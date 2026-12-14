"""Every Inbox entry of a kind's page, on the page (SPEC §4f, *Every item of a kind*): an entry's page edited in place
offers this entry only, every entry of its kind (change, request, ...), every entry, and every item of every materialization.
Saved for every change entry, another change entry draws it and an entry of another kind does not; Save for every entry
(the built-in materialization's own show, under `pages: ergostat.inbox: show:`) is written, not refused. Over the Story 1
fixture with Story 3's goal stuck (`--held`: two change entries waiting), and a request entry added; AI off.

It needs Playwright and a Chromium, as the smoke suite (tests/test_react_pages.py) does."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

from ergostat import web
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (browser: the module's fixture)
from tests.test_react_project_pages import editing, saved

pytestmark = [pytest.mark.slow, pytest.mark.skipif(not web.server.STATIC.joinpath("app", "index.html").is_file(),
                                                   reason="the React page is not built")]

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)

EVENTS = ".panel[aria-label='Its events']"


@pytest.fixture
def site(tmp_path):
    p = story1.build(tmp_path / "chirp", time.time(), held=True)
    p.events.add("ergostat.inbox.asked", item="ergostat.inbox/request/r1", source="ergostat",
                 data={"kind": "request", "summary": "a request of another kind", "asked": time.time() - 60, "round": 1})
    changes = sorted({e["item"].split("/", 1)[1] for e in p.events.query(n=None, type="ergostat.inbox.asked")
                      if e["item"].startswith("ergostat.inbox/change/")})
    assert len(changes) >= 2
    server, url = web.serve(p, 0)
    try:
        yield p, url, changes
    finally:
        server.shutdown()
        server.server_close()


def test_an_entry_saved_for_every_entry_of_its_kind_is_drawn_on_another_of_that_kind_only(browser, site):
    p, url, (one, two, *_) = site
    pg = opened(browser, f"{url}/ergostat.inbox/{one}")
    pg.locator(EVENTS).wait_for(timeout=WAIT)
    bar = editing(pg)
    assert bar.locator("button[data-save=item]").inner_text() == f"Save for this entry only ({one})"
    assert bar.locator("button[data-save=kind]").inner_text() == "Save for every change entry"
    assert bar.locator("button[data-save=one]").inner_text() == "Save for every entry"
    assert bar.locator("button[data-save=every]").inner_text() == "Save for every item of every materialization"
    pg.get_by_role("button", name="Remove Its events").click()
    bar.locator("button[data-save=kind]").click()
    saved(pg)
    text = Path(p.model.path).read_text()
    assert "\npages:\n  ergostat.inbox:\n    kinds:\n      change:\n" in text and "\n    show:\n" not in text

    pg.goto(f"{url}/ergostat.inbox/{two}")                               # another change entry: drawn without it
    pg.locator(".panel").first.wait_for(timeout=WAIT)
    bar = editing(pg)
    assert bar.get_by_test_id("drawn-from").inner_text() == "drawn from: every change entry's"
    assert pg.locator(EVENTS).count() == 0
    bar.get_by_role("button", name="Cancel").click()

    pg.goto(f"{url}/ergostat.inbox/request/r1")                          # a request entry: as it was
    pg.locator(EVENTS).wait_for(timeout=WAIT)
    bar = editing(pg)
    assert bar.locator("button[data-save=kind]").inner_text() == "Save for every request entry"
    assert bar.get_by_test_id("drawn-from").inner_text() == "drawn from: ergostat's default page for ergostat.inbox items"
    bar.get_by_role("button", name="Cancel").click()

    pg.goto(f"{url}/ergostat.inbox/{one}")                               # this entry's own still beats its kind's
    pg.locator(".panel").first.wait_for(timeout=WAIT)
    bar = editing(pg)
    bar.locator("button[data-save=item]").click()
    saved(pg)
    pg.wait_for_timeout(1500)
    bar = editing(pg)
    assert bar.get_by_test_id("drawn-from").inner_text() == "drawn from: this item's own"
    bar.get_by_role("button", name="Cancel").click()
    assert settled(pg) == []
    pg.close()


def test_save_for_every_entry_is_written_not_refused(browser, site):
    p, url, (one, *_) = site
    pg = opened(browser, f"{url}/ergostat.inbox/{one}")
    pg.locator(EVENTS).wait_for(timeout=WAIT)
    bar = editing(pg)
    pg.get_by_role("button", name="Remove Its events").click()
    bar.locator("button[data-save=one]").click()
    saved(pg)
    assert "\npages:\n  ergostat.inbox:\n    show:\n" in Path(p.model.path).read_text()
    pg.goto(f"{url}/ergostat.inbox/request/r1")                          # every entry, whatever its kind
    pg.locator(".panel").first.wait_for(timeout=WAIT)
    pg.wait_for_timeout(1500)
    assert pg.locator(EVENTS).count() == 0
    assert settled(pg) == []
    pg.close()
