"""widgets/downloads/page.py and rows.py: page kinds for the action bar, pasted URLs, row
text and row actions (no Qt)."""
import pytest

from downloads.progress import CANCELLED, DONE, DOWNLOADING, FAILED, PAUSED, PROCESSING, WAITING, DownloadItem
from widgets.downloads.page import (BLANK, OTHER, PLAYLIST, VIDEO, VIDEO_IN_PLAYLIST, classify_page,
                                    urls_from_text)
from widgets.downloads.rows import (CANCEL, MOVE_UP, OPEN_FILE, OPEN_FOLDER, PAUSE, REMOVE, RESUME, RETRY,
                                    action_label, bar_percent, hover_actions, menu_actions, row_text)

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize("url, kind", [
    ("", BLANK),
    ("about:blank", BLANK),
    ("https://www.youtube.com/", OTHER),
    ("https://www.youtube.com/?theme=dark&themeRefresh=1", OTHER),
    ("https://www.youtube.com/feed/subscriptions", OTHER),
    ("https://www.youtube.com/@somechannel/videos", OTHER),
    ("https://www.youtube.com/results?search_query=x", OTHER),
    ("https://example.com/watch?v=" + VID, OTHER),
    (f"https://www.youtube.com/watch?v={VID}", VIDEO),
    (f"https://www.youtube.com/watch?theme=dark&v={VID}&t=42s", VIDEO),
    (f"https://youtu.be/{VID}", VIDEO),
    (f"https://www.youtube.com/shorts/{VID}", VIDEO),
    (f"https://m.youtube.com/watch?v={VID}&list=PL123&index=3", VIDEO_IN_PLAYLIST),
    (f"https://www.youtube.com/watch?v={VID}&list=RD{VID}", VIDEO_IN_PLAYLIST),
    ("https://www.youtube.com/playlist?list=PL123", PLAYLIST),
])
def test_classify_page_kinds(url, kind):
    assert classify_page(url, "(3) Title - YouTube").kind == kind


def test_classify_page_urls_and_title():
    url = f"https://www.youtube.com/watch?theme=dark&v={VID}&list=PL123&index=3"
    page = classify_page(url, "(12) Ridichea uriașă | Poveste - YouTube")
    assert page.title == "Ridichea uriașă | Poveste"
    assert page.video_url == f"https://www.youtube.com/watch?v={VID}"
    assert page.playlist_id == "PL123"
    assert page.playlist_url == url  # Mix playlists need the video, so the page URL is read
    assert page.has_video and page.has_playlist

    playlist = classify_page("https://www.youtube.com/playlist?list=PL123", "My list - YouTube")
    assert not playlist.has_video and playlist.has_playlist
    home = classify_page("https://www.youtube.com/", "YouTube")
    assert not home.has_video and not home.has_playlist


def test_urls_from_text_keeps_youtube_links_once():
    text = (f"look https://www.youtube.com/watch?v={VID}, and https://youtu.be/{VID}\n"
            "https://example.com/x https://www.youtube.com/playlist?list=PL1 "
            "(https://www.youtube.com/watch?v=abcdefghijk)")
    assert urls_from_text(text) == [
        f"https://www.youtube.com/watch?v={VID}",
        "https://www.youtube.com/playlist?list=PL1",
        "https://www.youtube.com/watch?v=abcdefghijk",
    ]
    assert urls_from_text("") == []
    assert urls_from_text("no links here") == []


def item(**kwargs):
    base = dict(id="1", url=f"https://www.youtube.com/watch?v={VID}", title="The Giant Radish")
    base.update(kwargs)
    return DownloadItem(**base)


MB = 1024 * 1024


def test_row_text_while_downloading_is_exact():
    text = row_text(item(status=DOWNLOADING, stage="video 1/2", percent=62.44, downloaded_bytes=int(30.1 * MB),
                         total_bytes=int(48.2 * MB), speed=3.4 * MB, eta=5))
    assert text.title == "The Giant Radish"
    assert text.status == "62.4 % · video 1/2"
    assert text.detail == "30.1 / 48.2 MB · 3.4 MB/s · 0:05 left"
    assert bar_percent(item(status=DOWNLOADING, percent=62.44)) == 62.44


def test_row_text_of_the_other_states():
    assert row_text(item(status=DOWNLOADING, stage="starting")).status == "starting"
    assert row_text(item(status=DOWNLOADING, stage="downloading", percent=5.0)).status == "5.0 %"
    processing = item(status=PROCESSING, stage="merging", percent=100.0, total_bytes=int(48.2 * MB))
    assert row_text(processing).status == "merging"
    assert row_text(processing).detail == "48.2 MB downloaded"
    assert bar_percent(processing) is None  # indeterminate while merging
    assert bar_percent(item(status=DOWNLOADING)) is None
    assert row_text(item(status=DONE, total_bytes=int(48.2 * MB))).status == "Done · 48.2 MB"
    assert row_text(item(status=DONE)).status == "Done"
    failed = item(status=FAILED, error="HTTP Error 403: Forbidden")
    assert row_text(failed).status == "Failed: HTTP Error 403: Forbidden"
    assert row_text(failed).tooltip.endswith("HTTP Error 403: Forbidden")
    assert row_text(item(status=PAUSED, percent=41.0)).status == "Paused · 41.0 %"
    assert row_text(item(status=WAITING)).status == "Waiting"
    assert row_text(item(status=CANCELLED)).status == "Cancelled"
    untitled = item(title="")
    assert row_text(untitled).title == untitled.url
    assert row_text(untitled).tooltip == untitled.url
    assert row_text(item()).tooltip == f"The Giant Radish\nhttps://www.youtube.com/watch?v={VID}"


def test_row_actions_fit_the_state():
    assert hover_actions(item(status=DOWNLOADING)) == [PAUSE, CANCEL]
    assert hover_actions(item(status=PROCESSING)) == [PAUSE, CANCEL]
    assert hover_actions(item(status=WAITING)) == [MOVE_UP, REMOVE]
    assert hover_actions(item(status=PAUSED)) == [RESUME, REMOVE]
    assert hover_actions(item(status=FAILED)) == [RETRY, REMOVE]
    assert hover_actions(item(status=CANCELLED)) == [RETRY, REMOVE]
    assert hover_actions(item(status=DONE, filepath="x.mp4")) == [OPEN_FOLDER, REMOVE]
    assert hover_actions(item(status=DONE)) == [REMOVE]
    done_menu = menu_actions(item(status=DONE, filepath="x.mp4"))
    assert done_menu[:3] == [OPEN_FILE, OPEN_FOLDER, RETRY]
    assert action_label(RETRY, item(status=DONE)) == "Download again"
    assert action_label(RETRY, item(status=FAILED)) == "Retry"
    assert action_label(REMOVE, item(status=DOWNLOADING)) == "Cancel and remove"
    for status in (WAITING, DOWNLOADING, PROCESSING, PAUSED, DONE, FAILED, CANCELLED):
        actions = menu_actions(item(status=status))
        assert REMOVE in actions and actions.count(REMOVE) == 1
