import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import type {
  CatalogResponse,
  DownloadProgressEvent,
  InstalledModelInfo,
  SidecarStatus,
  SynthesizeRequest,
} from "./types";

export function getSidecarStatus(): Promise<SidecarStatus> {
  return invoke<SidecarStatus>("sidecar_status");
}

export function getCatalog(): Promise<CatalogResponse> {
  return invoke<CatalogResponse>("get_catalog");
}

// The sidecar returns raw audio bytes; the Rust command base64-encodes them for the JSON IPC
// channel (see commands/tts.rs) rather than using tauri::ipc::Response, trading a bit of
// throughput for a code path already proven end-to-end in Phase 2. Revisit if/when streaming
// (Phase 6) makes that trade-off matter.
export async function synthesize(req: SynthesizeRequest): Promise<Uint8Array> {
  const base64 = await invoke<string>("synthesize", { req });
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export function listModels(): Promise<InstalledModelInfo[]> {
  return invoke<InstalledModelInfo[]>("list_models");
}

export function downloadModel(modelId: string): Promise<string> {
  return invoke<string>("download_model", { modelId });
}

export function activateModel(modelId: string): Promise<SidecarStatus> {
  return invoke<SidecarStatus>("activate_model", { modelId });
}

export function deleteModel(modelId: string): Promise<void> {
  return invoke<void>("delete_model", { modelId });
}

export function onDownloadProgress(
  jobId: string,
  handler: (event: DownloadProgressEvent) => void,
): Promise<UnlistenFn> {
  return listen<DownloadProgressEvent>(`download-progress:${jobId}`, (e) => handler(e.payload));
}

export function synthesizeStream(req: SynthesizeRequest): Promise<string> {
  return invoke<string>("synthesize_stream", { req });
}

interface StreamChunkPayload {
  stream_id: string;
  index: number;
  audio_base64: string;
}

interface StreamDonePayload {
  stream_id: string;
  chunk_count: number;
  error: string | null;
}

function base64ToBytes(base64: string): Uint8Array {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export function onStreamChunk(
  streamId: string,
  handler: (index: number, bytes: Uint8Array) => void,
): Promise<UnlistenFn> {
  return listen<StreamChunkPayload>(`synth-chunk:${streamId}`, (e) =>
    handler(e.payload.index, base64ToBytes(e.payload.audio_base64)),
  );
}

export function onStreamDone(
  streamId: string,
  handler: (chunkCount: number, error: string | null) => void,
): Promise<UnlistenFn> {
  return listen<StreamDonePayload>(`synth-done:${streamId}`, (e) =>
    handler(e.payload.chunk_count, e.payload.error),
  );
}

export function mimeTypeFor(format: SynthesizeRequest["format"]): string {
  switch (format) {
    case "mp3":
      return "audio/mpeg";
    case "flac":
      return "audio/flac";
    default:
      return "audio/wav";
  }
}
