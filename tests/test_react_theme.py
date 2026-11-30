"""The header's colour theme (web/ui/src/state/theme.ts): the system's by default ("Auto"), or light or dark
whatever the system says, one button stepping through them, remembered in this browser, the stylesheet's tokens and the charts following it."""

from __future__ import annotations

import pytest

from tests.test_react_pages import WAIT, browser, site, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

LIGHT_BG, DARK_BG = "#ffffff", "#171a1d"


def bg(pg) -> str:
    return pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()").lower()


def test_light_chosen_on_a_dark_system_and_dark_on_a_light_one(browser, site):
    ctx = browser.new_context(color_scheme="dark", viewport={"width": 1400, "height": 900})
    pg = ctx.new_page()
    errs: list[str] = []
    pg.on("pageerror", lambda e: errs.append(f"page error: {e}"))
    pg.goto(site + "/goals", wait_until="load")
    choice = pg.locator("#when button[data-theme-choice]")
    choice.wait_for(timeout=WAIT)
    assert choice.get_attribute("data-theme-choice") == "system" and choice.inner_text() == "Auto"
    assert bg(pg) == DARK_BG                                             # the system's dark by default
    choice.click()                                                       # Auto, then Light
    assert bg(pg) == LIGHT_BG and choice.inner_text() == "Light"
    assert pg.evaluate("document.documentElement.dataset.theme") == "light"
    pg.reload(wait_until="load")                                         # remembered by this browser, from first paint
    assert bg(pg) == LIGHT_BG
    pg.locator("#when button[data-theme-choice='light']").click()        # Light, then Dark
    assert bg(pg) == DARK_BG and pg.evaluate("document.documentElement.dataset.theme") == "dark"
    pg.locator("#when button[data-theme-choice='dark']").click()         # Dark, then Auto: the system's again
    assert bg(pg) == DARK_BG and pg.evaluate("document.documentElement.dataset.theme") is None
    ctx.close()

    ctx = browser.new_context(color_scheme="light", viewport={"width": 1400, "height": 900})
    pg = ctx.new_page()
    pg.goto(site + "/goals", wait_until="load")
    pg.locator("#when button[data-theme-choice]").wait_for(timeout=WAIT)
    assert bg(pg) == LIGHT_BG
    pg.locator("#when button[data-theme-choice]").click()                # Light: no change on a light system
    pg.locator("#when button[data-theme-choice='light']").click()        # Dark, whatever the system says
    assert bg(pg) == DARK_BG
    pg.wait_for_timeout(1000)
    assert errs == []
    ctx.close()
