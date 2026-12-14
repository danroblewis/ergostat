"""The restored chart families (the Design Bible C13 XY, C14 Frequency, C15 Distribution, C16 Heatmap, C17
Candlestick) drawn from model queries, asked of the server as written (no answer stubbed): a scatter of two numbers of
each item and a phase portrait of one stock against another (``as points``), a Bode plot, a Nyquist plot and a
pole-zero map of a goal's declared process (``as response``), a histogram and a box plot of a field (``as
distribution``), a heatmap of the points, and candles of a stock's level (``as series``, the candlestick asking its
series as candles). Each drawn, saying no mismatch, with no page error.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_react_model_forms.py
"""

from __future__ import annotations

import json
import math
import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.spec import read
from ergostat.store import Project
from tests.test_react_pages import WAIT, browser, opened, settled  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

ROOT = Path(__file__).resolve().parent
POINTS = "chirp | keep stock.tasks-running, stock.tasks-pending | as points"
RESPONSE = "chirp | goal pending-short | as response"
SPREAD = "chirp | materialization task | items | show cost | as distribution"
PANELS = {                                       # title: (family, its model query)
    "scatter": ("scatter", "chirp | materialization task | items | show cost, events | as points"),
    "phase": ("phase", POINTS),
    "bode": ("bode", RESPONSE),
    "nyquist": ("nyquist", RESPONSE),
    "pole-zero": ("pole-zero", RESPONSE),
    "histogram": ("histogram", SPREAD),
    "box": ("box", SPREAD),
    "heatmap": ("heatmap", POINTS),
    "candlestick": ("candlestick", "chirp | keep stock.tasks-pending | as series"),
}


def board() -> str:
    from ergostat.spec.query_panel import FAMILY_KIND        # (each family its component, D9)
    panels = [{"panel": FAMILY_KIND[f][0], "title": t, "size": "m", "query": [{"id": "a", "model": q}],
               **({"draw": {**({"form": FAMILY_KIND[f][1]} if FAMILY_KIND[f][1] else {}),
                            **({"trend": "linear"} if f == "scatter" else {})}} if FAMILY_KIND[f][1] or f == "scatter" else {})}
              for t, (f, q) in PANELS.items()]
    return f"\ndashboards:\n  families:\n    title: Families\n    panels: {json.dumps(panels)}\n"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("modelforms") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text().replace("    tolerance: 2\n", "    tolerance: 2\n    process: {gain: 2, time-constant: 30m}\n", 1)
                 + board())
    assert [x for x in read(f)[1] if x.level == "error"] == []
    p = Project(mdl.load(d))
    now = time.time()
    rows = []
    for i in range(360):                           # six hours, a reading a minute: two stocks that trade places
        t = now - 21600 + 60 * i
        pending = 20 + 12 * math.sin(i / 30)
        rows += [("sensor/tasks-pending.main", t, round(pending, 2)),
                 ("sensor/tasks-running.main", t, round(40 - pending + 3 * math.cos(i / 11), 2))]
    p.measurements.add_many(rows)
    for n in range(40):                            # forty tasks, each its cost; a third of them started
        p.events.add("task.arrived", item=f"task/{n}", data={"cost": round(1 + (n * 7919) % 97 / 9, 2)}, at=now - 3000 + 60 * n)
        if n % 3 == 0:
            p.events.add("task.started", item=f"task/{n}", at=now - 2990 + 60 * n)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def page(browser, site):
    pg = opened(browser, site + "/families")
    yield pg
    assert settled(pg, 300) == []
    pg.close()


def drawn(pg, title: str) -> dict:
    """The family's figure once it has painted, its model; it says no mismatch."""
    p = pg.locator(f'article.panel[aria-label="{title}"]')
    fig = p.locator("figure.plot-form")
    fig.wait_for(timeout=WAIT)
    pg.wait_for_function("(el) => +el.dataset.paints > 0", arg=fig.element_handle(), timeout=WAIT)
    assert p.locator('[data-testid="panel-mismatch"]').count() == 0
    return json.loads(fig.get_attribute("data-model") or "{}")


CHECKS = {                                       # title: what its drawing holds, from the answer the server gave
    "scatter": lambda m: len(m["fits"]) == 1 and m["fits"][0]["n"] == 40,                  # a dot an item, its trend fitted
    "phase": lambda m: len(m["order"][0]) > 20 and m["marks"] > 0,                         # joined in time, its direction
    "bode": lambda m: abs(m["pts"][0]["db"] - 20 * math.log10(2)) < 0.05,                 # the process's gain of 2
    "nyquist": lambda m: abs(m["pts"][0]["re"] - 2) < 0.01,
    "pole-zero": lambda m: abs(m["poles"][0]["re"] + 1 / 1800) < 1e-9 and not m["discrete"],  # -1/τ, on the s-plane
    "histogram": lambda m: sum(m["counts"][0]) == 40,
    "box": lambda m: m["boxes"][0]["n"] == 40 and m["boxes"][0]["min"] == 1,
    "heatmap": lambda m: sum(map(sum, m["counts"])) > 20,
    "candlestick": lambda m: len(m["candles"]) > 10 and all(c["low"] <= min(c["open"], c["close"]) <= max(
        c["open"], c["close"]) <= c["high"] for c in m["candles"]),
}


@pytest.mark.parametrize("title", list(PANELS))
def test_each_restored_family_draws_from_a_model_query(page, title):
    m = drawn(page, title)
    assert CHECKS[title](m), json.dumps(m)[:400]


def test_the_phase_portrait_names_its_stock_and_the_way_time_runs(page):
    drawn(page, "phase")
    said = page.locator('article.panel[aria-label="phase"]').inner_text()
    assert "tasks-pending" in said and "direction of time" in said          # Y named; X on its axis
