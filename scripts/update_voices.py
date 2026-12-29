"""Writes src/rodnoy/voices.json: the Piper Voices rodnoy offers, pinned by checksum.

Run it to pick up new Voices: `uv run scripts/update_voices.py path/to/ffmpeg.exe`.

Piper does not say whether a Voice is male or female, so this measures the pitch of its sample.
Where men's and women's pitches overlap, the lists below decide.
"""

import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np

from rodnoy.languages import LANGUAGES
from rodnoy.storage import write_json

SITE = "https://huggingface.co"
REPOSITORY = "rhasspy/piper-voices"
OUTPUT = Path(__file__).parent.parent / "src" / "rodnoy" / "voices.json"
RATE = 16_000
# Between these pitches a Voice may be either.
SURELY_MALE_BELOW_HZ = 135
SURELY_FEMALE_ABOVE_HZ = 195
NON_COMMERCIAL = re.compile(r"by-nc|not licensed for commercial|lessac", re.IGNORECASE)
MALE = {"ald", "alan", "amir", "cadu", "danny", "denis", "dmitri", "edresson", "faber"}
MALE |= {"flemishguy", "jeff", "jirka", "karlsson", "kareem", "riccardo", "rohan", "sam"}
MALE |= {"thorsten", "tom", "tugão"}
FEMALE = {"alba", "alma", "amy", "anna", "berta", "cori", "daniela", "eva_k", "irina", "jenny"}
FEMALE |= {"kathleen", "kerstin", "kristin", "lessac", "lisa", "ljspeech", "nathalie", "paola"}
FEMALE |= {"claude", "jenny_dioco", "joy", "rapunzelina", "tetiana", "upc_ona"}
FEMALE |= {"ramona", "siwis", "southern_english_female"}


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(quote(url, safe=":/?="), timeout=30) as response:
        return bytes(response.read())


def pitch(sample: bytes, ffmpeg: str) -> float:
    """The median pitch in Hz, from the autocorrelation of each voiced 64 ms."""
    command = [ffmpeg, "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(RATE)]
    sound = subprocess.run(
        [*command, "-f", "f32le", "pipe:1"], input=sample, capture_output=True, check=True
    )
    audio = np.frombuffer(sound.stdout, dtype=np.float32)
    lags = np.arange(RATE // 400, RATE // 65)
    pitches = []
    for start in range(0, len(audio) - 1024, 512):
        frame = audio[start : start + 1024] - audio[start : start + 1024].mean()
        power = np.fft.irfft(np.abs(np.fft.rfft(frame, 2048)) ** 2)
        if power[0] > 1 and power[lags].max() > 0.5 * power[0]:
            pitches.append(RATE / lags[power[lags].argmax()])
    return float(np.median(pitches))


def gender(name: str, hertz: float) -> str:
    if hertz < SURELY_MALE_BELOW_HZ or name in MALE:
        return "male"
    if hertz > SURELY_FEMALE_ABOVE_HZ or name in FEMALE:
        return "female"
    guess = "male" if hertz < (SURELY_MALE_BELOW_HZ + SURELY_FEMALE_ABOVE_HZ) / 2 else "female"
    print(f"Listen to {name} ({hertz:.0f} Hz) and add it to a list; guessed {guess}", flush=True)
    return guess


def describe(
    voice: dict[str, Any], files: dict[str, dict[str, Any]], ffmpeg: str, base: str
) -> dict[str, Any] | None:
    model = next(path for path in voice["files"] if path.endswith(".onnx"))
    folder = model.rpartition("/")[0]
    settings = fetch(f"{base}/{model}.json")
    if json.loads(settings).get("phoneme_type", "espeak") != "espeak":
        # Needs more Python packages than rodnoy installs.
        return None
    sample = f"{folder}/samples/speaker_0.mp3"
    card = fetch(f"{base}/{folder}/MODEL_CARD").decode()
    licence = re.search(r"\* License: *(.+)", card)
    licence_text = licence.group(1).replace("*", "").strip() if licence else "Unknown"
    hertz = pitch(fetch(f"{base}/{sample}"), ffmpeg)
    return {
        "key": voice["key"],
        "language": voice["language"]["family"],
        "region": voice["language"]["country_english"],
        "name": voice["name"].replace("_", " ").title(),
        "quality": voice["quality"],
        "gender": gender(voice["name"], hertz),
        "licence": licence_text,
        "non_commercial": NON_COMMERCIAL.search(licence_text) is not None,
        "model": model,
        "size": files[model]["size"],
        "model_sha256": files[model]["lfs"]["oid"],
        "settings_sha256": hashlib.sha256(settings).hexdigest(),
        "sample": sample,
    }


def list_files(revision: str, language: str) -> list[dict[str, Any]]:
    """The files of one language's Voices; the answer comes in pages."""
    url = f"{SITE}/api/models/{REPOSITORY}/tree/{revision}/{language}?recursive=true"
    found: list[dict[str, Any]] = []
    while url:
        with urllib.request.urlopen(url, timeout=30) as response:
            found += json.load(response)
            following = re.search(r'<([^>]+)>; rel="next"', response.headers.get("Link", ""))
            url = following.group(1) if following else ""
    return found


def main() -> None:
    ffmpeg = sys.argv[1]
    revision = json.loads(fetch(f"{SITE}/api/models/{REPOSITORY}"))["sha"]
    base = f"{SITE}/{REPOSITORY}/resolve/{revision}"
    catalogue = json.loads(fetch(f"{base}/voices.json")).values()
    wanted = [
        voice
        for voice in catalogue
        if voice["language"]["family"] in LANGUAGES and voice["num_speakers"] == 1
    ]
    languages = {voice["language"]["family"] for voice in wanted}
    with ThreadPoolExecutor(12) as pool:
        listings = pool.map(lambda language: list_files(revision, language), languages)
        files = {file["path"]: file for listing in listings for file in listing}
        voices = pool.map(lambda voice: describe(voice, files, ffmpeg, base), wanted)
        kept = sorted(
            (voice for voice in voices if voice is not None), key=lambda voice: voice["key"]
        )
    write_json(OUTPUT, {"base": base, "voices": kept})
    print(f"{len(kept)} Voices")


if __name__ == "__main__":
    main()
