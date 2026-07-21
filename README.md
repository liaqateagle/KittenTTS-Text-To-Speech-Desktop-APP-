<div align="center">

# 🐱 KittenTTS Desktop

**A fast, private, offline text-to-speech app for your desktop.**

Type text, pick one of 8 voices, and generate natural speech — entirely on your own machine, no
account, no cloud, no data leaving your computer.

Built with **Tauri v2 + React** on top of [KittenML/KittenTTS](https://github.com/KittenML/KittenTTS) 0.8.

![KittenTTS Desktop — Studio](docs/screenshot.png)

</div>

---

## ✨ Features

- 🎙️ **8 expressive voices** — Bella, Jasper, Luna, Bruno, Rosie, Hugo, Kiki, Leo — each with an
  instant, pre-rendered preview so you can audition before generating.
- ⚡ **On-device & offline** — runs a CPU-only ONNX model locally. Once a model is downloaded, the
  app works with **zero network**. No API keys, no telemetry.
- 🎚️ **Studio controls** — model, voice, speed (0.5×–2.0×), and output format (WAV / MP3 / FLAC),
  with a live waveform player, `Ctrl/Cmd+Enter` to generate, and one-click **Save As**.
- 🌊 **Streaming synthesis** — start hearing long text while the rest still renders, with
  sentence-aware chunking.
- 📚 **History** — every generation is saved with its text and settings; search, replay, re-generate
  with tweaks, export, or clear.
- 📦 **Model management** — download / verify / activate / delete models in-app, with live progress
  and resumable downloads.
- 🎨 **Polished UX** — light / dark / system themes, keyboard-navigable, `prefers-reduced-motion`
  aware, sensible empty/error/loading states throughout.

## 📥 Download & install

Grab the latest installer from the [**Releases**](../../releases/latest) page:

| Platform | File |
|---|---|
| **Windows** | `KittenTTS_x.y.z_x64-setup.exe` (NSIS installer) or `KittenTTS_x.y.z_x64_en-US.msi` |
| **macOS (Apple Silicon)** | `KittenTTS_x.y.z_aarch64.dmg` |

> [!NOTE]
> The installers are **not code-signed** yet. On Windows, SmartScreen may warn you — choose
> *More info → Run anyway*. On macOS, right-click the app → *Open* the first time to get past
> Gatekeeper.

On first launch, open **Settings → Models**, download a model (**Mini** is the best-quality default,
~79 MB), and you're ready to generate. Models download once and are cached in your OS app-data
folder.

## 🚀 Quick start (from source)

**Prerequisites:** [Node](https://nodejs.org/) 20+, [Rust](https://www.rust-lang.org/tools/install)
stable (+ your OS's [Tauri prerequisites](https://tauri.app/start/prerequisites/)), and
[uv](https://docs.astral.sh/uv/).

```bash
# clone
git clone <this-repo-url> kittentts-desktop && cd kittentts-desktop

# set up the Python sidecar env (once)
cd sidecar && uv sync --extra dev && cd ..

# install frontend deps (once)
npm install

# run the app in dev mode
npm run tauri dev
```

In dev mode the Rust core launches the sidecar straight from the uv venv — no packaging step needed.

## 🧩 How it works

```
┌─────────────────────────────┐
│  React + TypeScript (WebView)│  Studio / Voices / History / Settings
└──────────────┬──────────────┘
               │  Tauri IPC (invoke / events)
┌──────────────▼──────────────┐
│  Rust core (src-tauri)      │  spawns & owns the sidecar, holds the port + bearer token,
│                             │  proxies every request, re-emits progress as events
└──────────────┬──────────────┘
               │  authenticated HTTP on 127.0.0.1:<ephemeral>
┌──────────────▼──────────────┐
│  Python sidecar (FastAPI)   │  KittenTTS synthesis, model download, audio encoding
└─────────────────────────────┘
```

The WebView **never** talks to the sidecar directly. The sidecar binds a random loopback port,
mints a 32-byte bearer token at startup, and requires it on every request; only the Rust core knows
the token. See [plan.md §2](plan.md) for the full security posture.

## 🏗️ Build & package

Packaging is **two ordered steps** — the Python sidecar is frozen first, then Tauri bundles it in:

```bash
# 1. freeze the sidecar → src-tauri/binaries/kitten-sidecar/  (PyInstaller onedir)
cd sidecar && uv run python build.py --clean && cd ..

# 2. build the app + installers
npm run tauri build
```

Output lands in `src-tauri/target/release/bundle/`. This is exactly what CI runs per-OS — see
[`.github/workflows/build.yml`](.github/workflows/build.yml). Pushing a `v*` tag builds Windows +
macOS and publishes a GitHub Release with the installers attached.

<details>
<summary><b>Packaging details</b></summary>

- The sidecar is a PyInstaller `--onedir` bundle (not onefile — onefile re-extracts a ~260 MB
  payload to temp on every launch). It's shipped via Tauri's `bundle.resources` and resolved at
  runtime by [`src-tauri/src/sidecar.rs`](src-tauri/src/sidecar.rs).
- The freeze **excludes torch** and its transitive deps (KittenTTS is pure ONNX) and prunes
  English-unused espeak dictionaries / Babel locale data.
- Bundled offline dependencies that matter: `espeakng_loader` (espeak-ng + English phoneme data),
  `en_core_web_sm` (the spaCy model misaki's G2P loads), `onnxruntime`, `soundfile` (libsndfile).
- **Type generation:** the pydantic models in `sidecar/kitten_sidecar/schema.py` are the single
  source of truth for the HTTP contract. Regenerate the TS mirror with
  `cd sidecar && uv run python export_types.py` (CI fails if it's stale).

</details>

## 🧪 Tests

```bash
cd sidecar && uv run python -m pytest -v   # sidecar suite (use `python -m pytest`, not bare `pytest`)
```

## 🗺️ Project layout

| Path | What |
|---|---|
| `src/` | React frontend (routes, components, IPC wrappers, stores) |
| `src-tauri/` | Rust core — sidecar lifecycle, command proxies, bundling config |
| `sidecar/` | Python FastAPI sidecar — engine, model download, encoding, `build.py` freeze |
| `plan.md` / `progress.md` | Design doc and phase-by-phase build history |

## 📄 License & credits

Built on [KittenTTS](https://github.com/KittenML/KittenTTS) (Apache 2.0). Model weights are
downloaded at runtime from Hugging Face, not bundled. Voices are English (US); the app carries a
`language` field so a future multilingual model drops in cleanly.

> **Not yet done:** code-signing / macOS notarization and auto-update are intentionally out of scope
> for now.
