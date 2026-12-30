"""Run rodnoy and take up changes as files are saved. Run as `.\\dev`."""

import os
from pathlib import Path

from watchfiles import PythonFilter, run_process

from rodnoy.__main__ import main

if __name__ == "__main__":
    # With this set, rodnoy reloads its own page, so only Python changes need a restart.
    os.environ["RODNOY_DEV"] = "1"
    source = Path(__file__).parents[1] / "src" / "rodnoy"
    run_process(source, target=main, watch_filter=PythonFilter())
