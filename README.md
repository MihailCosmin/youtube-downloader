<div align="center">

<img src="src-tauri/icons/128x128.png" width="96" height="96" alt="">

# Youtube Downloader

**A desktop app for downloading video and audio with [yt-dlp](https://github.com/yt-dlp/yt-dlp), for Windows and Linux.**

[![Latest release](https://img.shields.io/github/v/release/MihailCosmin/youtube-downloader?label=release)](https://github.com/MihailCosmin/youtube-downloader/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/MihailCosmin/youtube-downloader/total)](https://github.com/MihailCosmin/youtube-downloader/releases)
[![License: GPL v3](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)
![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-lightgrey)
![Built with Tauri](https://img.shields.io/badge/built%20with-Tauri%202%20%2B%20Svelte%205-24C8DB)

[Download](#install) · [Features](#features) · [Screenshots](#screenshots) · [Build from source](#build-from-source) · [Changelog](CHANGELOG.md)

<img src="docs/screenshots/queue.png" alt="The download queue with progress per item" width="850">

</div>

## Features

* **Videos, playlists and channels.** Paste or drop one link or many. A video lists its formats; a playlist or channel becomes a list you pick from.
* **Presets.** Best video, 1080p / 720p MP4, MP3 320k, M4A and FLAC with cover and tags, full archive. Make your own.
* **A real queue.** Parallel downloads with speed, time left and stage per item; pause, resume, retry, reorder. It survives a restart.
* **Subtitles, chapters, metadata, SponsorBlock**, and every other yt-dlp option in the Expert tab.
* **Subscriptions** to channels and playlists, plus a history of what you downloaded.
* **Built-in YouTube browser** with ad blocking (Brave's [adblock-rust](https://github.com/brave/adblock-rust) engine): watch, then download from the bar above the page.
* **Desktop integration.** Tray icon, global hotkey for the copied link, `ytdl://` links, command line, and a [browser extension](docs/usage.md#browser-extension) for Chrome, Edge and Firefox.
* **Stays current.** The app updates itself with signed releases; yt-dlp updates with one click.
* **Six languages:** English, Română, Deutsch, Français, Español, Italiano. Dark and light theme.

No account, no telemetry. Free and open source.

## Install

Take the file for your system from the [latest release](https://github.com/MihailCosmin/youtube-downloader/releases/latest):

| System | File |
|---|---|
| Windows 10 / 11 (x64) | `Youtube-Downloader_<version>_x64-setup.exe` |
| Ubuntu 22.04, 24.04, 26.04, Debian | `Youtube-Downloader_<version>_ubuntu<release>_amd64.deb` |
| Fedora, openSUSE | `Youtube-Downloader-<version>-1.x86_64.rpm` |
| Any Linux, portable | `Youtube-Downloader_<version>_amd64.AppImage` |

The Windows installer needs no administrator rights and includes yt-dlp, ffmpeg and deno. The Linux packages include yt-dlp and deno; the `.deb` and `.rpm` install ffmpeg from your distribution, the AppImage needs it installed.

Windows SmartScreen may warn because the installer has no code-signing certificate: choose **More info**, then **Run anyway**.

## Screenshots

| Download | Browse |
|---|---|
| ![A video link with its formats and options](docs/screenshots/download.png) | ![The built-in YouTube browser with the download bar](docs/screenshots/browse.png) |
| **Settings** | **Light theme** |
| ![The settings page](docs/screenshots/settings.png) | ![The queue in the light theme](docs/screenshots/light.png) |

The videos shown are [Blender open movies](https://studio.blender.org/films/) (CC BY).

## Build from source

Needs [Node.js 22](https://nodejs.org) and [Rust](https://rustup.rs); on Linux also the Tauri system packages (`libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev patchelf unzip`).

```sh
npm install
npm run binaries      # fetches yt-dlp, deno and (Windows) ffmpeg
npm run tauri dev     # run from source
npm run tauri build   # installer in src-tauri/target/release/bundle
```

On Windows `build_installer.bat` does all of this.

## Documentation

* [Using the app](docs/usage.md): links, command line, Browse tab, browser extension
* [Contributing](CONTRIBUTING.md): project layout and tests
* [Releasing](docs/releasing.md): building and publishing the installers

## Legal

Download only what you have the right to download, and follow the terms of the sites you use. This project is not affiliated with YouTube or Google.

Licensed under the [GPL-3.0](LICENSE). Bundled or used: [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense), [FFmpeg](https://ffmpeg.org) (GPL), [deno](https://deno.com) (MIT), [adblock-rust](https://github.com/brave/adblock-rust) (MPL-2.0), [uBlock Origin](https://github.com/gorhill/uBlock) scriptlets (GPL-3.0).
