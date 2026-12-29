"""Where rodnoy keeps its settings and the parts it downloads."""

import os
from pathlib import Path

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "rodnoy"
PARTS = HOME / "parts"
VOICES = HOME / "voices"
UPDATES = HOME / "updates"

# Each folder carries its version, so a release that pins another one downloads it anew.
MEDIAMTX_VERSION = "1.23.0"
MEDIAMTX_FOLDER = PARTS / f"mediamtx-{MEDIAMTX_VERSION}"
MEDIAMTX = MEDIAMTX_FOLDER / "mediamtx.exe"
FFMPEG_VERSION = "9.1"
FFMPEG_FOLDER = PARTS / f"ffmpeg-{FFMPEG_VERSION}"
FFMPEG = FFMPEG_FOLDER / "bin" / "ffmpeg.exe"
WHISPER_REVISION = "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"
WHISPER = PARTS / f"whisper-large-v3-turbo-{WHISPER_REVISION[:7]}"
PIPER_FOLDER = PARTS / "piper"
PIPER_PYTHON = PIPER_FOLDER / "Scripts" / "python.exe"
