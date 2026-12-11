//! Linux: WebKitGTK cannot hand each request of the Browse webview to the app, so its network
//! rules are WebKit content rules (adblock-rust's converter, as Brave does for WebKit on iOS:
//! `adblock::content_rules`). WebKit compiles them once into a `WebKitUserContentFilterStore`
//! in `<app data>/adblock/webkit`; later starts only load the compiled file. The filter is added
//! to the webview's user content manager before it opens its first page.
//!
//! webkit2gtk-rs has no bindings for the filter store, so this uses its C API.

use std::ffi::{CStr, CString};
use std::ptr;
use std::sync::Arc;

use tauri::{Url, Webview};
use webkit2gtk::ffi;
use webkit2gtk::gio::ffi as gio_ffi;
use webkit2gtk::glib::ffi as glib_ffi;
use webkit2gtk::glib::gobject_ffi;
use webkit2gtk::glib::object::ObjectType;

use crate::adblock::Adblock;

/// One load of the filter into one webview, passed through WebKit's async callbacks.
struct Job {
    view: *mut ffi::WebKitWebView,
    store: *mut ffi::WebKitUserContentFilterStore,
    id: CString,
    json: std::path::PathBuf,
    url: CString,
    bytes: *mut glib_ffi::GBytes,
}

impl Drop for Job {
    fn drop(&mut self) {
        unsafe {
            if !self.bytes.is_null() {
                glib_ffi::g_bytes_unref(self.bytes);
            }
            gobject_ffi::g_object_unref(self.store as *mut _);
            gobject_ffi::g_object_unref(self.view as *mut _);
        }
    }
}

/// The message of a GError, which is freed.
unsafe fn take_error(err: *mut glib_ffi::GError) -> String {
    if err.is_null() {
        return "unknown error".into();
    }
    let msg = CStr::from_ptr((*err).message).to_string_lossy().into_owned();
    glib_ffi::g_error_free(err);
    msg
}

unsafe fn open(view: *mut ffi::WebKitWebView, url: &CStr) {
    ffi::webkit_web_view_load_uri(view, url.as_ptr());
}

/// Add the compiled filter to the webview, then open the page.
unsafe fn use_filter(job: &Job, filter: *mut ffi::WebKitUserContentFilter) {
    let manager = ffi::webkit_web_view_get_user_content_manager(job.view);
    if !manager.is_null() {
        ffi::webkit_user_content_manager_add_filter(manager, filter);
    }
    ffi::webkit_user_content_filter_unref(filter);
    open(job.view, &job.url);
}

unsafe extern "C" fn loaded(_: *mut gobject_ffi::GObject, res: *mut gio_ffi::GAsyncResult, data: glib_ffi::gpointer) {
    let mut job = Box::from_raw(data as *mut Job);
    let mut err = ptr::null_mut();
    let filter = ffi::webkit_user_content_filter_store_load_finish(job.store, res, &mut err);
    if !filter.is_null() {
        use_filter(&job, filter);
        return;
    }
    let _ = take_error(err); // not compiled yet
    let data = match std::fs::read(&job.json) {
        Ok(d) => d,
        Err(e) => {
            eprintln!("ad blocking: {}: {e}", job.json.display());
            open(job.view, &job.url);
            return;
        }
    };
    // WebKit compiles the rules on a thread of its own (seconds for 100,000 rules)
    job.bytes = glib_ffi::g_bytes_new(data.as_ptr() as glib_ffi::gconstpointer, data.len());
    let (store, id, bytes) = (job.store, job.id.as_ptr(), job.bytes);
    ffi::webkit_user_content_filter_store_save(
        store,
        id,
        bytes,
        ptr::null_mut(),
        Some(saved),
        Box::into_raw(job) as glib_ffi::gpointer,
    );
}

unsafe extern "C" fn saved(_: *mut gobject_ffi::GObject, res: *mut gio_ffi::GAsyncResult, data: glib_ffi::gpointer) {
    let job = Box::from_raw(data as *mut Job);
    let mut err = ptr::null_mut();
    let filter = ffi::webkit_user_content_filter_store_save_finish(job.store, res, &mut err);
    if filter.is_null() {
        eprintln!("ad blocking: WebKit refused the content rules: {}", take_error(err));
        open(job.view, &job.url);
        return;
    }
    use_filter(&job, filter);
    remove_others(job.store, &job.id);
}

/// The store keeps the compiled rules of earlier list updates: remove them.
unsafe fn remove_others(store: *mut ffi::WebKitUserContentFilterStore, keep: &CStr) {
    struct Cleanup {
        store: *mut ffi::WebKitUserContentFilterStore,
        keep: CString,
    }
    unsafe extern "C" fn removed(src: *mut gobject_ffi::GObject, res: *mut gio_ffi::GAsyncResult, _: glib_ffi::gpointer) {
        let mut err = ptr::null_mut();
        ffi::webkit_user_content_filter_store_remove_finish(src as *mut _, res, &mut err);
        if !err.is_null() {
            glib_ffi::g_error_free(err);
        }
    }
    unsafe extern "C" fn fetched(_: *mut gobject_ffi::GObject, res: *mut gio_ffi::GAsyncResult, data: glib_ffi::gpointer) {
        let c = Box::from_raw(data as *mut Cleanup);
        let ids = ffi::webkit_user_content_filter_store_fetch_identifiers_finish(c.store, res);
        if !ids.is_null() {
            let mut i = 0;
            while !(*ids.add(i)).is_null() {
                let id = CStr::from_ptr(*ids.add(i));
                if id != c.keep.as_c_str() && id.to_bytes().starts_with(b"ytd-") {
                    ffi::webkit_user_content_filter_store_remove(c.store, id.as_ptr(), ptr::null_mut(), Some(removed), ptr::null_mut());
                }
                i += 1;
            }
            glib_ffi::g_strfreev(ids);
        }
        gobject_ffi::g_object_unref(c.store as *mut _);
    }
    gobject_ffi::g_object_ref(store as *mut _);
    let c = Box::new(Cleanup { store, keep: keep.to_owned() });
    ffi::webkit_user_content_filter_store_fetch_identifiers(store, ptr::null_mut(), Some(fetched), Box::into_raw(c) as _);
}

/// Generic hiding: cosmetic.js posts the page's class names and ids to the `ytdCosmetic` script
/// message handler; the answer is evaluated in the page. Must be registered before the first
/// page, which looks for the handler when it starts. (wry listens to every script message for
/// Tauri's IPC: Tauri logs these as invalid IPC calls in the page's console.)
fn listen(view: &webkit2gtk::WebView, webview: Webview, adblock: Arc<Adblock>) {
    use javascriptcore::ValueExt;
    use webkit2gtk::{UserContentManagerExt, WebViewExt};
    let Some(manager) = view.user_content_manager() else { return };
    if !manager.register_script_message_handler("ytdCosmetic") {
        eprintln!("ad blocking: no message handler");
        return;
    }
    manager.connect_script_message_received(Some("ytdCosmetic"), move |_, result| {
        let Some(value) = result.js_value() else { return };
        // a JSON string: the page cannot be asked for its URL from here (main thread)
        if let Some(js) = adblock.class_id_message(&value.to_str(), None) {
            let _ = webview.eval(js);
        }
    });
}

/// Add the ad-block content rules to this webview (made at `about:blank`), then open `url`.
pub fn attach(webview: &Webview, adblock: Arc<Adblock>, url: Url) {
    let filter = adblock.content_filter();
    let fallback = url.clone();
    let handle = webview.clone();
    let result = webview.with_webview(move |platform| unsafe {
        let view = platform.inner();
        listen(&view, handle, adblock);
        let raw = view.as_ptr();
        let Ok(curl) = CString::new(url.as_str()) else { return };
        let Some(filter) = filter else {
            open(raw, &curl);
            return;
        };
        let (Ok(id), Some(store_path)) = (
            CString::new(filter.id),
            std::fs::create_dir_all(&filter.store).ok().and_then(|_| CString::new(filter.store.to_string_lossy().as_bytes()).ok()),
        ) else {
            open(raw, &curl);
            return;
        };
        gobject_ffi::g_object_ref(raw as *mut _);
        let store = ffi::webkit_user_content_filter_store_new(store_path.as_ptr());
        let job = Box::new(Job { view: raw, store, id, json: filter.json, url: curl, bytes: ptr::null_mut() });
        let id = job.id.as_ptr();
        ffi::webkit_user_content_filter_store_load(store, id, ptr::null_mut(), Some(loaded), Box::into_raw(job) as _);
    });
    if let Err(e) = result {
        eprintln!("ad blocking: {e}");
        let _ = webview.navigate(fallback);
    }
}
