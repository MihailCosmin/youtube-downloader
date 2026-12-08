"""Unit tests for downloads/progress.py with hook dicts in the shape yt-dlp sends them."""
import pytest

from downloads.progress import (
    DONE, DOWNLOADING, FAILED, CANCELLED, PROCESSING, PLAN_PP_KEY,
    DownloadItem, ProgressThrottle, ProgressTracker,
    format_bytes, format_eta, format_percent, format_speed, progress_text,
    short_error, stage_for_postprocessor, stream_fraction, stream_plan, stream_weights,
)

MB = 1024 ** 2

VIDEO = {"format_id": "137", "ext": "mp4", "vcodec": "avc1.640028", "acodec": "none"}
AUDIO = {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2"}


def merge_info(video_size=40 * MB, audio_size=10 * MB, key="filesize"):
    video, audio = dict(VIDEO), dict(AUDIO)
    if video_size:
        video[key] = video_size
    if audio_size:
        audio[key] = audio_size
    return {"id": "abc", "title": "T", "format_id": "137+140", "requested_formats": [video, audio]}


def hook(status, fmt, downloaded=None, total=None, **extra):
    """A progress-hook dict as yt-dlp's downloaders send it for one stream."""
    d = {"status": status, "filename": f"T-abc.f{fmt['format_id']}.{fmt['ext']}",
         "tmpfilename": f"T-abc.f{fmt['format_id']}.{fmt['ext']}.part",
         "info_dict": dict(fmt), "elapsed": 1.0}
    if downloaded is not None:
        d["downloaded_bytes"] = downloaded
    if total is not None:
        d["total_bytes"] = total
    d.update(extra)
    return d


def pp_hook(key, status="started", info=None):
    return {"status": status, "postprocessor": key, "info_dict": info or {"id": "abc"}}


class TestVideoAudioMerge:
    def test_one_run_over_both_streams(self):
        t = ProgressTracker()
        t.set_plan(merge_info())
        assert t.start()["stage"] == "starting"

        s = t.update(hook("downloading", VIDEO, 20 * MB, 40 * MB, speed=2 * MB, eta=10))
        assert s["status"] == DOWNLOADING
        assert s["stage"] == "video 1/2"
        assert (s["stream_index"], s["stream_count"]) == (1, 2)
        assert s["percent"] == 40.0  # 0.8 weight * 50 %
        assert (s["downloaded_bytes"], s["total_bytes"]) == (20 * MB, 50 * MB)
        assert s["eta"] == 15  # 10 s of this stream + 10 MB of audio at 2 MB/s

        s = t.update(hook("finished", VIDEO, 40 * MB, 40 * MB))
        assert s["percent"] == 80.0
        assert s["speed"] is None and s["eta"] is None

        s = t.update(hook("downloading", AUDIO, 5 * MB, 10 * MB, speed=1 * MB, eta=5))
        assert s["stage"] == "audio 2/2"
        assert s["percent"] == 90.0
        assert (s["downloaded_bytes"], s["total_bytes"]) == (45 * MB, 50 * MB)
        assert s["eta"] == 5

        s = t.update(hook("finished", AUDIO, 10 * MB, 10 * MB))
        assert s["percent"] == 100.0

        s = t.update(pp_hook("Merger"))
        assert (s["status"], s["stage"], s["percent"]) == (PROCESSING, "merging", 100.0)
        s = t.update(pp_hook("Merger", "finished"))
        assert s["stage"] == "merging"

        s = t.finish("C:/out/T-abc.mp4", 50 * MB + 123)
        assert s["status"] == DONE and s["stage"] == ""
        assert s["filepath"] == "C:/out/T-abc.mp4"
        assert s["downloaded_bytes"] == s["total_bytes"] == 50 * MB + 123

    def test_percent_never_goes_back(self):
        t = ProgressTracker()
        t.set_plan(merge_info())
        first = t.update(hook("downloading", VIDEO, 20 * MB, 40 * MB))["percent"]
        # a second stream run starting at 0 % no longer resets the bar
        t.update(hook("finished", VIDEO, 40 * MB, 40 * MB))
        assert t.update(hook("downloading", AUDIO, 0, 10 * MB))["percent"] == 80.0 > first

    def test_equal_weights_without_sizes(self):
        t = ProgressTracker()
        t.set_plan(merge_info(None, None))
        s = t.update(hook("downloading", VIDEO, 10 * MB, 20 * MB, eta=7, speed=MB))
        assert s["percent"] == 25.0
        assert s["total_bytes"] is None  # audio size unknown
        assert s["eta"] == 7  # nothing known about the audio stream
        t.update(hook("finished", VIDEO, 20 * MB, 20 * MB))
        assert t.update(hook("downloading", AUDIO, 1 * MB, 4 * MB))["percent"] == 62.5

    def test_filesize_approx_weights(self):
        t = ProgressTracker()
        t.set_plan(merge_info(30 * MB, 10 * MB, key="filesize_approx"))
        assert t.weights == [0.75, 0.25]

    def test_merged_download_by_ffmpeg(self):
        # FFmpegFD downloads and merges both formats at once: the hook carries the whole info
        t = ProgressTracker()
        info = merge_info()
        t.set_plan(info)
        s = t.update({"status": "downloading", "downloaded_bytes": 10 * MB, "total_bytes_estimate": 50 * MB,
                      "info_dict": info, "filename": "T-abc.mp4"})
        assert (s["stage"], s["stream_index"], s["stream_count"], s["percent"]) == ("downloading", 1, 1, 20.0)

    def test_without_plan_streams_are_learned(self):
        t = ProgressTracker()
        s = t.update(hook("downloading", VIDEO, 5 * MB, 10 * MB))
        assert (s["stage"], s["percent"]) == ("downloading", 50.0)
        t.update(hook("finished", VIDEO, 10 * MB, 10 * MB))
        s = t.update(hook("downloading", AUDIO, 1 * MB, 2 * MB))
        assert s["stage"] == "audio 2/2"
        assert s["stream_count"] == 2
        assert s["downloaded_bytes"] == 11 * MB


class TestSingleStream:
    def test_progress_and_filepath(self):
        t = ProgressTracker()
        t.set_plan({"format_id": "22", "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a", "filesize_approx": 1000})
        fmt = {"format_id": "22", "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a"}
        s = t.update(hook("downloading", fmt, 500, 1000, speed=100.0, eta=5))
        assert (s["stage"], s["stream_count"], s["percent"], s["eta"]) == ("downloading", 1, 50.0, 5)
        s = t.update(hook("finished", fmt, 1000, 1000))
        assert s["filepath"] == "T-abc.f22.mp4"
        assert s["percent"] == 100.0

    def test_already_downloaded(self):
        t = ProgressTracker()
        s = t.update({"status": "finished", "filename": "T.mp4", "total_bytes": 777,
                      "info_dict": {"format_id": "18"}})
        assert (s["percent"], s["downloaded_bytes"], s["total_bytes"]) == (100.0, 777, 777)


class TestFragmentsAndUnknownSize:
    def test_hls_fragments(self):
        fmt = {"format_id": "hls-1080p", "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a"}
        t = ProgressTracker()
        t.set_plan(fmt)
        s = t.update(hook("downloading", fmt, 3000, fragment_index=3, fragment_count=10,
                          total_bytes_estimate=12000, speed=1000.0, eta=9))
        assert s["percent"] == 30.0  # fragments, not the jumpy estimate (25 %)
        assert s["total_bytes"] == 12000

    def test_estimate_without_fragments(self):
        assert stream_fraction({"downloaded_bytes": 25, "total_bytes_estimate": 100}) == 0.25

    def test_unknown_size(self):
        fmt = {"format_id": "0", "ext": "webm", "vcodec": "vp9", "acodec": "opus"}
        t = ProgressTracker()
        s = t.update(hook("downloading", fmt, 12345, speed=1000.0))
        assert s["percent"] is None  # indeterminate bar
        assert (s["downloaded_bytes"], s["total_bytes"]) == (12345, None)
        assert progress_text(s) == "12.1 KB · 1000 B/s"

    def test_fraction_is_clamped(self):
        assert stream_fraction({"downloaded_bytes": 120, "total_bytes": 100}) == 1.0
        assert stream_fraction({}) is None


class TestPostprocessing:
    def test_audio_extraction(self):
        t = ProgressTracker(audio_codec="mp3")
        t.set_plan(dict(AUDIO, filesize=4 * MB))
        t.update(hook("downloading", AUDIO, 2 * MB, 4 * MB))
        t.update(hook("finished", AUDIO, 4 * MB, 4 * MB))
        s = t.update(pp_hook("ExtractAudio"))
        assert (s["status"], s["stage"], s["percent"]) == (PROCESSING, "converting to mp3", 100.0)
        assert stage_for_postprocessor("ExtractAudio", "best") == "extracting audio"
        assert stage_for_postprocessor("ExtractAudio") == "extracting audio"

    def test_stage_names(self):
        assert stage_for_postprocessor("FixupM3u8") == "fixing up"
        assert stage_for_postprocessor("EmbedThumbnail") == "embedding thumbnail"
        assert stage_for_postprocessor("SomeNewThing") == "some new thing"

    def test_plan_postprocessor_is_not_a_stage(self):
        t = ProgressTracker()
        t.start()
        assert t.update(pp_hook(PLAN_PP_KEY))["stage"] == "starting"

    def test_error_hook_changes_nothing(self):
        t = ProgressTracker()
        before = t.update(hook("downloading", VIDEO, 1, 2))
        assert t.update({"status": "error", "info_dict": dict(VIDEO)}) == before


class TestEnds:
    def test_fail_and_cancel(self):
        t = ProgressTracker()
        t.update(hook("downloading", VIDEO, 1, 2, speed=5.0, eta=1))
        s = t.fail(Exception("ERROR: \x1b[0;31m[youtube] abc: HTTP Error 403: Forbidden\x1b[0m\nmore"))
        assert s["status"] == FAILED
        assert s["error"] == "[youtube] abc: HTTP Error 403: Forbidden"
        assert s["speed"] is None
        assert t.cancel()["status"] == CANCELLED

    def test_short_error(self):
        assert short_error(ValueError("")) == "ValueError"
        assert len(short_error("x" * 500)) == 200


class TestHelpers:
    def test_plan_and_weights(self):
        plan = stream_plan(merge_info(30, None))
        assert [(s.format_id, s.kind, s.size) for s in plan] == [("137", "video", 30), ("140", "audio", None)]
        assert stream_weights(plan) == [0.5, 0.5]  # unknown size gets the mean of the known ones
        assert stream_weights([]) == []

    def test_throttle(self):
        now = [0.0]
        th = ProgressThrottle(0.1, clock=lambda: now[0])
        a = {"status": DOWNLOADING, "stage": "video 1/2"}
        assert th.allow("x", a)
        now[0] = 0.05
        assert not th.allow("x", a)
        assert th.allow("y", a)  # per item
        assert th.allow("x", {"status": DOWNLOADING, "stage": "audio 2/2"})  # stage changed
        assert not th.allow("x", {"status": DOWNLOADING, "stage": "audio 2/2"})
        assert th.allow("x", {"status": DOWNLOADING, "stage": "audio 2/2"}, force=True)
        now[0] = 0.2
        assert th.allow("x", {"status": DOWNLOADING, "stage": "audio 2/2"})
        th.forget("x")
        assert th.allow("x", {"status": DOWNLOADING, "stage": "audio 2/2"})

    @pytest.mark.parametrize("value, text", [(None, "?"), (0, "0 B"), (1023, "1023 B"), (1536, "1.5 KB"),
                                             (48.2 * MB, "48.2 MB"), (1.25 * 1024 ** 3, "1.2 GB")])
    def test_format_bytes(self, value, text):
        assert format_bytes(value) == text

    def test_texts(self):
        assert format_eta(5) == "0:05"
        assert format_eta(750) == "12:30"
        assert format_eta(3723) == "1:02:03"
        assert format_eta(None) == ""
        assert format_speed(3.4 * MB) == "3.4 MB/s"
        assert format_speed(None) == ""
        assert format_percent(62.44) == "62.4 %"
        assert format_percent(None) == ""
        state = {"downloaded_bytes": 30.1 * MB, "total_bytes": 48.2 * MB, "speed": 3.4 * MB, "eta": 5}
        assert progress_text(state) == "30.1 / 48.2 MB · 3.4 MB/s · 0:05 left"
        assert progress_text({"downloaded_bytes": 0, "total_bytes": None}) == ""
        assert progress_text({"downloaded_bytes": 10, "total_bytes": 20}) == "10 / 20 B"

    def test_download_item(self):
        item = DownloadItem("1", "https://youtu.be/abc", title="T")
        t = ProgressTracker()
        t.set_plan(merge_info())
        item.apply(t.update(hook("downloading", VIDEO, 20 * MB, 40 * MB)) | {"id": "other"})
        assert (item.id, item.status, item.percent, item.stage) == ("1", DOWNLOADING, 40.0, "video 1/2")
        data = item.to_dict()
        assert DownloadItem.from_dict(data | {"unknown_key": 1}) == item
