from os.path import join
from os.path import isfile
from os.path import abspath
from os.path import expanduser

import logging

import yt_dlp

from utils.log import YtdlpLogger
from ytb.presets import FLAT, PRESET_KEYS, DEFAULT_PRESET

log = logging.getLogger("ytdl.youtube")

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
        self.ydl = yt_dlp.YoutubeDL(self.dl_ops)
        self.ydl2 = yt_dlp.YoutubeDL({'quiet': True, 'no_warnings': True, 'logger': YtdlpLogger()})
        self.progress_callback = None
        self.emit_bool = None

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

    def download_video(self, url, progress_callback=None):
        self.progress_callback = progress_callback
        self.emit_bool = True

        def my_hook(dictionary):
            log.debug("progress: %s", {k: dictionary.get(k) for k in ('status', 'filename', 'downloaded_bytes', 'total_bytes', 'total_bytes_estimate')})
            if self.emit_bool:
                total = dictionary.get('total_bytes') or dictionary.get('total_bytes_estimate')
                if dictionary['status'] == 'downloading' and self.progress_callback is not None and total:
                    self.progress_callback.emit(
                        min(round(float(dictionary['downloaded_bytes']) / float(total) * 100, 1), 100)
                    )
            if dictionary['status'] == 'finished':
                self.emit_bool = False

        self._set_dl_ops(
            {
                'noplaylist': True,
                'progress_hooks': [my_hook]
            }
        )
        self.ydl = yt_dlp.YoutubeDL(self._build_ydl_opts())
        log.info("download_video %s opts=%s", url, {k: v for k, v in self.dl_ops.items() if k != 'progress_hooks'})
        self.ydl.download([url])
        log.info("download_video done %s", url)

    def get_playlist_entries(self, url, progress_callback=None):
        """List the videos of a playlist without downloading: [(video_url, title), ...]."""
        log.info("get_playlist_entries %s", url)
        opts = {'quiet': True, 'no_warnings': True, 'extract_flat': 'in_playlist',
                'noplaylist': False, 'logger': YtdlpLogger()}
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
