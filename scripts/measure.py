"""Measures rodnoy on the GPU PC, for the report on delay and models.

While a Dub runs beside vMix, `uv run scripts/measure.py dub --minutes 10` prints how long each
step of the phrases took, and the GPU memory and CPU use meanwhile.

`uv run scripts/measure.py models talk.txt qwen3:8b other:7b` translates each line of a text into
Russian with each model, with the PC's own Term list, and prints the time and the texts to compare.
"""

import argparse
import io
import re
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from rodnoy import paths
from rodnoy.settings import load_settings
from rodnoy.terms_file import load_terms
from rodnoy.translate import TranslationError, Translator

STEPS = ("pause", "Whisper", "translation", "Voice")


def table(rows: dict[str, list[float]], unit: str) -> None:
    print("\n| | median | 95th percentile | longest |\n|---|---|---|---|\n", end="")
    for name, values in rows.items():
        # With one value, quantiles has nothing to divide.
        high = (
            statistics.quantiles(values, n=20, method="inclusive")[-1]
            if len(values) > 1
            else values[0]
        )
        middle = statistics.median(values)
        print(f"| {name} | {middle:.2f} {unit} | {high:.2f} {unit} | {max(values):.2f} {unit} |")


def read_phrases(log: str) -> tuple[dict[str, list[float]], int]:
    """The seconds of each step, from rodnoy's log, and how many phrases were left out."""
    steps: dict[str, list[float]] = defaultdict(list)
    for step in STEPS:
        steps[step] = [float(found) for found in re.findall(rf"{step} ([\d.]+) s", log)]
    steps["from the speaker's pause to the Dub"] = [
        float(found) for found in re.findall(r"spoken ([\d.]+) s behind", log)
    ]
    return {name: values for name, values in steps.items() if values}, log.count("left out")


def ask(*command: str) -> list[float]:
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return [float(number) for number in re.findall(r"[\d.]+", result.stdout)]


def measure_dub(minutes: float) -> None:
    log = paths.HOME / "rodnoy.log"
    before = log.stat().st_size
    memory, gpu, cpu = [], [], []
    deadline = time.monotonic() + minutes * 60
    while time.monotonic() < deadline:
        used, busy = ask(
            "nvidia-smi",
            "--query-gpu=memory.used,utilization.gpu",
            "--format=csv,noheader,nounits",
        )[:2]
        memory.append(used)
        gpu.append(busy)
        cpu += ask(
            *("powershell", "-NoProfile", "-Command"),
            "(Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average",
        )
        time.sleep(2)
    with log.open("rb") as file:
        # The log starts again when it is full.
        file.seek(before if log.stat().st_size >= before else 0)
        steps, skipped = read_phrases(file.read().decode())
    if not steps:
        sys.exit("No phrase was dubbed meanwhile")
    table(steps, "s")
    print(f"\nPhrases left out: {skipped}")
    table({"GPU memory": memory}, "MiB")
    table({"GPU use": gpu, "CPU use": cpu}, "%")


def compare_models(text: Path, models: Sequence[str]) -> None:
    settings = load_settings(paths.HOME / "settings.json")
    terms = load_terms(paths.HOME / "terms.json")
    phrases = [line for line in text.read_text(encoding="utf-8").splitlines() if line.strip()]
    seconds: dict[str, list[float]] = defaultdict(list)
    translations: dict[str, list[str]] = {phrase: [] for phrase in phrases}
    for model in models:
        translator = Translator(
            settings.ollama_url,
            model,
            settings.source_language,
            "ru",
            settings.subject,
            settings.polite,
        )
        translator.load()
        missing = 0
        for phrase in phrases:
            started = time.monotonic()
            try:
                translation = translator.translate(phrase, terms)
            except TranslationError as error:
                translation = f"[{error}]"
            seconds[model].append(time.monotonic() - started)
            missing += len(terms.missing(phrase, translation, "ru"))
            translations[phrase].append(translation)
        translator.release()
        print(f"{model}: {missing} terms not spelled as listed")
    table(seconds, "s")
    for phrase, results in translations.items():
        print(f"\n**{phrase}**\n")
        for model, translation in zip(models, results, strict=True):
            print(f"- {model}: {translation}")


def main() -> None:
    if isinstance(sys.stdout, io.TextIOWrapper):
        # A Windows console's own encoding lacks Cyrillic.
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    dub = commands.add_parser("dub")
    dub.add_argument("--minutes", type=float, default=10)
    models = commands.add_parser("models")
    models.add_argument("text", type=Path)
    models.add_argument("model", nargs="+")
    options = parser.parse_args()
    if options.command == "dub":
        measure_dub(options.minutes)
    else:
        compare_models(options.text, options.model)


if __name__ == "__main__":
    main()
