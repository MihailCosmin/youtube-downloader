//! Runs yt-dlp (and finds ffmpeg and deno): spawn, stream the output lines, kill the tree.

use std::collections::HashMap;
use std::io::{BufRead, BufReader, Read};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::Mutex;

use serde::Serialize;
use tauri::ipc::Channel;
use tauri::{AppHandle, Manager, State};

/// Process ids of the running jobs.
#[derive(Default)]
pub struct Running(Mutex<HashMap<String, u32>>);

#[derive(Clone, Serialize)]
#[serde(tag = "kind", rename_all = "lowercase")]
pub enum EngineEvent {
    Line { stream: &'static str, line: String },
    Exit { code: Option<i32> },
}

#[derive(Serialize)]
pub struct RunResult {
    code: Option<i32>,
    stdout: String,
    stderr: String,
}

fn exe(tool: &str) -> String {
    if cfg!(windows) {
        format!("{tool}.exe")
    } else {
        tool.to_string()
    }
}

fn on_path(name: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    std::env::split_paths(&path).map(|d| d.join(name)).find(|p| p.is_file())
}

/// Windows resource paths start with \\?\, which yt-dlp and deno do not understand everywhere.
fn plain(p: PathBuf) -> PathBuf {
    match p.to_str().and_then(|s| s.strip_prefix(r"\\?\")) {
        Some(s) if !s.starts_with("UNC\\") => PathBuf::from(s),
        _ => p,
    }
}

/// The program to run for a tool: the user's path, then the app's own copy, then PATH.
/// The bundled yt-dlp is copied to the data folder first, so that it can update itself.
pub fn resolve(app: &AppHandle, tool: &str, custom: Option<&str>) -> Result<PathBuf, String> {
    if !matches!(tool, "yt-dlp" | "ffmpeg" | "deno") {
        return Err(format!("unknown tool {tool}"));
    }
    if let Some(p) = custom.filter(|p| !p.is_empty()) {
        return Ok(PathBuf::from(p));
    }
    let name = exe(tool);
    let bundled = app
        .path()
        .resource_dir()
        .ok()
        .map(|d| plain(d.join("binaries").join(&name)))
        .filter(|p| p.is_file());
    if tool == "yt-dlp" {
        if let Ok(data) = app.path().app_data_dir() {
            let own = data.join("bin").join(&name);
            if own.is_file() {
                return Ok(own);
            }
            if let Some(src) = &bundled {
                std::fs::create_dir_all(data.join("bin")).map_err(|e| e.to_string())?;
                std::fs::copy(src, &own).map_err(|e| e.to_string())?;
                return Ok(own);
            }
        }
    }
    bundled
        .or_else(|| on_path(&name))
        .ok_or_else(|| format!("{tool} was not found; set its path in the settings"))
}

fn command(program: &Path, args: &[String]) -> Command {
    let mut c = Command::new(program);
    c.args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .env("PYTHONIOENCODING", "utf-8");
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        c.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        c.process_group(0); // so that kill reaches ffmpeg too
    }
    c
}

fn kill_tree(pid: u32) {
    #[cfg(windows)]
    {
        let args = ["/T".to_string(), "/F".into(), "/PID".into(), pid.to_string()];
        let _ = command(Path::new("taskkill"), &args).status();
    }
    #[cfg(unix)]
    {
        let args = ["-TERM".to_string(), "--".into(), format!("-{pid}")];
        let _ = command(Path::new("kill"), &args).status();
    }
}

pub fn kill_all(running: &Running) {
    for pid in running.0.lock().unwrap().values() {
        kill_tree(*pid);
    }
}

/// Send every line of a pipe; `\r` also ends a line (ffmpeg and yt-dlp progress).
fn pump(pipe: impl Read, stream: &'static str, events: &Channel<EngineEvent>) {
    let mut reader = BufReader::new(pipe);
    let mut buf = Vec::new();
    while matches!(reader.read_until(b'\n', &mut buf), Ok(n) if n > 0) {
        for part in String::from_utf8_lossy(&buf).split(['\r', '\n']) {
            if !part.is_empty() {
                let _ = events.send(EngineEvent::Line { stream, line: part.to_string() });
            }
        }
        buf.clear();
    }
}

#[tauri::command]
pub fn engine_spawn(
    app: AppHandle,
    running: State<'_, Running>,
    id: String,
    tool: String,
    path: Option<String>,
    args: Vec<String>,
    on_event: Channel<EngineEvent>,
) -> Result<(), String> {
    let program = resolve(&app, &tool, path.as_deref())?;
    let mut child = command(&program, &args)
        .spawn()
        .map_err(|e| format!("{}: {e}", program.display()))?;
    running.0.lock().unwrap().insert(id.clone(), child.id());
    let out = child.stdout.take().expect("piped stdout");
    let err = child.stderr.take().expect("piped stderr");
    std::thread::spawn(move || {
        let events = on_event.clone();
        let errors = std::thread::spawn(move || pump(err, "err", &events));
        pump(out, "out", &on_event);
        let _ = errors.join();
        let code = child.wait().ok().and_then(|s| s.code());
        app.state::<Running>().0.lock().unwrap().remove(&id);
        let _ = on_event.send(EngineEvent::Exit { code });
    });
    Ok(())
}

#[tauri::command(async)]
pub fn engine_kill(running: State<'_, Running>, id: String) {
    let pid = running.0.lock().unwrap().get(&id).copied();
    if let Some(pid) = pid {
        kill_tree(pid);
    }
}

#[tauri::command(async)]
pub fn engine_run(
    app: AppHandle,
    tool: String,
    path: Option<String>,
    args: Vec<String>,
) -> Result<RunResult, String> {
    let program = resolve(&app, &tool, path.as_deref())?;
    let out = command(&program, &args)
        .output()
        .map_err(|e| format!("{}: {e}", program.display()))?;
    Ok(RunResult {
        code: out.status.code(),
        stdout: String::from_utf8_lossy(&out.stdout).into_owned(),
        stderr: String::from_utf8_lossy(&out.stderr).into_owned(),
    })
}

/// Path, size and change time of a tool's program: the page keeps what it read from it
/// (the option list) until this changes.
#[tauri::command(async)]
pub fn tool_stamp(app: AppHandle, tool: String, path: Option<String>) -> Result<String, String> {
    let program = resolve(&app, &tool, path.as_deref())?;
    let meta = program.metadata().map_err(|e| format!("{}: {e}", program.display()))?;
    let changed = meta
        .modified()
        .ok()
        .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
        .map_or(0, |d| d.as_millis());
    Ok(format!("{}|{}|{changed}", program.display(), meta.len()))
}

#[tauri::command(async)]
pub fn tool_info(app: AppHandle) -> HashMap<&'static str, String> {
    ["yt-dlp", "ffmpeg", "deno"]
        .into_iter()
        .map(|t| {
            let p = resolve(&app, t, None).map(|p| p.display().to_string());
            (t, p.unwrap_or_default())
        })
        .collect()
}
