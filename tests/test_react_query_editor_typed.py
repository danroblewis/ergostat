"""The Query page's box (docs/proposals/model-algebra.md 20; modelquery/complete.py, analyse.py): Tab takes what the
type held at the cursor allows (a singular's names, the words after a noun), and the analyser's findings are said with
their severity, an error, a warning (today's model over past data), a note (a better spelling)."""

from __future__ import annotations

import pytest

from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401
from tests.test_react_query_page import box, site  # noqa: F401

pytestmark = pytest.mark.slow


def test_tab_completes_what_the_type_allows(browser, site):  # noqa: F811
    url, _ = site
    pg = opened(browser, url + "/query?q=")   # (an empty box: else it opens on $system)
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type("all | goals stu")
    pg.locator(".cm-tooltip-autocomplete li[aria-selected]", has_text="stuck").wait_for(timeout=WAIT)
    pg.keyboard.press("Tab")
    pg.wait_for_function("() => document.querySelector('.query-box .cm-content')?.innerText.includes('goals stuck')",
                         timeout=WAIT)
    pg.keyboard.type(" | as ")
    pg.wait_for_function("() => document.querySelector('.cm-tooltip-autocomplete')?.textContent.includes('control')",
                         timeout=WAIT)
    shown = pg.locator(".cm-tooltip-autocomplete li").all_inner_texts()
    assert not any(t.startswith("log") or t.startswith("transcript") for t in shown), shown   # (a slice: no log)
    pg.keyboard.type("contr")
    pg.locator(".cm-tooltip-autocomplete li[aria-selected]", has_text="control").wait_for(timeout=WAIT)
    pg.keyboard.press("Tab")
    pg.wait_for_function("() => document.querySelector('.query-box .cm-content')?.innerText.trim().endsWith('as control')",
                         timeout=WAIT)
    assert box(pg) == "all | goals stuck | as control"
    assert settled(pg) == []
    pg.close()


def test_the_findings_are_said_with_their_severity(browser, site):  # noqa: F811
    url, _ = site
    pg = opened(browser, url + "/query?q=")   # (an empty box: else it opens on $system)
    pg.locator(".query-box .cm-content").click()
    pg.keyboard.type("all | where kind = goal | as table")
    pg.keyboard.press("Escape")
    note = pg.locator("[data-testid='qe-diagnostic'][data-severity='info']")
    note.wait_for(timeout=WAIT)
    assert note.inner_text().startswith("Note: ") and "is written goals" in note.inner_text()
    pg.locator(".query-box .cm-lintRange-info").first.wait_for(timeout=WAIT)
    pg.keyboard.press("ControlOrMeta+a")
    pg.keyboard.type("all | as of 2026-12-01 | goals | as table")
    pg.keyboard.press("Escape")
    warn = pg.locator("[data-testid='qe-diagnostic'][data-severity='warning']")
    warn.wait_for(timeout=WAIT)
    assert warn.inner_text().startswith("Warning: ") and "today's model" in warn.inner_text()
    pg.keyboard.press("ControlOrMeta+a")
    pg.keyboard.type("all | goal nosuch | as table")
    pg.keyboard.press("Escape")
    err = pg.locator("[data-testid='qe-problem']")
    err.wait_for(timeout=WAIT)
    assert err.inner_text() == "Error: nosuch is not a goal of the model"
    assert settled(pg) == []
    pg.close()
