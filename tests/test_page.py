import re
from collections.abc import Iterator

import pytest
from fake_window import SCENES, WEB, actions, open_window
from playwright.sync_api import Browser, expect, sync_playwright


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        # Edge is part of Windows, and the app's window is Edge inside.
        browser = playwright.chromium.launch(
            channel="msedge", args=["--use-fake-device-for-media-stream"]
        )
        yield browser
        browser.close()


@pytest.mark.parametrize("scene", SCENES)
def test_every_screen_opens_without_errors(browser: Browser, scene: str) -> None:
    with open_window(browser, scene) as window:
        window.settle()
        for button in window.page.locator("nav button:visible").all():
            button.click()
            expect(window.page.locator(".screen:visible h2")).to_have_text(button.inner_text())
        window.settle()
        assert window.errors == []
        expect(window.page.locator("#message")).to_be_hidden()


def test_a_scene_reaches_the_page(browser: Browser) -> None:
    with open_window(browser, "live") as window:
        expect(window.page.locator("#dub-ru .status")).to_have_text("Live")
        expect(window.page.locator("#transcript .phrase")).to_have_count(3)


def test_the_page_waits_for_functions_that_arrive_late(browser: Browser) -> None:
    with open_window(browser, "idle", api_delay_ms=500) as window:
        window.settle()
        assert window.errors == []
        expect(window.page.locator("#message")).to_be_hidden()
        assert window.page.locator("#voice-rows tr").count() > 0


def test_the_page_calls_only_what_rodnoy_offers() -> None:
    called: set[str] = set()
    for script in WEB.glob("*.js"):
        text = script.read_text(encoding="utf-8")
        # The first argument, which may choose between two names.
        for argument in re.findall(r"\bcall\(([^,)]*)", text):
            called.update(re.findall(r'"(\w+)"', argument))
        called.update(re.findall(r"pywebview\.api\.(\w+)\(", text))
    assert {"state", "start", "play_file"} <= called
    assert called <= set(actions())


def test_a_refusal_is_shown(browser: Browser) -> None:
    with open_window(browser, "idle") as window:
        window.settle()
        window.show("terms")
        window.page.get_by_label("Term", exact=True).last.fill("Sadhana")
        window.page.keyboard.press("Tab")
        expect(window.page.locator("#message")).to_have_text("“Sadhana” is in the list twice")


def test_the_headphones_menu_shows_the_choice_at_once(browser: Browser) -> None:
    with open_window(browser, "idle") as window:
        window.settle()
        window.show("settings")
        menu = window.page.locator("#headphones")
        name = menu.locator("option").nth(1).inner_text()
        menu.focus()
        menu.select_option(name)
        window.settle()
        expect(menu).to_have_value(name)
        assert window.backend.app.state()["settings"]["headphones"] == name
