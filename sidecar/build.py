"""Freeze the KittenTTS sidecar into a standalone bundle with PyInstaller (plan.md §8, Phase 7).

Output: an ``--onedir`` bundle named with the Tauri target triple so the Tauri bundler can pick
the right one per platform::

    binaries/kitten-sidecar-<target-triple>/
        kitten-sidecar[.exe]     # the launcher
        _internal/               # onnxruntime DLLs, espeak-ng data, spacy model, ...

Why onedir, not onefile (plan.md §8): onefile re-extracts the whole ~100 MB payload
(onnxruntime + spacy + libsndfile + espeak data) to a temp dir on *every* launch, adding seconds
of startup latency and tripping antivirus heuristics. onedir pays that cost once at install time.

Why this folder is bundled via Tauri's ``bundle.resources`` and NOT ``bundle.externalBin``:
externalBin copies a single named binary and appends the target triple to it — it has no way to
carry the ``_internal/`` sibling tree an onedir build needs. So src-tauri/tauri.conf.json maps
this whole folder in through ``bundle.resources`` instead, and src-tauri/src/sidecar.rs resolves
``<resource_dir>/sidecar/kitten-sidecar[.exe]`` at runtime. (A single-file build *would* fit
externalBin; we accept the resources indirection to keep onedir's startup win.)

Excludes (verified safe in progress.md Phase 0 via a sys.meta_path import blocker): torch,
curated_transformers, spacy_curated_transformers. misaki's English G2P uses spaCy's plain
tokenizer pipeline, which never imports torch — dropping it recovers the plan's size target.

Usage:
    cd sidecar && uv run python build.py
    cd sidecar && uv run python build.py --clean   # wipe previous build/dist first
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SIDECAR_DIR = Path(__file__).resolve().parent
# Emit straight into src-tauri/ so tauri.conf.json's bundle.resources path is a stable sibling
# relative reference regardless of where this script is run from.
OUT_ROOT = SIDECAR_DIR.parent / "src-tauri" / "binaries"
WORK_DIR = SIDECAR_DIR / "build" / "pyi-work"
SPEC_DIR = SIDECAR_DIR / "build"

NAME = "kitten-sidecar"

# Packages whose data files / bundled native libraries PyInstaller's import graph does NOT pick
# up on its own — each needs an explicit collect so the frozen app is fully offline:
#   espeakng_loader   → ships espeak-ng.dll + the 19 MB espeak-ng-data phoneme dir (engine.py
#                       points PHONEMIZER_ESPEAK_* at these at runtime; no dll = no phonemization)
#   en_core_web_sm    → the spaCy English model misaki.en.G2P loads via spacy.load(); in dev it
#                       silently pip-installs on first use, which a frozen binary cannot do
#   misaki / kittentts→ carry JSON pronunciation dictionaries and config alongside the code
#   spacy / thinc     → Cython extensions + lang data the tokenizer pipeline needs
COLLECT_ALL = [
    "espeakng_loader",
    "en_core_web_sm",
    "misaki",
    "kittentts",
    "spacy",
    "thinc",
    "srsly",
    "catalogue",
    # misaki's import chain (misaki -> segments -> csvw -> language_tags/babel) reaches these
    # third-party packages whose JSON/locale data files PyInstaller's code-graph doesn't collect
    # on its own — without them the frozen exe dies at import with a FileNotFoundError.
    "language_tags",
    "babel",
    "csvw",
    "segments",
]

# uvicorn lazy-imports its event-loop / protocol implementations by string name, so the import
# graph misses them unless we pull the whole subtree in.
COLLECT_SUBMODULES = [
    "uvicorn",
    "kitten_sidecar",
]

# Dead weight for our use case (see module docstring). Excluding torch also transitively drops
# sympy/networkx/etc., which are only reachable through it.
EXCLUDES = [
    "torch",
    "curated_transformers",
    "spacy_curated_transformers",
    "matplotlib",
    "scipy",
    "tkinter",
    "pytest",
    "IPython",
    # huggingface_hub's Xet transfer accelerator (~9 MB native .pyd). We only use huggingface_hub
    # for hf_hub_url() (URL building) and download over plain `requests` (downloads.py), so the
    # Xet backend is never invoked — dead weight.
    "hf_xet",
    # `--collect-all spacy/thinc/srsly/catalogue` also sweeps in each package's *test suite*
    # (spacy.tests.*, thinc.tests.*, …), which pulls _pytest/rich/rdflib/httpx and hundreds of
    # modules the sidecar never runs. Dropping them shrinks the bundle and narrows the surface
    # PyInstaller's isolated binary-dependency analysis has to import (that step crashed importing
    # spacy.lang.fr on a full sweep).
    "spacy.tests",
    "thinc.tests",
    "srsly.tests",
    "catalogue.tests",
]

# English-only data prune (verified safe: the frozen smoke test synthesizes byte-identically
# after this runs). Cuts ~55 MB by dropping locale/phoneme data no English synthesis touches:
#   babel  → keep only root + en locale-data (imported transitively via
#            phonemizer.backend.segments -> csvw -> babel, but no non-en locale is ever requested)
#   espeak → keep only en_dict (espeak loads a language's *_dict only when phonemizing it)
KEEP_BABEL_LOCALES = {"root.dat", "en.dat"}
KEEP_ESPEAK_DICTS = {"en_dict"}


def target_triple() -> str:
    """The Rust host triple, e.g. x86_64-pc-windows-msvc — matches how Tauri names sidecars."""
    try:
        out = subprocess.run(
            ["rustc", "-vV"], capture_output=True, text=True, check=True
        ).stdout
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        raise SystemExit(
            "could not run `rustc -vV` to determine the target triple — is Rust installed and on "
            f"PATH? ({exc})"
        )
    for line in out.splitlines():
        if line.startswith("host:"):
            return line.split(":", 1)[1].strip()
    raise SystemExit("`rustc -vV` output had no `host:` line")


def _robust_rmtree(path: Path, attempts: int = 5) -> None:
    """rmtree that retries transient Windows locks. Antivirus / the file indexer briefly hold
    handles on a freshly-written bundle, so a plain rmtree can raise WinError 32/5 that a short
    wait-and-retry clears."""
    for i in range(attempts):
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(1.5)


def _prune_data(final_dir: Path) -> None:
    """Delete English-unused locale/phoneme data from the collected bundle (see KEEP_* above)."""
    internal = final_dir / "_internal"
    removed = 0

    babel_locales = internal / "babel" / "locale-data"
    if babel_locales.is_dir():
        for dat in babel_locales.glob("*.dat"):
            if dat.name not in KEEP_BABEL_LOCALES:
                dat.unlink()
                removed += 1

    espeak_data = internal / "espeakng_loader" / "espeak-ng-data"
    if espeak_data.is_dir():
        for dict_file in espeak_data.glob("*_dict"):
            if dict_file.name not in KEEP_ESPEAK_DICTS:
                dict_file.unlink()
                removed += 1

    print(f"[build] pruned {removed} English-unused data files")


def build(clean: bool) -> Path:
    triple = target_triple()
    dist_dir = OUT_ROOT
    # PyInstaller writes to <distpath>/<name>/. We keep that constant name (no target-triple
    # suffix): unlike Tauri's `externalBin` — which bundles every triple and picks one at runtime
    # — `bundle.resources` copies a fixed path, so each platform's CI runner just builds into this
    # same `binaries/kitten-sidecar/` before `tauri build`. The triple is printed for information
    # only. (This also sidesteps a Windows `os.rename` "access denied" race on the freshly-written
    # exe that a rename-to-triple step tripped over.)
    final_dir = dist_dir / NAME

    if clean:
        for d in (WORK_DIR, final_dir):
            if d.exists():
                _robust_rmtree(d)

    args = [
        "frozen_entry.py",
        "--name", NAME,
        "--onedir",
        "--noconfirm",
        "--console",          # we need real stdout (READY line) + stdin (watchdog) — not windowed
        "--distpath", str(dist_dir),
        "--workpath", str(WORK_DIR),
        "--specpath", str(SPEC_DIR),
        "--paths", str(SIDECAR_DIR),
    ]
    for pkg in COLLECT_ALL:
        args += ["--collect-all", pkg]
    for pkg in COLLECT_SUBMODULES:
        args += ["--collect-submodules", pkg]
    for pkg in EXCLUDES:
        args += ["--exclude-module", pkg]

    from PyInstaller import __main__ as pyi

    os.chdir(SIDECAR_DIR)
    print(f"[build] freezing {NAME} for {triple} …", flush=True)
    pyi.run(args)  # --noconfirm makes PyInstaller overwrite final_dir in place

    _prune_data(final_dir)

    exe = final_dir / (f"{NAME}.exe" if os.name == "nt" else NAME)
    size_mb = sum(f.stat().st_size for f in final_dir.rglob("*") if f.is_file()) / (1024 * 1024)
    print(f"\n[build] done: {exe}")
    print(f"[build] bundle size: {size_mb:.0f} MB")
    return exe


def main() -> None:
    ap = argparse.ArgumentParser(description="Freeze the KittenTTS sidecar with PyInstaller.")
    ap.add_argument("--clean", action="store_true", help="remove prior build/dist first")
    args = ap.parse_args()
    exe = build(clean=args.clean)
    if not exe.exists():
        raise SystemExit(f"expected launcher not found at {exe}")


if __name__ == "__main__":
    sys.exit(main())
