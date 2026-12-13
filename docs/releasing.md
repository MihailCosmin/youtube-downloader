# Releasing

The app updates itself from the latest GitHub release: at start and once a day it reads
`latest.json` there, and installs a newer signed installer when the user says so.

## Publish a version

1. Raise the version: `npm version <x.y.z> --no-git-tag-version`, set the same one in
   `src-tauri/Cargo.toml`, and add a `## <x.y.z> (date)` section to `CHANGELOG.md`.
   Commit and push.
2. Run `release.bat` (or `npm run release`) on the machine that holds the private key
   (`~/.tauri/ytd.key`, or `YTD_SIGNING_KEY`) and a `gh` login.

It builds and signs the Windows installer and the Linux `.deb`, `.rpm` and `.AppImage`, and publishes
them with `latest.json` as the release `v<version>`, with the changelog section and a download table
as its notes.

| Option | Effect |
|---|---|
| `--dry-run` | build everything, publish nothing |
| `--no-linux` | Windows installer only |
| `--wsl <name>` (repeat) | WSL distributions for the Linux builds, oldest first |
| `--add <file>` | also ship a package built elsewhere (signed here) |
| `--notes "..."` | release notes instead of the changelog section |

With npm put `--` before the options: `npm run release -- --dry-run`.

Keep a copy of `~/.tauri/ytd.key` somewhere safe and never commit it: installed apps only accept
updates signed with it. Another release marked "latest" in this repository would hide `latest.json`.

## Linux packages from Windows

`scripts/build-linux.sh` builds them in WSL, from a clean checkout of HEAD in each distribution's
`~/youtube-downloader-build`. A package runs only on Linux with the build system's glibc and
WebKitGTK or newer, so every Ubuntu release gets its own `.deb`; the first, oldest distribution also
builds the `.rpm` and `.AppImage`, and `latest.json` points the updater at its packages. Default
distributions: `Ubuntu-22.04`, `Ubuntu-24.04`, `Ubuntu` (26.04).

Set up each once: `wsl --install -d Ubuntu-24.04 --no-launch`, a default user, and in it Rust
(`curl -sSf https://sh.rustup.rs | sh -s -- -y`), Node.js 22 (on PATH or in `~/.local/node`) and

    sudo apt-get install -y build-essential curl wget file unzip xz-utils patchelf pkg-config \
      libssl-dev libxdo-dev libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev

`bash scripts/build-linux.sh --check` says what is missing. On a Linux machine, `npm run release`
builds the Linux packages only.

Running the app in WSL can print `double free or corruption` when a page or the app closes: that is
Mesa's D3D12 driver (WSL only) in a WebKit process that is ending, not the app. Test with
`GALLIUM_DRIVER=llvmpipe LIBGL_ALWAYS_SOFTWARE=1` to avoid it.
