# A small installer, with large parts downloaded on first run

Rodnoy needs about 4 GB of parts besides its own code: NVIDIA's CUDA libraries and other Python packages for Whisper (about 2 GB), the Whisper model (about 1.5 GB), MediaMTX and ffmpeg, Piper, and one Voice per Target language. Bundled, the installer would be gigabytes in size, and every update would download it again.

The installer therefore holds only rodnoy's code and [uv](https://docs.astral.sh/uv/). On first run, a setup screen downloads what is missing into `%LOCALAPPDATA%\rodnoy`, with a progress bar per part:

- **Python packages, CUDA wheels included:** uv installs them from the repository's lock file, which pins each package's version and checksum.
- **Piper** is a Python package too, so uv installs it the same way, but from a lock file and into an environment of its own (`piper/`), because rodnoy runs it as a separate program (ADR 0001).
- **Everything else** (the Whisper model, MediaMTX, ffmpeg and Voices): rodnoy downloads it from URLs whose version and SHA-256 are pinned in the repository, resumes broken downloads, and refuses a file whose checksum differs.
- **The translation model** stays in Ollama, which rodnoy asks to pull it.

Updates replace only the small app; downloaded parts are kept, and a new release that pins a different version downloads only that part.

## Considered Options

- **One installer with everything** (as with Electron apps): rejected for its size, and because each update would download it all again.
- **Rodnoy's own downloader for Python packages too:** rejected. uv already resolves, verifies and caches them, so rodnoy writes a downloader only for files that are not Python packages.

## Consequences

- The first run needs internet and takes a while, so a PC is set up before a show, not during it.
- A small launcher, `rodnoy.exe`, installs Python and the few packages the window needs before the setup screen can appear.
- A PC without internet is set up by copying `%LOCALAPPDATA%\rodnoy` from one that has everything; rodnoy finds the parts and downloads nothing. Python environments do not survive being moved, so uv's caches stay in that folder, and rodnoy puts the packages in place from them again.
- Updates are offered at start-up, downloaded and installed only when the Operator clicks, and never while a Dub runs.
