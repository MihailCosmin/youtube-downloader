//! The Browse tab: a second webview inside the main window, laid over the area the page
//! leaves for it, with the ad-block engine's scripts and its request filter (Windows) or
//! content rules (Linux).
//!
//! Its start scripts are fixed when it is made: when the rules change it is made again, at
//! once if it is hidden or was made without rules (the first start, before the lists are
//! downloaded), else the next time the user leaves the tab.

use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::{Arc, Mutex};

use serde::Serialize;
use tauri::webview::{NewWindowResponse, PageLoadEvent, WebviewBuilder};
use tauri::{AppHandle, Emitter, EventTarget, Manager, PhysicalPosition, PhysicalSize, Url, Webview, WebviewUrl};

use crate::adblock::Adblock;

const HOME: &str = "https://www.youtube.com/";

#[derive(Default)]
pub struct Browse {
    /// x, y, width, height in physical pixels of the window's client area (the page sends CSS
    /// pixels times devicePixelRatio: Tauri's logical units used a scale of 1 on a 112 % screen)
    bounds: Mutex<(f64, f64, f64, f64)>,
    visible: AtomicBool,
    /// the rules changed since the webview was made
    stale: AtomicBool,
    /// the webview was made with ad-block scripts
    scripted: AtomicBool,
    title: Mutex<String>,
    /// webviews are made again under a new label (closing one is not immediate)
    serial: AtomicU32,
    label: Mutex<String>,
    making: Mutex<()>,
}

#[derive(Clone, Serialize)]
pub struct Page {
    url: String,
    title: String,
}

fn webview(app: &AppHandle) -> Option<Webview> {
    let label = app.state::<Browse>().label.lock().unwrap().clone();
    (!label.is_empty()).then(|| app.get_webview(&label)).flatten()
}

fn page(app: &AppHandle) -> Page {
    let state = app.state::<Browse>();
    let url = webview(app).and_then(|w| w.url().ok()).map(|u| u.to_string()).unwrap_or_default();
    let title = state.title.lock().unwrap().clone();
    Page { url, title }
}

/// Tell the page what the browser shows (from a thread: `url()` waits for the event loop).
fn report(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let p = page(&app);
        let _ = app.emit_to(EventTarget::webview("main"), "browse-page", p);
    });
}

fn make(app: &AppHandle, url: Url) -> Result<Webview, String> {
    let state = app.state::<Browse>();
    let window = app.get_window("main").ok_or("no main window")?;
    let adblock = app.state::<Arc<Adblock>>().inner().clone();
    let label = format!("browse-{}", state.serial.fetch_add(1, Ordering::SeqCst));
    let opener = app.clone();
    let loads = adblock.clone();
    // Linux: the content rules are added first (netfilter_linux), then the page opens
    #[cfg(target_os = "linux")]
    let (url, first) = (Url::parse("about:blank").unwrap(), url);
    let mut builder = WebviewBuilder::new(&label, WebviewUrl::External(url))
        .on_document_title_changed(|wv, title| {
            *wv.app_handle().state::<Browse>().title.lock().unwrap() = title;
            report(wv.app_handle());
        })
        .on_page_load(move |wv, payload| {
            if payload.event() == PageLoadEvent::Finished {
                if let Some(js) = loads.page_script(payload.url().as_str()) {
                    let _ = wv.eval(js);
                }
            }
            report(wv.app_handle());
        })
        // links that open a new window (target=_blank) open here
        .on_new_window(move |url, _| {
            if let Some(wv) = webview(&opener) {
                let _ = wv.navigate(url);
            }
            NewWindowResponse::Deny
        });
    let scripts = adblock.init_scripts();
    state.scripted.store(!scripts.is_empty(), Ordering::SeqCst);
    for script in scripts {
        builder = builder.initialization_script_for_all_frames(script);
    }
    state.stale.store(false, Ordering::SeqCst);
    let (x, y, w, h) = *state.bounds.lock().unwrap();
    let wv = window
        .add_child(builder, PhysicalPosition::new(x, y), PhysicalSize::new(w.max(1.0), h.max(1.0)))
        .map_err(|e| e.to_string())?;
    #[cfg(windows)]
    crate::netfilter_win::attach(&wv, adblock);
    #[cfg(target_os = "linux")]
    crate::netfilter_linux::attach(&wv, adblock, first);
    *state.label.lock().unwrap() = label;
    Ok(wv)
}

/// Make the webview again with the current rules, at the page it shows.
fn remake(app: &AppHandle) -> Result<(), String> {
    let state = app.state::<Browse>();
    let _making = state.making.lock().unwrap();
    let Some(old) = webview(app) else { return Ok(()) };
    // about:blank: a Linux webview still waiting for its content rules
    let url = old.url().ok().filter(|u| u.scheme() != "about").unwrap_or_else(|| Url::parse(HOME).unwrap());
    let _ = old.close();
    let wv = make(app, url)?;
    if !state.visible.load(Ordering::SeqCst) {
        wv.hide().map_err(|e| e.to_string())?;
    }
    Ok(())
}

/// The ad-block rules or the on/off switch changed.
pub fn rules_changed(app: &AppHandle) {
    let Some(state) = app.try_state::<Browse>() else { return };
    state.stale.store(true, Ordering::SeqCst);
    let unscripted = !state.scripted.load(Ordering::SeqCst) && app.state::<Arc<Adblock>>().enabled();
    let now = !state.visible.load(Ordering::SeqCst) || unscripted;
    if now && webview(app).is_some() {
        let app = app.clone();
        tauri::async_runtime::spawn(async move {
            if let Err(e) = remake(&app) {
                eprintln!("browse: {e}");
            }
        });
    }
}

fn place(wv: &Webview, (x, y, w, h): (f64, f64, f64, f64)) -> Result<(), String> {
    wv.set_position(PhysicalPosition::new(x, y)).map_err(|e| e.to_string())?;
    wv.set_size(PhysicalSize::new(w.max(1.0), h.max(1.0))).map_err(|e| e.to_string())
}

// Commands are async: making a webview from the main thread would wait for itself.

/// Show the browser over this area of the page (made at the first call).
#[tauri::command]
pub async fn browse_show(app: AppHandle, x: f64, y: f64, width: f64, height: f64) -> Result<(), String> {
    let state = app.state::<Browse>();
    *state.bounds.lock().unwrap() = (x, y, width, height);
    state.visible.store(true, Ordering::SeqCst);
    let existing = webview(&app);
    match existing {
        Some(wv) => {
            place(&wv, (x, y, width, height))?;
            wv.show().map_err(|e| e.to_string())?;
        }
        None => {
            let _making = state.making.lock().unwrap();
            make(&app, Url::parse(HOME).unwrap())?;
        }
    }
    report(&app);
    Ok(())
}

#[tauri::command]
pub async fn browse_hide(app: AppHandle) -> Result<(), String> {
    let state = app.state::<Browse>();
    state.visible.store(false, Ordering::SeqCst);
    if let Some(wv) = webview(&app) {
        wv.hide().map_err(|e| e.to_string())?;
        if state.stale.load(Ordering::SeqCst) {
            remake(&app)?;
        }
    }
    Ok(())
}

#[tauri::command]
pub async fn browse_bounds(app: AppHandle, x: f64, y: f64, width: f64, height: f64) -> Result<(), String> {
    *app.state::<Browse>().bounds.lock().unwrap() = (x, y, width, height);
    match webview(&app) {
        Some(wv) => place(&wv, (x, y, width, height)),
        None => Ok(()),
    }
}

/// back, forward, reload, home, or open `url`.
#[tauri::command]
pub async fn browse_go(app: AppHandle, action: String, url: Option<String>) -> Result<(), String> {
    let Some(wv) = webview(&app) else { return Ok(()) };
    let r = match action.as_str() {
        "back" => wv.eval("history.back()"),
        "forward" => wv.eval("history.forward()"),
        "reload" => wv.reload(),
        "home" => wv.navigate(Url::parse(HOME).unwrap()),
        "open" => {
            let url = Url::parse(url.as_deref().unwrap_or_default()).map_err(|e| e.to_string())?;
            if !matches!(url.scheme(), "http" | "https") {
                return Err(format!("not a web address: {url}"));
            }
            wv.navigate(url)
        }
        _ => return Err(format!("unknown action {action}")),
    };
    r.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn browse_page(app: AppHandle) -> Page {
    page(&app)
}
