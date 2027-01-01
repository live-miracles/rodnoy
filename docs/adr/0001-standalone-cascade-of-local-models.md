# A standalone app that chains local models and sends each Dub over SRT

Rodnoy replaces a human interpreter in a vMix workflow: each language's vMix already receives the Source over SRT and does its own ducking, auto-gain and noise suppression, so it only needs the translated voice. Rodnoy runs on one Windows PC with an NVIDIA GPU (developed against an RTX 3070 with 8 GB), with a delay of 3–5 s behind the speaker as the target.

It chains three local models: speech recognition (Whisper), translation (a local LLM served by Ollama) and speech synthesis (Piper). Each Dub is published over SRT through a MediaMTX that rodnoy runs, so a vMix adds it like any other SRT input. Nothing is sent to a cloud service.

## Considered Options

- **Extend konryu**: konryu mixes a Translator's voice into a Programme and sends it to Destinations, so an AI voice would fit as one more kind of Translator. Rejected: vMix already does the mixing, so konryu would add little, and konryu runs only on Linux while the GPU PC is Windows. Porting konryu's GStreamer mixer and RNNoise build to Windows was the most expensive option of all.
- **One end-to-end speech translation model** (SeamlessStreaming, Kyutai Hibiki): rejected. SeamlessStreaming is licensed for non-commercial use only and gives no control over how terms are spelled. Hibiki does not translate into Russian. A chain lets each step be swapped and lets the Term list be enforced on text.
- **NDI instead of SRT**: lower delay and discovered by vMix without setup, but sending NDI needs NDI's SDK, whose licence is awkward for a public MIT project. SRT is what the team already runs. NDI can be added later if the SRT buffer, about 0.3–0.5 s, matters.

## Consequences

- vMix expects video on an SRT input, so each Dub carries a small, low-frame-rate picture, which shows the translated text.
- A Dub's audio must never stop: silence fills the gaps between spoken phrases, so the vMix input stays live and a stopped Dub is visible at once.
- Rodnoy levels the voice itself: Piper brings every phrase to full scale, which vMix's auto-gain script, whose gain starts at 0 dB, cannot lower.
- A Dub leaves nothing out for being late. An unfinished sentence waits for its end before it is translated, and a Dub that falls behind speaks faster, up to 1.5 times, and catches up in the speaker's pauses. So during fast speech the delay can go beyond the target of 3–5 s. Phrases were once skipped after 5 s, and the listener lost whole sentences.
- Piper's current release is GPL-3, so rodnoy downloads it and runs it as a separate program rather than bundling or importing it.
- One translation model, Hy-MT3 7B, serves every Dub: two do not fit beside Whisper on 8 GB. In small tests from English into Russian, German, French, Italian, Chinese and Arabic it made few mistakes in meaning. In Russian it was about as good as YandexGPT 5 Lite, which fails in Arabic. TranslateGemma 4B got more wrong, such as “stand” for “sit” in German, and so did qwen3 8B in Russian, German and Arabic, the languages it was tried in. Native speakers have not checked this.
- Numbers from ten on go to the translation model as digits, because it got some wrong as words (72,000 became 220,000 in German). The Voice then reads digits, in Russian sometimes with the wrong case ending.
- Whisper and the LLM share the GPU's memory. On 8 GB this limits the translation model to about 8B parameters at 4-bit.
