//! Sidecar lifecycle: spawn the Python process, parse its `KITTEN_READY` handshake line,
//! keep draining its stdout/stderr for the life of the process, and restart it (capped) if it
//! exits unexpectedly. See plan.md section 2 for the security posture this implements.
use std::future::Future;
use std::path::PathBuf;
use std::pin::Pin;
use std::time::Duration;

use serde::Deserialize;
use tauri::{AppHandle, Manager};
use tauri_plugin_shell::process::CommandEvent;
use tauri_plugin_shell::ShellExt;

use crate::state::SidecarState;

const MAX_RESTARTS: u32 = 5;
const READY_TIMEOUT: Duration = Duration::from_secs(30);

#[derive(Deserialize)]
struct ReadyPayload {
    port: u16,
    token: String,
}

/// How to launch the sidecar: the program to run, its args, and the working directory.
struct SidecarCommand {
    program: String,
    args: Vec<String>,
    cwd: PathBuf,
}

/// Resolves how to start the sidecar, differing by build profile:
///
/// - **Dev (`debug_assertions`)**: runs the uv-managed venv Python as `python -m kitten_sidecar`,
///   resolved relative to `CARGO_MANIFEST_DIR`. Requires `uv sync` to have been run in `sidecar/`.
/// - **Release**: runs the PyInstaller-frozen launcher shipped inside the app's resource dir at
///   `sidecar/kitten-sidecar[.exe]` (see `sidecar/build.py` and `tauri.conf.json`'s
///   `bundle.resources`). No `-m` args — the frozen entry point *is* the sidecar.
///
/// The `debug_assertions` split (rather than only compiling one path) keeps the release binary
/// from ever depending on `CARGO_MANIFEST_DIR`, which points at this machine's source tree and
/// won't exist on a user's install.
fn resolve_sidecar_command(app: &AppHandle) -> Result<SidecarCommand, String> {
    if cfg!(debug_assertions) {
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let sidecar_dir = manifest_dir
            .parent()
            .ok_or("could not resolve repo root from CARGO_MANIFEST_DIR")?
            .join("sidecar");

        let python = if cfg!(windows) {
            sidecar_dir.join(".venv").join("Scripts").join("python.exe")
        } else {
            sidecar_dir.join(".venv").join("bin").join("python")
        };
        if !python.exists() {
            return Err(format!(
                "sidecar venv python not found at {} — run `uv sync` in sidecar/ first",
                python.display()
            ));
        }
        Ok(SidecarCommand {
            program: python.to_string_lossy().to_string(),
            args: vec!["-m".into(), "kitten_sidecar".into()],
            cwd: sidecar_dir,
        })
    } else {
        let resource_dir = app
            .path()
            .resource_dir()
            .map_err(|e| format!("could not resolve resource dir: {e}"))?;
        let exe_name = if cfg!(windows) {
            "kitten-sidecar.exe"
        } else {
            "kitten-sidecar"
        };
        let exe = resource_dir.join("sidecar").join(exe_name);
        if !exe.exists() {
            return Err(format!(
                "frozen sidecar not found at {} — was it bundled via bundle.resources?",
                exe.display()
            ));
        }
        let cwd = exe
            .parent()
            .map(PathBuf::from)
            .unwrap_or_else(|| resource_dir.clone());
        Ok(SidecarCommand {
            program: exe.to_string_lossy().to_string(),
            args: vec![],
            cwd,
        })
    }
}

/// Spawns the sidecar and waits for its readiness handshake. On success, `state` is populated
/// with the port/token and a background task keeps owning the process for its whole lifetime
/// (draining output, detecting crashes, restarting up to MAX_RESTARTS).
///
/// Returns a boxed future rather than being a plain `async fn`: the restart path below calls
/// this function recursively (via a freshly spawned task), and rustc cannot prove an
/// async-recursive function's future is `Send` without this indirection to break the cycle.
pub fn spawn_sidecar(
    app: AppHandle,
    state: SidecarState,
) -> Pin<Box<dyn Future<Output = Result<(), String>> + Send>> {
    Box::pin(spawn_sidecar_inner(app, state))
}

async fn spawn_sidecar_inner(app: AppHandle, state: SidecarState) -> Result<(), String> {
    let cmd = resolve_sidecar_command(&app)?;

    let models_dir = app
        .path()
        .app_data_dir()
        .map_err(|e| format!("could not resolve app data dir: {e}"))?
        .join("models");

    let (mut rx, child) = app
        .shell()
        .command(cmd.program)
        .args(cmd.args)
        .current_dir(cmd.cwd)
        .env("KITTEN_MODELS_DIR", models_dir.to_string_lossy().to_string())
        .spawn()
        .map_err(|e| format!("failed to spawn sidecar: {e}"))?;

    {
        let mut guard = state.lock().unwrap();
        guard.child = Some(child);
        guard.ready = false;
        guard.port = None;
        guard.token = None;
        guard.shutting_down = false;
    }

    let (ready_tx, ready_rx) = tokio::sync::oneshot::channel::<()>();
    let mut ready_tx = Some(ready_tx);

    let task_state = state.clone();
    let task_app = app.clone();
    tauri::async_runtime::spawn(async move {
        while let Some(event) = rx.recv().await {
            match event {
                CommandEvent::Stdout(line) => {
                    let text = String::from_utf8_lossy(&line);
                    let text = text.trim();
                    if let Some(json_part) = text.strip_prefix("KITTEN_READY ") {
                        match serde_json::from_str::<ReadyPayload>(json_part) {
                            Ok(payload) => {
                                let mut guard = task_state.lock().unwrap();
                                guard.port = Some(payload.port);
                                guard.token = Some(payload.token);
                                guard.ready = true;
                                guard.last_error = None;
                                drop(guard);
                                if let Some(tx) = ready_tx.take() {
                                    let _ = tx.send(());
                                }
                            }
                            Err(e) => eprintln!("[sidecar] bad READY line: {e}"),
                        }
                    } else {
                        println!("[sidecar] {text}");
                    }
                }
                CommandEvent::Stderr(line) => {
                    eprintln!("[sidecar:err] {}", String::from_utf8_lossy(&line).trim());
                }
                CommandEvent::Error(err) => {
                    eprintln!("[sidecar] spawn/io error: {err}");
                    let mut guard = task_state.lock().unwrap();
                    guard.last_error = Some(err.to_string());
                }
                CommandEvent::Terminated(payload) => {
                    let (was_shutting_down, restart_count) = {
                        let mut guard = task_state.lock().unwrap();
                        guard.ready = false;
                        guard.child = None;
                        if !guard.shutting_down {
                            guard.last_error =
                                Some(format!("sidecar exited unexpectedly (code {:?})", payload.code));
                        }
                        (guard.shutting_down, guard.restart_count)
                    };

                    if !was_shutting_down && restart_count < MAX_RESTARTS {
                        let mut guard = task_state.lock().unwrap();
                        guard.restart_count += 1;
                        drop(guard);
                        eprintln!(
                            "[sidecar] restarting (attempt {}/{})",
                            restart_count + 1,
                            MAX_RESTARTS
                        );
                        let respawn_app = task_app.clone();
                        let respawn_state = task_state.clone();
                        tauri::async_runtime::spawn(async move {
                            if let Err(e) = spawn_sidecar(respawn_app, respawn_state).await {
                                eprintln!("[sidecar] restart failed: {e}");
                            }
                        });
                    } else if !was_shutting_down {
                        let mut guard = task_state.lock().unwrap();
                        guard.last_error =
                            Some("sidecar crashed repeatedly; giving up on restarts".into());
                    }
                    break;
                }
                _ => {}
            }
        }
    });

    match tokio::time::timeout(READY_TIMEOUT, ready_rx).await {
        Ok(Ok(())) => Ok(()),
        Ok(Err(_)) => Err("sidecar exited before signaling ready".into()),
        Err(_) => Err("timed out waiting for sidecar readiness".into()),
    }
}

/// Kills the sidecar if running, marking the exit as intentional so the crash-restart logic
/// above leaves it dead.
pub fn shutdown_sidecar(state: &SidecarState) {
    let mut guard = state.lock().unwrap();
    guard.shutting_down = true;
    if let Some(child) = guard.child.take() {
        let _ = child.kill();
    }
    guard.ready = false;
}
