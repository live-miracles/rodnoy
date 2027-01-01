# Rodnoy

Local AI dubbing of a live programme. Rodnoy listens to a live **Source** over SRT, recognises the speech, translates it and speaks the translation, sending one **Dub** per language over SRT, ready to add as an input in vMix. All models run on your own Windows PC: nothing goes to a cloud service.

_Родной язык_: "native language" in Russian.

**Status: early.** English to Russian works, 2–3 s behind the end of each phrase on a Quadro RTX 4000. It has not been used in a show yet. Rodnoy translates whole sentences and never leaves one out for being late: when it falls behind, the Dub speaks faster and catches up in the speaker's pauses, so it can be 8–10 s behind for a while.

Terms are defined in [GLOSSARY.md](GLOSSARY.md). Architecture decisions are in [docs/adr](docs/adr).

## How it fits together

```
encoder or vMix ──SRT──► MediaMTX ──► rodnoy
                                       speech recognition (Whisper, on the GPU)
                                       → translation (a local LLM in Ollama), keeping the Term list's spellings
                                       → speech synthesis (Piper, on the CPU)
                 MediaMTX ◄──SRT── one Dub per Target language: voice + translated text as a picture
                    │
   vMix: Add Input → SRT → srt://<rodnoy-pc>:8890?streamid=read:<language>
```

To try rodnoy without a live feed, choose a sound or video file under **Test file** on the Dubs screen and play it. It is sent on a loop in place of the live feed, and is refused while a live Source is connected.

While there is a Source, the Dubs screen shows a small preview of it, with its left and right levels.

To hear the Source or a Dub, choose your headphones under **Settings** and press **Listen** on its card. You hear what rodnoy offers to vMix, about a second late. Rodnoy receives every live Dub muted, so listening starts at once. While you listen to the Source and a Dub together, the Source is lowered whenever the Dub speaks, about as in the final mix; the levels and times are under **Settings**, where it can also be turned off. Rodnoy never plays on the Windows default device, so that a Dub does not end up in a show.

Every phrase of a Dub has its highest peak at about −5.5 dB, so it needs no auto-gain in vMix. vMix does the rest, such as ducking the Source under the Dub.

The Term list travels between PCs as a CSV file: a `term` column, `variants` separated by semicolons, one column per language code (`ru`), and optionally `ru pronunciation`.

## Requirements

- Windows 10 or 11, 64-bit
- An NVIDIA GPU with 8 GB of memory or more
- [Ollama](https://ollama.com), on the same PC or reachable over the network

## Install

Run `rodnoy-setup-….exe` from the [latest release](https://github.com/live-miracles/rodnoy/releases/latest). On first start, the Setup screen downloads about 4 GB. Do this before the day of a show.

The translation model is Tencent's Hy-MT3 7B (5.2 GB), which the Setup screen asks Ollama to download. Another one can be set under **Settings**; a PC that already has settings keeps its model until it is changed there. Set the **Subject of the talk** there too, such as “yoga and meditation”: it helps the model choose the right words. Another switch there chooses between the polite and the familiar “you”, such as “вы” and “ты”.

Everything is kept in `%LOCALAPPDATA%\rodnoy`. To set up a PC without internet, install rodnoy there and copy that folder from a PC that is set up; Ollama and its model are separate. If something goes wrong, `rodnoy.log` in that folder says more.

## Develop

Install [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org) 26, which only the checks need, then:

```sh
uv sync --extra models                # speech recognition and CUDA included
npm ci                                # Biome and oxlint, for the checks
git config core.hooksPath .githooks   # format, lint and type check before each commit
uv run rodnoy                         # its Setup screen gets the other parts
```

While working on it, run `.\dev` instead. A saved page file (`web/`) reloads the page, and Dubs carry on; a saved Python file restarts rodnoy. Ctrl+C ends it.

| Task                                                                        | Command                                              |
| --------------------------------------------------------------------------- | ---------------------------------------------------- |
| Format Python                                                               | `uv run ruff format`                                 |
| Format the page, Markdown, JSON and YAML                                    | `npm run format`                                     |
| Lint Python                                                                 | `uv run ruff check`                                  |
| Lint the page                                                               | `npm run lint`                                       |
| Type check                                                                  | `uv run ty check`                                    |
| Test                                                                        | `uv run pytest`                                      |
| See the window in any state                                                 | `uv run scripts/screenshots.py --help`               |
| Build the installer (needs [Inno Setup](https://jrsoftware.org/isinfo.php)) | `installer/build.ps1`                                |
| Pick up new Voices                                                          | `uv run scripts/update_voices.py path/to/ffmpeg.exe` |
| Measure delay, GPU and models                                               | `uv run scripts/measure.py --help`                   |

To release, set the same version in `pyproject.toml` and `src/rodnoy/__init__.py`, run `uv lock`, and push the tag `v<version>`: GitHub Actions publishes the installer, and running copies offer it as an update.

## Licence

MIT. Rodnoy downloads some tools at first run, such as Piper, which come under their own licences.
