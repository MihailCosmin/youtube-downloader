"""What the browser shows, for the action bar of the downloads panel (docs/ui-redesign.md,
'Target layout'), and the URLs found in pasted text. No Qt here: tested in
tests/test_downloads_page.py."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from downloads.queue import clean_page_title, video_key

# Page kinds
BLANK = "blank"  # nothing loaded yet
OTHER = "other"  # home, feed, channel, search: nothing to download
VIDEO = "video"
PLAYLIST = "playlist"
VIDEO_IN_PLAYLIST = "video_playlist"

YOUTUBE_HOSTS = ("youtube.com", "music.youtube.com", "youtube-nocookie.com", "youtu.be")


@dataclass(frozen=True)
class PageInfo:
    """The page of the browser: kind, cleaned title and what can be downloaded from it.

    video_url is the canonical watch URL of the video (no list, index or time); playlist_url
    the URL yt-dlp reads the playlist from (the page URL, since Mix playlists need the video)."""
    kind: str
    title: str = ""
    url: str = ""
    video_url: str = ""
    playlist_url: str = ""
    playlist_id: str = ""

    @property
    def has_video(self) -> bool:
        return bool(self.video_url)

    @property
    def has_playlist(self) -> bool:
        return bool(self.playlist_url)


def _host(parsed) -> str:
    host = (parsed.hostname or "").lower()
    for prefix in ("www.", "m."):
        if host.startswith(prefix):
            host = host[len(prefix):]
    return host


def is_youtube_url(url: str) -> bool:
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and _host(parsed) in YOUTUBE_HOSTS


def classify_page(url: str, title: str = "") -> PageInfo:
    """PageInfo of a browser URL and its page title ('(3) Song - YouTube')."""
    url = (url or "").strip()
    title = clean_page_title(title)
    if not url or url == "about:blank":
        return PageInfo(BLANK, "", url)
    if not is_youtube_url(url):
        return PageInfo(OTHER, title, url)
    parsed = urlparse(url)
    key = video_key(url)
    video_url = f"https://www.youtube.com/watch?v={key[3:]}" if key.startswith("yt:") else ""
    playlist_id = (parse_qs(parsed.query).get("list") or [""])[0].strip()
    playlist_url = url if playlist_id else ""
    if video_url and playlist_id:
        kind = VIDEO_IN_PLAYLIST
    elif video_url:
        kind = VIDEO
    elif playlist_id:
        kind = PLAYLIST
    else:
        kind = OTHER
    return PageInfo(kind, title, url, video_url, playlist_url, playlist_id)


_URL = re.compile(r"https?://[^\s<>\"']+")


def urls_from_text(text: str) -> list[str]:
    """The YouTube URLs in pasted text, in order, without duplicates (same video = same URL)."""
    seen = set()
    urls = []
    for match in _URL.findall(text or ""):
        url = match.rstrip(".,;)]}>")
        if not is_youtube_url(url):
            continue
        key = video_key(url)
        if key in seen:
            continue
        seen.add(key)
        urls.append(url)
    return urls
