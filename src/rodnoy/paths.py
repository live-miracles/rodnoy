"""Where rodnoy keeps its settings and the parts it downloads."""

import os
from pathlib import Path

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "rodnoy"
PARTS = HOME / "parts"
VOICES = HOME / "voices"
UPDATES = HOME / "updates"

# Each folder carries its version, so a release that pins another one downloads it anew.
MEDIAMTX_FOLDER = PARTS / "mediamtx-1.23.0"
MEDIAMTX = MEDIAMTX_FOLDER / "mediamtx.exe"
FFMPEG_FOLDER = PARTS / "ffmpeg-9.1"
FFMPEG = FFMPEG_FOLDER / "bin" / "ffmpeg.exe"
WHISPER = PARTS / "whisper-large-v3-turbo-0a363e9"
PIPER_FOLDER = PARTS / "piper"
PIPER_PYTHON = PIPER_FOLDER / "Scripts" / "python.exe"
