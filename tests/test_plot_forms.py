"""The chart families (the Design Bible's renderings, docs/DESIGN-BIBLE.md 2.15) in the React page, against known data:
each family drawn from an answer of the shape the server sends (query/frames.py ``describe``, applied to every fixture
here), a first-order system's exact frequency response, quartiles worked by hand, the options that change the
numbers, a family that does not take an answer saying what it needs, and every family the editor's matrix names
(web/ui/src/lib/forms.ts) drawn by a component (spec/query_panel.py FAMILY_KIND: the query panel folded into the
components, D9).

The families were the 2026-11-22 page's (static/plots-*.js, tested by this file then); the React port dropped them
and phase 1 of docs/roadmap/panels-consolidation.md ported them back; since 2026-11-30 each is a component of its own
(xy, frequency, distribution, heatmap, candlestick), and line, bar, stat, table and graph are the components that drew
them already. Each panel is a component of a dashboard declared in the model; /api/query is answered here from the
fixtures, by the text each panel's query carries.

    uv run --with playwright==1.63.0 python -m pytest -q tests/test_plot_forms.py

PLOT_SHOTS=<directory> also saves a screenshot of each family.
"""

from __future__ import annotations

import base64
import cmath
import json
import math
import os
import random
import re
import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from ergostat import model as mdl
from ergostat import web
from ergostat.query.frames import SHAPES, describe
from ergostat.query.spread import box as spread_box
from ergostat.spec import dashboards as sd
from ergostat.spec.query_panel import FAMILY_KIND
from ergostat.store import Project
from ergostat.web import server as ws

ROOT = Path(__file__).resolve().parent.parent
FORMS_TS = ROOT / "ergostat" / "web" / "ui" / "src" / "lib" / "forms.ts"
WAIT = 20_000
NOW = 1795400000.0
STEP = 720
TIMES = [NOW - STEP * (119 - i) for i in range(120)]


# ---- the answers, as the server shapes them

def shaped(got: dict, agg: str | None = None) -> dict:
    """An answer with the frame the server gives it (query/frames.py), so the page reads exactly what it would."""
    return {"read_log": False, "capped": 0, **got, **describe(got, agg)}


def first_order(gain=2.0, corner=0.01, n=61):
    """G(s) = K / (1 + s/wc), exactly, from three decades below the corner to two above."""
    hz = [corner * 10 ** (-3 + 5 * i / (n - 1)) for i in range(n)]
    g = [gain / complex(1, f / corner) for f in hz]
    return {"hz": hz, "magnitude_db": [20 * math.log10(abs(z)) for z in g], "phase_deg": [math.degrees(cmath.phase(z)) for z in g],
            "re": [z.real for z in g], "im": [z.imag for z in g], "coherence": [0.97] * n}


def third_order(n=121):
    """Three lags: the phase passes -180, so a wrapped phase would jump."""
    hz = [10 ** (-3 + 4 * i / (n - 1)) for i in range(n)]
    g = [4 / complex(1, f / 0.02) ** 3 for f in hz]
    return {"hz": hz, "magnitude_db": [20 * math.log10(abs(z)) for z in g], "phase_deg": [math.degrees(cmath.phase(z)) for z in g],
            "re": [z.real for z in g], "im": [z.imag for z in g], "coherence": [0.95 if not 50 <= i < 62 else 0.3 for i in range(n)]}


def frequency(fr=None, floor=0.6, **extra):
    """An empirical answer as query/frequency.py gives it: the floor is the server's, never the page's."""
    return shaped({"frequency": fr or first_order(), "method": "empirical", "samples": 240, "unit": "", "supported": True,
                   "coherence_floor": floor, **extra})


def wave(i, a=30.0, b=12.0, k=9.0):
    return a + b * math.sin(i / k) + 0.3 * b * math.sin(i / 2.3)


def time_result(names=("ready", "review", "merged"), unit="items", times=None):
    return shaped({"times": times or TIMES, "unit": unit, "series": [
        {"name": n, "values": [None if 50 <= i < 54 else round(wave(i, 30 + 14 * k, 8 + 3 * k), 3) for i in range(120)]}
        for k, n in enumerate(names)]})


def spiral():
    """A damped oscillator's trajectory: position against velocity, spiralling in to rest."""
    xs, ys = [], []
    for i in range(120):
        t = i / 6
        xs.append(round(40 * math.exp(-t / 9) * math.cos(t) + 50, 4))
        ys.append(round(-40 * math.exp(-t / 9) * math.sin(t) + 12, 4))
    return shaped({"x": {"type": "query", "label": "gaps ready", "unit": "gaps", "scale": "number"}, "unit": "gaps/h",
                   "series": [{"name": "y", "xs": xs, "values": ys, "times": TIMES, "ids": None}]})


def scattered():
    r = random.Random(7)
    xs = [round(r.uniform(5, 400), 2) for _ in range(160)]
    return shaped({"x": {"type": "field", "label": "net_lines", "unit": "lines", "scale": "number"}, "unit": "usd", "series": [
        {"name": "ai_cost_usd", "xs": xs, "values": [round(0.02 * x + 0.6 + r.gauss(0, 1.1), 3) for x in xs], "times": TIMES[:40] * 4,
         "ids": [f"item-{i}" for i in range(160)], "sizes": [round(r.uniform(1, 40), 1) for _ in xs],
         "colors": [("small" if x < 150 else "large") for x in xs]}]})


def binned():
    r = random.Random(3)
    edges = [i * 10.0 for i in range(21)]
    values = [r.gauss(95, 32) for _ in range(800)]
    counts = [sum(1 for v in values if edges[i] <= v < edges[i + 1]) for i in range(20)]
    return shaped({"x": {"type": "bins", "label": "cycle time", "unit": "min", "scale": "number", "edges": edges}, "unit": "",
                   "series": [{"name": "count", "xs": [(edges[i] + edges[i + 1]) / 2 for i in range(20)], "values": counts, "ids": None}]},
                  agg="count")


def categories():
    return shaped({"x": {"type": "category", "label": "state", "unit": "", "scale": "category"}, "unit": "usd", "series": [
        {"name": "cost", "xs": ["ready", "building", "review", "merging", "merged", "failed"],
         "values": [12.5, 48.0, 31.25, 7.5, 96.0, 4.0], "ids": None}]})


def spread(groups=None):
    """Each category's values as query/shaped.py's category_spread answers them: a bounded sample and exact statistics."""
    r = random.Random(11)
    groups = groups or {"ready": [round(r.gauss(30, 6), 3) for _ in range(120)] + [62, 66, 3],
                        "review": [round(r.gauss(48, 12), 3) for _ in range(120)] + [110, 2, 90],
                        "merging": [round(r.gauss(18, 3), 3) for _ in range(120)] + [40, 41, 1]}
    return shaped({"x": {"type": "category", "label": "state", "unit": "", "scale": "category", "distribution": True}, "unit": "min",
                   "series": [{"name": n, "xs": [n] * len(v), "values": sorted(v), "ids": None, "box": spread_box(v)} for n, v in groups.items()]})


def candles(n=48):
    r = random.Random(5)
    t = [NOW - 3600 * (n - 1 - i) for i in range(n)]
    o, hi, lo, c, count, level = [], [], [], [], [], 100.0
    for i in range(n):
        if i == 20:
            for col in (o, hi, lo, c, count):
                col.append(None)
            continue
        op = level
        cl = op + r.gauss(0.25, 2.6)
        o.append(round(op, 2))
        c.append(round(cl, 2))
        hi.append(round(max(op, cl) + abs(r.gauss(0, 1.2)), 2))
        lo.append(round(min(op, cl) - abs(r.gauss(0, 1.2)), 2))
        count.append(r.randint(8, 70))
        level = cl
    return shaped({"times": t, "unit": "usd", "series": [{"name": "cost", "open": o, "high": hi, "low": lo, "close": c, "count": count}]})


def graph():
    ids = ["intake", "triage", "build", "review", "merge", "deploy"]
    edges = [("intake", "triage"), ("triage", "build"), ("build", "review"), ("review", "build"), ("review", "merge"), ("merge", "deploy")]
    return shaped({"shape": "graph", "kind": "service", "nodes": {"id": ids, "label": ids, "holds": [1] * 6, "fields": []},
                   "edges": {"id": [f"e{i}" for i in range(len(edges))], "source": [a for a, _ in edges], "target": [b for _, b in edges],
                             "relation": ["depends"] * len(edges), "evidence": ["observed"] * 5 + ["declared"], "n": [3, 3, 4, 1, 3, 2],
                             "fields": []},
                   "semantics": {"paths_real": False}})


def model_response():
    return shaped({"frequency": first_order(), "method": "model", "process_from": "declared", "unit": "", "supported": True,
                   "poles": [[-0.5, 0.8], [-0.5, -0.8], [-1.4, 0]], "zeros": [[-2.0, 0]], "domain": "s"})


BOX_VALUES = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 100]
HIST = shaped({"x": {"type": "bins", "label": "v", "unit": "s", "scale": "number", "edges": [0.0, 1.0, 2.0, 4.0]}, "unit": "",
               "series": [{"name": "n", "xs": [0.5, 1.5, 3.0], "values": [2, 6, 2]}]}, agg="count")
LINE = {"x": {"type": "field", "label": "a", "unit": ""}, "unit": "",
        "series": [{"name": "y", "xs": [1, 2, 3, 4, 5], "values": [3 + 2 * x for x in (1, 2, 3, 4, 5)], "times": None, "ids": None}]}

# each case: its family, its options, and the answer its query gets
CASES: dict[str, tuple[str, dict, dict]] = {
    # (the time chart draws the page's window, ending now: the line's answer its last ten hours)
    "line": ("line", {"style": "smooth"}, time_result(times=[time.time() - 300 * (119 - i) for i in range(120)])),
    "bar": ("bar", {}, categories()),
    "stat": ("stat", {}, time_result(("done",))),
    "table": ("table", {}, time_result()),
    "scatter": ("scatter", {"trend": "linear", "size": "sizes", "color_by": "size"}, scattered()),
    "phase": ("phase", {}, spiral()),
    "histogram": ("histogram", {}, binned()),
    "box": ("box", {"violin": "on"}, spread()),
    "heatmap": ("heatmap", {"y_bins": 8}, scattered()),
    "candlestick": ("candlestick", {"volume": "on"}, candles()),
    "bode": ("bode", {}, frequency(third_order())),
    "nyquist": ("nyquist", {}, frequency(first_order(gain=2.0, corner=0.01))),
    "pole-zero": ("pole-zero", {}, model_response()),
    "graph": ("graph", {}, graph()),
}
GALLERY = list(CASES)
CHECKS: dict[str, tuple[str, dict, dict]] = {
    "bode-first-order": ("bode", {}, frequency(first_order(gain=2.0, corner=0.01))),
    "bode-wrapped": ("bode", {"phase_wrap": "wrapped"}, frequency(third_order())),
    "box-tukey": ("box", {}, spread({"x": BOX_VALUES})),
    "box-minmax": ("box", {"whiskers": "min-max"}, spread({"x": BOX_VALUES})),
    "box-p5p95": ("box", {"whiskers": "p5-p95"}, spread({"x": BOX_VALUES})),
    "hist-count": ("histogram", {}, HIST),
    "hist-percent": ("histogram", {"normalize": "percent"}, HIST),
    "hist-density": ("histogram", {"normalize": "density"}, HIST),
    "hist-cumulative": ("histogram", {"cumulative": "on"}, HIST),
    "heat-log": ("heatmap", {"scale": "log"}, scattered()),
    "scatter-fit": ("scatter", {"trend": "linear"}, shaped(LINE)),
    "phase-off": ("phase", {"direction": "off", "markers": "off", "fade": "off"}, spiral()),
    "bar-sorted": ("bar", {"orientation": "horizontal", "sort": "value-desc", "values": "on"}, categories()),
    "bode-on-series": ("bode", {}, time_result()),
    "candle-no-ohlc": ("candlestick", {}, time_result()),
    "box-on-series": ("box", {}, time_result()),
    "refused": ("bode", {}, frequency(supported=False, refused="the input never moved")),
}
ANSWERS = {**CASES, **CHECKS}


OWN = {"line": ("time-chart", {"style": "smooth"}), "bar": ("bars", {}), "bar-sorted": ("bars", {"sort": "value-desc"})}


def panel(name: str, form: str, options: dict) -> dict:
    """A component drawing the family: its kind and draw.form by FAMILY_KIND, its options its draw (on and off its
    flags); the old line, bar, stat, table and graph the components that drew them."""
    kind, family = FAMILY_KIND[form]
    draw = dict(OWN[name][1]) if name in OWN else {k: {"on": True, "off": False}.get(v, v) for k, v in options.items()}
    if name in OWN:
        kind = OWN[name][0]
    if family:
        draw["form"] = family
    return {"panel": kind, "title": name, "size": "m", **({"draw": draw} if draw else {}),
            "query": [{"id": "a", "sql": f"select '{name}' as fixture"}]}


def yaml_of(dashboards: dict) -> str:
    return "\n" + "dashboards:\n" + "".join(f"  {name}:\n    title: {name}\n    panels: {json.dumps(ps)}\n" for name, ps in dashboards.items())


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    if not (ws.STATIC / "app" / "index.html").is_file():
        pytest.skip("the React page is not built")
    d = tmp_path_factory.mktemp("forms") / "first-loop"
    shutil.copytree(ROOT / "tests" / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    gallery = [panel(n, *CASES[n][:2]) for n in GALLERY]
    checks = [panel(n, *CHECKS[n][:2]) for n in CHECKS]
    checks.append({"panel": "candlestick", "title": "asks-ohlc", "size": "s",
                   "query": [{"id": "a", "source": "series", "series": "inbox", "agg": "avg"}]})
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + yaml_of({"forms": gallery, "checks": checks}))
    p = Project(mdl.load(d))
    problems = [x for x in getattr(p.model, "problems", []) if getattr(x, "level", "") == "error"]
    assert not problems, problems
    server, url = web.serve(p, 0)
    try:
        yield url
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        try:
            b = pw.chromium.launch()
        except Exception as e:                        # no Chromium here
            pytest.skip(f"no Chromium to drive: {e}")
        yield b
        b.close()


class Page:
    """A dashboard opened in Chromium, /api/query answered from the fixtures by each query's text."""

    def __init__(self, browser, url: str, width=1400, scheme="light"):
        self.pg = browser.new_page(viewport={"width": width, "height": 1000}, color_scheme=scheme)
        self.errors: list[str] = []
        self.asked: list[dict] = []
        self.pg.on("pageerror", lambda e: self.errors.append(f"page error: {e}"))
        self.pg.route(re.compile(r".*/api/query\?.*"), self.answer)
        self.pg.goto(url, wait_until="load")

    def answer(self, route):
        q = parse_qs(urlparse(route.request.url).query).get("q", [""])[0]
        payload = json.loads(base64.urlsafe_b64decode(q + "=" * (-len(q) % 4)))
        self.asked.append(payload)
        out = []
        for x in payload["queries"]:
            m = re.search(r"select '([^']+)'", x.get("text") or x.get("sql") or "")
            got = ANSWERS[m.group(1)][2] if m and m.group(1) in ANSWERS else candles()
            out.append({**got, "id": x["id"]})
        route.fulfill(json={"now": NOW, "since": NOW - STEP * 119, "until": NOW, "step": STEP, "results": out})

    def unfold(self) -> "Page":
        """Every fold of the solved page opened. The page solver remembers each page as its whole search laid it out,
        per band, on the server (lib/layout/memory.ts), and a later visit draws that at once: it may fold panels under
        "More on this page" that a first visit's quick layout drew (these tests share the module's site, so a page is
        as an earlier test left it remembered). Opened, every family is drawn."""
        self.pg.locator(".dash-solved article.panel").first.wait_for(timeout=WAIT)
        for fold in self.pg.locator(".dash-solved .dash-row-fold[aria-expanded=false]").all():
            fold.click()
        return self

    def panel(self, title: str):
        return self.pg.locator(f'article.panel[aria-label="{title}"]')

    def drawn(self, title: str) -> dict:
        """The figure's model once it has painted (a graph: once laid out)."""
        fig = self.panel(title).locator("figure.plot-form")
        fig.wait_for(timeout=WAIT)
        self.pg.wait_for_function("(el) => +el.dataset.paints > 0", arg=fig.element_handle(), timeout=WAIT)
        return json.loads(fig.get_attribute("data-model") or "{}")

    def legend(self, title: str) -> str:
        return self.panel(title).locator(".plot-legend").inner_text()

    def close(self):
        self.pg.close()


@pytest.fixture
def forms(browser, site):
    p = Page(browser, site + "/forms").unfold()
    yield p
    assert not p.errors, p.errors
    p.close()


@pytest.fixture(scope="module")
def checks(browser, site):
    p = Page(browser, site + "/checks").unfold()
    yield p
    assert not p.errors, p.errors
    p.close()


# ---- the matrix

def families_ts() -> list[str]:
    text = FORMS_TS.read_text()
    body = text[text.index("export const FAMILIES"):text.index("export const FAMILY:")]
    return re.findall(r'^  \{ name: "([a-z-]+)"', body, re.M)


def test_every_family_is_drawn_by_a_component():
    assert set(families_ts()) <= set(FAMILY_KIND), "a family no component draws"
    assert {FAMILY_KIND[f][0] for f in families_ts()} <= set(sd.COMPONENTS)
    assert set(GALLERY) == set(families_ts()), "the gallery draws every family"
    assert "query" in sd.DELETED and "query" not in sd.KINDS


def test_each_family_takes_only_the_servers_shapes():
    text = FORMS_TS.read_text()
    seen = set()
    for m in re.finditer(r"shapes: \{", text):
        depth, i, keys = 1, m.end(), []
        while depth:
            c = text[i]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            elif depth == 1 and (k := re.match(r"\s*([a-z_]+):", text[i:])) and text[i - 1] in "{, ":
                keys.append(k.group(1))
            i += 1
        assert keys and set(keys) <= set(SHAPES), keys
        seen |= set(keys)
    assert seen == set(SHAPES), "every shape the server sends has a family that draws it"


# ---- every family drawn

@pytest.mark.parametrize("name", [n for n in GALLERY if n not in ("stat", "table", "line", "bar", "graph")])
def test_each_family_draws_from_its_shape(forms, name):
    m = forms.drawn(name)
    assert m is not None
    assert forms.panel(name).locator('[data-testid="panel-mismatch"]').count() == 0
    if name != "graph":
        colours = forms.pg.evaluate("""(sel) => { const c = document.querySelector(sel); const d = c.getContext('2d')
            .getImageData(0, 0, c.width, c.height).data, seen = new Set(); for (let i = 0; i < d.length; i += 44) if (d[i + 3])
            seen.add(`${d[i]},${d[i + 1]},${d[i + 2]}`); return seen.size; }""", f'article.panel[aria-label="{name}"] canvas.plot-base')
        assert colours > 3, f"{name} painted {colours} colours"
    if os.environ.get("PLOT_SHOTS"):
        out = Path(os.environ["PLOT_SHOTS"])
        out.mkdir(parents=True, exist_ok=True)
        forms.panel(name).screenshot(path=str(out / f"{name}.png"))


def test_line_bar_stat_table_and_graph_are_drawn_by_their_components(forms):
    forms.panel("stat").locator(".panel-stat-num").first.wait_for(timeout=WAIT)
    forms.panel("table").locator("table tbody tr").first.wait_for(timeout=WAIT)
    forms.panel("line").locator(".time-chart svg path.tc-line").first.wait_for(timeout=WAIT)   # (smooth: a curve)
    assert " C " in forms.panel("line").locator(".time-chart svg path.tc-line").first.get_attribute("d")
    forms.panel("bar").locator("table.stays tbody tr[data-state=merged] .stay-p50").wait_for(state="attached", timeout=WAIT)
    g = forms.panel("graph").locator(".graph-view")
    g.wait_for(timeout=WAIT)
    assert g.get_attribute("data-nodes") == "6" and g.get_attribute("data-edges") == "6"
    assert not forms.panel("bar").locator('[data-testid="panel-mismatch"]').count()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [1280, 390])
def test_the_gallery_has_no_page_scroll(browser, site, scheme, width):
    p = Page(browser, site + "/forms", width=width, scheme=scheme)
    p.unfold()
    p.drawn("bode")
    p.panel("graph").locator(".graph-view").wait_for(timeout=WAIT)
    assert p.pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    if os.environ.get("PLOT_SHOTS"):
        p.pg.screenshot(path=str(Path(os.environ["PLOT_SHOTS"]) / f"gallery-{scheme}-{width}.png"), full_page=True)
    assert not p.errors, p.errors
    p.close()


# ---- the numbers

def test_bode_of_a_first_order_system_reads_its_exact_response(checks):
    m = checks.drawn("bode-first-order")
    at = min(m["pts"], key=lambda p: abs(math.log(p["hz"] / 0.01)))
    assert at["hz"] == pytest.approx(0.01, rel=1e-6)
    assert at["db"] == pytest.approx(20 * math.log10(2) - 10 * math.log10(2), abs=1e-6), "-3 dB at the corner"
    assert at["deg"] == pytest.approx(-45, abs=1e-6)
    decade = sorted(m["pts"], key=lambda p: p["hz"])[-13:]
    slope = (decade[-1]["db"] - decade[0]["db"]) / math.log10(decade[-1]["hz"] / decade[0]["hz"])
    assert slope == pytest.approx(-20, abs=0.1), "-20 dB per decade above the corner"
    assert m["panes"]["upperBottom"] < m["panes"]["lowerTop"], "magnitude over phase"


def test_bode_carries_phase_past_180_and_says_where_it_is_unreliable(forms):
    m = forms.drawn("bode")
    degs = [p["deg"] for p in sorted(m["pts"], key=lambda p: p["hz"])]
    assert min(degs) < -180, "unwrapped: three lags reach -270"
    assert all(abs(b - a) < 90 for a, b in zip(degs, degs[1:], strict=False)), "no jump of a turn"
    assert m["bands"], "the low-coherence stretch shaded"
    assert "unreliable" in forms.legend("bode")


def test_bode_wrapped_phase_stays_within_a_turn(checks):
    m = checks.drawn("bode-wrapped")
    assert all(-180 <= p["deg"] <= 180 for p in m["pts"])


def test_a_response_the_server_refused_is_said(checks):
    text = checks.panel("refused").locator('[data-testid="panel-mismatch"]').inner_text(timeout=WAIT)
    assert "cannot support a frequency response" in text and "never moved" in text


def test_nyquist_has_equal_axes_the_critical_point_and_direction(forms):
    m = forms.drawn("nyquist")
    assert m["perX"] == pytest.approx(m["perY"], rel=1e-6), "one unit is the same length on both axes"
    assert m["arrows"] >= 2
    for p in m["pts"]:
        assert (p["re"] - 1) ** 2 + p["im"] ** 2 == pytest.approx(1, abs=1e-6), "a first-order lag is a circle through 0 and K"
    legend = forms.legend("nyquist")
    assert "critical point" in legend and "unit circle" in legend and "frequency increasing" in legend


def test_pole_zero_names_the_unstable_half(forms):
    m = forms.drawn("pole-zero")
    assert len(m["poles"]) == 3 and len(m["zeros"]) == 1 and m["discrete"] is False
    assert m["perX"] == pytest.approx(m["perY"], rel=1e-6)
    assert "right half-plane" in forms.legend("pole-zero")


def test_phase_portrait_is_joined_in_time_order_with_marks(forms):
    m = forms.drawn("phase")
    one = CASES["phase"][2]["series"][0]
    assert m["start"]["x"] == pytest.approx(one["xs"][0]) and m["end"]["x"] == pytest.approx(one["xs"][-1])
    assert m["marks"] >= 5, "direction marks along the path"
    legend = forms.legend("phase")
    assert "start" in legend and "end" in legend and "direction" in legend


def test_phase_options_turn_their_marks_off(checks):
    m = checks.drawn("phase-off")
    assert m["marks"] == 0 and m["start"] is None


def test_quartiles_and_each_whisker_rule(checks):
    b = checks.drawn("box-tukey")["boxes"][0]
    assert (b["q1"], b["median"], b["q3"]) == (3.5, 6, 8.5), "numpy's default quartiles"
    assert (b["lo"], b["hi"]) == (1, 10), "Tukey: furthest value within 1.5 IQR"
    b = checks.drawn("box-minmax")["boxes"][0]
    assert (b["lo"], b["hi"], b["outliers"]) == (1, 100, [])
    b = checks.drawn("box-p5p95")["boxes"][0]
    assert b["lo"] == pytest.approx(1.5) and b["hi"] == pytest.approx(55)


def test_histogram_normalizes_truly(checks):
    for name, want in (("hist-count", [2, 6, 2]), ("hist-percent", [20, 60, 20]), ("hist-density", [0.2, 0.6, 0.1]),
                       ("hist-cumulative", [2, 8, 10])):
        assert checks.drawn(name)["shaped"][0] == pytest.approx(want), name


def test_heatmap_counts_every_point(forms, checks):
    m = forms.drawn("heatmap")
    assert m["total"] == 160 and len(m["counts"][0]) == 8
    assert m["at"][0] == 0 and m["at"][2] == 1
    m = checks.drawn("heat-log")
    assert m["at"][1] == pytest.approx(math.log(2) / math.log(1 + m["top"]))


def test_candles_skip_an_empty_bucket_and_mark_rises_by_open_and_close(forms):
    m = forms.drawn("candlestick")
    assert len(m["candles"]) == 47 and m["volume"] is True
    assert all(c["up"] == (c["close"] >= c["open"]) for c in m["candles"])


def test_scatter_trend_is_least_squares(checks):
    fit = checks.drawn("scatter-fit")["fits"][0]
    assert fit["slope"] == pytest.approx(2) and fit["intercept"] == pytest.approx(3) and fit["r2"] == pytest.approx(1)


def test_scatter_colours_and_sizes_from_the_items(forms):
    m = forms.drawn("scatter")
    assert m["bySize"] == "sizes" and sorted(m["groups"]) == ["large", "small"]


def test_sorted_bars(checks):
    rows = checks.panel("bar-sorted").locator("table.stays tbody tr")
    rows.first.wait_for(timeout=WAIT)
    states = rows.evaluate_all("rs => rs.map(r => r.dataset.state)")
    assert states[0] == "merged" and states[-1] == "failed", states


# ---- the matrix on the page: a family that does not take the answer says what it needs

@pytest.mark.parametrize(("name", "words"), [("bode-on-series", "needs a frequency response"),
                                             ("candle-no-ohlc", "open, high, low and close"),
                                             ("box-on-series", "a distribution as samples or quartiles")])
def test_a_family_says_what_shape_it_needs(checks, name, words):
    text = checks.panel(name).locator('[data-testid="panel-mismatch"]').inner_text(timeout=WAIT)
    assert words in text, text


def test_a_candlestick_asks_for_ohlc(checks):
    checks.panel("asks-ohlc").locator("figure.plot-form").wait_for(timeout=WAIT)
    sent = [q for a in checks.asked for q in a["queries"] if q.get("source") == "series"]
    assert sent and all(q["agg"] == "ohlc" and q["transform"] == "none" for q in sent)


def test_the_editor_greys_the_components_an_answer_cannot_be_drawn_by_and_says_what_a_choice_needs(browser, site):
    """The panel editor's kind select lists every kind, each component the answer cannot be drawn by greyed with what
    it needs (lib/pivot.ts `cannot`, the Bible 5.4); a kind that cannot draw the answer moves to the next kind in the
    list that can (the owner, 2026-11-30: e0f4df739), its query kept, and that kind's own draw: options are drawn (the
    family's, as GET /api/panel-kinds declares them)."""
    p = Page(browser, site + "/checks").unfold()
    p.panel("bode-on-series").locator('[data-testid="panel-mismatch"]').wait_for(timeout=WAIT)
    p.pg.get_by_role("button", name="Edit", exact=True).first.click()
    p.pg.get_by_role("button", name="Edit bode-on-series", exact=True).click()
    editor = p.pg.locator("[aria-label='Edit panel']")
    kinds = editor.get_by_label("Kind of panel")
    kinds.wait_for(timeout=WAIT)
    # (a frequency response's kind, given a series: moved on to the next kind in the select's order that draws it)
    p.pg.wait_for_function("(s) => s.value === 'distribution'", arg=kinds.element_handle(), timeout=WAIT)
    labels = dict(kinds.locator("option").evaluate_all("os => os.map(o => [o.value, [o.disabled, o.textContent]])"))
    assert labels["frequency"][0] is True and "needs a frequency response" in labels["frequency"][1]
    assert labels["time-chart"][0] is False and labels["distribution"][0] is False, "values over time: a time chart, a histogram"
    assert labels["candlestick"][0] is True and "open, high, low and close" in labels["candlestick"][1]
    assert editor.locator('[data-testid="pe-kind-needs"]').count() == 0          # (the kind drawn draws it)
    assert editor.locator("[data-draw=normalize]").count() == 1 and editor.locator("[data-draw=coherence]").count() == 0
    assert "select 'bode-on-series'" in json.dumps(p.asked[-1])                   # (its query kept)
    kinds.select_option("time-chart")
    editor.locator("[data-draw=stack]").wait_for(state="attached", timeout=WAIT)
    assert editor.locator("[data-draw=stack]").count() == 1
    editor.locator("[aria-label='The panel as it will draw'] .time-chart").wait_for(timeout=WAIT)
    assert not p.errors, p.errors
    p.close()
