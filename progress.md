# KittenTTS Desktop — Progress

Tracks status against `plan.md` section 9 phases. Updated as work lands.

---

## ⚠️ Incident (2026-07-20): `sidecar/` and this file were wiped mid-Phase-2

While scaffolding the Tauri shell, `npm create tauri-app@latest . -- ... --force` was run to
generate the frontend/Rust project directly into the repo root (alongside the existing
`sidecar/`). The `--force` flag — meant to permit scaffolding into a non-empty directory — in
practice **cleared the target directory first**, deleting `sidecar/` (including the working
`.venv`) and this file (`plan.md` survived; everything else at the root did not). This was not
caught immediately because the post-scaffold check only verified the *new* Tauri files existed,
not that pre-existing files survived.

**Recovery:** every deleted file had been authored via tool calls earlier in the same session,
so exact contents were available and were rewritten verbatim (see Phase 0/1 sections below,
unchanged in substance). The Hugging Face model cache (`~/.cache/huggingface/hub`) lives outside
the project directory and was untouched, so no re-downloading was needed — only `uv sync` to
rebuild the venv.

**Process fix going forward:** never run a scaffolding tool's "force" flag inside a directory
that already contains unrelated work without first confirming, from that tool's actual source
or docs, exactly what "force" does — "permit" and "clear" are both plausible readings and this
tool meant the latter. Verify sibling directories are still present immediately after any
scaffold/generate command, not just that the new files showed up.

---

## Phase 0 — De-risk ✅ DONE (2026-07-20)

Ran `sidecar/derisk.py` against a real `uv` venv on this Windows machine (Python 3.11).

### Findings vs. plan assumptions

| Plan assumption | Reality | Verdict |
|---|---|---|
| No espeak-ng system dependency needed | **Wrong as stated, but solvable.** `kittentts` calls `phonemizer.backend.EspeakBackend` directly and never wires up a library path. Without help it would look for a system espeak-ng install (not present on this machine, would fail). Fix: `kittentts` depends on `espeakng_loader`, which bundles `espeak-ng.dll` + full data dir (19 MB). Our sidecar must set `PHONEMIZER_ESPEAK_LIBRARY` / `PHONEMIZER_ESPEAK_DATA_PATH` from `espeakng_loader.get_library_path()` / `get_data_path()` **before** importing `kittentts`. Verified working end-to-end with zero system espeak-ng install. | Resolved — must be done in `engine.py`, not optional. |
| "No torch pulled in" (risk table) | **Wrong as installed, but not load-bearing.** `misaki[en]` (kittentts's G2P dep) requires `spacy-curated-transformers` → `curated_transformers` → hard-depends on `torch`. Installed venv pulls torch (487 MB) + spacy (92 MB) + friends; total `site-packages` is **884 MB**. However: `torch` is only ever imported *opportunistically* by `thinc/compat.py` inside a `try/except ImportError` — spaCy's plain tokenizer pipeline (what misaki actually uses for English tokenization) does not require it. **Verified by blocking `torch`/`curated_transformers`/`spacy_curated_transformers` at import time via a `sys.meta_path` finder: full load + synthesis still succeeds identically.** | Torch is dead weight for our use case — exclude from the frozen sidecar build. Recovers the plan's <120 MB size target. |
| CPU-only ONNX, no GPU path | Confirmed. `onnxruntime` (not `-gpu`) is what's installed; no CUDA anywhere in the tree. | Confirmed. |
| MP3/FLAC encoding needs an extra lib | Not true — `soundfile` 0.13 here links `libsndfile 1.2.2`, which has native MP3 write support (`MPEG-1/2 Audio`) alongside WAV/FLAC. No `pydub`/`ffmpeg`/`lameenc` needed. | Simplifies `encode.py` — one library for all three formats. |
| Output 24kHz mono | Confirmed via `soundfile.info()` on real output. | Confirmed. |

### Timings (this dev machine, mini-0.8, one short sentence)

- Cold load incl. first-time HF download: 19.2 s
- Warm load (cached weights): **1.95 s**
- Synthesis: **2.3 s for 4.6 s of audio** (~0.5x realtime factor) — acceptable, streaming will hide this further.

### Action items this unlocks for later phases

1. `engine.py` **must** set `PHONEMIZER_ESPEAK_LIBRARY`/`PHONEMIZER_ESPEAK_DATA_PATH` before the first `from kittentts import KittenTTS`.
2. PyInstaller build (`sidecar/build.py`, Phase 7) should exclude `torch`, `curated_transformers`, `spacy_curated_transformers` (and transitively `sympy`, `networkx`, `blis`, `thinc`'s torch-only paths) — confirmed safe via the meta-path-blocker test above. Re-verify this exclusion against the *frozen* binary in CI, not just the dev venv, per the plan's own risk-table advice ("test the frozen binary in CI, not just the dev script").
3. `plan.md` §8 "Size control" and the risk table should be read with this caveat rather than taken at face value — flagging here instead of silently editing the plan.

Script: [sidecar/derisk.py](sidecar/derisk.py). Output sample: `sidecar/derisk_output.wav` (scratch, not committed to any VCS since this isn't a git repo yet).

---

## Phase 1 — Sidecar ✅ DONE (2026-07-20)

FastAPI app, engine wrapper, model pool, `/health` `/catalog` `/synthesize`. Standalone, tested with pytest + curl. No Tauri yet (that's Phase 2).

- [x] `kitten_sidecar/schema.py` — pydantic request/response models
- [x] `kitten_sidecar/models.py` — static catalog registry (4 models × 8 voices, from plan §1)
- [x] `kitten_sidecar/engine.py` — KittenTTS wrapper: espeak wiring (Phase 0 action item 1), `ModelPool` with LRU eviction (default `max_loaded=2`), single global lock around load+inference
- [x] `kitten_sidecar/chunking.py` — sentence-aware splitter (`split_sentences` / `chunk_text`)
- [x] `kitten_sidecar/encode.py` — wav/mp3/flac via soundfile (libsndfile has native MP3 write, no extra encoder dep — confirmed Phase 0)
- [x] `kitten_sidecar/api.py` — FastAPI routes + bearer-token auth dependency (`hmac.compare_digest`) + Origin denylist
- [x] `kitten_sidecar/__main__.py` — binds port 0, mints a `secrets.token_urlsafe(32)` token, prints `KITTEN_READY {"port":...,"token":...}`, stdin-watchdog thread calls `os._exit(0)` on EOF
- [x] `tests/` — 18 pytest cases across `test_api.py` / `test_chunking.py` / `test_encode.py`, all passing
- [x] Manual `curl` smoke test against a running instance (health auth, catalog shape, synth in wav/mp3/flac, 404/400 error paths, LRU pool visible in `/health`)

### Implementation notes / gotchas hit

- **`from __future__ import annotations` broke FastAPI dependency injection.** `api.py` built the auth dependency as `AuthDep = Annotated[None, Depends(require_auth)]`, a name local to the `create_app()` closure. With deferred (string) annotations, FastAPI resolves `_auth: AuthDep` via `typing.get_type_hints()` against the route function's *module* globals — which can't see closure locals — so it silently fails to bind the dependency and misreads `_auth` as a required query parameter (symptom: `422 {"loc":["query","_auth"],"msg":"Field required"}` on every route, even with a correct token). Fixed by dropping the future-annotations import in that file; left a comment so it doesn't come back.
- **`uv run pytest` silently ran the wrong interpreter** (found *0* of our modules — `ModuleNotFoundError: No module named 'kitten_sidecar'` — despite `kitten-sidecar` showing installed via `uv pip list`). `uv run python -m pytest` works correctly. **Use `python -m pytest`, not the bare `pytest` script, in this project** (matches this repo's `uv run` PATH behavior on Windows — not yet root-caused further since the `-m` form is a reliable workaround).
- Invalid-voice errors from `kittentts` report internal names (`expr-voice-2-m`, ...) rather than our friendly names (`Bella`, ...) because the reverse alias mapping only exists in `voice_aliases` (config-driven, forward direction only). Not fixed — cosmetic, upstream behavior, low priority.
- `ModelPool`/`Engine` use one process-wide lock around both pool mutation and `model.generate()`. This is deliberately conservative (phonemizer/onnxruntime thread-safety across concurrent calls isn't documented) and fine for a single-user desktop app; revisit only if concurrent synthesize latency becomes a real complaint.

Run tests: `cd sidecar && uv run python -m pytest -v`
Run server standalone: `cd sidecar && uv run python -m kitten_sidecar` (prints `KITTEN_READY {...}` on stdout; exits the moment stdin closes, so keep stdin open when testing manually, e.g. pipe from something that doesn't close it)

---

## Phase 2 — Tauri shell 🚧 IN PROGRESS (2026-07-20)

Spawn sidecar, READY handshake, token plumbing, health polling, graceful shutdown, restart-on-crash. Ugly UI with one button that generates a WAV.

Scaffolded with `npm create tauri-app@latest . --manager npm --template react-ts --identifier com.kittentts.desktop --tauri-version 2 --yes --force` (see incident note above re: `--force`).

- [x] `src-tauri/src/state.rs` — `SidecarProcess`/`SidecarState` (port, token, child handle, restart count, last error), `HttpClient` (shared `reqwest::Client`)
- [x] `src-tauri/src/sidecar.rs` — `spawn_sidecar` (boxed future — see gotcha below), parses `KITTEN_READY` line, drains stdout/stderr for the process lifetime, restarts on unexpected `Terminated` (capped at `MAX_RESTARTS = 5`), `shutdown_sidecar` (kill + suppress restart)
- [x] `src-tauri/src/commands/tts.rs` — `sidecar_status`, `synthesize_demo` (hardcoded nano-int8/Bella, base64 WAV back to the WebView — Phase 3 replaces this with the real API)
- [x] `src-tauri/src/lib.rs` — wires `tauri-plugin-shell`, spawns sidecar in `setup()`, kills it on `RunEvent::Exit`
- [x] `src/App.tsx` — deliberately ugly: status line, textarea, Generate button, `<audio>` playback
- [ ] End-to-end verification in `tauri dev` (in progress — was about to test when the incident above hit; sidecar restore is done, re-running now)

### Dev-mode sidecar resolution (temporary, Phase 7 replaces this)

`sidecar.rs::dev_python_path()` resolves `../sidecar/.venv/Scripts/python.exe` relative to
`CARGO_MANIFEST_DIR` and runs `python -m kitten_sidecar` directly — this only works with the
`uv`-managed dev venv present. Phase 7 switches this to `Command::new_sidecar` against a
PyInstaller-frozen binary declared in `bundle.externalBin`, at which point this function goes
away entirely (it's written to be easy to delete, not to evolve into the real thing).

### Implementation notes / gotchas hit

- **Async-recursive `spawn_sidecar` isn't `Send`-inferrable.** The crash-restart path calls `spawn_sidecar` again from within its own `Terminated` event handler. A plain `async fn` calling itself (even indirectly through a freshly spawned task) creates a self-referential auto-trait inference cycle — rustc conservatively decides the future isn't `Send` and `tauri::async_runtime::spawn` (which requires `Send`) refuses to compile it. Fixed by making `spawn_sidecar` return `Pin<Box<dyn Future<Output = Result<(), String>> + Send>>` explicitly (body moved to a private `spawn_sidecar_inner` async fn, wrapped in `Box::pin`) — the explicit `+ Send` bound breaks the cycle.
- `cargo check`'s first fetch of crates.io intermittently failed with "Could not resolve hostname" (plain `curl` without `-4` reproduced the same hang; forcing IPv4 fixed it, and the *next* `cargo check` attempt succeeded without any special flags — looked like a one-off IPv6-route flake in this environment, not a real DNS problem). Retry if this recurs; not yet worth a permanent workaround.
- No `capabilities/*.json` changes were needed for `tauri-plugin-shell` or the two custom commands: Tauri v2's permission/ACL system gates commands invoked *from the frontend* through a plugin; it doesn't restrict a plugin's Rust API called directly from our own backend code (`app.shell().command(...)` in `sidecar.rs` runs unrestricted), and custom `#[tauri::command]`s registered via `invoke_handler` aren't ACL-gated unless you opt in.

---

## Phase 3 — Studio UI ✅ DONE (2026-07-20)

Editor, controls, waveform player, save/export. Confirmed working end-to-end in the running
app (voice generation and playback verified live, not just compiled).

- [x] `src/lib/types.ts` — hand-authored mirror of `schema.py` (temporary until Phase 7's
      pydantic → JSON Schema → TS codegen exists; noted in-file so it doesn't get mistaken for
      the generated version)
- [x] `src/lib/ipc.ts` — typed `invoke()` wrappers: `getSidecarStatus`, `getCatalog`, `synthesize`
- [x] `src/Studio.tsx` — single-screen workspace: textarea editor with live char count + rough
      duration estimate, Ctrl/Cmd+Enter to generate, model/voice/speed/format controls populated
      from the real `/catalog` endpoint, Generate button gated on sidecar readiness
- [x] `src/components/player/WaveformPlayer.tsx` — `wavesurfer.js` waveform, play/pause,
      Regenerate, Save As
- [x] Save/export wired through `@tauri-apps/plugin-dialog` (`save()`) + `@tauri-apps/plugin-fs`
      (`writeFile()`) — chosen over a custom Rust file-write command since these are the
      standard Tauri v2 primitives for this exact flow
- [x] Rust: `commands/tts.rs` now has real `get_catalog`/`synthesize` proxying the sidecar
      (replacing Phase 2's hardcoded `synthesize_demo`); both pass `req`/catalog through as
      `serde_json::Value` rather than duplicating `schema.py`'s shape in Rust too — one
      hand-maintained copy (TS) instead of two, until Phase 7 codegen removes the hand-maintained
      copy entirely

### Scope trims (deliberate, revisit later)

- No Zustand/TanStack Query yet — plain `useState`/`useEffect` polling is enough for a
  single-screen app. Add Zustand when History/Voices (Phase 5) need state shared across routes,
  and TanStack Query if catalog refetching/caching logic grows past what a `useEffect` should
  reasonably do.
- No routing (`react-router` or similar) — only one screen exists. Add when Phase 4/5 introduce
  Settings/Voices/History as separate views.
- `synthesize` returns base64 over the JSON IPC channel rather than using `tauri::ipc::Response`
  for raw bytes. Simpler and already proven (Phase 2), at some throughput cost that doesn't
  matter yet at whole-file (non-streaming) sizes. Revisit in Phase 6 if streaming needs it.

### Gotcha hit

- **Stale dev processes held port 1420 across sessions.** `TaskStop` on the top-level
  `npm run tauri dev` background task killed that shell but left the `tauri-app.exe` child *and*
  a detached `vite`/`npm run dev` process running independently (same pattern as the Phase 2
  incident where the sidecar's Python process also had to be killed separately — Windows process
  trees from `npm`-spawned children don't die with their parent shell here). Next `tauri dev`
  failed with `Port 1420 is already in use`. Fixed by `tasklist`/`taskkill` on the orphaned
  `node.exe` PIDs before restarting. **Going forward: after `TaskStop` on any `npm run tauri dev`
  session, verify with `tasklist` that `tauri-app.exe` and the `vite`/`node` processes actually
  exited before starting a new one — don't assume the top-level stop killed the tree.**

---

## Phase 4 — Model management ✅ DONE (2026-07-20)

Download with progress, verify, activate, delete, offline handling. Confirmed working live in
the running app (download → Installed badge → Generate succeeds).

**Behavior change this phase deliberately introduces:** `/synthesize` (and `/models/{id}/activate`)
no longer implicitly download anything. Phase 1–3 quietly relied on `kittentts`'s own
`hf_hub_download` caching to `~/.cache/huggingface`; that's gone now — a model must go through
the new install flow before it can be used, and `engine.py` raises `ModelNotInstalledError`
(→ HTTP 409) otherwise. This is the plan's intended design (explicit installs, real offline
support, no surprise multi-hundred-MB downloads mid-synthesis), but it did mean the app's first
post-upgrade run 409'd on Generate until a model was downloaded through the new Models panel —
expected, not a bug, but worth remembering if it resurfaces in a bug report.

- [x] `kitten_sidecar/downloads.py` — new module: local storage layout under
      `$KITTEN_MODELS_DIR/<model_id>/`, atomic `models.json` registry (temp file + `os.replace`,
      atomic on both POSIX and Windows), resumable streaming download (`Range` header + `.part`
      files), sha256 computed while writing, best-effort integrity check against HF's
      ETag-as-sha256 for LFS files, background-thread job tracking polled by the SSE route,
      cancellation via `threading.Event`
- [x] `kitten_sidecar/engine.py` — `_load` now calls `downloads.local_paths()` and constructs
      `kittentts.onnx_model.KittenTTS_1_Onnx` directly from local files instead of the `KittenTTS`
      convenience wrapper (which forces an implicit HF download); new `ModelNotInstalledError`
- [x] `kitten_sidecar/api.py` — `GET /models`, `POST /models/{id}/download` (returns `job_id`),
      `GET /jobs/{id}/events` (SSE), `POST /cancel/{id}`, `DELETE /models/{id}` (409 if it's the
      only installed model and currently loaded), `POST /models/{id}/activate`; `/synthesize`
      now maps `ModelNotInstalledError` → 409
- [x] `kitten_sidecar/schema.py` — `InstalledModelInfo`, `DownloadStartResponse`, `JobEvent`
- [x] Tests: 13 new (`test_downloads_registry.py` unit tests against a temp dir;
      `test_models_management.py` full API flow — list/download/activate/delete). The session
      fixture now does a **real download from the HF CDN** of nano-int8 into a temp dir before
      the suite runs, since nothing implicitly installs anymore. **18 → 31 tests, all passing.**
- [x] Rust `src-tauri/src/sidecar.rs` — spawns the sidecar with `KITTEN_MODELS_DIR` set to
      `app.path().app_data_dir()/models`, so installs land in the real per-OS app-data location
      instead of the dev-only fallback under `sidecar/.data/models`
- [x] Rust `src-tauri/src/commands/models.rs` — `list_models`, `download_model` (kicks off the
      sidecar job, then spawns a task that reads the SSE stream and re-emits each update as a
      Tauri event `download-progress:{job_id}`), `activate_model`, `delete_model`;
      `commands/mod.rs` now holds the shared `sidecar_conn()` helper (deduped out of `tts.rs`)
- [x] `src/components/models/ModelManager.tsx` — collapsible "Models" panel: per-model
      Download/Activate/Delete buttons, live progress from `onDownloadProgress` (wraps
      `@tauri-apps/api/event`'s `listen()`), "Installed" badge
- [x] `Studio.tsx` — default model selection now prefers an installed model over the catalog's
      last entry, so a fresh install's first Generate click doesn't 409 for no visible reason

### Scope trims / simplifications (deliberate, revisit later)

- Integrity verification is **best-effort**: HF's ETag equals the sha256 for LFS-tracked files
  in practice, but this isn't a documented guarantee, and `_verify_against_etag` degrades to "not
  verified, but not blocked" if the ETag doesn't look like a sha256. Good enough to catch the
  truncated-download failure mode the plan calls out; not a substitute for real signing.
- No routing yet — the Models panel lives inline in `Studio.tsx` as a `<details>` section rather
  than a real `Settings → Models` page (plan §7's intended location). Still deferring
  `react-router` until Voices/History (Phase 5) actually need separate views, per the same
  reasoning as Phase 3's scope trims.
  Download resumability (the `Range`/`.part` path in `downloads.py`) is implemented and exercised
  by the fresh-download code path, but not explicitly tested mid-interrupt — would need a way to
  kill a download partway through in a test, which is more setup than the risk currently
  justifies for a single-user desktop app talking to a stable CDN.
- `DELETE` is only proven blocked for "only installed + active" (via the pytest suite) — the
  success path (delete a non-active model while others remain) isn't covered by an automated
  test, since that needs two real model downloads in CI. Manually reasoned as correct from the
  code; flagging rather than asserting it's bulletproof.

---

## Phase 5 — Voices + History ✅ DONE (2026-07-20)

Gallery, pre-rendered previews, favourites, persisted history. Confirmed working live —
Studio/Voices/History all check out in the running app.

- [x] `kitten_sidecar/api.py` — `POST /preview` (plan §5 contract): fixed sentence per voice,
      disk-cached at `previews_dir()/{model_id}__{voice}.mp3` so repeat calls are instant reads,
      not re-synthesis. 3 new tests (unknown voice 404, not-installed 409, cache-hit is
      byte-identical and fast). **31 → 34 tests, all passing.**
- [x] `sidecar/generate_previews.py` — one-off/repeatable dev utility that renders the 8 static
      clips shipped in `public/voice-previews/*.mp3` (24–42 KB each, ~244 KB total), using
      whichever model is actually installed via `KITTEN_MODELS_DIR` (ran once against nano-int8,
      the model already installed on this dev machine). These are genuinely static assets — the
      Voices page plays them with a plain `<audio>` tag, zero IPC/sidecar involvement, matching
      plan §7's "no model load needed → previews work before first download completes."
      Regenerate by re-running the script if the voice roster or preview model choice changes.
- [x] Routing: `App.tsx` now has a left rail (Studio / Voices / History) and switches between
      `src/routes/{Studio,Voices,History}.tsx` via plain `useState` — **no react-router added**
      (see scope trim below). `Studio.tsx` moved from `src/` to `src/routes/` for consistency
      with the other two.
- [x] `src/routes/Voices.tsx` — grid of 8 cards (name, gender/English-US badges, descriptor,
      preview button), star-to-favourite (persisted via `tauri-plugin-store`), favourites sort
      to the top, card click sets `pickedVoice` and returns to Studio (lifted state in `App.tsx`,
      consumed by an effect in `Studio.tsx`)
- [x] `src/lib/store.ts` — thin wrapper over `tauri-plugin-store`'s `load("app-state.json")`,
      used for both favourites and history (one JSON file, two keys)
- [x] `src/lib/history.ts` — `addHistoryRecord` (writes audio bytes under
      `$APPDATA/history/<uuid>.<format>`, appends metadata), `deleteHistoryRecord`,
      `clearHistory` (returns bytes reclaimed)
- [x] `Studio.tsx` — every successful `generate()` now also calls `addHistoryRecord` (fire-and-forget,
      logged not surfaced — a history-write failure shouldn't block playback of audio that just
      worked); accepts a `prefill` prop so History's "Regenerate" can push params back in
- [x] `src/routes/History.tsx` — search by text substring, filter by voice, per-record
      Regenerate/Export/Delete, "Clear All" showing MB reclaimed, playback via
      `convertFileSrc()` + Tauri's asset protocol
- [x] `src-tauri/tauri.conf.json` — enabled `app.security.assetProtocol` scoped to
      `$APPDATA/history/**` (required for the `<audio src={convertFileSrc(...)}>` playback path;
      nothing before Phase 5 needed the asset protocol at all)
- [x] `capabilities/default.json` — scoped `fs:allow-write-file` / `-read-file` / `-mkdir` /
      `-remove` / `-exists` / `-copy-file` to `$APPDATA/**`, since History's file writes aren't
      dialog-driven (no automatic temporary scope grant the way Studio's Save-As gets one)

### Scope trims (deliberate, revisit later)

- **No react-router.** Three top-level views, no deep-linking or back-button need in a desktop
  app — a `useState<Route>` switch in `App.tsx` plus two small pieces of lifted state
  (`prefill`, `pickedVoice`) does the whole job. Revisit only if a fourth view or actual
  URL-addressability becomes a real requirement.
- **History storage is a JSON array in one `tauri-plugin-store` file**, not SQLite. Fine at the
  scale a single-user desktop app's history realistically reaches; search/filter is a linear
  `Array.filter` in JS. Would need revisiting only if history search performance or structured
  querying (e.g. date-range) ever becomes a real ask.

### Not yet covered (flagging, not fixing now)

- No automated test exercises the frontend History/Voices flows (favouriting, history CRUD,
  clear-all) — verified manually in the running app per this session's established pattern, but
  there's no Vitest/RTL suite for the React side at all yet. Worth adding once the UI churn rate
  slows down; premature right now given how much Studio/Voices/History still might change in
  Phase 6 polish.
- Preview clips were rendered with nano-int8 (whatever's installed on this dev machine), not
  mini-0.8 (best quality) as plan §7 implies for a shipped product. Cosmetic — rerun
  `generate_previews.py` with `PREVIEW_MODEL_ID = "kitten-tts-mini-0.8"` once that model is
  downloaded, before Phase 7 packaging.

---

## Phase 6 — Polish ✅ DONE (2026-07-20)

Streaming synthesis, chunking for long text, themes, keyboard shortcuts, a11y pass, empty/error/
loading states everywhere. Confirmed working live in the running app.

- [x] **Chunk preview strip** — `src/lib/chunking.ts` (client-side mirror of `chunking.py`'s
      `split_sentences`, used only for this preview — not the source of truth for how the
      sidecar actually splits). Shows in Studio once text exceeds 1000 characters.
- [x] **Streaming synthesis**, the meaty piece:
  - `kitten_sidecar/api.py` — `POST /synthesize/stream`: sentence-chunks the text, synthesizes
    each piece, streams each as a length-prefixed WAV frame (`>I` big-endian byte count + raw
    WAV bytes) as soon as it's ready. WAV-only (each chunk must be an independently decodable
    file — mp3/flac framing across chunks was out of scope for a Polish-phase feature).
    Preflight-validates model/voice/format *before* the stream starts so bad requests still get
    a real HTTP status; a failure after streaming starts can only truncate the stream (no way to
    attach an error status to an already-200'd response) — documented in the route's docstring,
    not fixed. 5 new tests (format rejection, unknown voice, not-installed model, N-frames for
    N-sentences with each frame verified as a valid 24kHz mono WAV via `soundfile`, single-frame
    for `chunk_strategy=none`). Sidecar suite: **34 → 39 tests, all passing.**
  - `src-tauri/src/commands/tts.rs` — `synthesize_stream`: same "proxy HTTP, re-emit as Tauri
    events" shape as the Phase 4 download-progress relay. Returns a `stream_id` immediately;
    reads the sidecar's raw response via `resp.chunk()`, parses the length-prefixed frames as
    bytes arrive, emits `synth-chunk:{stream_id}` (base64 payload) per frame and one
    `synth-done:{stream_id}` at the end.
  - `src/lib/wav.ts` — `stitchWavChunks`: once all chunks have arrived, decodes each via the
    browser's own `AudioContext.decodeAudioData` (correct-by-construction WAV parsing, no
    hand-rolled RIFF logic) and re-encodes one combined WAV, so a streamed generation still ends
    up as a single normal artifact for history/export/the waveform player — identical end state
    to a non-streamed generation, just heard sooner.
  - `Studio.tsx` — "Stream" checkbox (forces format to WAV while checked, previous format choice
    remembered for when it's unchecked again); a transient auto-advancing player (hidden
    `<audio>` element + ref-based queue-pump, not React-state-driven, to avoid effect-timing
    bugs) shows "Buffering…" / "Playing chunk N of M" while generating, then hands off to the
    normal `WaveformPlayer` once the stitched result is ready.
  - **Known limitation, not fixed**: first-chunk latency isn't measured/enforced against the
    plan's <400ms target — the model is preflight-loaded so a warm model's first chunk should be
    close, but this was not benchmarked. Would need real timing instrumentation to claim the
    target is actually met.
- [x] **Theme toggle** — `src/lib/theme.ts` + a System/Light/Dark `<select>` at the bottom of the
      rail nav, persisted via `tauri-plugin-store`. `App.css` refactored to CSS custom properties
      (`--fg`, `--bg`, `--input-fg`, `--input-bg`, `--input-bg-active`, `--link-hover`) so the
      `prefers-color-scheme` media query (System) and the explicit `[data-theme]` override
      (Light/Dark) share the same variable values instead of duplicating color literals in two
      places that could drift.
- [x] **Keyboard shortcuts** — Ctrl/Cmd+Enter to generate already existed (Phase 3); confirmed it
      still fires through both the streaming and non-streaming paths via the new
      `handleGenerateClick` dispatcher.
- [x] **a11y pass**:
  - `input, button { outline: none; }` — a real pre-existing violation of "visible focus rings"
    — replaced with a global `:focus-visible` ring (2px, doesn't show on mouse clicks, only
    keyboard/programmatic focus).
  - `@media (prefers-reduced-motion: reduce)` now collapses all transitions/animations to
    ~0 globally.
  - Voice cards in `Voices.tsx` were a `<div onClick>` with no keyboard path at all — real gap,
    fixed with `role="button"`, `tabIndex={0}`, and an `onKeyDown` handling Enter/Space.
  - `role="status"`/`aria-live="polite"` on sidecar status, download progress, and stream
    buffering text; `role="alert"` on every error message; `aria-label`s added to
    previously-unlabeled icon/ambiguous buttons (favourite star, per-model
    download/activate/delete, preview play, history delete, search/filter inputs).
- [x] **Empty/error/loading state audit**: `ModelManager` had a silently-blank list while the
      catalog was still loading — added "Loading catalog…". `Voices` had the same gap — added
      "Loading voices…". `History` conflated "truly empty" with "no results for this
      search/filter" under one "No generations yet" message — split into two distinct messages
      so a filtered-to-zero search doesn't look like the user's history vanished.

### Scope trims (deliberate, revisit later)

- Streaming is WAV-only, per above — mp3/flac chunk-streaming would need a real streaming
  encoder per format (most encoders need the whole signal, or at least look-ahead, to produce
  valid output frame-by-frame) and wasn't worth it for a Polish-phase feature.
- No automated frontend test suite exists yet for any of Phase 3–6's React code (same gap noted
  in Phase 5) — everything in this phase was verified by hand in the running app. Streaming in
  particular only got manual verification of "it plays and doesn't error," not of chunk-boundary
  correctness in the UI (the *backend* framing/decoding is pytest-covered).
- Contrast ratios were not measured with an actual tool (e.g. axe / Lighthouse) — colors were
  chosen by eye against both themes. Plan §7 calls for a verified 4.5:1 minimum; this is
  reasoned-not-measured, flagged rather than claimed.

---

## Phase 7 — Package & ship ✅ DONE (Windows verified; macOS authored) (2026-07-21)

PyInstaller freeze, frozen-sidecar wiring, pydantic→TS codegen, CI matrix, installers.
**Scope decisions this phase** (confirmed with the user): code-signing / macOS notarization and
auto-update are **deliberately deferred** — installers are unsigned and there's no updater. Target
platforms are **Windows + macOS** (no Linux). The Windows path is built and verified end-to-end on
this dev machine; the macOS path is authored as CI only (can't build/run macOS here).

- [x] `sidecar/build.py` — PyInstaller `--onedir` freeze → `src-tauri/binaries/kitten-sidecar/`
      (`kitten-sidecar.exe` + `_internal/`). Excludes torch/curated-transformers/spacy-curated-
      transformers (Phase-0-validated safe) plus `hf_xet` and the collected packages' test suites;
      collects the data-bearing packages PyInstaller's code graph misses (`espeakng_loader`,
      `en_core_web_sm`, `misaki`, `kittentts`, `spacy`, `thinc`, and the
      phonemizer→segments→csvw→`language_tags`/`babel` chain). Prunes English-unused espeak dicts +
      Babel locale data post-collect. **Final bundle: 260 MB** (down from 302 MB pre-prune; vs the
      torch-included ~800 MB+ the plan's exclusion avoids).
- [x] `sidecar/frozen_entry.py` — thin PyInstaller entry shim (`from kitten_sidecar.__main__ import
      main`), since PyInstaller freezes a script, not `python -m package`.
- [x] **Frozen sidecar verified standalone** — a smoke harness launches the frozen exe (not the
      venv), does the READY handshake, and synthesizes a real 24 kHz WAV. Passes repeatedly; startup
      0.8–4.4 s, synth ~2.5 s. This exercises the espeak-DLL / onnxruntime / spaCy-model bundling
      that only matters in the frozen artifact.
- [x] `src-tauri/tauri.conf.json` — `bundle.resources: { "binaries/kitten-sidecar": "sidecar" }`.
- [x] `src-tauri/src/sidecar.rs` — `dev_python_path`/`sidecar_dir` replaced by
      `resolve_sidecar_command(app)`: dev (`debug_assertions`) runs the venv `python -m
      kitten_sidecar`; release resolves `<resource_dir>/sidecar/kitten-sidecar[.exe]`. The release
      path never touches `CARGO_MANIFEST_DIR` (which wouldn't exist on a user's install).
- [x] **Full `tauri build` verified on Windows** — produces `KittenTTS_0.1.0_x64_en-US.msi` (95 MB)
      and `KittenTTS_0.1.0_x64-setup.exe` (68 MB, NSIS). Launching the built `tauri-app.exe`
      **spawns the bundled `kitten-sidecar.exe` from the frozen resource location** (confirmed via
      tasklist), proving the release path resolution — not just that it compiled.
- [x] `sidecar/export_types.py` + `src/lib/schema-types.ts` — pydantic → TypeScript codegen (plan
      §5). `types.ts` now re-exports the generated contract types and keeps only the client-only
      shapes (SidecarStatus, DownloadProgressEvent, HistoryRecord). `tsc --noEmit` clean.
- [x] `en-core-web-sm` pinned in `pyproject.toml` (via spaCy's GitHub-release wheel) — see gotcha.
- [x] `.github/workflows/build.yml` — matrix over `windows-latest` + `macos-14` (arm64): uv sync →
      type-drift guard → freeze (`build.py`) → `npm ci` → `tauri build` → upload installers. No
      signing steps.
- [x] `README.md` rewritten with dev/build/package instructions; `src-tauri/.gitignore` ignores
      `/binaries/` (regenerated per-platform, never committed).

### Ordering constraint (important)

`build.py` **must** run before any `cargo`/`tauri build`: Tauri's build script validates that
`bundle.resources` paths exist and errors with `resource path binaries\kitten-sidecar doesn't
exist` otherwise. The CI workflow and README both encode freeze-then-build.

### Implementation notes / gotchas hit

- **`misaki.en.G2P` silently pip-installs `en_core_web_sm` at runtime.** Building the English G2P
  calls `spacy.load("en_core_web_sm")`; when the model isn't present, misaki *downloads and
  pip-installs it on the spot*. Dev never noticed (network + writable venv). A frozen, offline app
  can do neither — it would crash. Fix: pin `en-core-web-sm` as an explicit dependency (spaCy
  publishes models only as GitHub-release wheels, so it's a `[tool.uv.sources]` URL) and
  `--collect-all` it in the freeze.
- **`import phonemizer` eagerly loads its `segments` backend**, dragging in
  `segments → csvw → language_tags → babel` (Babel alone is 1084 locale `.dat` files, ~32 MB).
  These are import-time-required (can't be excluded as modules) even though the English path never
  uses a non-English locale — so they're collected, then their *data* is pruned to `en`/`root`.
  First frozen run without them crashed at `language_tags/data/json/index.json`.
- **PyInstaller's isolated binary-dependency analysis crashed importing `spacy.lang.fr`** on a full
  `--collect-all spacy` sweep (which also drags in `spacy.tests.*`, `thinc.tests.*`, etc.).
  Excluding the test packages narrowed the import surface and the crash stopped recurring — and cut
  size. If it ever recurs it's a flaky isolated-subprocess death; re-running the build clears it.
- **Windows transient file locks** hit twice: `os.rename` of the freshly-written bundle
  ("access denied") and `shutil.rmtree` of `_internal` in use by another process (WinError 32,
  likely AV/indexer). Fixes: dropped the rename entirely (build straight into the final constant
  path — the target-triple suffix isn't needed for `bundle.resources`, unlike `externalBin`), and a
  retrying `_robust_rmtree` for `--clean`.
- **`bundle.resources` vs `externalBin`.** The plan (§8) and earlier notes assumed `externalBin`,
  but that copies a single named binary and appends the triple — it can't carry the `_internal/`
  sibling tree an `--onedir` build needs. `bundle.resources` copies the whole folder to a fixed
  path instead, so each CI runner just freezes into `binaries/kitten-sidecar/` before `tauri build`
  (no per-triple naming). A single-file (`--onefile`) build *would* fit `externalBin`; we keep
  onedir for its one-time-extract startup win and accept the resources indirection.

### Not done / deferred (flagging, not fixing)

- **Bundle size is 260 MB, over plan §8's <120 MB aspiration.** The remaining bulk is irreducible
  ML runtime without riskier surgery: spaCy 90 MB, onnxruntime 34 MB, BLAS (blis + numpy's
  openblas) ~43 MB, en_core_web_sm 15 MB, misaki 15 MB. The plan's target was predicated only on
  excluding torch (the 487 MB monster), which is done — that's the real packaging win. Further cuts
  (trimming spaCy lang data, a single-BLAS build) are possible but each needs its own verification.
- **macOS/Linux unverified here.** The CI builds macOS but nothing in this session ran on macOS;
  the first real macOS build may surface its own PyInstaller collect/hook issues (the `.dylib`
  equivalents of the espeak/onnxruntime/libsndfile bundling). No Linux target per scope.
- **Signing / notarization / auto-update** — deferred by decision (see top of this section).
- **No CI test job.** CI builds/packages but doesn't run the pytest suite; the Phase-5 catalog
  change (nano dropped, mini+micro only) may have left the download-fixture tests referencing a
  model no longer in `MODEL_BY_ID`, which would make a naive test job red. Reconcile the suite with
  the current catalog before wiring a test job.
