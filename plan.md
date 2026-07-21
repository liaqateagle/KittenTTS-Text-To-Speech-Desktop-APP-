# KittenTTS Desktop — Implementation Plan

A cross-platform desktop TTS application: **Tauri v2 + React** frontend, **Python sidecar** running
[KittenTTS](https://github.com/KittenML/KittenTTS) v0.8 for synthesis.

---

## 1. Ground truth about KittenTTS (verified 2026-07-20)

Design decisions below depend on these facts, so they are stated first.

### Models (v0.8 line)

| Repo ID | Params | Size | Notes |
|---|---|---|---|
| `KittenML/kitten-tts-mini-0.8` | 80M | ~79 MB | Best quality |
| `KittenML/kitten-tts-micro-0.8` | 40M | ~41 MB | Balanced |
| `KittenML/kitten-tts-nano-0.8-fp32` | 15M | ~56 MB | Fast, fp32 |
| `KittenML/kitten-tts-nano-0.8-int8` | 15M | ~25 MB | Smallest / fastest |

Each repo contains an `.onnx` graph (e.g. `kitten_tts_mini_v0_8.onnx`) plus `voices.npz`.
The library can load from a repo ID **or** from explicit local `model.onnx` + `voices.npz` paths —
the latter is what we use, since we manage downloads ourselves.

### Voices — 8 total

`Bella`, `Jasper`, `Luna`, `Bruno`, `Rosie`, `Hugo`, `Kiki`, `Leo`

Same set across all four model variants. Gender split is 4 female / 4 male, but the upstream repo
does not publish per-voice metadata (age, accent, timbre) — we author our own descriptors and
preview clips locally.

### Languages — English only

There is no multilingual model in the KittenTTS line. The Rust port bundles espeak-ng with 100+
languages, but that only affects *phonemization*, not the acoustic model — non-English input
produces English-accented mispronunciation, not real language support.

**Consequence:** we do not ship a language dropdown pretending to offer choices. The data model
carries a `language` field (`"en-US"`) on voices and models so a future multilingual release drops
in cleanly, and the UI renders a static, non-interactive "English (US)" badge in the voice picker.
If a multilingual model ships later, the badge becomes a filter with zero schema churn.

### Other

- Output: **24 kHz**, mono, float32 → we encode to WAV/MP3/FLAC.
- Params: `voice` (str), `speed` (float, default 1.0), `clean_text` (bool — expands numbers/currency).
- Runtime: CPU-only ONNX. No GPU path. No CUDA wheels to package. This is a large packaging win.
- License: Apache 2.0. Model weights redistributable, but we download at runtime rather than
  bundling (keeps installer ~15 MB instead of ~200 MB).

---

## 2. Architecture

```
┌─────────────────────────────────────────────────────┐
│  Tauri Window (WebView)                             │
│  React 19 + TS + Tailwind + shadcn/ui               │
│  Zustand state · TanStack Query for sidecar calls   │
└────────────────────┬────────────────────────────────┘
                     │ Tauri IPC (invoke / event)
┌────────────────────▼────────────────────────────────┐
│  Rust Core (src-tauri)                              │
│  · sidecar lifecycle (spawn, health, restart, kill) │
│  · secrets: port + bearer token                     │
│  · fs: app data dirs, file save dialogs             │
│  · proxies HTTP → sidecar, re-emits SSE as events   │
└────────────────────┬────────────────────────────────┘
                     │ HTTP on 127.0.0.1:<ephemeral>
┌────────────────────▼────────────────────────────────┐
│  Python Sidecar (FastAPI + uvicorn, PyInstaller)    │
│  · KittenTTS model pool (LRU, 1–2 loaded)           │
│  · synthesis, streaming, chunking                   │
│  · HF model download w/ progress                    │
│  · audio encode (wav/mp3/flac)                      │
└─────────────────────────────────────────────────────┘
```

### Why HTTP-over-loopback instead of stdio JSON-RPC

Stdio is simpler for request/response, but we need **streamed audio** (start playback before a long
paragraph finishes) and **progress streams** (model downloads). Multiplexing binary audio + progress
+ RPC over one stdout pipe means inventing a framing protocol. HTTP gives us chunked transfer, SSE,
and `Range` requests for free, and makes the sidecar independently testable with `curl`.

**Security posture** (this matters — a naive local server is an open door for any process/webpage on
the machine):
- Bind `127.0.0.1` only, **port 0** (OS assigns ephemeral).
- Sidecar generates a random 32-byte bearer token at startup, prints
  `KITTEN_READY {"port":PORT,"token":"..."}` as a single line on stdout, then never logs it again.
- Rust parses that line, holds the token, and **never exposes it to the WebView**. All frontend
  traffic goes through Tauri `invoke` commands; the WebView cannot reach the sidecar directly.
- Sidecar requires `Authorization: Bearer <token>` on every route and enforces an `Origin`
  denylist to blunt DNS-rebinding.
- Sidecar exits if stdin closes (parent died) — a watchdog thread. Prevents orphaned processes.

---

## 3. Tech stack

**Frontend**
- React 19, TypeScript, Vite
- Tailwind CSS v4 + shadcn/ui (Radix primitives — accessible by default)
- Zustand (app state), TanStack Query (sidecar data/caching)
- `wavesurfer.js` for waveform + scrub
- `framer-motion` for transitions (used sparingly)
- `react-hook-form` + `zod` for the settings forms

**Rust**
- Tauri v2
- `tauri-plugin-shell` (sidecar), `-dialog`, `-fs`, `-store` (persisted settings), `-opener`
- `reqwest` (proxy to sidecar), `tokio`, `serde`

**Python**
- 3.11 (best PyInstaller support / wheel availability)
- `kittentts==0.8.1`, `onnxruntime`, `fastapi`, `uvicorn`, `soundfile`, `numpy`, `huggingface-hub`
- `uv` for dependency management, PyInstaller for freezing

---

## 4. Repository layout

```
kittentts-desktop/
├── plan.md
├── package.json
├── src/                          # React
│   ├── main.tsx  App.tsx
│   ├── routes/
│   │   ├── Studio.tsx            # main synthesis workspace
│   │   ├── Voices.tsx            # voice gallery + previews
│   │   ├── History.tsx           # past generations
│   │   └── settings/
│   │       ├── Models.tsx        # download/manage/switch  ← core requirement
│   │       ├── Audio.tsx         # format, sample rate, output dir
│   │       ├── Appearance.tsx    # theme, density
│   │       └── Advanced.tsx      # sidecar diagnostics, cache, logs
│   ├── components/
│   │   ├── editor/               # TextEditor, CharCounter, ChunkPreview
│   │   ├── player/               # WaveformPlayer, TransportBar
│   │   ├── voice/                # VoiceCard, VoiceGrid, VoicePreviewButton
│   │   └── ui/                   # shadcn generated
│   ├── lib/
│   │   ├── ipc.ts                # typed wrappers over invoke()
│   │   ├── types.ts              # shared types, generated from sidecar schema
│   │   └── audio.ts
│   └── stores/
├── src-tauri/
│   ├── tauri.conf.json
│   ├── capabilities/default.json
│   └── src/
│       ├── lib.rs
│       ├── sidecar.rs            # spawn/health/restart/shutdown
│       ├── commands/             # tts.rs, models.rs, files.rs
│       └── state.rs
├── sidecar/
│   ├── pyproject.toml
│   ├── kitten_sidecar/
│   │   ├── __main__.py           # port-0 bind, token, READY line, stdin watchdog
│   │   ├── api.py                # FastAPI routes
│   │   ├── engine.py             # KittenTTS wrapper + model pool
│   │   ├── models.py             # registry, download, verify, delete
│   │   ├── chunking.py           # sentence-aware splitting
│   │   ├── encode.py             # wav/mp3/flac
│   │   └── schema.py             # pydantic → JSON Schema → TS types
│   ├── tests/
│   └── build.py                  # PyInstaller → binaries/<target-triple>
└── resources/voice-previews/     # pre-rendered 3s clips, shipped in installer
```

---

## 5. Sidecar API contract

All routes require `Authorization: Bearer <token>`.

| Method | Route | Purpose |
|---|---|---|
| `GET` | `/health` | `{status, version, loaded_model, uptime_s}` |
| `GET` | `/catalog` | Static registry: 4 models × metadata, 8 voices × metadata |
| `GET` | `/models` | Installed models: `{id, path, size_bytes, sha256_ok, installed_at}` |
| `POST` | `/models/{id}/download` | Starts download, returns `{job_id}` |
| `GET` | `/jobs/{job_id}/events` | **SSE**: `{pct, bytes, total, speed_bps, state}` |
| `DELETE` | `/models/{id}` | Remove weights from disk |
| `POST` | `/models/{id}/activate` | Load into memory, evict LRU |
| `POST` | `/synthesize` | Full render → audio bytes (`Content-Type` per format) |
| `POST` | `/synthesize/stream` | Chunked WAV, first-chunk latency target < 400 ms |
| `POST` | `/preview` | Short fixed sentence for a voice, cached on disk |
| `POST` | `/cancel/{job_id}` | Abort in-flight synthesis |

**Synthesize request**
```json
{
  "text": "…",
  "model_id": "kitten-tts-mini-0.8",
  "voice": "Jasper",
  "speed": 1.0,
  "clean_text": true,
  "format": "wav",
  "sample_rate": 24000,
  "chunk_strategy": "sentence",
  "seed": null
}
```

Pydantic models are the single source of truth: `build.py` emits JSON Schema →
`json-schema-to-typescript` → `src/lib/types.ts`. No hand-maintained type duplication across the
three languages.

---

## 6. Model management (Settings → Models)

This is the feature with the most hidden complexity, so it gets explicit design.

**Storage:** `$APPDATA/com.<you>.kittentts/models/<repo-id>/` — resolved via Tauri's app-data API,
not hardcoded, so it's correct on Windows/macOS/Linux.

**Registry file:** `models.json` alongside the weights, recording per-model `{repo_id, files,
sha256, size, downloaded_at, source_revision}`. Written atomically (temp + rename) so a crash
mid-write cannot corrupt it.

**Download flow**
1. Card shows state: `Not installed` / `Downloading 43%` / `Installed` / `Active` / `Update available`.
2. Download streams to `<file>.part`, hashes as it writes, renames on success. Interrupted downloads
   resume via HTTP `Range` when the server supports it, else restart clean.
3. Integrity: verify sha256 against the HF-reported blob hash. A truncated ONNX file otherwise fails
   deep inside onnxruntime with an incomprehensible error — catching it here produces a real message.
4. Progress surfaces through SSE → Rust → `emit` → React. Cancellable; cancel deletes the `.part`.

**Switching models:** activation is async and non-blocking. The UI keeps the previous model live
until the new one loads, then swaps — no dead period where synthesis is unavailable. Model pool
keeps at most 2 loaded (configurable), evicting LRU, since mini+micro together is ~120 MB RSS.

**Deletion:** blocked with an explanation if the model is currently active and it's the only one
installed. Never silently leaves the app in a state with no usable engine.

**Offline:** the app is fully functional with zero network once any model is installed. The Models
page degrades to showing installed items with a clear offline indicator rather than spinning.

---

## 7. UI/UX design

**Visual direction:** dark-first, warm neutral greys with a single accent; generous whitespace;
type-led hierarchy (no decorative chrome). Light theme fully supported, follows OS by default.
Layout: persistent left rail (Studio / Voices / History / Settings) + content area. Custom Tauri
titlebar for a native-but-branded feel.

### Studio (primary screen)
- Large text editor, centered, max ~72ch measure. Live char count + estimated audio duration.
- Sticky bottom control bar: voice chip (opens picker), speed slider (0.5–2.0 with 1.0 detent),
  model chip, format chip, and a prominent **Generate** button.
- `Cmd/Ctrl+Enter` generates. Every control is keyboard reachable.
- On generate: inline waveform player expands beneath the editor — play/pause, scrub, download,
  "save as", regenerate. Not a modal; the text stays visible and editable for iteration.
- Long text (>1000 chars) shows a chunk preview strip so the user sees where sentence splits land
  before committing to a long render.
- Streaming mode plays the first chunk while later chunks render, with a subtle buffering indicator.

### Voices
- Grid of 8 voice cards. Each: name, gender, an authored one-line character descriptor, an
  "English (US)" badge, and an instant-play preview button using pre-rendered clips (no model load
  needed → previews work before the first download completes).
- Star to favourite; favourites pin to the top of the Studio picker.
- Card click sets the active voice and returns to Studio.

### History
- Every generation persisted with text, params, timestamp, and audio file path.
- Search by text content, filter by voice/model. Replay, re-generate with modified params, export,
  delete. Bulk clear with size reclaimed shown.

### Settings
Four sections as listed in the layout. **Advanced** includes sidecar status (PID, port, uptime),
a restart button, log tail, and cache size with a clear action — real diagnostics rather than a
dead end when something breaks.

**Accessibility:** shadcn/Radix gives focus management and ARIA. We add: visible focus rings,
`prefers-reduced-motion` respected, 4.5:1 contrast minimum verified on both themes, full keyboard
path through generate → play → save.

---

## 8. Packaging & build

**Sidecar freeze:** PyInstaller `--onedir` (not `--onefile` — onefile extracts to temp on every
launch, adding seconds of startup and tripping antivirus heuristics). Output named with the Tauri
target triple: `binaries/kitten-sidecar-x86_64-pc-windows-msvc.exe`, declared in
`tauri.conf.json → bundle.externalBin`.

**Size control:** onnxruntime CPU wheel is the bulk. Exclude `onnxruntime-gpu`, torch (not needed —
KittenTTS is pure ONNX), scipy, and matplotlib via PyInstaller `excludes`. Target: sidecar bundle
< 120 MB, installer < 150 MB, no model weights included.

**CI (GitHub Actions):** matrix over `windows-latest` / `macos-14` (arm64) / `ubuntu-22.04`. Each
job builds the sidecar then `tauri build`. macOS needs codesign + notarization for the sidecar
binary specifically — an unsigned nested executable is the single most common Tauri-sidecar
shipping failure, so it gets a dedicated CI step and a smoke test that launches the built app.

**Windows note:** this is your dev platform. Verify early that no `espeak-ng` system dependency is
required at runtime — v0.8 appears to do its own text cleaning, but if a phonemizer backend is
needed, it must be bundled, and that materially changes packaging. This is Phase 0 work.

---

## 9. Phases

**Phase 0 — De-risk (½ day)**
Bare Python script: install `kittentts==0.8.1`, load mini-0.8, synthesize to WAV on Windows.
Confirm: no espeak-ng needed, no torch pulled in, CPU-only wheel resolves, latency on your machine.
*Everything downstream assumes this works — prove it before writing any UI.*

**Phase 1 — Sidecar** — FastAPI app, engine wrapper, model pool, `/health` `/catalog` `/synthesize`.
Runs standalone, tested with pytest + curl. No Tauri yet.

**Phase 2 — Tauri shell** — Spawn sidecar, READY handshake, token plumbing, health polling,
graceful shutdown, restart-on-crash. Ugly UI with one button that generates a WAV. This is the
integration risk; isolate it.

**Phase 3 — Studio UI** — Editor, controls, waveform player, save/export. The app becomes usable.

**Phase 4 — Model management** — Download with progress, verify, activate, delete, offline handling.

**Phase 5 — Voices + History** — Gallery, pre-rendered previews, favourites, persisted history.

**Phase 6 — Polish** — Streaming synthesis, chunking for long text, themes, keyboard shortcuts,
a11y pass, empty/error/loading states everywhere.

**Phase 7 — Package & ship** — PyInstaller, CI matrix, signing/notarization, installers, auto-update.

---

## 10. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| espeak-ng system dep needed on Windows | High — breaks packaging | Phase 0 spike settles it before anything is built on the assumption |
| PyInstaller + onnxruntime hidden imports | Medium | Known-good pattern; test the *frozen* binary in CI, not just the dev script |
| macOS notarization of nested sidecar binary | Medium | Dedicated CI step + smoke test on built artifact |
| Sidecar orphaned on hard app kill | Low | stdin watchdog + PID file cleanup on next launch |
| Slow synthesis on weak CPUs | Medium | Recommend nano-int8 by default on low core counts; streaming hides latency |
| KittenTTS 0.8 API drift | Low | Pin exact wheel version; engine wrapper isolates the surface to one file |

---

## 11. Decisions to confirm before Phase 1

1. **Default bundled model** — recommend nano-0.8-int8 (25 MB → fastest first-run) with mini-0.8
   offered as a one-click upgrade in Settings.
2. **Ship weights in installer, or download on first run?** — recommend download-on-first-run with a
   friendly onboarding screen; keeps the installer small and the update path simple.
3. **Target platforms for v1** — Windows-only first, or the full three-platform matrix from the
   start? This affects how much CI work lands in Phase 0 vs Phase 7.
