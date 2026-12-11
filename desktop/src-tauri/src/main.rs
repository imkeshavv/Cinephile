#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[tauri::command]
fn get_backend_url() -> String {
    std::env::var("CINEPHILE_BACKEND_URL").unwrap_or_else(|_| "http://127.0.0.1:8000".to_string())
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![get_backend_url])
        .run(tauri::generate_context!())
        .expect("error while running Cinephile OS desktop application");
}
