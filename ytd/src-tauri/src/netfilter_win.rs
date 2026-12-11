//! Windows: every request of the Browse webview goes through WebView2's WebResourceRequested
//! event and is blocked, redirected or let through by the ad-block engine. The page's cosmetic
//! script sends its class names and ids through WebMessageReceived (generic hiding rules).

use std::sync::Arc;

use base64::Engine as _;
use tauri::Webview;
use webview2_com::Microsoft::Web::WebView2::Win32::*;
use webview2_com::{take_pwstr, WebMessageReceivedEventHandler, WebResourceRequestedEventHandler};
use windows::core::{Interface, HSTRING, PWSTR};
use windows::Win32::UI::Shell::SHCreateMemStream;

use crate::adblock::{Adblock, Verdict};

/// adblock's request type for a WebView2 resource context. A document request may be the
/// page itself or an iframe: as a subdocument, a rule meant for frames also stops a click
/// on an ad link, which is fine.
fn kind(context: COREWEBVIEW2_WEB_RESOURCE_CONTEXT) -> &'static str {
    match context {
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_DOCUMENT => "subdocument",
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_STYLESHEET => "stylesheet",
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_IMAGE => "image",
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_MEDIA => "media",
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_FONT => "font",
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_SCRIPT => "script",
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_XML_HTTP_REQUEST | COREWEBVIEW2_WEB_RESOURCE_CONTEXT_FETCH => "xhr",
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_WEBSOCKET => "websocket",
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_PING => "ping",
        COREWEBVIEW2_WEB_RESOURCE_CONTEXT_CSP_VIOLATION_REPORT => "csp_report",
        _ => "other",
    }
}

/// The bytes and type of a `data:<mime>;base64,<data>` URL.
fn decode_data_url(url: &str) -> Option<(String, Vec<u8>)> {
    let (head, data) = url.strip_prefix("data:")?.split_once(',')?;
    let mime = head.strip_suffix(";base64")?;
    let bytes = base64::engine::general_purpose::STANDARD.decode(data).ok()?;
    Some((mime.to_string(), bytes))
}

unsafe fn respond(
    env: &ICoreWebView2Environment,
    args: &ICoreWebView2WebResourceRequestedEventArgs,
    verdict: Verdict,
) -> windows::core::Result<()> {
    let response = match verdict {
        Verdict::Allow => return Ok(()),
        Verdict::Block => env.CreateWebResourceResponse(None, 403, &HSTRING::from("Blocked"), &HSTRING::new())?,
        Verdict::Redirect(url) => {
            let Some((mime, body)) = decode_data_url(&url) else {
                return respond(env, args, Verdict::Block);
            };
            let stream = SHCreateMemStream(Some(&body));
            let headers = HSTRING::from(format!("Content-Type: {mime}\r\nAccess-Control-Allow-Origin: *"));
            env.CreateWebResourceResponse(stream.as_ref(), 200, &HSTRING::from("OK"), &headers)?
        }
    };
    args.SetResponse(&response)
}

/// Send every request of this webview to the engine.
pub fn attach(webview: &Webview, adblock: Arc<Adblock>) {
    let cosmetic = adblock.clone();
    let result = webview.with_webview(move |platform| unsafe {
        let env = platform.environment();
        let Ok(core) = platform.controller().CoreWebView2() else { return };
        let filter = HSTRING::from("*");
        // iframes, shared and service workers too (YouTube has a service worker)
        let added = match core.cast::<ICoreWebView2_22>() {
            Ok(core22) => core22.AddWebResourceRequestedFilterWithRequestSourceKinds(
                &filter,
                COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL,
                COREWEBVIEW2_WEB_RESOURCE_REQUEST_SOURCE_KINDS_ALL,
            ),
            Err(_) => core.AddWebResourceRequestedFilter(&filter, COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL),
        };
        if let Err(e) = added {
            eprintln!("ad blocking: no request filter: {e}");
            return;
        }
        let handler = WebResourceRequestedEventHandler::create(Box::new(move |sender, args| {
            let (Some(sender), Some(args)) = (sender, args) else { return Ok(()) };
            if !adblock.enabled() {
                return Ok(());
            }
            let request = args.Request()?;
            let mut uri = PWSTR::null();
            request.Uri(&mut uri)?;
            let uri = take_pwstr(uri);
            // the app's own schemes (ipc.localhost, tauri.localhost) are not web requests
            if !uri.starts_with("http") || uri.contains(".localhost/") {
                return Ok(());
            }
            let mut method = PWSTR::null();
            request.Method(&mut method)?;
            let method = take_pwstr(method);
            let mut context = COREWEBVIEW2_WEB_RESOURCE_CONTEXT_OTHER;
            args.ResourceContext(&mut context)?;
            let mut source = PWSTR::null();
            sender.Source(&mut source)?;
            let source = take_pwstr(source);
            let verdict = adblock.check(&uri, &source, kind(context), &method);
            respond(&env, &args, verdict)
        }));
        let mut token = 0i64;
        if let Err(e) = core.add_WebResourceRequested(&handler, &mut token) {
            eprintln!("ad blocking: no request handler: {e}");
        }

        // generic hiding: cosmetic.js posts the page's class names and ids as a JSON string. Not as
        // an object: wry's handler (Tauri's IPC), called first, fails on one and WebView2 then calls
        // no other handler. Tauri logs these strings as invalid IPC calls in the page's console.
        let messages = WebMessageReceivedEventHandler::create(Box::new(move |sender, args| {
            let (Some(sender), Some(args)) = (sender, args) else { return Ok(()) };
            let mut json = PWSTR::null();
            args.WebMessageAsJson(&mut json)?;
            let json = take_pwstr(json);
            let mut source = PWSTR::null();
            args.Source(&mut source)?;
            let source = take_pwstr(source);
            if let Some(js) = cosmetic.class_id_message(&json, Some(&source)) {
                sender.ExecuteScript(&HSTRING::from(js), None)?;
            }
            Ok(())
        }));
        let mut token = 0i64;
        if let Err(e) = core.add_WebMessageReceived(&messages, &mut token) {
            eprintln!("ad blocking: no message handler: {e}");
        }
    });
    if let Err(e) = result {
        eprintln!("ad blocking: {e}");
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn data_urls() {
        let (mime, body) = super::decode_data_url("data:application/javascript;base64,KGZ1bmN0aW9uKCl7fSkoKTs=").unwrap();
        assert_eq!(mime, "application/javascript");
        assert_eq!(body, b"(function(){})();");
        assert!(super::decode_data_url("https://x").is_none());
    }
}
