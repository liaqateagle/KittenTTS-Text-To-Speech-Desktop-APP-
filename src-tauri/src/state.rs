use std::sync::{Arc, Mutex};

use tauri_plugin_shell::process::CommandChild;

/// Snapshot of sidecar status safe to serialize straight to the frontend.
#[derive(Clone, serde::Serialize, Default)]
pub struct SidecarStatus {
    pub ready: bool,
    pub port: Option<u16>,
    pub restart_count: u32,
    pub last_error: Option<String>,
}

/// Everything the Rust side knows about the running (or restarting) sidecar process.
/// The bearer token lives here and nowhere else — it is never sent to the WebView.
#[derive(Default)]
pub struct SidecarProcess {
    pub child: Option<CommandChild>,
    pub port: Option<u16>,
    pub token: Option<String>,
    pub ready: bool,
    pub restart_count: u32,
    pub last_error: Option<String>,
    /// Set right before an intentional kill so the Terminated event handler
    /// knows not to treat this exit as a crash requiring a restart.
    pub shutting_down: bool,
}

impl SidecarProcess {
    pub fn status(&self) -> SidecarStatus {
        SidecarStatus {
            ready: self.ready,
            port: self.port,
            restart_count: self.restart_count,
            last_error: self.last_error.clone(),
        }
    }
}

pub type SidecarState = Arc<Mutex<SidecarProcess>>;

/// Shared reqwest client (cheap to clone, pools connections) used by every command that talks
/// to the sidecar over loopback HTTP.
pub struct HttpClient(pub reqwest::Client);
