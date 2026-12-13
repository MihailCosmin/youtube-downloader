mod adblock;
mod browse;
mod engine;
mod files;
#[cfg(target_os = "linux")]
mod netfilter_linux;
#[cfg(windows)]
mod netfilter_win;

use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, RunEvent};

/// The command line arguments this instance was started with.
#[tauri::command]
fn launch_args() -> Vec<String> {
    std::env::args().skip(1).collect()
}

#[tauri::command]
fn quit(app: AppHandle) {
    app.exit(0);
}

/// Linux: start the freshly installed version (on Windows the installer does it).
#[tauri::command]
fn restart(app: AppHandle) {
    app.request_restart();
}

/// The tray menu items, kept to rename them when the language changes.
struct TrayItems([MenuItem<tauri::Wry>; 3]);

#[tauri::command]
fn tray_labels(app: AppHandle, show: String, paste: String, quit: String) -> Result<(), String> {
    // no tray on this desktop: nothing to rename
    let Some(items) = app.try_state::<TrayItems>() else { return Ok(()) };
    for (item, text) in items.0.iter().zip([show, paste, quit]) {
        item.set_text(text).map_err(|e| e.to_string())?;
    }
    Ok(())
}

fn show_window(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.show();
        let _ = w.unminimize();
        let _ = w.set_focus();
    }
}

fn tray(app: &AppHandle) -> tauri::Result<()> {
    let show = MenuItem::with_id(app, "show", "Show", true, None::<&str>)?;
    let paste = MenuItem::with_id(app, "paste", "Download from clipboard", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&show, &paste, &quit])?;
    let mut builder = TrayIconBuilder::new()
        .menu(&menu)
        .show_menu_on_left_click(false)
        .tooltip("Youtube Downloader")
        .on_menu_event(|app, event| match event.id.as_ref() {
            "show" => show_window(app),
            "paste" => {
                let _ = app.emit("tray-paste", ());
            }
            // the page saves its state, then calls `quit`
            "quit" => {
                let _ = app.emit("quit-requested", ());
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                show_window(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder.build(app)?;
    app.manage(TrayItems([show, paste, quit]));
    Ok(())
}

pub fn run() {
    let app = tauri::Builder::default()
        // must be the first plugin: a second start hands its arguments to the running app
        .plugin(tauri_plugin_single_instance::init(|app, argv, _cwd| {
            let args: Vec<String> = argv.into_iter().skip(1).collect();
            if args.is_empty() {
                show_window(app);
            }
            let _ = app.emit("launch", args);
        }))
        .plugin(tauri_plugin_deep_link::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(engine::Running::default())
        .manage(browse::Browse::default())
        .invoke_handler(tauri::generate_handler![
            adblock::adblock_status,
            adblock::adblock_update,
            adblock::adblock_set_enabled,
            browse::browse_show,
            browse::browse_hide,
            browse::browse_bounds,
            browse::browse_go,
            browse::browse_page,
            engine::engine_spawn,
            engine::engine_kill,
            engine::engine_run,
            engine::tool_info,
            engine::tool_stamp,
            files::state_read,
            files::state_write,
            files::default_folder,
            files::archive_path,
            files::read_text,
            files::write_text,
            files::open_path,
            files::show_file,
            launch_args,
            quit,
            restart,
            tray_labels,
        ])
        .setup(|app| {
            // AppImage and portable builds have no installer that registers ytdl://
            #[cfg(any(target_os = "linux", all(debug_assertions, windows)))]
            {
                use tauri_plugin_deep_link::DeepLinkExt;
                let _ = app.deep_link().register_all();
            }
            if let Err(e) = adblock::start(app.handle()) {
                eprintln!("no ad blocking: {e}");
            }
            if let Err(e) = tray(app.handle()) {
                eprintln!("no tray icon: {e}");
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to build the app");
    app.run(|app, event| {
        if let RunEvent::Exit = event {
            engine::kill_all(&app.state::<engine::Running>());
        }
    });
}
