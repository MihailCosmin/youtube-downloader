# YT Downloader (Tauri + Svelte)

The new desktop app (Windows and Linux). The old PySide6 app in `../src` stays until this one is accepted.

## Layout

    src/lib/engine/   yt-dlp arguments, progress, queue, presets, subscriptions, option schema (plain TypeScript)
    src/lib/ui/       Svelte screens and desktop integration
    src/lib/i18n/     every text of the interface (strings.ts: one row per text, one column per language)
    src-tauri/        window, tray, process runner, state files, Browse tab and its ad blocker
    extension/        browser extension: right click a link or page, "Download"
    tests/            vitest; uses the real yt-dlp from PATH and a local HTTP server

## Build

Needs Node 22, Rust, and on Linux the Tauri system packages
(`libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev patchelf unzip`).

    npm install
    npm run binaries      # yt-dlp, deno and (Windows) ffmpeg into src-tauri/binaries
    npm test
    npm run check
    npm run tauri build   # installer in src-tauri/target/release/bundle
    npm run tauri dev     # run from source

## Release

The app updates itself from the latest GitHub release: at start and once a day it reads
`latest.json` there, and installs a newer signed installer when the user says so.

1. Raise the version: `npm version <x.y.z> --no-git-tag-version` (the installer takes it from
   `package.json`), commit and push.
2. `npm run release` on the machine with the private key (`~/.tauri/ytd.key`, or `YTD_SIGNING_KEY`)
   and a `gh` login. It builds and signs the Windows installer and the Linux `.deb`, `.rpm` and
   `.AppImage`, and publishes them with `latest.json` as the latest release `ytd-v<version>`.
   `-- --dry-run` publishes nothing, `-- --no-linux` builds the Windows installer only.
3. On Windows the Linux packages are built in WSL by `scripts/build-linux.sh`, in a clean checkout
   of HEAD in each distribution's `~/ytd-build`. A package runs only on Linux with the build
   system's glibc and WebKitGTK or newer, so every Ubuntu release gets its own
   `ytd_<version>_ubuntu<release>_amd64.deb`; the first, oldest distribution also builds the `.rpm`
   and `.AppImage`, and `latest.json` points the updater at its packages. Distributions:
   `-- --wsl <name> --wsl <name> ...`, oldest first, default `Ubuntu-22.04 Ubuntu-24.04 Ubuntu`
   (26.04). Set up each once: `wsl --install -d Ubuntu-24.04 --location D:\WSL\Ubuntu-24.04 --no-launch`,
   a default user, and in it
   Rust (`curl -sSf https://sh.rustup.rs | sh -s -- -y`), Node.js 22 (on PATH or in `~/.local/node`)
   and `sudo apt-get install -y build-essential curl wget file unzip xz-utils patchelf pkg-config
   libssl-dev libxdo-dev libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev`.
   `bash scripts/build-linux.sh --check` says what is missing. On a Linux machine, `npm run release`
   builds the Linux packages only.
   Running the app in WSL can print `double free or corruption` when a page or the app closes: that is
   Mesa's D3D12 driver (WSL only) in a WebKit process that is ending, not ytd. Test with
   `GALLIUM_DRIVER=llvmpipe LIBGL_ALWAYS_SOFTWARE=1` to avoid it.

Keep a copy of `~/.tauri/ytd.key` somewhere safe and never commit it: installed apps only accept
updates signed with it. Another release marked "latest" in this repository (for the old Python app)
would hide `latest.json`; publish those with `--latest=false`.

## Use

* Language: Settings, App: the system's (default), English, Română, Deutsch, Français, Español, Italiano.
  yt-dlp's own texts (expert options, most errors) stay English.
* Paste or drop a link: a video shows its formats, a playlist or channel shows a selectable list.
* Command line, into the running app: `ytd <url>... [-p <preset id or name>]`
* Links: `ytdl://download?url=<encoded url>&preset=<id>`
* Hotkey (default Ctrl+Shift+Y): download the link in the clipboard.
* Preset ids: `video-best`, `video-1080-mp4`, `video-720-mp4`, `audio-mp3-320`, `audio-m4a`, `audio-flac`, `archive`.

## Browse tab

YouTube inside the app (a second webview over the tab, `src-tauri/src/browse.rs`). The bar above it
shows what the page holds: Download now (top of the queue), Add to queue, Grab playlist (opens the
playlist in the Download tab as a selectable list). A YouTube login stays in the app's webview profile.

Ads are blocked with adblock-rust, the engine inside Brave (`src-tauri/src/adblock.rs`):

* Lists: uBlock Origin filters (with the yearly lists, unbreak, quick fixes, privacy), EasyList,
  EasyPrivacy, Brave Unbreak and Brave Specific. Downloaded at start when older than a day and then once a
  day; the compiled engine is kept in `<app data>/adblock/` so a start needs no network. Settings, Browse:
  on/off and "Update lists now".
* Requests: on Windows every request of the webview goes through WebView2's WebResourceRequested
  (`netfilter_win.rs`). WebKitGTK has no such hook: on Linux the network rules become WebKit content
  rules (`netfilter_linux.rs`).
* YouTube's video ads are not blockable by URL: uBlock Origin's scriptlets (json-prune, set-constant, ...)
  run in every frame before the page's scripts, with the hiding rules of the YouTube hosts.
* Cosmetic filters run in the page through `src-tauri/adblock/cosmetic.js`: the hosts' hiding CSS,
  procedural filters (`:has-text`, `:upward`, `:xpath`, `:matches-css`, `:remove()`, `:remove-attr()` ...)
  and generic hiding: the page sends the class names and ids it shows to the app (WebView2 web messages,
  a WebKit script message handler on Linux), which answers with EasyList's and uBO's generic rules for them.
  Tested by `tests/cosmetic.test.ts` (jsdom) and the Rust unit tests.
* The scriptlets come from `src-tauri/adblock/ubo-resources.json` (uBlock Origin, GPL-3.0), built by
  `npm run adblock-resources` from uBO's latest release. The app ships it and also reads the newest copy
  from this repository's `main` each day: run the script and commit the file when uBO publishes new
  scriptlets. Brave's own resources are downloaded from brave/adblock-resources.

## Browser extension

Chrome / Edge: Extensions, Developer mode, "Load unpacked", choose `extension/`.
Firefox: `about:debugging`, "This Firefox", "Load Temporary Add-on", choose `extension/manifest.json`.
