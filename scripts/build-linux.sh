#!/usr/bin/env bash
# Builds the Linux packages (.deb, .rpm, .AppImage) with their updater signatures, in a clean
# checkout of one commit, and copies them to an output folder. release.mjs runs it in WSL on
# Windows; it also runs on any Ubuntu/Debian machine.
#
#   build-linux.sh --check                              are the tools and libraries there?
#   build-linux.sh <repo> <commit> <out dir> <key file> [bundles]
#
# [bundles] defaults to deb,rpm,appimage. The .deb is named for the system it was built on
# (Youtube-Downloader_<version>_ubuntu22.04_amd64.deb): it needs that system's glibc and WebKitGTK or newer.
#
# <repo> is a git repository to fetch <commit> from (the Windows checkout under /mnt/c works).
# The build happens in ~/youtube-downloader-build, never in the Windows checkout: its src-tauri/binaries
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

[ $# -ge 4 ] || { echo "usage: $0 <repo> <commit> <out dir> <key file> [bundles]" >&2; exit 2; }
repo=$1 commit=$2 out=$3 key=$4 bundles=${5:-deb,rpm,appimage}
distro=$(. /etc/os-release && echo "$ID$VERSION_ID")
check

src="$HOME/youtube-downloader-build"
[ -d "$src/.git" ] || git init -q "$src"
git -C "$src" fetch -q "$repo" "$commit"
git -C "$src" checkout -q --force --detach FETCH_HEAD
git -C "$src" clean -q -fdx -e node_modules -e src-tauri/target -e src-tauri/binaries
cd "$src"
version=$(node -p "require('./package.json').version")
echo "Linux build: Youtube Downloader $version at $(git rev-parse --short HEAD) on $distro ($bundles)"

npm ci --no-audit --no-fund
npm run binaries

export TAURI_SIGNING_PRIVATE_KEY
TAURI_SIGNING_PRIVATE_KEY=$(cat "$key")
export TAURI_SIGNING_PRIVATE_KEY_PASSWORD="${TAURI_SIGNING_PRIVATE_KEY_PASSWORD:-}"
bundle=src-tauri/target/release/bundle
rm -rf "$bundle"
node node_modules/@tauri-apps/cli/tauri.js build --bundles "$bundles" \
  --config '{"bundle":{"createUpdaterArtifacts":true}}'

mkdir -p "$out"
n=0
for f in "$bundle"/deb/*"$version"*.deb "$bundle"/rpm/*"$version"*.rpm "$bundle"/appimage/*"$version"*.AppImage; do
  [ -f "$f" ] || continue
  [ -f "$f.sig" ] || { echo "no signature for $f" >&2; exit 1; }
  # no spaces: GitHub would turn them into dots and break the URLs in latest.json
  name=$(basename "$f")
  name=${name// /-}
  case $name in *.deb) name="${name/_${version}_/_${version}_${distro}_}" ;; esac
  cp "$f" "$out/$name"
  cp "$f.sig" "$out/$name.sig"
  echo "Linux build: $name"
  n=$((n + 1))
done
expected=$(echo "$bundles" | tr , '\n' | wc -l)
[ "$n" -eq "$expected" ] || { echo "Linux build: expected $expected packages, got $n" >&2; exit 1; }
