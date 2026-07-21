// Wire-contract types (VoiceInfo, SynthesizeRequest, JobEvent, …) are GENERATED from the
// pydantic schema — see ./schema-types.ts and sidecar/export_types.py. Re-exported here so the
// rest of the app keeps importing from "./types" unchanged.
//
// This file holds only the types that are NOT part of the sidecar HTTP contract: shapes owned by
// the Rust side or persisted client-side. Those stay hand-authored.

export * from "./schema-types";

import type { AudioFormat, JobEvent } from "./schema-types";

// Shape of the Rust `sidecar_status` command result (src-tauri/src/commands/tts.rs).
export interface SidecarStatus {
  ready: boolean;
  port: number | null;
  restart_count: number;
  last_error: string | null;
}

// Emitted by the Rust side as `download-progress:{job_id}` events (see
// src-tauri/src/commands/models.rs) relaying the sidecar's SSE job stream: the wire JobEvent
// plus the identifiers the frontend needs to route it.
export interface DownloadProgressEvent extends JobEvent {
  job_id: string;
  model_id: string;
}

// Persisted client-side (tauri-plugin-store), not part of the sidecar HTTP contract.
export interface HistoryRecord {
  id: string;
  text: string;
  model_id: string;
  voice: string;
  speed: number;
  format: AudioFormat;
  created_at: string; // ISO 8601
  audio_path: string; // absolute path under the app data dir
  size_bytes: number;
}
