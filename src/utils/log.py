import logging
import sys
from logging.handlers import RotatingFileHandler

LOG_FILE = "youtube_downloader.log"


def setup_logging():
    """Log to youtube_downloader.log (working directory) and log uncaught exceptions."""
    logger = logging.getLogger("ytdl")
    if logger.handlers:
        return logger
    logger.setLevel(logging.DEBUG)
    handler = RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(message)s"))
    logger.addHandler(handler)

    def excepthook(exc_type, exc, tb):
        logger.critical("Uncaught exception", exc_info=(exc_type, exc, tb))

    sys.excepthook = excepthook
    logger.info("Logging started")
    return logger


class YtdlpLogger:
    """Adapter so yt-dlp's own messages end up in the log file."""

    def __init__(self):
        self.log = logging.getLogger("ytdl.yt_dlp")

    def debug(self, msg):
        self.log.debug(msg)

    def info(self, msg):
        self.log.info(msg)

    def warning(self, msg):
        self.log.warning(msg)

    def error(self, msg):
        self.log.error(msg)
