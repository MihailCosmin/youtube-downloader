"""Text and buttons of one queue row (docs/ui-redesign.md, 'Target layout'). No Qt here:
the delegate (delegate.py) draws what these functions return; tested in
tests/test_downloads_rows.py."""
from __future__ import annotations

from dataclasses import dataclass

from downloads.progress import (CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, PROCESSING, WAITING,
                                DownloadItem, format_bytes, format_percent, progress_text)

# Row actions (hover buttons and context menu)
PAUSE = "pause"
CANCEL = "cancel"
RESUME = "resume"
RETRY = "retry"
MOVE_UP = "move_up"
MOVE_DOWN = "move_down"
REMOVE = "remove"
OPEN_FOLDER = "open_folder"
OPEN_FILE = "open_file"
OPEN_PAGE = "open_page"
COPY_URL = "copy_url"
DOWNLOAD_NOW = "download_now"

ACTION_LABELS = {
    PAUSE: "Pause",
    CANCEL: "Cancel",
    RESUME: "Resume",
    RETRY: "Retry",
    MOVE_UP: "Move up",
    MOVE_DOWN: "Move down",
    REMOVE: "Remove from queue",
    OPEN_FOLDER: "Show in folder",
    OPEN_FILE: "Open file",
    OPEN_PAGE: "Open video page",
    COPY_URL: "Copy URL",
    DOWNLOAD_NOW: "Download now",
}

ACTIVE = (DOWNLOADING, PROCESSING)

STATUS_LABELS = {
    WAITING: "Waiting",
    DOWNLOADING: "Downloading",
    PROCESSING: "Processing",
    PAUSED: "Paused",
    DONE: "Done",
    FAILED: "Failed",
    CANCELLED: "Cancelled",
}


@dataclass(frozen=True)
class RowText:
    """title: the first line (elided by the delegate); status: the second line (for the
    running item the text beside the bar); detail: a third line, only while downloading;
    tooltip: full title, URL and error."""
    title: str
    status: str
    detail: str = ""
    tooltip: str = ""


def is_running(item: DownloadItem) -> bool:
    return item.status in ACTIVE


def bar_percent(item: DownloadItem) -> float | None:
    """Percent of the bar of a running row; None = indeterminate (starting, processing)."""
    if item.status == PROCESSING or item.percent is None:
        return None
    return max(0.0, min(100.0, float(item.percent)))


def row_text(item: DownloadItem) -> RowText:
    title = item.title or item.url
    tooltip = f"{item.title}\n{item.url}" if item.title else item.url
    if item.error and item.status == FAILED:
        tooltip += f"\n{item.error}"
    if item.status == DOWNLOADING:
        stage = item.stage if item.stage and item.stage != "downloading" else ""
        percent = format_percent(item.percent)
        status = " · ".join(p for p in (percent, stage) if p) or "starting"
        detail = progress_text(item.to_dict())
        return RowText(title, status, detail, tooltip)
    if item.status == PROCESSING:
        size = format_bytes(item.total_bytes or item.downloaded_bytes) if (item.total_bytes or item.downloaded_bytes) else ""
        detail = f"{size} downloaded" if size else ""
        return RowText(title, item.stage or "processing", detail, tooltip)
    if item.status == DONE:
        size = item.total_bytes or item.downloaded_bytes
        parts = ["Done", format_bytes(size) if size else ""]
        return RowText(title, " · ".join(p for p in parts if p), "", tooltip)
    if item.status == FAILED:
        return RowText(title, f"Failed: {item.error}" if item.error else "Failed", "", tooltip)
    if item.status == PAUSED:
        percent = format_percent(item.percent) if item.percent and item.percent < 100 else ""
        return RowText(title, f"Paused · {percent}" if percent else "Paused", "", tooltip)
    return RowText(title, STATUS_LABELS.get(item.status, item.status.capitalize()), "", tooltip)


def hover_actions(item: DownloadItem) -> list[str]:
    """Buttons drawn at the right of a row (hovered, selected or running), left to right."""
    if is_running(item):
        return [PAUSE, CANCEL]
    if item.status == WAITING:
        return [MOVE_UP, REMOVE]
    if item.status == PAUSED:
        return [RESUME, REMOVE]
    if item.status in (FAILED, CANCELLED):
        return [RETRY, REMOVE]
    if item.status == DONE:
        return [OPEN_FOLDER, REMOVE] if item.filepath else [REMOVE]
    return [REMOVE]


def menu_actions(item: DownloadItem) -> list[str | None]:
    """Context menu of one row; None is a separator."""
    actions: list[str | None] = []
    if is_running(item):
        actions += [PAUSE, CANCEL]
    elif item.status == WAITING:
        actions += [DOWNLOAD_NOW, PAUSE, CANCEL]
    elif item.status == PAUSED:
        actions += [RESUME, DOWNLOAD_NOW, CANCEL]
    elif item.status in (FAILED, CANCELLED):
        actions += [RETRY, DOWNLOAD_NOW]
    elif item.status == DONE:
        actions += [OPEN_FILE, OPEN_FOLDER] if item.filepath else []
        actions += [RETRY]
    actions += [None, MOVE_UP, MOVE_DOWN, REMOVE, None, COPY_URL, OPEN_PAGE]
    return actions


def action_label(action: str, item: DownloadItem | None = None) -> str:
    if action == RETRY and item is not None and item.status == DONE:
        return "Download again"
    if action == REMOVE and item is not None and is_running(item):
        return "Cancel and remove"
    return ACTION_LABELS[action]
