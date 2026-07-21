pub mod models;
pub mod tts;

use tauri::State;

use crate::state::SidecarState;

/// Shared by every command that proxies to the sidecar: grabs (port, token) or a clear error
/// if the sidecar isn't up yet. Kept here instead of duplicated in tts.rs/models.rs.
pub(crate) fn sidecar_conn(state: &State<'_, SidecarState>) -> Result<(u16, String), String> {
    let guard = state.lock().unwrap();
    if !guard.ready {
        return Err("sidecar is not ready yet".into());
    }
    Ok((
        guard.port.ok_or("sidecar has no port")?,
        guard.token.clone().ok_or("sidecar has no token")?,
    ))
}
