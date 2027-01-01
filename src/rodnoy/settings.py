"""The Operator's settings, kept between runs."""

from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from rodnoy.storage import read_json, write_json

THEMES = ("dark", "light")
# The lowest and highest value of each ducking setting.
DUCKING = {
    "duck_threshold_db": (-60, 0),
    "duck_reduced_db": (-60, 0),
    "duck_full_db": (-60, 0),
    "duck_down_ms": (0, 10_000),
    "duck_silence_ms": (0, 30_000),
    "duck_up_ms": (0, 10_000),
}


@dataclass(frozen=True)
class Settings:
    source_language: str = "en"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "hf.co/tencent/Hy-MT3-7B-GGUF:Q4_K_M"
    # What the talk is about, which helps the translation model choose the right words.
    subject: str = ""
    # Whether a Dub addresses the audience politely, such as with “вы” and not “ты”.
    polite: bool = True
    srt_port: int = 8890
    # Also translate speech in other languages than the Source language.
    translate_others: bool = False
    # How the window looks, one of THEMES.
    theme: str = "dark"
    # The name of the sound device the Operator listens on; empty while none is chosen.
    headphones: str = ""
    # How loud the Operator hears each, in percent.
    source_volume: int = 50
    dub_volume: int = 50
    # Lower the Source in the headphones while the Dub speaks, as vMix does in the show.
    ducking: bool = True
    # How, as in vmix-master's Translator script. Its fade down takes longer, 900 ms, because there
    # the Dub is delayed by 800 ms.
    duck_threshold_db: int = -20
    duck_reduced_db: int = -24
    duck_full_db: int = -6
    duck_down_ms: int = 350
    duck_silence_ms: int = 2000
    duck_up_ms: int = 2000
    # The Voice of each Dub, by Target language; empty while none is chosen.
    dubs: dict[str, str] = field(default_factory=lambda: {"ru": "ru_RU-dmitri-medium"})


def load_settings(path: Path) -> Settings:
    """The saved settings; whatever is missing or has the wrong type keeps its default.

    Raises ValueError if the file holds no settings at all.
    """
    saved = read_json(path)
    if saved is None:
        return Settings()
    if not isinstance(saved, dict):
        raise ValueError(f"{path.name} holds no settings")
    defaults = asdict(Settings())
    known = {
        setting.name: saved[setting.name]
        for setting in fields(Settings)
        if type(saved.get(setting.name)) is type(defaults[setting.name])
    }
    return Settings(**known)


def save_settings(path: Path, settings: Settings) -> None:
    write_json(path, asdict(settings))
