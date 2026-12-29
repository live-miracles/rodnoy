"""Where rodnoy keeps its settings and the parts it downloads."""

import os
from pathlib import Path

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "rodnoy"
SETTINGS = HOME / "settings.json"
TERMS = HOME / "terms.json"
PARTS = HOME / "parts"
VOICES = HOME / "voices"

MEDIAMTX = PARTS / "mediamtx-1.23.0" / "mediamtx.exe"
FFMPEG = PARTS / "ffmpeg-9.1" / "bin" / "ffmpeg.exe"
PIPER_PYTHON = PARTS / "piper-1.9.3" / "Scripts" / "python.exe"
WHISPER = PARTS / "whisper-large-v3-turbo"
