import { useEffect, useMemo, useRef, useState } from "react";
import { save } from "@tauri-apps/plugin-dialog";
import { writeFile } from "@tauri-apps/plugin-fs";
import {
  getCatalog,
  getSidecarStatus,
  listModels,
  mimeTypeFor,
  onStreamChunk,
  onStreamDone,
  synthesize,
  synthesizeStream,
} from "../lib/ipc";
import { addHistoryRecord } from "../lib/history";
import { splitSentences } from "../lib/chunking";
import { stitchWavChunks } from "../lib/wav";
import type { AudioFormat, CatalogResponse, InstalledModelInfo, SidecarStatus } from "../lib/types";
import { WaveformPlayer } from "../components/player/WaveformPlayer";

const DEFAULT_TEXT =
  "Welcome to KittenTTS Desktop. Type or paste text here, pick a voice, and press Generate.";

// Rough chars-per-second estimate for the duration hint below the editor; not model-specific
// yet since we don't have real per-model timing data collected across voices/speeds.
const ESTIMATED_CHARS_PER_SECOND = 15;

// Chunk preview strip only earns its screen space once a render actually gets split into
// several pieces worth previewing (plan.md section 7).
const CHUNK_PREVIEW_THRESHOLD = 1000;

export interface StudioPrefill {
  text: string;
  model_id: string;
  voice: string;
  speed: number;
  format: AudioFormat;
}

interface Props {
  prefill?: StudioPrefill | null;
  onPrefillConsumed?: () => void;
  pickedVoice?: string | null;
  onPickedVoiceConsumed?: () => void;
  onOpenSettings?: () => void;
}

export function Studio({
  prefill,
  onPrefillConsumed,
  pickedVoice,
  onPickedVoiceConsumed,
  onOpenSettings,
}: Props) {
  const [status, setStatus] = useState<SidecarStatus | null>(null);
  const [catalog, setCatalog] = useState<CatalogResponse | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [hasInstalledModel, setHasInstalledModel] = useState(true);

  const [text, setText] = useState(DEFAULT_TEXT);
  const [modelId, setModelId] = useState("");
  const [voice, setVoice] = useState("");
  const [speed, setSpeed] = useState(1.0);
  const [format, setFormat] = useState<AudioFormat>("wav");

  const [audioBytes, setAudioBytes] = useState<Uint8Array | null>(null);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [streamingEnabled, setStreamingEnabled] = useState(false);
  const [streamActive, setStreamActive] = useState(false);
  const [streamBuffering, setStreamBuffering] = useState(false);
  const [streamChunkCount, setStreamChunkCount] = useState(0);
  const [streamPlayedCount, setStreamPlayedCount] = useState(0);
  const chunkQueueRef = useRef<string[]>([]);
  const collectedChunksRef = useRef<Uint8Array[]>([]);
  const streamPlayingRef = useRef(false);
  const streamCompleteRef = useRef(false);
  const streamAudioElRef = useRef<HTMLAudioElement>(null);

  useEffect(() => {
    const poll = () => getSidecarStatus().then(setStatus).catch(() => {});
    poll();
    const id = setInterval(poll, 1500);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (!status?.ready || catalog) return;
    Promise.all([getCatalog(), listModels().catch(() => [] as InstalledModelInfo[])])
      .then(([c, installed]) => {
        setCatalog(c);
        // Only count installs that are still in the catalog — a model dropped from the catalog
        // (e.g. a previously-installed nano) is orphaned on disk but must not drive the default
        // selection, or Generate would point at a model the UI can't manage.
        const catalogIds = new Set(c.models.map((m) => m.id));
        const installedInCatalog = installed.filter((m) => catalogIds.has(m.id));
        setHasInstalledModel(installedInCatalog.length > 0);

        const MINI = "kitten-tts-mini-0.8";
        const installedIds = new Set(installedInCatalog.map((m) => m.id));
        // Default to Mini (best quality, naturally paced). If it isn't installed, fall back to
        // whatever installed catalog model exists, else still point at Mini so the install
        // banner nudges the user to download it.
        const preferred = installedIds.has(MINI)
          ? MINI
          : installedInCatalog[0]?.id ?? MINI;
        setModelId((prev) => prev || preferred);

        // Default to Jasper — naturally paced at 1.0×, and the reference tool's default too.
        const defaultVoice = c.voices.find((v) => v.id === "Jasper")?.id ?? c.voices[0]?.id ?? "";
        setVoice((prev) => prev || defaultVoice);
      })
      .catch((e) => setCatalogError(String(e)));
  }, [status?.ready, catalog]);

  useEffect(() => {
    if (!prefill) return;
    setText(prefill.text);
    setModelId(prefill.model_id);
    setVoice(prefill.voice);
    setSpeed(prefill.speed);
    setFormat(prefill.format);
    onPrefillConsumed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prefill]);

  useEffect(() => {
    if (!pickedVoice) return;
    setVoice(pickedVoice);
    onPickedVoiceConsumed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pickedVoice]);

  useEffect(() => {
    return () => {
      if (audioUrl) URL.revokeObjectURL(audioUrl);
    };
  }, [audioUrl]);

  async function generate() {
    if (!modelId || !voice || generating) return;
    setGenerating(true);
    setError(null);
    try {
      const bytes = await synthesize({
        text,
        model_id: modelId,
        voice,
        speed,
        clean_text: true,
        format,
      });
      const blob = new Blob([bytes], { type: mimeTypeFor(format) });
      setAudioUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return URL.createObjectURL(blob);
      });
      setAudioBytes(bytes);
      addHistoryRecord(bytes, { text, model_id: modelId, voice, speed, format }).catch((e) =>
        console.error("failed to save history record", e),
      );
    } catch (e) {
      setError(String(e));
    } finally {
      setGenerating(false);
    }
  }

  function pumpStreamQueue() {
    const el = streamAudioElRef.current;
    if (!el || streamPlayingRef.current) return;
    const next = chunkQueueRef.current.shift();
    if (!next) {
      setStreamBuffering(!streamCompleteRef.current);
      if (streamCompleteRef.current) setStreamActive(false);
      return;
    }
    streamPlayingRef.current = true;
    setStreamBuffering(false);
    el.src = next;
    el.play().catch(() => {
      streamPlayingRef.current = false;
    });
  }

  function onStreamAudioEnded() {
    streamPlayingRef.current = false;
    setStreamPlayedCount((n) => n + 1);
    pumpStreamQueue();
  }

  async function generateStreaming() {
    if (!modelId || !voice || generating) return;
    setGenerating(true);
    setError(null);
    setStreamActive(true);
    setStreamBuffering(true);
    setStreamChunkCount(0);
    setStreamPlayedCount(0);
    chunkQueueRef.current = [];
    collectedChunksRef.current = [];
    streamPlayingRef.current = false;
    streamCompleteRef.current = false;

    try {
      const streamId = await synthesizeStream({
        text,
        model_id: modelId,
        voice,
        speed,
        clean_text: true,
        format: "wav",
      });

      const unlistenChunk = await onStreamChunk(streamId, (index, bytes) => {
        collectedChunksRef.current[index] = bytes;
        setStreamChunkCount((n) => Math.max(n, index + 1));
        chunkQueueRef.current.push(URL.createObjectURL(new Blob([bytes], { type: "audio/wav" })));
        pumpStreamQueue();
      });

      const unlistenDone = await onStreamDone(streamId, async (_chunkCount, streamErr) => {
        unlistenChunk();
        unlistenDone();
        streamCompleteRef.current = true;
        setGenerating(false);

        if (streamErr) {
          setError(streamErr);
          setStreamActive(false);
          return;
        }
        pumpStreamQueue(); // in case playback was already waiting on "is this really the end?"

        try {
          const stitched = await stitchWavChunks(collectedChunksRef.current);
          const blob = new Blob([stitched], { type: "audio/wav" });
          setAudioUrl((prev) => {
            if (prev) URL.revokeObjectURL(prev);
            return URL.createObjectURL(blob);
          });
          setAudioBytes(stitched);
          addHistoryRecord(stitched, {
            text,
            model_id: modelId,
            voice,
            speed,
            format: "wav",
          }).catch((e) => console.error("failed to save history record", e));
        } catch (e) {
          console.error("failed to stitch streamed chunks", e);
        }
      });
    } catch (e) {
      setError(String(e));
      setGenerating(false);
      setStreamActive(false);
    }
  }

  function handleGenerateClick() {
    if (streamingEnabled) {
      generateStreaming();
    } else {
      generate();
    }
  }

  async function saveAs() {
    if (!audioBytes) return;
    const path = await save({
      defaultPath: `kittentts-output.${format}`,
      filters: [{ name: format.toUpperCase(), extensions: [format] }],
    });
    if (!path) return;
    try {
      await writeFile(path, audioBytes);
    } catch (e) {
      setError(String(e));
    }
  }

  function onEditorKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      handleGenerateClick();
    }
  }

  const estSeconds = Math.round(text.length / ESTIMATED_CHARS_PER_SECOND);
  const canGenerate = Boolean(status?.ready && modelId && voice && text.trim() && !generating);
  const chunkPreview = useMemo(
    () => (text.length > CHUNK_PREVIEW_THRESHOLD ? splitSentences(text) : []),
    [text],
  );

  const sidecarState =
    status === null ? "checking" : status.ready ? "ready" : "down";

  return (
    <main className="page">
      <div className="studio-top">
        <div className="page-head">
          <h1>Studio</h1>
          <p>Type something and let a kitten read it aloud.</p>
        </div>
        <span className="pill-status" role="status" aria-live="polite">
          <span className={`dot ${sidecarState === "ready" ? "ok" : sidecarState === "down" ? "bad" : ""}`} />
          {sidecarState === "checking"
            ? "Waking the engine…"
            : sidecarState === "ready"
              ? "Engine ready"
              : "Engine offline"}
          {status && status.restart_count > 0 ? ` · ${status.restart_count} restarts` : ""}
        </span>
      </div>

      {status?.last_error && (
        <p className="error" role="alert">
          Sidecar: {status.last_error}
        </p>
      )}
      {catalogError && (
        <p className="error" role="alert">
          Catalog: {catalogError}
        </p>
      )}

      {catalog && !hasInstalledModel && (
        <div className="card banner">
          <span className="banner-ico" aria-hidden="true">
            🐈
          </span>
          <div className="banner-body">
            <strong>No voice model installed yet</strong>
            <span>Download one to start generating — it only takes a moment.</span>
          </div>
          <button className="btn-primary" onClick={onOpenSettings}>
            Open Settings
          </button>
        </div>
      )}

      <div className="card editor-card">
        <textarea
          className="editor"
          rows={8}
          aria-label="Text to synthesize"
          placeholder="Once upon a time, a small ginger kitten learned to talk…"
          value={text}
          onChange={(e) => setText(e.currentTarget.value)}
          onKeyDown={onEditorKeyDown}
        />
        <div className="editor-meta">
          <span>{text.length.toLocaleString()} characters</span>
          <span>·</span>
          <span>~{estSeconds}s estimated</span>
          <span className="spacer" />
          <span>
            <kbd>Ctrl</kbd> <kbd>↵</kbd> to generate
          </span>
        </div>
      </div>

      {chunkPreview.length > 1 && (
        <div className="chunk-preview">
          <p className="chunk-preview-label">
            This will render in {chunkPreview.length} chunks:
          </p>
          <div className="chunk-strip">
            {chunkPreview.map((chunk, i) => (
              <span key={i} className="chunk-pill" title={chunk}>
                {i + 1}
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="card control-bar">
        <div className="field">
          <span className="field-label">Model</span>
          <select value={modelId} onChange={(e) => setModelId(e.currentTarget.value)}>
            {catalog?.models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <span className="field-label">Voice</span>
          <select value={voice} onChange={(e) => setVoice(e.currentTarget.value)}>
            {catalog?.voices.map((v) => (
              <option key={v.id} value={v.id}>
                {v.id}
              </option>
            ))}
          </select>
        </div>

        <div className="field speed-field">
          <span className="field-label">
            Speed <span className="speed-value">{speed.toFixed(2)}×</span>
          </span>
          <input
            type="range"
            min={0.5}
            max={2}
            step={0.05}
            aria-label="Speech speed"
            value={speed}
            onChange={(e) => setSpeed(parseFloat(e.currentTarget.value))}
          />
        </div>

        <div className="field">
          <span className="field-label">Format</span>
          <select
            value={streamingEnabled ? "wav" : format}
            disabled={streamingEnabled}
            title={streamingEnabled ? "Streaming only supports WAV" : undefined}
            onChange={(e) => setFormat(e.currentTarget.value as AudioFormat)}
          >
            <option value="wav">WAV</option>
            <option value="mp3">MP3</option>
            <option value="flac">FLAC</option>
          </select>
        </div>

        <label className="stream-toggle" title="Play the first chunk while the rest renders">
          <input
            type="checkbox"
            checked={streamingEnabled}
            onChange={(e) => setStreamingEnabled(e.currentTarget.checked)}
          />
          Stream
        </label>

        <button className="btn-primary generate" onClick={handleGenerateClick} disabled={!canGenerate}>
          {generating ? "Generating…" : "🐾 Generate"}
        </button>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {streamActive && (
        <div className="card stream-player">
          {/* eslint-disable-next-line jsx-a11y/media-has-caption */}
          <audio ref={streamAudioElRef} onEnded={onStreamAudioEnded} style={{ display: "none" }} />
          <span className="bars" aria-hidden="true">
            <i />
            <i />
            <i />
            <i />
          </span>
          <p className="status-line" role="status" aria-live="polite">
            {streamBuffering
              ? "Buffering…"
              : `Playing chunk ${Math.min(streamPlayedCount + 1, streamChunkCount)}`}
            {streamChunkCount > 0 ? ` of ${streamChunkCount}${generating ? "+" : ""}` : ""}
          </p>
        </div>
      )}

      {audioUrl && (
        <WaveformPlayer audioUrl={audioUrl} onRegenerate={handleGenerateClick} onSaveAs={saveAs} />
      )}
    </main>
  );
}
