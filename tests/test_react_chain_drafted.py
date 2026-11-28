"""The diagrams after modelling drafted a projection's chain and the owner accepted it (SPEC §12e, *The chain from a
projection*): the Dynamics view draws its stocks measured, with their readings, and its flows; the Blocks view the
goals' loops, nothing acting on them; the Process view the states. CHAIN_SHOTS=DIR keeps a screenshot of each."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from ergostat import web
from ergostat.numbers import chaindraft as cd
from ergostat.numbers import yamledit as ye
from ergostat.web import server as ws
from tests.test_chain_drafted import INSTANCE, again, fleet_record, project, readings
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401  (browser: the module's fixture)

pytestmark = [pytest.mark.skipif(not (ws.STATIC / "app" / "index.html").is_file(), reason="the React page is not built"),
              pytest.mark.slow]


def written(p, raw: dict):
    for f in raw["edit"]["files"]:
        e = ye.Edit.from_dict({k: v for k, v in f.items() if k != "diff"})
        Path(e.file).write_text(ye.apply(e))
    return again(p)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    p = project(tmp_path_factory.mktemp("chain") / "aws", INSTANCE)
    fleet_record(p)
    p = written(p, cd.draft(p, p.model.spec, "instance"))
    done: set = set()
    while True:                                             # as the owner accepts them, one by one
        todo = [r for r in cd.goals(p, p.model.spec, "instance") if key(r) not in done]
        if not todo:
            break
        done.add(key(todo[0]))
        p = written(p, todo[0])
    readings(p, hours=12)
    server, url = web.serve(p, 0)
    try:
        yield p, url
    finally:
        server.shutdown()
        server.server_close()


def key(raw: dict) -> str:
    g = raw["goal"]
    return (g.get("auxiliary") or {}).get("state") or g["part"]


def shot(browser, url: str, name: str) -> None:
    """With CHAIN_SHOTS=DIR, the view drawn large (its diagram alone, and the whole page) kept there to look at."""
    d = os.environ.get("CHAIN_SHOTS")
    if not d:
        return
    Path(d).mkdir(parents=True, exist_ok=True)
    pg = browser.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=2)
    pg.goto(url, wait_until="load")
    pg.wait_for_selector("#diagram-caption", timeout=WAIT)
    pg.wait_for_timeout(3000)
    pg.screenshot(path=str(Path(d) / f"chain-{name}-page.png"))
    svg = pg.locator("svg.canvas")
    if svg.count():
        svg.first.screenshot(path=str(Path(d) / f"chain-{name}.png"))
    pg.close()


def test_the_dynamics_view_draws_the_chain_measured(site, browser):
    p, url = site
    pg = opened(browser, f"{url}/diagrams?view=dynamics")
    pg.wait_for_selector('svg.canvas g.node[data-id="stock:instances-running"]', timeout=WAIT)
    for s in ("pending", "running", "stopping", "stopped", "shutting-down"):
        node = pg.locator(f'svg.canvas g.node[data-id="stock:instances-{s}"]')
        assert node.count() == 1, s
        assert "unmeasured" not in (node.get_attribute("class") or ""), s     # read: its readings, not "unmeasured"
    assert pg.locator('svg.canvas g.node.unmeasured[data-id^="stock:instances-"]').count() == 0
    shot(browser, f"{url}/diagrams?view=dynamics&window=7d", "dynamics")
    assert settled(pg) == []
    pg.close()


@pytest.mark.parametrize("view", ["blocks", "process"])
def test_the_blocks_and_process_views_draw(site, browser, view):
    p, url = site
    pg = opened(browser, f"{url}/diagrams?view={view}")
    pg.wait_for_selector("#diagram-caption", timeout=WAIT)
    if view == "blocks":
        pg.wait_for_selector("svg.canvas g.node", timeout=WAIT)
    shot(browser, f"{url}/diagrams?view={view}&window=7d", view)
    assert settled(pg) == []
    pg.close()
