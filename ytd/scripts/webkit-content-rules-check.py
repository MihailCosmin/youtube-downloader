#!/usr/bin/env python3
"""Check ytd's Linux ad-block content rules in the real WebKitGTK (youtube-downloader-N9).

Compiles content-rules.json (from <app data>/adblock/, or written by
`YTD_CONTENT_RULES=<file> cargo test --lib real_lists -- --ignored`) into a
WebKitUserContentFilterStore, as the app does, then fetches ad and normal URLs from a page on
https://www.youtube.com/ with and without the rules.

Usage: python3 webkit-content-rules-check.py content-rules.json
Needs python3-gi and gir1.2-webkit2-4.1, and a display (xvfb-run -a works).
Exit code 0 when the rules compile, an ad URL is blocked and the normal URLs are not.
"""
import json
import shutil
import sys
import tempfile
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2  # noqa: E402

ADS = [
    "https://googleads.g.doubleclick.net/pagead/id",
    "https://securepubads.g.doubleclick.net/tag/js/gpt.js",
    "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js",
    "https://www.googletagservices.com/tag/js/gpt.js",
    "https://static.doubleclick.net/instream/ad_status.js",
    "https://www.youtube.com/pagead/viewthroughconversion/1/",
    "https://www.youtube.com/api/stats/ads?ver=2",
]
NORMAL = [
    "https://www.youtube.com/favicon.ico",
    "https://i.ytimg.com/vi/dQw4w9WgXcQ/default.jpg",
]
PAGE = """<!doctype html><html><body><script>
window.results = {};
for (const url of %s) {
  fetch(url, {mode: 'no-cors', cache: 'no-store'})
    .then(() => { results[url] = 'loaded'; }, () => { results[url] = 'failed'; });
}
</script></body></html>"""


def wait(cond, seconds):
    end = time.time() + seconds
    ctx = GLib.MainContext.default()
    while not cond() and time.time() < end:
        ctx.iteration(False)
        time.sleep(0.01)


def compile_rules(path):
    store_dir = tempfile.mkdtemp(prefix="ytd-webkit-")
    store = WebKit2.UserContentFilterStore.new(store_dir)
    data = open(path, "rb").read()
    out = {}

    def saved(store, res, _data):
        try:
            out["filter"] = store.save_finish(res)
        except GLib.Error as e:
            out["error"] = e.message

    started = time.time()
    store.save("ytd-check", GLib.Bytes.new(data), None, saved, None)
    wait(lambda: out, 600)
    out["seconds"] = round(time.time() - started, 1)
    out["rules"] = len(json.loads(data))
    out["store"] = store_dir
    return out


def probe(filter_):
    manager = WebKit2.UserContentManager()
    if filter_ is not None:
        manager.add_filter(filter_)
    view = WebKit2.WebView.new_with_user_content_manager(manager)
    win = Gtk.OffscreenWindow()
    win.add(view)
    win.show_all()
    view.load_html(PAGE % json.dumps(ADS + NORMAL), "https://www.youtube.com/")
    results = {}

    modern = hasattr(view, "evaluate_javascript")  # WebKitGTK 2.40+

    def done(view, res, _data):
        try:
            if modern:
                value = view.evaluate_javascript_finish(res)
            else:
                value = view.run_javascript_finish(res).get_js_value()
            results.update(json.loads(value.to_string()))
        except GLib.Error:
            pass
        results["_done"] = True

    def ask():
        script = "JSON.stringify(window.results || {})"
        if modern:
            view.evaluate_javascript(script, -1, None, None, None, done, None)
        else:
            view.run_javascript(script, None, done, None)

    end = time.time() + 30
    while time.time() < end:
        results.clear()
        ask()
        wait(lambda: "_done" in results, 5)
        if len(results) - 1 >= len(ADS) + len(NORMAL):
            break
        wait(lambda: False, 1)
    results.pop("_done", None)
    win.destroy()
    return results


def main():
    out = compile_rules(sys.argv[1])
    print(f"WebKitGTK {WebKit2.get_major_version()}.{WebKit2.get_minor_version()}.{WebKit2.get_micro_version()}")
    print(f"{out['rules']} rules, compile {'failed' if 'error' in out else 'ok'} in {out['seconds']} s")
    if "error" in out:
        print("error:", out["error"])
        return 1
    plain, blocked = probe(None), probe(out["filter"])
    shutil.rmtree(out["store"], ignore_errors=True)
    print(f"{'URL':70} {'no rules':10} with rules")
    for url in ADS + NORMAL:
        print(f"{url:70} {plain.get(url, '?'):10} {blocked.get(url, '?')}")
    ads_blocked = sum(1 for u in ADS if plain.get(u) == "loaded" and blocked.get(u) == "failed")
    normal_ok = all(blocked.get(u) == "loaded" for u in NORMAL)
    print(f"ads blocked: {ads_blocked}/{len(ADS)}, normal URLs load: {normal_ok}")
    return 0 if ads_blocked > 0 and normal_ok else 1


if __name__ == "__main__":
    sys.exit(main())
