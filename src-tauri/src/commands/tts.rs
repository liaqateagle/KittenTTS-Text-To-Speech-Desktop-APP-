use base64::Engine;
use serde::Serialize;
use tauri::{AppHandle, Emitter, State};
use uuid::Uuid;

use crate::commands::sidecar_conn;
use crate::state::{HttpClient, SidecarState, SidecarStatus};

#[tauri::command]
pub fn sidecar_status(state: State<'_, SidecarState>) -> SidecarStatus {
    state.lock().unwrap().status()
}

/// Proxies GET /catalog. Passed through as raw JSON rather than a hand-duplicated Rust struct —
/// schema.py is the single source of truth (plan.md section 5); Phase 7's codegen pipeline is
/// what keeps this honest long-term, this is the pragmatic stand-in until then.
#[tauri::command]
pub async fn get_catalog(
    state: State<'_, SidecarState>,
    http: State<'_, HttpClient>,
) -> Result<serde_json::Value, String> {
    let (port, token) = sidecar_conn(&state)?;

    let resp = http
        .0
        .get(format!("http://127.0.0.1:{port}/catalog"))
        .bearer_auth(token)
        .send()
        .await
        .map_err(|e| format!("request to sidecar failed: {e}"))?;

    if !resp.status().is_success() {
        return Err(format!("sidecar returned {}", resp.status()));
    }

    resp.json()
        .await
        .map_err(|e| format!("failed to parse sidecar response: {e}"))
}

/// Proxies POST /synthesize. `req` is forwarded to the sidecar as-is (frontend builds it to
/// match `SynthesizeRequest` in schema.py); response bytes come back base64-encoded over the
/// JSON IPC channel — see lib/ipc.ts for why that trade-off was made over `tauri::ipc::Response`.
#[tauri::command]
pub async fn synthesize(
    state: State<'_, SidecarState>,
    http: State<'_, HttpClient>,
    req: serde_json::Value,
) -> Result<String, String> {
    let (port, token) = sidecar_conn(&state)?;

    let resp = http
        .0
        .post(format!("http://127.0.0.1:{port}/synthesize"))
        .bearer_auth(token)
        .json(&req)
        .send()
        .await
        .map_err(|e| format!("request to sidecar failed: {e}"))?;

    if !resp.status().is_success() {
        let status = resp.status();
        let detail = resp.text().await.unwrap_or_default();
        return Err(format!("sidecar returned {status}: {detail}"));
    }

    let bytes = resp
        .bytes()
        .await
        .map_err(|e| format!("failed to read sidecar response: {e}"))?;

    Ok(base64::engine::general_purpose::STANDARD.encode(bytes))
}

#[derive(Serialize, Clone)]
struct StreamChunkPayload {
    stream_id: String,
    index: u32,
    audio_base64: String,
}

#[derive(Serialize, Clone)]
struct StreamDonePayload {
    stream_id: String,
    chunk_count: u32,
    error: Option<String>,
}

/// Proxies POST /synthesize/stream. Unlike `synthesize`, this returns immediately with a
/// `stream_id` and relays each length-prefixed WAV frame (see api.py's `/synthesize/stream`
/// docstring for the wire format) as a `synth-chunk:{stream_id}` event, followed by one
/// `synth-done:{stream_id}` event. Frontend plays chunks as they arrive instead of waiting for
/// the whole render — same "proxy HTTP, re-emit as events" shape as the download-progress relay
/// in commands/models.rs.
#[tauri::command]
pub async fn synthesize_stream(
    app: AppHandle,
    state: State<'_, SidecarState>,
    http: State<'_, HttpClient>,
    req: serde_json::Value,
) -> Result<String, String> {
    let (port, token) = sidecar_conn(&state)?;

    let resp = http
        .0
        .post(format!("http://127.0.0.1:{port}/synthesize/stream"))
        .bearer_auth(token)
        .json(&req)
        .send()
        .await
        .map_err(|e| format!("request to sidecar failed: {e}"))?;

    if !resp.status().is_success() {
        let status = resp.status();
        let detail = resp.text().await.unwrap_or_default();
        return Err(format!("sidecar returned {status}: {detail}"));
    }

    let stream_id = Uuid::new_v4().to_string();
    let task_stream_id = stream_id.clone();

    tauri::async_runtime::spawn(async move {
        let mut resp = resp;
        let chunk_event = format!("synth-chunk:{task_stream_id}");
        let done_event = format!("synth-done:{task_stream_id}");
        let mut buf: Vec<u8> = Vec::new();
        let mut index: u32 = 0;
        let mut error: Option<String> = None;

        loop {
            match resp.chunk().await {
                Ok(Some(bytes)) => {
                    buf.extend_from_slice(&bytes);
                    while buf.len() >= 4 {
                        let len = u32::from_be_bytes([buf[0], buf[1], buf[2], buf[3]]) as usize;
                        if buf.len() < 4 + len {
                            break;
                        }
                        let frame: Vec<u8> = buf.drain(..4 + len).skip(4).collect();
                        let payload = StreamChunkPayload {
                            stream_id: task_stream_id.clone(),
                            index,
                            audio_base64: base64::engine::general_purpose::STANDARD.encode(&frame),
                        };
                        let _ = app.emit(&chunk_event, &payload);
                        index += 1;
                    }
                }
                Ok(None) => break,
                Err(e) => {
                    error = Some(e.to_string());
                    break;
                }
            }
        }

        let _ = app.emit(
            &done_event,
            &StreamDonePayload { stream_id: task_stream_id, chunk_count: index, error },
        );
    });

    Ok(stream_id)
}
