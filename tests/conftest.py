import os
import shutil
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))

# Test temp folders go on D: when it exists (C: is small); removed after the run.
D_TEMP = Path("D:/ClaudeTemp/youtube-downloader/pytest")


def pytest_configure(config):
    if not config.option.basetemp and Path("D:/").exists():
        D_TEMP.parent.mkdir(parents=True, exist_ok=True)
        config.option.basetemp = str(D_TEMP)


def pytest_unconfigure(config):
    if config.option.basetemp and Path(config.option.basetemp) == D_TEMP and os.environ.get("KEEP_TEST_TEMP") != "1":
        shutil.rmtree(D_TEMP, ignore_errors=True)
