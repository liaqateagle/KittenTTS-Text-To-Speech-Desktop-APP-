use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, State};

use crate::commands::sidecar_conn;
use crate::state::{HttpClient, SidecarState};

#[tauri::command]
pub async fn list_models(
    state: State<'_, SidecarState>,
    http: State<'_, HttpClient>,
) -> Result<serde_json::Value, String> {
    let (port, token) = sidecar_conn(&state)?;
    let resp = http
        .0
        .get(format!("http://127.0.0.1:{port}/models"))
        .bearer_auth(token)
        .send()
        .await
        .map_err(|e| e.to_string())?;
    if !resp.status().is_success() {
        return Err(format!("sidecar returned {}", resp.status()));
    }
    resp.json().await.map_err(|e| e.to_string())
}

#[derive(Deserialize)]
struct StartDownloadResponse {
    job_id: String,
}

#[derive(Serialize, Clone)]
struct DownloadProgressPayload {
    job_id: String,
    model_id: String,
    pct: f64,
    bytes: u64,
    total: u64,
    speed_bps: f64,
    state: String,
    error: Option<String>,
}

/// Starts a download on the sidecar, then spawns a background task that relays its SSE
/// progress stream as Tauri events named `download-progress:{job_id}` — the frontend
/// subscribes with `listen()`. Matches the "proxies HTTP -> sidecar, re-emits SSE as events"
/// line in plan.md's architecture diagram.
#[tauri::command]
pub async fn download_model(
    app: AppHandle,
    state: State<'_, SidecarState>,
    http: State<'_, HttpClient>,
    model_id: String,
) -> Result<String, String> {
    let (port, token) = sidecar_conn(&state)?;

    let resp = http
        .0
        .post(format!("http://127.0.0.1:{port}/models/{model_id}/download"))
        .bearer_auth(token.clone())
        .send()
        .await
        .map_err(|e| e.to_string())?;

    if !resp.status().is_success() {
        let status = resp.status();
        let detail = resp.text().await.unwrap_or_default();
        return Err(format!("sidecar returned {status}: {detail}"));
    }

    let start: StartDownloadResponse = resp.json().await.map_err(|e| e.to_string())?;
    let job_id = start.job_id;

    let events_url = format!("http://127.0.0.1:{port}/jobs/{job_id}/events");
    let http_client = http.0.clone();
    let app_for_task = app.clone();
    let job_id_for_task = job_id.clone();

    tauri::async_runtime::spawn(async move {
        if let Err(e) = relay_job_events(
            http_client,
            events_url,
            token,
            app_for_task,
            job_id_for_task.clone(),
            model_id,
        )
        .await
        {
            eprintln!("[models] SSE relay for job {job_id_for_task} failed: {e}");
        }
    });

    Ok(job_id)
}

async fn relay_job_events(
    http: reqwest::Client,
    url: String,
    token: String,
    app: AppHandle,
    job_id: String,
    model_id: String,
) -> Result<(), String> {
    let mut resp = http
        .get(&url)
        .bearer_auth(token)
        .send()
        .await
        .map_err(|e| e.to_string())?;

    let event_name = format!("download-progress:{job_id}");
    let mut buf = String::new();

    while let Some(chunk) = resp.chunk().await.map_err(|e| e.to_string())? {
        buf.push_str(&String::from_utf8_lossy(&chunk));
        while let Some(pos) = buf.find("\n\n") {
            let frame: String = buf.drain(..pos + 2).collect();
            for line in frame.lines() {
                let Some(data) = line.strip_prefix("data: ") else { continue };
                let Ok(v) = serde_json::from_str::<serde_json::Value>(data) else { continue };
                let payload = DownloadProgressPayload {
                    job_id: job_id.clone(),
                    model_id: model_id.clone(),
                    pct: v.get("pct").and_then(|x| x.as_f64()).unwrap_or(0.0),
                    bytes: v.get("bytes").and_then(|x| x.as_u64()).unwrap_or(0),
                    total: v.get("total").and_then(|x| x.as_u64()).unwrap_or(0),
                    speed_bps: v.get("speed_bps").and_then(|x| x.as_f64()).unwrap_or(0.0),
                    state: v.get("state").and_then(|x| x.as_str()).unwrap_or("").to_string(),
                    error: v.get("error").and_then(|x| x.as_str()).map(str::to_string),
                };
                let _ = app.emit(&event_name, &payload);
            }
        }
    }
    Ok(())
}

#[tauri::command]
pub async fn activate_model(
    state: State<'_, SidecarState>,
    http: State<'_, HttpClient>,
    model_id: String,
) -> Result<serde_json::Value, String> {
    let (port, token) = sidecar_conn(&state)?;
    let resp = http
        .0
        .post(format!("http://127.0.0.1:{port}/models/{model_id}/activate"))
        .bearer_auth(token)
        .send()
        .await
        .map_err(|e| e.to_string())?;

    if !resp.status().is_success() {
        let status = resp.status();
        let detail = resp.text().await.unwrap_or_default();
        return Err(format!("sidecar returned {status}: {detail}"));
    }
    resp.json().await.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn delete_model(
    state: State<'_, SidecarState>,
    http: State<'_, HttpClient>,
    model_id: String,
) -> Result<(), String> {
    let (port, token) = sidecar_conn(&state)?;
    let resp = http
        .0
        .delete(format!("http://127.0.0.1:{port}/models/{model_id}"))
        .bearer_auth(token)
        .send()
        .await
        .map_err(|e| e.to_string())?;

    if !resp.status().is_success() {
        let status = resp.status();
        let detail = resp.text().await.unwrap_or_default();
        return Err(format!("sidecar returned {status}: {detail}"));
    }
    Ok(())
}
