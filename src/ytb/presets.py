"""Download presets.

Each preset is a dict of yt-dlp options. Applying a preset first removes every key any
preset can set (so switching presets never leaves old values behind), then sets its own.
Options changed by hand in the Expert tab are applied after the preset and win.
"""

_VIDEO_MP4 = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"


def _mp4(height=None):
    if height is None:
        return {"format": _VIDEO_MP4, "merge_output_format": "mp4"}
    h = f"[height<={height}]"
    return {
        "format": f"bv*[ext=mp4]{h}+ba[ext=m4a]/b[ext=mp4]{h}/bv*{h}+ba/b{h}",
        "merge_output_format": "mp4",
    }


def _container(fmt, height=None):
    h = f"[height<={height}]" if height else ""
    return {"format": f"bv*{h}+ba/b{h}", "merge_output_format": fmt}


def _audio(codec, quality=None):
    opts = {"format": "bestaudio/best", "extractaudio": "True", "audioformat": codec}
    if quality is not None:
        opts["audioquality"] = quality
    return opts


# yt-dlp --audio-quality: 0 (best VBR) .. 10 (worst), or a bitrate such as "192K"
PRESETS = {
    "Video": {
        "Best quality (MP4)": _mp4(),
        "4K / 2160p (MP4)": _mp4(2160),
        "1440p (MP4)": _mp4(1440),
        "1080p (MP4)": _mp4(1080),
        "720p (MP4)": _mp4(720),
        "480p (MP4)": _mp4(480),
        "360p (MP4)": _mp4(360),
        "Best quality (MKV)": _container("mkv"),
        "1080p (MKV)": _container("mkv", 1080),
        "Best quality (WebM)": _container("webm"),
        "1080p (WebM)": _container("webm", 1080),
        "720p (WebM)": _container("webm", 720),
        "Smallest file (MP4, 360p)": {"format": "worst[ext=mp4]/worst", "merge_output_format": "mp4"},
    },
    "Audio": {
        "MP3 - best (VBR)": _audio("mp3", "0"),
        "MP3 - 320 kbps": _audio("mp3", "320K"),
        "MP3 - 256 kbps": _audio("mp3", "256K"),
        "MP3 - 192 kbps": _audio("mp3", "192K"),
        "MP3 - 128 kbps": _audio("mp3", "128K"),
        "M4A (AAC)": _audio("m4a", "0"),
        "AAC": _audio("aac", "0"),
        "Opus": _audio("opus", "0"),
        "Vorbis (OGG)": _audio("vorbis", "0"),
        "FLAC (lossless)": _audio("flac"),
        "WAV (lossless)": _audio("wav"),
        "Original audio (no conversion)": {"format": "bestaudio/best"},
    },
}

DEFAULT_VIDEO = "Video: Best quality (MP4)"
DEFAULT_AUDIO = "Audio: MP3 - best (VBR)"
DEFAULT_PRESET = DEFAULT_VIDEO

# preset id ("Video: 1080p (MP4)") -> options
FLAT = {f"{group}: {name}": opts for group, items in PRESETS.items() for name, opts in items.items()}

# every key any preset can set
PRESET_KEYS = sorted({key for opts in FLAT.values() for key in opts})


def preset_type(preset_id: str) -> str:
    return "Audio" if preset_id.startswith("Audio") else "Video"
