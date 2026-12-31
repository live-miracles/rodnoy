"""Pictures of the window in any state, without a GPU, Ollama or a Source.

`uv run scripts/screenshots.py` shows every screen of the scene `live`, each in a PNG of its own
and together in `sheet.png`. The options choose others: `--help` lists them.
"""

import argparse
import io
import logging
import sys
from base64 import b64encode
from itertools import product
from pathlib import Path

from playwright.sync_api import Browser, sync_playwright

sys.path.insert(0, str(Path(__file__).parents[1] / "tests"))

from fake_window import SCENES, open_window

OUT = Path(__file__).parents[1] / "build" / "screenshots"
SCREENS = ("dubs", "languages", "terms", "settings", "setup")


def main() -> None:
    # The console's own encoding lacks the Cyrillic that an error may quote.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    # The scenes have failures in them, which rodnoy logs.
    logging.disable()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", nargs="+", choices=SCENES, default=["live"])
    parser.add_argument("--screen", nargs="+", choices=SCREENS, default=SCREENS)
    parser.add_argument("--theme", nargs="+", choices=("dark", "light"), default=["dark"])
    parser.add_argument("--size", nargs="+", type=_size, default=[(1280, 800)], metavar="WxH")
    parser.add_argument("--out", type=Path, default=OUT)
    options = parser.parse_args()
    options.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        files: list[Path] = []
        for scene, theme, size in product(options.scene, options.theme, options.size):
            files += _shoot(browser, scene, theme, size, options.screen, options.out)
        if len(files) > 1:
            files.append(_sheet(browser, files, options.out / "sheet.png"))
        browser.close()
    print(*files, sep="\n")


def _size(text: str) -> tuple[int, int]:
    width, height = text.split("x")
    return int(width), int(height)


def _shoot(
    browser: Browser, scene: str, theme: str, size: tuple[int, int], screens: list[str], out: Path
) -> list[Path]:
    files = []
    with open_window(browser, scene, theme=theme, size=size) as window:
        window.settle()
        for screen in screens:
            if not window.page.locator(f'nav [data-screen="{screen}"]').is_visible():
                print(f"{scene} has no screen {screen}")
                continue
            window.show(screen)
            window.settle()
            file = out / f"{scene}-{screen}-{theme}-{size[0]}x{size[1]}.png"
            window.page.screenshot(path=file)
            files.append(file)
        for error in window.errors:
            print(f"Error in {scene}: {error}")
    return files


def _sheet(browser: Browser, files: list[Path], target: Path) -> Path:
    figures = "".join(
        f"<figure><figcaption>{file.stem}</figcaption>"
        f'<img src="data:image/png;base64,{b64encode(file.read_bytes()).decode()}"></figure>'
        for file in files
    )
    page = browser.new_page(viewport={"width": 1560, "height": 100})
    page.set_content(
        "<!doctype html><style>body { margin: 8px; display: grid; gap: 8px; "
        "grid-template-columns: 1fr 1fr; font: 14px sans-serif }"
        "figure { margin: 0 } img { width: 100% }</style>" + figures
    )
    page.screenshot(path=target, full_page=True)
    page.close()
    return target


if __name__ == "__main__":
    main()
