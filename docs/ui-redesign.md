# UI redesign plan (08.12.2026)

The tasks are in `tasklist.json` (group `UI redesign`, ids UI1-UI8). This file holds the design.

## What is wrong now

Seen in the screenshot of a 45-video playlist and in the code:

| Problem | Cause |
|---|---|
| Queue titles are clipped on both sides ("ing Adventure and the Sly Fox!") and the `[done]` / `[waiting]` status is often cut off | Each queue item is a `QPushButton` with centred text in a column fixed at 17 % of the screen width (`left.py`, `left_width`); the status is a text prefix |
| No exact progress | One tiny bar (35 % of the panel, ~110 px) next to "Download Queue"; `_progress_bar_update` hides the text while downloading; only an integer percent is sent, no MB, speed or ETA |
| The bar jumps back to 0 | yt-dlp downloads video and audio streams separately; each stream reports 0-100 %; merging / audio conversion is not reported at all |
| No per-item progress | Items only get a status word; the percent of the current item is folded into the queue total |
| A click on a queue item deletes it | `button.clicked.connect(remove_checklist_button)` |
| No cancel, pause, retry, clear finished, open folder | Not built |
| Three progress bars, three code paths | Single video, playlist and queue each have their own bar and worker |
| Layout breaks on resize / other screens | Widths and heights computed from the primary screen size and fixed (`setFixedWidth`, `setFixedHeight`) |
| Accent colour rewrites `src/themes/*.qss` and `src/images/icons/*_hover.svg` on disk | `change_accent`; breaks in the frozen exe (read-only / reinstall loses it) and leaves the repo dirty |
| `left_widget` background is `red` in Dark.qss | leftover |

## Target layout

```
┌rail┬──────────── Downloads panel (QSplitter, default 400 px, resizable) ───┬── YouTube ──
│ ←  │ On this page: Ridichea uriașă | Poveste pentru copii …   (video)      │
│ ⬇  │ [⬇ Download now] [+ Add to queue] [≡ Add playlist (45)]                │
│ ⟳  │ ────────────────────────────────────────────────────────────────────── │
│    │ Queue  25 items · 9 done · 1 failed · 15 waiting      [filter ▾] [⋯]   │
│    │ ┌────────────────────────────────────────────────────────────────────┐ │
│    │ │[thumb] The Giant Radish | Story for Children | Tr…            ✓    │ │
│    │ │        Done · 48.2 MB · 0:11:00                          [📂]       │ │
│    │ │[thumb] Ivan Turbinca | Children's Story | Trilu…          [⏸][✕]   │ │
│    │ │        ██████████████░░░░░░░░  62.4 %   video 1/2                   │ │
│    │ │        30.1 / 48.2 MB · 3.4 MB/s · 0:05 left                        │ │
│    │ │[thumb] Harap Alb | Bedtime story for kids | Tri…          [▲][✕]   │ │
│    │ │        Waiting                                                     │ │
│    │ │[thumb] Pinocchio | Bedtime Story for Kids | Tr…           [↻][✕]   │ │
│    │ │        Failed: HTTP Error 403 (see log)                            │ │
│    │ └────────────────────────────────────────────────────────────────────┘ │
│    │ Overall ██████████░░░░░░░░░░  10/25 · 41 % · 1.2 GB left · ~6 min      │
│    │ [▶ Start] [⏸ Pause] [■ Stop]                       [Clear finished]    │
```

- **One pipeline.** "Download now" adds the current video to the top of the queue and starts it; "Add playlist" fills the queue
  (as today). The three separate bars go away.
- **Context-aware action bar.** It shows the title of the current page and enables only the actions that fit it (video page,
  playlist page, home/feed page). The playlist button shows the number of videos once known.
- **Queue rows** (`QListView` + model + custom delegate, not buttons): two or three lines, title elided at the right with the full
  title and URL in the tooltip, status icon/colour, and for the running item a real progress bar with the exact text
  `62.4 %`, `30.1 / 48.2 MB · 3.4 MB/s · 0:05 left` and the stage (`video 1/2`, `audio 2/2`, `merging`, `converting to mp3`).
  Done rows show the size and an "open folder" button; failed rows show the short error and a retry button.
- **Row actions** on hover and in the context menu: pause/cancel (running), move up/down, retry (failed), remove, copy URL,
  open in the browser, open file / folder (done). A single click selects; nothing is removed by a click. Multi-select + Delete
  key; drag to reorder; paste URLs (Ctrl+V and context menu, as today).
- **Footer**: overall bar with text (`10/25 · 41 % · 1.2 GB left · ~6 min`), Start / Pause / Stop, Clear finished, filter
  (all / active / failed / done).
- **Notifications**: the existing `BubbleLabel` for "queue finished, 1 failed".

## Progress model

`DownloadItem` (dataclass): `id`, `url`, `title`, `thumbnail`, `status` (`waiting`, `downloading`, `processing`, `paused`, `done`,
`failed`, `cancelled`), `stage`, `stream_index` / `stream_count`, `downloaded_bytes`, `total_bytes`, `speed`, `eta`,
`filepath`, `error`.

- The yt-dlp progress hook sends a dict per update: `downloaded_bytes`, `total_bytes` or `total_bytes_estimate`, `speed`, `eta`,
  `fragment_index` / `fragment_count` (HLS/DASH without a byte total), `info_dict.format_id`.
- **Combined percent over streams**: the sizes of `requested_formats` (`filesize` / `filesize_approx`) weight each stream, so
  video+audio is one 0-100 % run instead of two. Without sizes: equal weights. Fragment count is the fallback when there is no
  byte total.
- `postprocessor_hooks` give the `processing` stage (`Merger`, `ExtractAudio`, ...), shown as an indeterminate bar with its name.
- These rules are a pure function (`progress.py`) with unit tests; the Qt side only displays the result.
- The progress hook only sees one stream at a time (yt-dlp removes `requested_formats` from the per-stream info), so
  `ytb/youtube.py` adds a `before_dl` postprocessor (`ProgressPlanPP`) that hands the full info dict to
  `ProgressTracker.set_plan` before the first byte. `post_hooks` give the final file path.
- The percent never goes back within a stream (byte estimates jitter); during postprocessing `percent` stays 100 and
  `status` is `processing`.
- Signals carry `(item_id, dict)`, throttled to about 10 updates per second per item so the GUI stays smooth.
- **Cancel / pause**: a flag checked in the progress hook raises `yt_dlp.utils.DownloadCancelled`; pause = cancel and keep the
  `.part` file, resume = download again (yt-dlp continues the `.part`).
- **Persistence**: the queue (items, statuses, file paths) is saved to `src/config/queue.json` and restored at start; items that
  were downloading come back as `waiting`.

## Queue manager (UI2)

`src/downloads/queue.py`: `QueueModel` (`QAbstractListModel`; DisplayRole title, ToolTipRole title + URL, `ITEM_ROLE` the
`DownloadItem`, `FIELD_ROLES` one role per field) and `QueueManager` (GUI thread) that runs one item at a time on the thread pool
and saves the queue (debounced, atomic write) on every add, remove, move and status change, and on close.

| Action | Running item | Other items |
|---|---|---|
| `start()` | - | paused -> waiting; runs the first waiting item |
| `pause()` | -> paused (`.part` kept), queue stands | unchanged |
| `stop()` | -> waiting (`.part` kept), queue stands | unchanged |
| `pause_item(id)` | -> paused, queue goes on | waiting -> paused |
| `cancel_item(id)` | -> cancelled, queue goes on | waiting/paused -> cancelled |
| `retry(id)` / `resume(id)` | - | failed/cancelled/paused/done -> waiting, queue starts |
| `remove(id)` | cancelled and removed, queue goes on | removed (files stay) |
| `download_now(url)` | -> waiting, continues after the new one | video put at the top (added if new) and started |

Duplicates are found by video id (`watch?v=`, `youtu.be/`, `shorts/`, `embed/`, `live/`), so the same video is never queued twice.

## Downloads panel (UI3)

`src/widgets/downloads/` replaces `widgets/left.py`:

| File | What it does |
|---|---|
| `page.py` | `classify_page(url, title)`: page kind (`blank`, `other`, `video`, `playlist`, `video_playlist`), cleaned title, canonical video URL, playlist id/URL; `urls_from_text` for pasted or dropped text. No Qt. |
| `rows.py` | Text of a row (`62.4 % · video 1/2`, `30.1 / 48.2 MB · 3.4 MB/s · 0:05 left`, `Done · 48.2 MB`, `Failed: <error>`), hover buttons and context-menu actions per status. No Qt. |
| `delegate.py` | `QueueDelegate`: paints the rows (status icon, title elided at the right, bar with exact percent, indeterminate bar while starting or merging, hover buttons), handles the button clicks without touching the selection, tooltips. `RowColors` per theme and accent. |
| `view.py` | `QueueView` (`QListView`): extended selection, Delete removes the selected rows, Ctrl+V pastes, drag and drop reorders (through `QueueManager.move_items`), links dropped from outside are added. |
| `action_bar.py` | Caption and title of the browser page; Download now / Add to queue (`In the queue` when queued) / Add playlist (count once read). |
| `panel.py` | `DownloadsPanel`: wires everything to the `QueueManager`; playlists of a playlist page are read in the background (cached by list id) for the count; footer (overall bar with text, Start/Pause, Stop, Clear finished), counts line and a status filter (`filter.py`, `StatusFilterModel`, a QSortFilterProxyModel; reorder by drag maps proxy rows to queue rows). |

Hover buttons: running `⏸ ✕`, waiting `▲ ✕`, paused `▶ ✕`, failed/cancelled `↻ ✕`, done `📂 ✕`. Double click on a done row
opens the file. The QMenu stylesheet comes from the palette (`themes.theme.menu_qss`).

## Layout and theme

- `QSplitter` between the downloads panel and the browser instead of widths computed from the screen size (`widgets/splitter.py`,
  `PanelSplitter`): panel default 400 px, minimum 300, the browser (minimum 200) takes the rest and absorbs window resizes. The
  panel width is saved (debounced, and on close) as `panel_width` in `src/config/config.json`. The rail stays 50 px.
- The downloads button shows/hides the panel (width kept); the settings button replaces splitter by the settings page
  (`SettingsPage`, a scroll area around `SettingsWidget`: three columns with equal stretch, editors take the free width, a
  small window scrolls) and brings back the previous panel state. No animation.
- Theme (`src/themes/theme.py` + `template.qss`, done in UI6): one QSS template with tokens (`{bg}`, `{surface}`, `{text}`, `{muted}`, `{accent}`) rendered in memory for Dark and
  Light. The accent colour no longer rewrites files: SVG icons are tinted in memory (`QSvgRenderer` → `QPixmap` → `QIcon`).
  Context menus and the delegate take their colours from the same palette (no inline stylesheets in `left.py`).
- `utils/format.py`: `format_loading_bar` is removed (UI4); `format_button` went with the old UI (UI5: `utils/format.py` deleted); sizes and colours come from QSS.

## Order

1. UI1 engine: progress model + hooks + cancel (testable without the GUI)
2. UI2 queue manager + model + persistence, single video through the queue
3. UI3 downloads panel: action bar, list view + delegate, row actions
4. UI4 footer: overall progress, start/pause/stop, clear, filter
5. UI5 layout: splitter, no fixed sizes, panel toggle
6. UI6 theme tokens, in-memory accent and icons
7. UI7 thumbnails (optional)
8. UI8 tests (pytest for progress, pytest-qt for model/delegate) and a visual test of the whole flow
