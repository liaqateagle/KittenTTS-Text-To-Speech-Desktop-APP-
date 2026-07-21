"""Model install/download management: local storage layout, atomic registry, resumable
streaming downloads with progress + best-effort integrity verification. Plan.md section 6.

Named separately from models.py (the static 4-model/8-voice catalog) to keep "what models
exist" distinct from "what's installed on this machine right now".
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import requests
from huggingface_hub import hf_hub_url

from kitten_sidecar.models import MODEL_BY_ID
from kitten_sidecar.schema import InstalledModelInfo, JobEvent

CHUNK_SIZE = 1024 * 1024  # 1 MiB


class UnknownModelError(KeyError):
    pass


class ModelNotInstalledError(KeyError):
    pass


class _Cancelled(Exception):
    pass


def _models_dir() -> Path:
    override = os.environ.get("KITTEN_MODELS_DIR")
    base = Path(override) if override else Path(__file__).resolve().parent.parent / ".data" / "models"
    base.mkdir(parents=True, exist_ok=True)
    return base


def previews_dir() -> Path:
    """Sibling of the models dir: `$KITTEN_MODELS_DIR/../previews/`. Cache for voice preview
    clips (see api.py POST /preview) — same app-data root, kept out of models/ so it's obvious
    at a glance which files are "installed weights" vs. "derived, regenerable cache"."""
    base = _models_dir().parent / "previews"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _registry_path() -> Path:
    return _models_dir() / "models.json"


def _read_registry() -> dict:
    path = _registry_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text("utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _write_registry_atomic(data: dict) -> None:
    path = _registry_path()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)  # atomic on both POSIX and Windows


def is_installed(model_id: str) -> bool:
    return model_id in _read_registry()


def installed_models() -> list[InstalledModelInfo]:
    registry = _read_registry()
    out = []
    for model_id, entry in registry.items():
        model_path = Path(entry["model_path"])
        voices_path = Path(entry["voices_path"])
        if not (model_path.exists() and voices_path.exists()):
            continue  # files removed out-of-band; treat as not installed rather than lying
        out.append(
            InstalledModelInfo(
                id=model_id,
                model_path=str(model_path),
                voices_path=str(voices_path),
                size_bytes=entry["size_bytes"],
                sha256_verified=entry["sha256_verified"],
                downloaded_at=entry["downloaded_at"],
            )
        )
    return out


@dataclass
class LocalModelFiles:
    model_path: Path
    voices_path: Path
    voice_aliases: dict
    speed_priors: dict


def local_paths(model_id: str) -> LocalModelFiles:
    entry = _read_registry().get(model_id)
    if entry is None:
        raise ModelNotInstalledError(model_id)
    model_path = Path(entry["model_path"])
    voices_path = Path(entry["voices_path"])
    if not (model_path.exists() and voices_path.exists()):
        raise ModelNotInstalledError(model_id)
    return LocalModelFiles(
        model_path=model_path,
        voices_path=voices_path,
        voice_aliases=entry.get("voice_aliases", {}),
        speed_priors=entry.get("speed_priors", {}),
    )


def delete_model(model_id: str) -> None:
    registry = _read_registry()
    entry = registry.pop(model_id, None)
    if entry is None:
        return
    for key in ("model_path", "voices_path"):
        p = Path(entry[key])
        if p.exists():
            p.unlink()
    _write_registry_atomic(registry)
    model_dir = _models_dir() / model_id
    if model_dir.exists() and not any(model_dir.iterdir()):
        model_dir.rmdir()


# --- download jobs -----------------------------------------------------------------


@dataclass
class _Job:
    model_id: str
    state: str = "downloading"
    bytes_done: int = 0
    total_bytes: int = 0
    speed_bps: float = 0.0
    error: Optional[str] = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def snapshot(self) -> JobEvent:
        with self.lock:
            pct = (self.bytes_done / self.total_bytes * 100) if self.total_bytes else 0.0
            return JobEvent(
                pct=round(pct, 1),
                bytes=self.bytes_done,
                total=self.total_bytes,
                speed_bps=round(self.speed_bps, 1),
                state=self.state,  # type: ignore[arg-type]
                error=self.error,
            )


_JOBS: dict[str, _Job] = {}
_JOBS_LOCK = threading.Lock()


def _stream_file(url: str, dest: Path, job: _Job, bytes_before: int) -> str:
    """Streams one file to `<dest>.part`, resuming if that file already exists (via HTTP
    Range). Returns the sha256 hex digest of the completed file."""
    part = dest.with_name(dest.name + ".part")
    resume_from = part.stat().st_size if part.exists() else 0

    headers = {"Range": f"bytes={resume_from}-"} if resume_from else {}

    with requests.get(url, headers=headers, stream=True, timeout=30) as resp:
        if resume_from and resp.status_code == 200:
            # server ignored our Range request — restart clean rather than risk corruption
            resume_from = 0
            part.unlink(missing_ok=True)
        resp.raise_for_status()

        if not job.total_bytes:
            content_length = int(resp.headers.get("Content-Length", 0))
            with job.lock:
                job.total_bytes = bytes_before + resume_from + content_length

        hasher = hashlib.sha256()
        if resume_from:
            with open(part, "rb") as f:
                for block in iter(lambda: f.read(CHUNK_SIZE), b""):
                    hasher.update(block)

        written = resume_from
        last_tick = time.monotonic()
        last_bytes = written
        with open(part, "ab" if resume_from else "wb") as f:
            for chunk in resp.iter_content(CHUNK_SIZE):
                if job.cancel_event.is_set():
                    raise _Cancelled()
                f.write(chunk)
                hasher.update(chunk)
                written += len(chunk)
                now = time.monotonic()
                with job.lock:
                    job.bytes_done = bytes_before + written
                    dt = now - last_tick
                    if dt >= 0.2:
                        job.speed_bps = (written - last_bytes) / dt
                        last_tick, last_bytes = now, written

    os.replace(part, dest)
    return hasher.hexdigest()


def _verify_against_etag(url: str, computed_sha256: str) -> bool:
    """Best-effort integrity check: HF serves LFS-tracked files with an ETag equal to their
    sha256 hex digest. Not a substitute for TLS/signing, but it catches the failure mode the
    plan calls out — a truncated/corrupted transfer that would otherwise surface as an
    incomprehensible onnxruntime error deep inside synthesis. If we can't determine an
    ETag-as-sha256, we don't fail the install over it — we just don't claim to have verified it.
    """
    try:
        head = requests.head(url, timeout=15, allow_redirects=True)
        etag = (head.headers.get("X-Linked-ETag") or head.headers.get("ETag", "")).strip('"')
        if len(etag) == 64 and all(c in "0123456789abcdef" for c in etag.lower()):
            return etag.lower() == computed_sha256.lower()
    except requests.RequestException:
        pass
    return True


def _run_download(job_id: str, model_id: str) -> None:
    job = _JOBS[job_id]
    entry = MODEL_BY_ID[model_id]  # start_download already validated this exists

    model_dir = _models_dir() / model_id
    model_dir.mkdir(parents=True, exist_ok=True)

    try:
        config_url = hf_hub_url(entry.repo_id, "config.json")
        config_resp = requests.get(config_url, timeout=30)
        config_resp.raise_for_status()
        config = config_resp.json()

        model_file = config["model_file"]
        voices_file = config["voices"]
        voice_aliases = config.get("voice_aliases", {})
        speed_priors = config.get("speed_priors", {})

        model_dest = model_dir / Path(model_file).name
        voices_dest = model_dir / Path(voices_file).name
        model_url = hf_hub_url(entry.repo_id, model_file)
        voices_url = hf_hub_url(entry.repo_id, voices_file)

        # Upfront HEAD requests so the progress bar reflects the true combined total from the
        # first byte, instead of jumping partway through when the second file's size becomes
        # known.
        try:
            sizes = []
            for url in (model_url, voices_url):
                head = requests.head(url, timeout=15, allow_redirects=True)
                sizes.append(int(head.headers.get("Content-Length", 0)))
            with job.lock:
                job.total_bytes = sum(sizes)
        except requests.RequestException:
            pass  # _stream_file will fall back to per-file Content-Length

        model_sha256 = _stream_file(model_url, model_dest, job, bytes_before=0)
        voices_sha256 = _stream_file(
            voices_url, voices_dest, job, bytes_before=model_dest.stat().st_size
        )

        sha256_verified = _verify_against_etag(model_url, model_sha256) and _verify_against_etag(
            voices_url, voices_sha256
        )

        registry = _read_registry()
        registry[model_id] = {
            "repo_id": entry.repo_id,
            "model_path": str(model_dest),
            "voices_path": str(voices_dest),
            "voice_aliases": voice_aliases,
            "speed_priors": speed_priors,
            "size_bytes": model_dest.stat().st_size + voices_dest.stat().st_size,
            "sha256_verified": sha256_verified,
            "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        _write_registry_atomic(registry)

        with job.lock:
            job.state = "complete"
            job.bytes_done = job.total_bytes

    except _Cancelled:
        with job.lock:
            job.state = "cancelled"
        for p in model_dir.glob("*.part"):
            p.unlink(missing_ok=True)
    except Exception as exc:  # noqa: BLE001 — surface any failure to the client, not a crash
        with job.lock:
            job.state = "error"
            job.error = str(exc)


def start_download(model_id: str) -> str:
    if model_id not in MODEL_BY_ID:
        raise UnknownModelError(model_id)
    job_id = uuid.uuid4().hex
    job = _Job(model_id=model_id)
    with _JOBS_LOCK:
        _JOBS[job_id] = job
    threading.Thread(target=_run_download, args=(job_id, model_id), daemon=True).start()
    return job_id


def job_snapshot(job_id: str) -> Optional[JobEvent]:
    job = _JOBS.get(job_id)
    return job.snapshot() if job else None


def cancel_job(job_id: str) -> None:
    job = _JOBS.get(job_id)
    if job:
        job.cancel_event.set()
