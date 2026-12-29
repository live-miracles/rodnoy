# Rodnoy

Local AI dubbing of a live programme. Rodnoy listens to a live **Source** over SRT, recognises the speech, translates it and speaks the translation, sending one **Dub** per language over SRT, ready to add as an input in vMix. All models run on your own Windows PC: nothing goes to a cloud service.

*Родной язык*: "native language" in Russian.

**Status: early.** The repository is set up; the app is being built. The first goal is English to Russian, 3–5 s behind the speaker.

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

vMix does the rest: ducking the Source under the Dub, auto-gain and noise suppression.

## Requirements

- Windows 10 or 11, 64-bit
- An NVIDIA GPU with 8 GB of memory or more
- [Ollama](https://ollama.com), on the same PC or reachable over the network

## Develop

Install [uv](https://docs.astral.sh/uv/), then:

```sh
uv sync
git config core.hooksPath .githooks   # format, lint and type check before each commit
uv run rodnoy
```

| Task | Command |
|---|---|
| Format | `uv run ruff format` |
| Lint | `uv run ruff check` |
| Type check | `uv run ty check` |
| Test | `uv run pytest` |

## Licence

MIT. Rodnoy downloads some tools at first run, such as Piper, which come under their own licences.
