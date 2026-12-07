"""The catalogue's sizes held to the drawn page (docs/solver/CATALOGUE.md): each component the vocabulary's own test
does not hold (tests/test_react_layout_skeleton.py holds the table, stat tiles, time chart and spans within 2 px) drawn
on a fixture page at the page's widths, its panel's height against what the catalogue predicts from the answer's
measured characteristics, within the tolerance the catalogue declares for it (2 px where it says exact). If this fails,
the generator prices renderings on sizes the page does not draw."""

from __future__ import annotations

import base64
import json
import urllib.request

import pytest

from ergostat import web
from ergostat.layout import catalogue as cat
from ergostat.layout.characteristics import characteristics
from tests.catalogue_fixture import FITTED, HEIGHTS, PANELS, seeded
from tests.layout_fixture import SIZED
from tests.test_react_pages import EXAMPLE, WAIT, browser, opened  # noqa: F401

pytestmark = pytest.mark.skipif(not __import__("ergostat.web.server", fromlist=["STATIC"]).STATIC.joinpath(
    "app", "index.html").is_file(), reason="the React page is not built")

WIDTHS = (1150, 640, 420, 300)


@pytest.fixture(scope="module")
def sheet(tmp_path_factory):
    p = seeded(tmp_path_factory.mktemp("catalogue") / EXAMPLE)
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


def asked(url: str, q: dict) -> dict:
    src = "sql" if "sql" in q else "model"
    body = {"queries": [{"id": "a", "source": src, "text": q[src]}], "since": "1h"}
    enc = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    with urllib.request.urlopen(f"{url}/api/query?q={enc}", timeout=60) as r:
        return json.load(r)["results"][0]


@pytest.mark.slow
def test_each_components_predicted_height_is_the_drawn_one_within_its_tolerance(browser, sheet):
    pg = opened(browser, sheet + "/catalogue")
    pg.locator("article.panel[aria-label='Candles'] canvas").first.wait_for(timeout=WAIT)
    pg.locator("article.panel[aria-label='Graph'] .state-graph").first.wait_for(timeout=WAIT)
    chars = {title: characteristics(asked(sheet, q)) for title, _, q, _ in PANELS}
    off, checked = [], 0
    for w in WIDTHS:
        pg.evaluate(SIZED, [w])
        pg.wait_for_timeout(500)
        got = pg.evaluate(HEIGHTS)
        for title, kind, _, draw in PANELS:
            drawn = got.get(title) or next((x for k, x in got.items() if k and k.startswith(title)), None)
            assert drawn, (title, "not drawn")
            c = chars[title]
            assert cat.accepts(kind, c)[0], (title, cat.accepts(kind, c))
            opts = {k: draw[k] for k in ("form", "layout") if k in draw}
            if kind not in FITTED and kind in ("log", "table"):
                opts["height"] = "box"
            form = cat.forms_at(kind, opts, c, w)[0]
            tol = cat.components()[kind]["size"]["tolerance"]
            checked += 1
            if abs(drawn[1] - form["height"]) > tol:
                off.append((w, title, kind, form["id"], round(drawn[1], 1), form["height"], tol))
    assert checked == len(WIDTHS) * len(PANELS)
    assert not off, off
