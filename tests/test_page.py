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


def test_every_live_dub_is_received_before_anyone_listens(browser: Browser) -> None:
    with open_window(browser, "live") as window:
        asked: set[str] = set()
        window.page.on("request", lambda request: asked.add(request.url.rpartition("/listen/")[2]))
        window.settle()
        name = window.page.locator("#headphones option").nth(1).text_content()
        window.backend.app.choose_headphones(name or "")
        window.settle()
        window.page.wait_for_timeout(500)

        assert {"source", "ru", "de"} <= asked
        # Not the Dub that is stopped.
        assert "es" not in asked
        button = window.page.locator("#listen-ru button")
        expect(button).to_have_attribute("aria-pressed", "false")
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")


def test_ducking_is_changed_and_a_wrong_value_goes_back(browser: Browser) -> None:
    with open_window(browser, "idle") as window:
        window.settle()
        window.show("settings")
        level = window.page.locator('[name="duck_reduced_db"]')
        expect(level).to_have_value("-24")
        level.fill("-30")
        level.blur()
        window.settle()
        assert window.backend.app.state()["settings"]["duck_reduced_db"] == -30

        level.fill("5")
        level.blur()
        expect(level).to_have_value("-30")

        window.page.locator("#ducking").click()
        expect(level).to_be_hidden()


def test_the_source_is_seen_and_metered_without_headphones(browser: Browser) -> None:
    with open_window(browser, "live") as window:
        asked: list[str] = []
        window.page.on("request", lambda request: asked.append(request.url))
        window.settle()
        window.page.wait_for_timeout(500)

        expect(window.page.locator("#preview-meter")).to_be_visible()
        assert {url.rpartition("localhost/")[2] for url in asked} >= {
            "listen/source",
            "preview/source",
        }
        # A Dub is only received to be heard, and there is nothing to hear it on.
        assert not any(url.endswith("listen/ru") for url in asked)


def test_the_preview_goes_with_the_source(browser: Browser) -> None:
    with open_window(browser, "idle") as window:
        window.settle()
        expect(window.page.locator("#preview")).to_be_hidden()

        window.backend.engine.source_live = True

        expect(window.page.locator("#preview")).to_be_visible()
        expect(window.page.locator("#source-text")).to_have_text("Source is live")
