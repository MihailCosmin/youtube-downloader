#!/usr/bin/env bash
# Builds the Linux packages (.deb, .rpm, .AppImage) with their updater signatures, in a clean
# checkout of one commit, and copies them to an output folder. release.mjs runs it in WSL on
# Windows; it also runs on any Ubuntu/Debian machine.
#
#   build-linux.sh --check                              are the tools and libraries there?
#   build-linux.sh <repo> <commit> <out dir> <key file>
#
# <repo> is a git repository to fetch <commit> from (the Windows checkout under /mnt/c works).
# The build happens in ~/ytd-build, never in the Windows checkout: its src-tauri/binaries
# holds the Windows yt-dlp and deno. TAURI_SIGNING_PRIVATE_KEY_PASSWORD is used when set.
set -euo pipefail

export PATH="$HOME/.cargo/bin:$HOME/.local/node/bin:$PATH"
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-6}"
# linuxdeploy is an AppImage itself; WSL has no FUSE
export APPIMAGE_EXTRACT_AND_RUN=1

PACKAGES="build-essential curl wget file unzip xz-utils patchelf pkg-config libssl-dev libxdo-dev \
libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev"

check() {
  local missing=()
  command -v cargo >/dev/null || missing+=("Rust: curl -sSf https://sh.rustup.rs | sh -s -- -y")
  command -v node >/dev/null || missing+=("Node.js 22 in ~/.local/node or on PATH")
  for p in $PACKAGES; do
    dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "ok installed" || missing+=("apt package $p")
  done
  if [ ${#missing[@]} -gt 0 ]; then
    echo "Linux build: missing:" >&2
    printf '  - %s\n' "${missing[@]}" >&2
    echo "Install the packages with:" >&2
    echo "  sudo apt-get update && sudo apt-get install -y $PACKAGES" >&2
    return 3
  fi
}

if [ "${1:-}" = "--check" ]; then
  check
  echo "Linux build: ready"
  exit 0
fi

[ $# -eq 4 ] || { echo "usage: $0 <repo> <commit> <out dir> <key file>" >&2; exit 2; }
repo=$1 commit=$2 out=$3 key=$4
check

src="$HOME/ytd-build"
[ -d "$src/.git" ] || git init -q "$src"
git -C "$src" fetch -q "$repo" "$commit"
git -C "$src" checkout -q --force --detach FETCH_HEAD
git -C "$src" clean -q -fdx -e ytd/node_modules -e ytd/src-tauri/target -e ytd/src-tauri/binaries
cd "$src/ytd"
version=$(node -p "require('./package.json').version")
echo "Linux build: ytd $version at $(git rev-parse --short HEAD)"

npm ci --no-audit --no-fund
npm run binaries

export TAURI_SIGNING_PRIVATE_KEY
TAURI_SIGNING_PRIVATE_KEY=$(cat "$key")
export TAURI_SIGNING_PRIVATE_KEY_PASSWORD="${TAURI_SIGNING_PRIVATE_KEY_PASSWORD:-}"
bundle=src-tauri/target/release/bundle
rm -rf "$bundle"
node node_modules/@tauri-apps/cli/tauri.js build --bundles deb,rpm,appimage \
  --config '{"bundle":{"createUpdaterArtifacts":true}}'

mkdir -p "$out"
n=0
for f in "$bundle"/deb/*"$version"*.deb "$bundle"/rpm/*"$version"*.rpm "$bundle"/appimage/*"$version"*.AppImage; do
  [ -f "$f" ] || continue
  [ -f "$f.sig" ] || { echo "no signature for $f" >&2; exit 1; }
  cp "$f" "$f.sig" "$out/"
  echo "Linux build: $(basename "$f")"
  n=$((n + 1))
done
[ "$n" -eq 3 ] || { echo "Linux build: expected 3 packages, got $n" >&2; exit 1; }
