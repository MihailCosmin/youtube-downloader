"""Progress model of one download (docs/ui-redesign.md, 'Progress model').

yt-dlp reports progress per stream: a video+audio download runs 0-100 % twice, and
merging or audio conversion is not reported by the progress hook at all.
ProgressTracker turns the progress-hook and postprocessor-hook dicts of one item into
one item state: a combined percent over all streams, the stage, bytes, speed and ETA.

No Qt and no I/O in this module: it is tested with recorded hook dicts
(tests/test_progress.py), and the Qt side only displays the result.
"""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, fields

# Item statuses
WAITING = "waiting"
DOWNLOADING = "downloading"
PROCESSING = "processing"
PAUSED = "paused"
DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"
STATUSES = (WAITING, DOWNLOADING, PROCESSING, PAUSED, DONE, FAILED, CANCELLED)

# Key of the before_dl postprocessor that hands the stream plan to the tracker
# (ytb/youtube.py, ProgressPlanPP); its own hook calls are not a stage.
PLAN_PP_KEY = "ProgressPlan"

# Postprocessor key (PostProcessor.pp_key()) -> stage shown to the user
PP_STAGES = {
    "Merger": "merging",
    "VideoConvertor": "converting",
    "VideoRemuxer": "remuxing",
    "Metadata": "writing metadata",
    "EmbedThumbnail": "embedding thumbnail",
    "EmbedSubtitle": "embedding subtitles",
    "SubtitlesConvertor": "converting subtitles",
    "ThumbnailsConvertor": "converting thumbnail",
    "SplitChapters": "splitting chapters",
    "ModifyChapters": "cutting chapters",
    "SponsorBlock": "reading SponsorBlock",
    "MoveFiles": "moving files",
    "Exec": "running command",
}


@dataclass
class DownloadItem:
    """One entry of the download queue.

    total_bytes, speed, eta and percent are None while unknown; percent None means the
    bar is indeterminate. While status is 'processing' the bar is indeterminate and the
    stage names the postprocessor ('merging', 'converting to mp3').
    """
    id: str
    url: str
    title: str = ""
    thumbnail: str = ""
    status: str = WAITING
    stage: str = ""
    stream_index: int = 0
    stream_count: int = 0
    downloaded_bytes: int = 0
    total_bytes: int | None = None
    speed: float | None = None
    eta: int | None = None
    percent: float | None = None
    filepath: str = ""
    error: str = ""

    def apply(self, state: dict) -> None:
        """Take the fields of a tracker state (id and url never change)."""
        for key, value in state.items():
            if key in _ITEM_FIELDS and key not in ("id", "url"):
                setattr(self, key, value)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DownloadItem":
        return cls(**{k: v for k, v in data.items() if k in _ITEM_FIELDS})


_ITEM_FIELDS = {f.name for f in fields(DownloadItem)}


@dataclass
class Stream:
    """One requested format of an item."""
    format_id: str
    kind: str  # 'video' or 'audio'
    size: int | None  # filesize or filesize_approx; None = unknown


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def _format_size(fmt: dict) -> int | None:
    for key in ("filesize", "filesize_approx"):
        value = _number(fmt.get(key))
        if value and value > 0:
            return int(value)
    return None


def _format_kind(fmt: dict) -> str:
    return "audio" if fmt.get("vcodec") == "none" else "video"


def stream_plan(info: dict) -> list[Stream]:
    """The streams yt-dlp will download for an info dict, in download order."""
    formats = info.get("requested_formats") or [info]
    return [Stream(str(f.get("format_id") or ""), _format_kind(f), _format_size(f)) for f in formats]


def stream_weights(plan: list[Stream]) -> list[float]:
    """Share of each stream in the item's 0-100 %: by size, equal when no size is known.
    A stream without a size gets the mean size of the others."""
    if not plan:
        return []
    known = [s.size for s in plan if s.size]
    if not known:
        return [1.0 / len(plan)] * len(plan)
    mean = sum(known) / len(known)
    sizes = [s.size or mean for s in plan]
    total = sum(sizes)
    return [size / total for size in sizes]


def stream_fraction(hook: dict) -> float | None:
    """Done fraction (0-1) of the stream a progress-hook dict is about, None if unknown.
    Order: exact byte total, fragment count (HLS/DASH), estimated byte total."""
    downloaded = _number(hook.get("downloaded_bytes"))
    total = _number(hook.get("total_bytes"))
    if total and downloaded is not None:
        return _clamp(downloaded / total)
    index = _number(hook.get("fragment_index"))
    count = _number(hook.get("fragment_count"))
    if count and index is not None:
        return _clamp(index / count)
    estimate = _number(hook.get("total_bytes_estimate"))
    if estimate and downloaded is not None:
        return _clamp(downloaded / estimate)
    return None


def _camel_words(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name).lower()


def stage_for_postprocessor(key: str, audio_codec: str | None = None) -> str:
    if key == "ExtractAudio":
        return f"converting to {audio_codec}" if audio_codec and audio_codec != "best" else "extracting audio"
    if key.startswith("Fixup"):
        return "fixing up"
    return PP_STAGES.get(key) or _camel_words(key or "processing")


_ANSI = re.compile(r"\x1b\[[0-9;]*m")


def short_error(error) -> str:
    """First line of an error without colour codes and the 'ERROR: ' prefix, at most 200 characters."""
    text = _ANSI.sub("", str(error)).strip()
    text = text.splitlines()[0] if text else type(error).__name__
    if text.startswith("ERROR: "):
        text = text[len("ERROR: "):]
    return text if len(text) <= 200 else text[:199] + "…"


class ProgressTracker:
    """Item state of one download, fed with the hook dicts of yt-dlp.

    set_plan(info) gives the requested formats before the download starts (the before_dl
    postprocessor in ytb/youtube.py); without it the plan is taken from the first hook and
    grows when an unknown stream shows up. update(hook) takes a progress-hook or
    postprocessor-hook dict; start, finish, fail and cancel mark the ends. Each returns a
    copy of the state, a dict with the DownloadItem progress fields.
    """

    def __init__(self, audio_codec: str | None = None):
        self.audio_codec = audio_codec
        self.plan: list[Stream] = []
        self.weights: list[float] = []
        self._done_bytes: dict[int, int] = {}  # plan index -> bytes of a finished stream
        self._last = (None, None)  # (stream index, percent) for keeping the bar from going back
        self.state = {
            "status": WAITING, "stage": "", "stream_index": 0, "stream_count": 0,
            "downloaded_bytes": 0, "total_bytes": None, "speed": None, "eta": None,
            "percent": None, "filepath": "", "error": "",
        }

    # -- plan --------------------------------------------------------------------------
    def set_plan(self, info: dict) -> None:
        self.plan = stream_plan(info)
        self.weights = stream_weights(self.plan)
        self._done_bytes = {}
        self._last = (None, None)

    def _locate(self, hook: dict) -> int | None:
        """Plan index of the stream a hook is about; None when one download covers every
        stream (ffmpeg downloading and merging at once)."""
        info = hook.get("info_dict") or {}
        if not self.plan:
            self.set_plan(info)
        format_id = str(info.get("format_id") or "")
        ids = [s.format_id for s in self.plan]
        if format_id in ids:
            return ids.index(format_id)
        if "+" in format_id or info.get("requested_formats"):
            return None
        if not format_id:
            return self._last[0] or 0
        # A stream the plan does not know (no before_dl plan): it comes after the others
        self.plan.append(Stream(format_id, _format_kind(info), _format_size(info)))
        self.weights = stream_weights(self.plan)
        return len(self.plan) - 1

    # -- hooks -------------------------------------------------------------------------
    def update(self, hook: dict) -> dict:
        if "postprocessor" in hook:
            return self._postprocessor(hook)
        return self._download(hook)

    def _download(self, hook: dict) -> dict:
        status = hook.get("status")
        if status not in ("downloading", "finished"):
            return dict(self.state)  # 'error': the exception that follows ends the item
        index = self._locate(hook)
        fraction = 1.0 if status == "finished" else stream_fraction(hook)
        downloaded = int(_number(hook.get("downloaded_bytes")) or 0)
        stream_total = _number(hook.get("total_bytes")) or _number(hook.get("total_bytes_estimate"))
        stream_total = int(stream_total) if stream_total else None
        if status == "finished" and not downloaded:
            downloaded = stream_total or 0  # file was already on disk
        speed = _number(hook.get("speed"))
        eta = _number(hook.get("eta"))

        if index is None:
            count, number, stage = 1, 1, "downloading"
            percent = None if fraction is None else fraction * 100
            all_downloaded, all_total = downloaded, stream_total
            later_bytes = 0
        else:
            count, number = len(self.plan), index + 1
            stage = "downloading" if count == 1 else f"{self.plan[index].kind} {number}/{count}"
            for earlier in range(index):  # streams before this one are finished (or were on disk)
                self._done_bytes.setdefault(earlier, self.plan[earlier].size or 0)
            if status == "finished":
                self._done_bytes[index] = downloaded
            base = sum(self.weights[:index])
            percent = None if fraction is None else (base + self.weights[index] * fraction) * 100
            all_downloaded = sum(self._done_bytes[j] for j in range(index)) + downloaded
            sizes = [self._done_bytes[j] for j in range(index)]
            sizes.append(stream_total or self.plan[index].size)
            sizes.extend(s.size for s in self.plan[index + 1:])
            all_total = None if any(s is None for s in sizes) else int(sum(sizes))
            later = [s.size for s in self.plan[index + 1:]]
            later_bytes = sum(later) if all(later) else None

        if percent is not None:
            percent = round(min(percent, 100.0), 1)
            last_index, last_percent = self._last
            if last_index == index and last_percent is not None and percent < last_percent:
                percent = last_percent  # estimates jitter; the bar never goes back within a stream
            self._last = (index, percent)
        if eta is not None and speed and later_bytes:
            eta += later_bytes / speed
        if status == "finished":
            speed, eta = None, None

        self.state.update(
            status=DOWNLOADING, stage=stage, stream_index=number, stream_count=count,
            downloaded_bytes=all_downloaded, total_bytes=all_total, speed=speed,
            eta=None if eta is None else int(round(eta)), percent=percent,
        )
        if status == "finished" and hook.get("filename") and count == 1:
            self.state["filepath"] = hook["filename"]
        return dict(self.state)

    def _postprocessor(self, hook: dict) -> dict:
        key = hook.get("postprocessor") or ""
        if key == PLAN_PP_KEY or hook.get("status") != "started":
            return dict(self.state)
        if self.state["status"] == DOWNLOADING:
            self.state["percent"] = 100.0  # every stream is down; what follows is postprocessing
        self.state.update(status=PROCESSING, stage=stage_for_postprocessor(key, self.audio_codec),
                          speed=None, eta=None)
        return dict(self.state)

    # -- ends --------------------------------------------------------------------------
    def start(self) -> dict:
        self.state.update(status=DOWNLOADING, stage="starting", percent=None, error="")
        return dict(self.state)

    def finish(self, filepath: str | None = None, size: int | None = None) -> dict:
        self.state.update(status=DONE, stage="", percent=100.0, speed=None, eta=None)
        if filepath:
            self.state["filepath"] = filepath
        if size:
            self.state.update(downloaded_bytes=size, total_bytes=size)
        elif self.state["total_bytes"] is None and self.state["downloaded_bytes"]:
            self.state["total_bytes"] = self.state["downloaded_bytes"]
        return dict(self.state)

    def fail(self, error) -> dict:
        self.state.update(status=FAILED, error=short_error(error), speed=None, eta=None)
        return dict(self.state)

    def cancel(self) -> dict:
        self.state.update(status=CANCELLED, speed=None, eta=None)
        return dict(self.state)


class ProgressThrottle:
    """Lets through at most one state per interval and item, and always a state whose
    status or stage changed (or one sent with force=True)."""

    def __init__(self, interval: float = 0.1, clock=time.monotonic):
        self.interval = interval
        self.clock = clock
        self._last: dict[str, tuple[float, tuple]] = {}

    def allow(self, item_id: str, state: dict, force: bool = False) -> bool:
        now = self.clock()
        key = (state.get("status"), state.get("stage"))
        previous = self._last.get(item_id)
        if force or previous is None or previous[1] != key or now - previous[0] >= self.interval:
            self._last[item_id] = (now, key)
            return True
        return False

    def forget(self, item_id: str) -> None:
        self._last.pop(item_id, None)


# -- text for the GUI ------------------------------------------------------------------
_UNITS = (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024))


def _unit(value: float) -> tuple[str, int]:
    for label, size in _UNITS:
        if value >= size:
            return label, size
    return "B", 1


def format_bytes(value) -> str:
    """'48.2 MB'; '?' when unknown."""
    value = _number(value)
    if value is None:
        return "?"
    label, size = _unit(value)
    return f"{int(value)} B" if size == 1 else f"{value / size:.1f} {label}"


def format_speed(value) -> str:
    value = _number(value)
    return "" if not value else f"{format_bytes(value)}/s"


def format_eta(seconds) -> str:
    """'0:05', '12:30', '1:02:03'; '' when unknown."""
    seconds = _number(seconds)
    if seconds is None or seconds < 0:
        return ""
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_percent(percent) -> str:
    percent = _number(percent)
    return "" if percent is None else f"{percent:.1f} %"


def progress_text(state: dict) -> str:
    """'30.1 / 48.2 MB · 3.4 MB/s · 0:05 left' (the parts that are known)."""
    downloaded = _number(state.get("downloaded_bytes"))
    total = _number(state.get("total_bytes"))
    parts = []
    if total:
        label, size = _unit(total)
        if size == 1:
            parts.append(f"{int(downloaded or 0)} / {int(total)} B")
        else:
            parts.append(f"{(downloaded or 0) / size:.1f} / {total / size:.1f} {label}")
    elif downloaded:
        parts.append(format_bytes(downloaded))
    speed = format_speed(state.get("speed"))
    if speed:
        parts.append(speed)
    eta = format_eta(state.get("eta"))
    if eta:
        parts.append(f"{eta} left")
    return " · ".join(parts)


def format_duration(seconds) -> str:
    """'~6 min', '~45 s', '~1 h 5 min'; '' when unknown."""
    seconds = _number(seconds)
    if seconds is None or seconds < 0:
        return ""
    seconds = int(round(seconds))
    if seconds < 60:
        return f"~{seconds} s"
    minutes = max(1, round(seconds / 60))
    hours, minutes = divmod(minutes, 60)
    return f"~{hours} h {minutes} min" if hours else f"~{minutes} min"
