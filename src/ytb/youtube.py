from os.path import join
from os.path import isfile
from os.path import abspath
from os.path import dirname
from os.path import expanduser
from os.path import getsize

import logging
import sys
import threading

import yt_dlp
from yt_dlp.postprocessor import PostProcessor
from yt_dlp.utils import DownloadCancelled
from yt_dlp.utils import DownloadError

from downloads.progress import PLAN_PP_KEY
from downloads.progress import ProgressThrottle
from downloads.progress import ProgressTracker
from utils.log import YtdlpLogger
from ytb.presets import FLAT, PRESET_KEYS, DEFAULT_PRESET

log = logging.getLogger("ytdl.youtube")


def js_challenge_opts():
    """yt-dlp options for the YouTube JS challenge solver (https://github.com/yt-dlp/yt-dlp/wiki/EJS).

    Uses src/3rd/deno.exe when it exists (next to the bundled ffmpeg), else deno from PATH
    (yt-dlp finds it itself), and allows downloading the solver script from GitHub when the
    yt-dlp-ejs package is not installed. Without it, some YouTube formats are missing."""
    opts = {'remote_components': ['ejs:github']}
    for base in (join(dirname(abspath(__file__)), '..', '3rd'), join('src', '3rd'), '3rd'):
        deno = abspath(join(base, 'deno.exe' if sys.platform == 'win32' else 'deno'))
        if isfile(deno):
            opts['js_runtimes'] = {'deno': {'path': deno}}
            break
    return opts


class ProgressPlanPP(PostProcessor):
    """before_dl postprocessor: gives the tracker the requested formats (and their sizes)
    before the streams are downloaded; the progress hooks only see one stream at a time."""

    def __init__(self, tracker):
        super().__init__(None)
        self._tracker = tracker

    def run(self, info):
        self._tracker.set_plan(info)
        return [], info


assert ProgressPlanPP.pp_key() == PLAN_PP_KEY

class YoutubeDLP():
    """YoutubeDLP
    https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/options.py
    """
    def __init__(self, config: dict = None):
        self.dl_ops = {
            'outtmpl': join(expanduser("~/OneDrive/Desktop"), '%(title)s-%(id)s.%(ext)s'),
            'quiet': True,
            'noprogress': True,
            'logger': YtdlpLogger(),
            'no_warnings': True,
            'throttled-rate': '100K'
        }
        self.dl_ops.update(js_challenge_opts())
        self.ydl = yt_dlp.YoutubeDL(self.dl_ops)
        self.ydl2 = yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'logger': YtdlpLogger(), **js_challenge_opts()})
        self.progress_interval = 0.1  # seconds between two progress updates of an item
        self._cancel_event = None

    def _set_dl_ops(self, dl_ops):
        for key in dl_ops:
            try:
                if dl_ops[key] == "":
                    self.dl_ops[key] = 0
                else:
                    self.dl_ops[key] = int(dl_ops[key])
            except ValueError:
                self.dl_ops[key] = dl_ops[key]
            except TypeError:
                self.dl_ops[key] = dl_ops[key]

    def _build_ydl_opts(self):
        """Translate CLI-style options the Python API ignores (extractaudio, audioformat,
        audioquality) into yt-dlp postprocessors."""
        opts = {k: v for k, v in self.dl_ops.items() if k not in ('extractaudio', 'audioformat', 'audioquality')}
        if str(self.dl_ops.get('extractaudio', '')).lower() in ('true', '1'):
            opts.setdefault('format', 'bestaudio/best')
            pp = {'key': 'FFmpegExtractAudio', 'preferredcodec': str(self.dl_ops.get('audioformat', 'best'))}
            quality = self.dl_ops.get('audioquality')
            if quality is not None and str(quality) != '':
                pp['preferredquality'] = str(quality)
            opts['postprocessors'] = list(opts.get('postprocessors', [])) + [pp]
        return opts

    def download_video(self, url, progress_callback=None, item_id=None, cancel_event=None):
        """Download one video.

        progress_callback is called as progress_callback(item_id, state), or is a Qt signal
        whose emit(item_id, state) is called; state is a dict with the DownloadItem progress
        fields (downloads/progress.py), sent at most ~10 times a second, and always when the
        status or stage changes. item_id defaults to the URL.
        Setting cancel_event (or calling cancel()) stops the download at the next progress
        update: the .part file stays, so downloading again resumes it.
        Returns the final state; raises yt_dlp.utils.DownloadCancelled when cancelled and
        the yt-dlp error when the download failed (the state sent last says so too).
        """
        item_id = url if item_id is None else item_id
        emit = getattr(progress_callback, 'emit', progress_callback)
        cancel = cancel_event if cancel_event is not None else threading.Event()
        self._cancel_event = cancel

        opts = self._build_ydl_opts()
        codec = None
        if str(self.dl_ops.get('extractaudio', '')).lower() in ('true', '1'):
            codec = str(self.dl_ops.get('audioformat', 'best'))
        tracker = ProgressTracker(audio_codec=codec)
        throttle = ProgressThrottle(self.progress_interval)
        final = {}

        def send(state, force=False):
            if emit is not None and throttle.allow(item_id, state, force):
                emit(item_id, state)

        def progress_hook(hook):
            if cancel.is_set():
                raise DownloadCancelled()
            send(tracker.update(hook), force=hook.get('status') == 'finished')

        def postprocessor_hook(hook):
            if hook.get('status') != 'started' or hook.get('postprocessor') == PLAN_PP_KEY:
                return  # only the start of a postprocessor changes the state
            if cancel.is_set():
                raise DownloadCancelled()
            send(tracker.update(hook))

        def post_hook(filepath):
            final['filepath'] = filepath

        opts.update(
            noplaylist=True,
            progress_hooks=[progress_hook],
            postprocessor_hooks=[postprocessor_hook],
            post_hooks=[post_hook],
        )
        log.info("download_video %s opts=%s", url, {k: v for k, v in opts.items() if not k.endswith('hooks') and k != 'logger'})
        send(tracker.start(), force=True)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                self.ydl = ydl
                ydl.add_post_processor(ProgressPlanPP(tracker), when='before_dl')
                retcode = ydl.download([url])
            if retcode and not cancel.is_set():
                # with ignoreerrors yt-dlp logs the error and returns 1 instead of raising
                raise DownloadError("yt-dlp reported an error (see log)")
            if cancel.is_set():
                raise DownloadCancelled()
        except DownloadCancelled:
            log.info("download_video cancelled %s", url)
            send(tracker.cancel(), force=True)
            raise
        except Exception as exc:
            if cancel.is_set():
                log.info("download_video cancelled %s (%s)", url, exc)
                send(tracker.cancel(), force=True)
                raise DownloadCancelled() from exc
            send(tracker.fail(exc), force=True)
            raise
        path = final.get('filepath') or tracker.state['filepath']
        size = getsize(path) if path and isfile(path) else None
        state = tracker.finish(path, size)
        send(state, force=True)
        log.info("download_video done %s -> %s", url, path)
        return state

    def cancel(self):
        """Stop the running download_video at its next progress update."""
        if self._cancel_event is not None:
            self._cancel_event.set()

    def get_playlist_entries(self, url, progress_callback=None):
        """List the videos of a playlist without downloading: [(video_url, title), ...]."""
        log.info("get_playlist_entries %s", url)
        opts = {'quiet': True, 'no_warnings': True, 'extract_flat': 'in_playlist',
                'noplaylist': False, 'logger': YtdlpLogger(), **js_challenge_opts()}
        if "list=RD" in url:
            # YouTube "Mix" playlists are generated endlessly; take the first 50 videos only
            opts['playlistend'] = 50
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        entries = []
        for entry in (info or {}).get('entries') or []:
            if not entry:
                continue
            video_id = entry.get('id')
            video_url = entry.get('url') or ''
            if not video_url.startswith('http'):
                video_url = f"https://www.youtube.com/watch?v={video_id}"
            entries.append((video_url, entry.get('title') or video_url))
        log.info("playlist %r has %d videos", (info or {}).get('title'), len(entries))
        return entries

    def check_if_url_is_playlist(self, url):
        # return self.ydl2.extract_info(url, download=False).get('entries') is not None
        return "list" in url

    def apply_preset(self, preset_id: str):
        """Set the options of a download preset (see ytb/presets.py)."""
        for key in PRESET_KEYS:
            self.dl_ops.pop(key, None)
        opts = FLAT.get(preset_id) or FLAT[DEFAULT_PRESET]
        for key, value in opts.items():
            self.dl_ops[key] = value
        log.info("preset %s -> %s", preset_id, opts)

    def update_dl_ops(self, key: str, value: str):
        if key == "ffmpeg_location" and isinstance(value, str) and not isfile(value) and isfile(join("src", value)):
            # bundled ffmpeg is stored as "3rd/ffmpeg.exe", relative to the "src" folder
            value = abspath(join("src", value))
            log.info("ffmpeg_location resolved to %s", value)
        if key == "download_location":
            key = "outtmpl"
            value = join(expanduser(value), '%(title)s-%(id)s.%(ext)s')
        if key == "file_pattern":
            key = "outtmpl"
            value = join(self.dl_ops["outtmpl"].split("%")[0], value)
        try:
            if value == "":
                self.dl_ops[key] = 0
            else:
                self.dl_ops[key] = int(value)
        except ValueError:
            self.dl_ops[key] = value
        except TypeError:
            self.dl_ops[key] = value
        # print(self.dl_ops)
