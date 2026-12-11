Youtube Downloader GUI
======================

Installation
------------

See <a href="https://github.com/MihailCosmin/youtube_downloader/releases">releases</a> for precompiled binaries.

Build on Windows: `build_installer.bat` builds the new app (`ytd/`, Tauri) and its installer
`ytd\src-tauri\target\release\bundle\nsis\ytd_<version>_x64-setup.exe`;
`build_exe.bat` builds the old PySide6 app (`src/`) into `build\`.


Dependencies
------------

* PySide6
* ytp-dl
* pyperclip
* regex
* adblockparser


Tests
-----

```
pip install -r requirements-dev.txt
python -m pytest tests
```

`tests/test_progress.py` checks the progress model (`src/downloads/progress.py`) with yt-dlp hook dicts;
`tests/test_download_video.py` downloads from a local HTTP server (no network needed);
`tests/test_queue.py` checks the download queue (`src/downloads/queue.py`: model, one-at-a-time
runner, pause/stop/cancel/retry, `queue.json`) with a fake downloader and once with yt-dlp.

The download queue is saved to `src/config/queue.json` and restored at start; a download
that was running when the app closed comes back as waiting and resumes its `.part` file.


Demo
----

![Main Demo](demos/main.jpg?raw=true "Main Demo")
![Alternative Demo](demos/alternate_main.jpg?raw=true "Alternative Demo")
![Settings Demo](demos/settings.jpg?raw=true "Settings Demo")


History
-------

See <a href="HISTORY.md">HISTORY.md</a>
