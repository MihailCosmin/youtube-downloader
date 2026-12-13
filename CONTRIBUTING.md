# Contributing

Bug reports and pull requests are welcome. For a bug, say which system and app version you use,
the link that fails (if you can share it) and the job's log (Queue, Log).

## Layout

| Path | Content |
|---|---|
| `src/lib/engine/` | yt-dlp arguments, progress, queue, presets, subscriptions, option schema (plain TypeScript) |
| `src/lib/ui/` | Svelte screens and desktop integration |
| `src/lib/i18n/` | every text of the interface (`strings.ts`: one row per text, one column per language) |
| `src-tauri/` | window, tray, process runner, state files, Browse tab and its ad blocker (Rust) |
| `extension/` | browser extension |
| `scripts/` | tool download, Linux build, release |
| `tests/` | vitest; uses the real yt-dlp from PATH and a local HTTP server |

## Checks

    npm test
    npm run check
    cargo test --manifest-path src-tauri/Cargo.toml

## Ad blocker

* Requests: on Windows every request of the webview goes through WebView2's WebResourceRequested
  (`netfilter_win.rs`). WebKitGTK has no such hook: on Linux the network rules become WebKit content
  rules (`netfilter_linux.rs`).
* YouTube's video ads are not blockable by URL: uBlock Origin's scriptlets (json-prune, set-constant, ...)
  run in every frame before the page's scripts, with the hiding rules of the YouTube hosts.
* Cosmetic filters run in the page through `src-tauri/adblock/cosmetic.js`: the hosts' hiding CSS,
  procedural filters (`:has-text`, `:upward`, `:xpath`, `:matches-css`, `:remove()`, `:remove-attr()` ...)
  and generic hiding: the page sends the class names and ids it shows to the app, which answers with
  EasyList's and uBO's generic rules for them.
* The scriptlets come from `src-tauri/adblock/ubo-resources.json` (uBlock Origin, GPL-3.0), built by
  `npm run adblock-resources` from uBO's latest release. The app ships it and also reads the newest copy
  from this repository's `main` each day: run the script and commit the file when uBO publishes new
  scriptlets.
