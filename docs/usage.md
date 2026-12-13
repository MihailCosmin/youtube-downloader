# Using the app

## Links

* Paste or drop a link: a video shows its formats, a playlist or channel shows a selectable list.
* Hotkey (default Ctrl+Shift+Y): download the link in the clipboard.
* Command line, into the running app: `"Youtube Downloader.exe" <url>... [-p <preset>]` on Windows,
  `youtube-downloader <url>... [-p <preset>]` on Linux.
* Links: `ytdl://download?url=<encoded url>&preset=<id>`
* Preset ids: `video-best`, `video-1080-mp4`, `video-720-mp4`, `audio-mp3-320`, `audio-m4a`, `audio-flac`, `archive`.

## Language and theme

Settings, App. The language follows the system unless you pick one. yt-dlp's own texts (expert
options, most errors) stay English.

## Browse tab

YouTube inside the app. The bar above it shows what the page holds: Download now (top of the queue),
Add to queue, Grab playlist (opens the playlist in the Download tab as a selectable list). A YouTube
login stays in the app's webview profile.

Ads are blocked with adblock-rust, the engine inside Brave, using the uBlock Origin, EasyList,
EasyPrivacy and Brave lists. The lists update once a day. Settings, Browse: on/off and
"Update lists now".

## Browser extension

Right click a link or a page, "Download". Get the [`extension/`](../extension) folder, then:

* Chrome / Edge: Extensions, Developer mode, "Load unpacked", choose `extension/`.
* Firefox: `about:debugging`, "This Firefox", "Load Temporary Add-on", choose `extension/manifest.json`.
