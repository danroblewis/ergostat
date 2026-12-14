"""The diagrams after modelling drafted a materialization's chain and the owner accepted it (SPEC §12e, *The chain from a
materialization*): the Dynamics view draws its stocks measured, with their readings, and its flows; the Blocks view the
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


BOXES = """() => {
  const r = (el) => { const b = el.getBoundingClientRect(); return {x: b.x, y: b.y, w: b.width, h: b.height}; };
  const texts = [...document.querySelectorAll("svg.canvas text")].filter((t) => t.textContent.trim())
    .map((t) => ({...r(t), t: t.textContent.trim(), node: t.closest("g.node")?.dataset.id || null}));
  const shapes = [...document.querySelectorAll("svg.canvas g.node")].map((g) => {
    const s = g.querySelector(":scope > g > circle, :scope > g > rect.bd-line, :scope > circle, :scope > rect.bd-bar");
    return s ? {...r(s), id: g.dataset.id} : null; }).filter(Boolean);
  return [texts, shapes];
}"""


def hit(a: dict, b: dict, slack: float = 2.0) -> bool:
    """Two boxes overlap (by more than ``slack`` px each way: a text's box is its line's, a little more than its ink)."""
    return (a["x"] + slack < b["x"] + b["w"] and b["x"] + slack < a["x"] + a["w"]
            and a["y"] + slack < b["y"] + b["h"] and b["y"] + slack < a["y"] + a["h"])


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
    # read left to right along the flow, the main chain on one row: each stock after the stock that feeds it, the
    # cycle (running, stopping, stopped, back to pending) broken at the pipe that returns, drawn under the row back to
    # pending (chain.ts); shutting-down, a side chain, on a row of its own under it
    box = {i: pg.locator(f'svg.canvas g.node[data-id="{i}"]').bounding_box() for i in (
        "stock:instances-pending", "stock:instances-running", "stock:instances-stopping", "stock:instances-stopped",
        "flow:instances-stopped-to-pending", "stock:instances-shutting-down")}
    x = {i: b["x"] for i, b in box.items()}
    assert (x["stock:instances-pending"] < x["stock:instances-running"] < x["stock:instances-stopping"]
            < x["stock:instances-stopped"]), x
    row = box["stock:instances-pending"]
    assert all(abs(box[f"stock:instances-{s}"]["y"] - row["y"]) < 1 for s in ("running", "stopping", "stopped"))
    back = box["flow:instances-stopped-to-pending"]
    assert back["y"] > row["y"] + row["height"] and x["stock:instances-pending"] < back["x"] < x["stock:instances-stopped"]
    assert box["stock:instances-shutting-down"]["y"] > back["y"]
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
        pg.wait_for_timeout(500)
        texts, shapes = pg.evaluate(BOXES)
        # no label overlaps another, nor a junction or block it is not part of
        over = [(a["t"], b["t"]) for i, a in enumerate(texts) for b in texts[i + 1:] if hit(a, b)]
        assert over == [], over
        over = [(a["t"], b["id"]) for a in texts for b in shapes if a["node"] != b["id"] and hit(a, b)]
        assert over == [], over
        # each signal named once: the setpoints in time, and no wire's name said twice
        said = [t["t"] for t in texts]
        assert not [t for t in said if said.count(t) > 1 and t.startswith(("y", "r", "d"))], said
        assert any(t.startswith("≤") and t.endswith("s") for t in said), said         # ≤ 55s, not ≤ 0.01528
        assert not [t for t in said if t.startswith("≤ 0.0")], said
    shot(browser, f"{url}/diagrams?view={view}&window=7d", view)
    assert settled(pg) == []
    pg.close()
