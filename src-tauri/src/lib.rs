mod commands;
mod sidecar;
mod state;

use std::sync::{Arc, Mutex};

use tauri::Manager;

use state::{HttpClient, SidecarProcess};

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_store::Builder::new().build())
        .manage(Arc::new(Mutex::new(SidecarProcess::default())) as state::SidecarState)
        .manage(HttpClient(reqwest::Client::new()))
        .invoke_handler(tauri::generate_handler![
            commands::tts::sidecar_status,
            commands::tts::get_catalog,
            commands::tts::synthesize,
            commands::tts::synthesize_stream,
            commands::models::list_models,
            commands::models::download_model,
            commands::models::activate_model,
            commands::models::delete_model,
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            let sidecar_state = app.state::<state::SidecarState>().inner().clone();
            tauri::async_runtime::spawn(async move {
                if let Err(e) = sidecar::spawn_sidecar(handle, sidecar_state.clone()).await {
                    eprintln!("[sidecar] initial spawn failed: {e}");
                    sidecar_state.lock().unwrap().last_error = Some(e);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                let sidecar_state = app_handle.state::<state::SidecarState>().inner().clone();
                sidecar::shutdown_sidecar(&sidecar_state);
            }
        });
}
