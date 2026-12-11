# YT Downloader (Tauri + Svelte)

The new desktop app (Windows and Linux). The old PySide6 app in `../src` stays until this one is accepted.

## Layout

    src/lib/engine/   yt-dlp arguments, progress, queue, presets, subscriptions, option schema (plain TypeScript)
    src/lib/ui/       Svelte screens and desktop integration
    src/lib/i18n/     every text of the interface (strings.ts: one row per text, one column per language)
    src-tauri/        window, tray, process runner, state files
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
2. `npm run release` on the machine with the private key (`~/.tauri/ytd.key`, or `YTD_SIGNING_KEY`).
   It builds, signs and publishes `ytd-v<version>` as the latest release. `-- --dry-run` publishes nothing.
3. Linux: build on a Linux machine, then add the files here:
   `npm run release -- --add <ytd_..._amd64.AppImage> --add <ytd_..._amd64.deb>`.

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

## Browser extension

Chrome / Edge: Extensions, Developer mode, "Load unpacked", choose `extension/`.
Firefox: `about:debugging`, "This Firefox", "Load Temporary Add-on", choose `extension/manifest.json`.
