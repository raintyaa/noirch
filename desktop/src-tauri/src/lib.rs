pub mod backend;

use std::sync::{Arc, Mutex};

use tauri::State;

use crate::backend::{BackendConnectionPayload, BackendManager, BackendStatusPayload};

pub struct AppState {
    pub backend: Arc<Mutex<BackendManager>>,
}

#[tauri::command]
fn get_backend_connection(state: State<'_, AppState>) -> Result<BackendConnectionPayload, String> {
    let mut manager = state
        .backend
        .lock()
        .map_err(|_| "Backend state lock was poisoned.".to_string())?;

    if let Some(conn) = manager.connection() {
        return Ok(conn);
    }

    let detail = manager
        .last_error()
        .unwrap_or("Local noirch serve sidecar is not running.");
    Err(detail.to_string())
}

#[tauri::command]
fn get_backend_status(state: State<'_, AppState>) -> BackendStatusPayload {
    match state.backend.lock() {
        Ok(mut manager) => manager.status(),
        Err(_) => BackendStatusPayload {
            running: false,
            base_url: None,
            workspace: None,
            last_error: Some("Backend state lock was poisoned.".to_string()),
        },
    }
}

#[tauri::command]
async fn pick_folder(initial_dir: Option<String>) -> Option<String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut dialog = rfd::FileDialog::new().set_title("Select Noirch Project Folder");
        if let Some(dir) = initial_dir.filter(|d| !d.trim().is_empty()) {
            let path = std::path::PathBuf::from(dir);
            if path.is_dir() {
                dialog = dialog.set_directory(path);
            }
        }
        dialog.pick_folder().map(|p| p.display().to_string())
    })
    .await
    .ok()
    .flatten()
}

pub fn run() {
    let backend = Arc::new(Mutex::new(BackendManager::start_default()));
    let backend_for_exit = Arc::clone(&backend);

    let app = tauri::Builder::default()
        .manage(AppState { backend })
        .invoke_handler(tauri::generate_handler![
            get_backend_connection,
            get_backend_status,
            pick_folder
        ])
        .build(tauri::generate_context!())
        .expect("error while building Noirch desktop shell");

    app.run(move |_app_handle, event| {
        if matches!(
            event,
            tauri::RunEvent::Exit | tauri::RunEvent::ExitRequested { .. }
        ) {
            if let Ok(mut manager) = backend_for_exit.lock() {
                manager.shutdown();
            }
        }
    });
}
