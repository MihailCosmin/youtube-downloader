//! State files, text files and "open in the file manager".

use std::path::{Path, PathBuf};
use std::process::Command;

use tauri::{AppHandle, Manager};

fn data_dir(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir)
}

fn state_path(app: &AppHandle, name: &str) -> Result<PathBuf, String> {
    if name.contains(['/', '\\']) || name.starts_with('.') {
        return Err(format!("bad state name {name}"));
    }
    Ok(data_dir(app)?.join(name))
}

#[tauri::command]
pub fn state_read(app: AppHandle, name: String) -> Result<Option<String>, String> {
    Ok(std::fs::read_to_string(state_path(&app, &name)?).ok())
}

#[tauri::command]
pub fn state_write(app: AppHandle, name: String, content: String) -> Result<(), String> {
    let path = state_path(&app, &name)?;
    let tmp = path.with_extension("tmp");
    std::fs::write(&tmp, content).map_err(|e| e.to_string())?;
    std::fs::rename(&tmp, &path).map_err(|e| e.to_string())
}

/// The system's Downloads folder, or ~/Downloads where the system names none (Linux without
/// xdg-user-dirs, WSL): the app does not start without a folder.
#[tauri::command]
pub fn default_folder(app: AppHandle) -> Result<String, String> {
    let dir = match app.path().download_dir() {
        Ok(dir) => dir,
        Err(e) => app.path().home_dir().map_err(|_| e.to_string())?.join("Downloads"),
    };
    Ok(dir.display().to_string())
}

#[tauri::command]
pub fn archive_path(app: AppHandle, scope: String) -> Result<String, String> {
    let clean: String = scope.chars().filter(|c| c.is_ascii_alphanumeric() || *c == '-').collect();
    Ok(data_dir(&app)?.join(format!("archive-{clean}.txt")).display().to_string())
}

#[tauri::command]
pub fn read_text(path: String) -> Option<String> {
    std::fs::read_to_string(path).ok()
}

#[tauri::command]
pub fn write_text(path: String, content: String) -> Result<(), String> {
    std::fs::write(path, content).map_err(|e| e.to_string())
}

fn open_in_system(path: &Path) -> Result<(), String> {
    let program = if cfg!(windows) { "explorer" } else { "xdg-open" };
    Command::new(program).arg(path).spawn().map(|_| ()).map_err(|e| e.to_string())
}

/// Open a folder (only folders: this must not start programs).
#[tauri::command]
pub fn open_path(path: String) -> Result<(), String> {
    let p = PathBuf::from(path.replace('/', std::path::MAIN_SEPARATOR_STR));
    if !p.is_dir() {
        return Err(format!("not a folder: {}", p.display()));
    }
    open_in_system(&p)
}

/// Show a downloaded file in the file manager.
#[tauri::command]
pub fn show_file(path: String) -> Result<(), String> {
    let p = PathBuf::from(path.replace('/', std::path::MAIN_SEPARATOR_STR));
    #[cfg(windows)]
    if p.is_file() {
        use std::os::windows::process::CommandExt;
        return Command::new("explorer")
            .raw_arg(format!("/select,\"{}\"", p.display()))
            .spawn()
            .map(|_| ())
            .map_err(|e| e.to_string());
    }
    match p.parent().filter(|d| d.is_dir()) {
        Some(dir) => open_in_system(dir),
        None => Err(format!("not found: {}", p.display())),
    }
}
