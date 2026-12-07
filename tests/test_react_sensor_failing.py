"""The page says a failing sensor: the header's "1 sensor failing", the stock drawn unmeasured on the diagram, and
its side panel saying why; the Goals page's housekeeping carries it, never "for you"."""

from __future__ import annotations

import pytest

from ergostat import web
from ergostat.web import server as ws

from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (browser: the module's fixture)
from tests.test_sensor_failing import fail, project

pytestmark = pytest.mark.skipif(not (ws.STATIC / "app" / "index.html").is_file(), reason="the React page is not built")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project(tmp_path_factory.mktemp("failing"))
    for _ in range(3):
        fail(p)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def test_the_header_and_the_diagram_say_the_sensor_is_failing(site, browser):
    pg = opened(browser, site + "/diagram")
    pg.wait_for_selector("#sensors-failing", timeout=WAIT)
    assert pg.locator("#sensors-failing").inner_text() == "1 sensor failing"
    assert "mission.main: it printed nothing" in pg.locator("#sensors-failing").get_attribute("title")
    node = pg.locator('.node.unmeasured[data-id="stock:mission"]')
    node.wait_for(timeout=WAIT)
    node.click()
    # its side panel (a part's detail, a dashboard of its kind's panels: its Unmeasured panel) says why
    unmeasured = pg.locator("#detail article.panel[data-panel='unmeasured']")
    unmeasured.locator("tbody tr").first.wait_for(timeout=WAIT)
    note = unmeasured.inner_text()
    assert "Unmeasured" in note and "mission.main" in note and "it printed nothing" in note and "never" in note, note
    assert "around=stock%2Fmission" in pg.locator("#sensors-failing").get_attribute("href")   # the diagram around it
    assert pg.locator("#waits").count() == 0                                   # a fault, not a decision: not "for you"
    assert settled(pg) == []
    pg.close()
    pg = opened(browser, site + "/goals")                                      # the fault is the Goals page's housekeeping
    pg.locator("[data-panel=attention] tr", has_text="sensor mission.main").first.wait_for(state="attached", timeout=WAIT)
    pg.close()
