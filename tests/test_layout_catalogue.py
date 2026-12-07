"""The Design Bible as data (ergostat/layout/catalogue.json; docs/solver/CATALOGUE.md) held to the Bible and to the code
it summarises, so it cannot drift: every component C1-C18 is in it; what each accepts is what the Bible's heading says
it takes and what the page draws (lib/pivot.ts, the model query's `as` words); each option is a declared draw option
(spec/dashboards.py DRAW) with values the loader allows (DRAW_WORDS); the grid, the CSS and the layout constants the
size rules read are the page's; each conveyance is a proposal with its sources; the gestures it says a form keeps
are the vocabulary's. The sizes themselves are held to the drawn page by tests/test_react_layout_catalogue.py."""

from __future__ import annotations

import re
from pathlib import Path

from ergostat.layout import catalogue as cat
from ergostat.layout import vocabulary as v
from ergostat.modelquery.parse import MANY, PANELS
from ergostat.spec.dashboards import DRAW, DRAW_WORDS

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "ergostat" / "web" / "ui" / "src"
BIBLE = (ROOT / "docs" / "DESIGN-BIBLE.md").read_text()
S = {"S1": "series", "S2": "table", "S3": "pivot", "S4": "distribution", "S5": "graph", "S6": "dynamics",
     "S7": "control", "S8": "process", "S9": "schema", "S10": "log", "S11": "document", "S12": "points", "S13": "response"}
# (what the Bible's heading says a component takes that the page does not draw yet, and why)
NOT_DRAWN = {("diagram", "graph"): "parse.py MANY: a diagram draws dynamics, control or process; a graph is C6's"}
COMPONENTS = cat.components()


def headings() -> dict:
    """Each component's id (C1 ... C18) and the shapes its Bible heading says it takes."""
    out = {}
    for line in BIBLE.splitlines():
        if not re.match(r"### C\d+\. ", line):
            continue
        for part in line[4:].split(" · "):
            m = re.match(r"(C\d+)\. .*? — takes (.*)", part)
            if m:
                out[m.group(1)] = {S[s] for s in re.findall(r"\bS\d+\b", re.sub(r"\(.*?\)", "", m.group(2)))}
    return out


def ids_of(name: str) -> list[str]:
    e = COMPONENTS[name]
    return e.get("ids") or [e["id"]]


def test_every_bible_component_is_in_the_catalogue_once():
    want = headings()
    assert sorted(want, key=lambda x: int(x[1:])) == [f"C{i}" for i in range(1, 19)]
    got = [i for n in COMPONENTS for i in ids_of(n)]
    assert sorted(got, key=lambda x: int(x[1:])) == sorted(want, key=lambda x: int(x[1:]))
    # (each is a panel kind the page draws: spec/dashboards.py DRAW)
    assert set(COMPONENTS) <= set(DRAW)


def test_each_accepts_what_its_bible_heading_says_it_takes():
    want = headings()
    for name, e in COMPONENTS.items():
        shapes = {a["shape"] for a in e["accepts"]}
        takes = set().union(*(want[i] for i in ids_of(name)))
        missing = {s for s in takes - shapes if (name, s) not in NOT_DRAWN}
        assert not missing, (name, missing)


def test_what_it_accepts_agrees_with_the_page_and_the_model_query():
    pivot = (UI / "lib" / "pivot.ts").read_text()
    general = re.search(r"export const GENERAL = \[(.*?)\]", pivot).group(1)
    for name in re.findall(r'"([a-z-]+)"', general):            # every general component draws any table
        assert "table" in {a["shape"] for a in COMPONENTS[name]["accepts"]}, name
    for name, shapes in re.findall(r'^\s+([a-z-]+): \{ shapes: \[([^\]]*)\]', pivot, re.M):
        assert {a["shape"] for a in COMPONENTS[name]["accepts"]} >= set(re.findall(r'"([a-z]+)"', shapes)), name
    for panel, shape in PANELS.items():                         # `as stat` is a table drawn by Stat tiles ...
        assert shape in {a["shape"] for a in COMPONENTS[panel]["accepts"]}, panel
    for panel, shapes in MANY.items():
        assert set(shapes) <= {a["shape"] for a in COMPONENTS[panel]["accepts"]}, panel


def test_each_option_is_a_declared_draw_option_with_values_the_loader_allows():
    for name, e in COMPONENTS.items():
        for opt, spec in e["options"].items():
            assert spec["domain"], (name, opt)
            if spec.get("panel"):                              # (a panel's own key: fit, tall)
                assert opt == "height" and set(spec["domain"]) == {"fit", "box", "tall"}
                continue
            assert opt in DRAW[name], (name, opt)
            typ = DRAW[name][opt][0]
            vals = [x for x in spec["domain"] if x is not None]
            if typ == "flag" or all(isinstance(x, bool) for x in vals):
                assert set(vals) <= {True, False}, (name, opt)
            elif opt in DRAW_WORDS.get(name, {}):
                assert set(vals) <= set(DRAW_WORDS[name][opt]), (name, opt, vals)
            else:
                assert typ in ("choice", "text"), (name, opt, typ)


def test_conveyance_is_a_proposal_with_sources_and_qualities_between_0_and_1():
    c = cat.catalogue()
    kinds, sources = set(c["answer_kinds"]), set(c["sources"])
    for name, e in COMPONENTS.items():
        assert e["conveys"], name
        for k, spec in e["conveys"].items():
            assert k in kinds and 0 <= spec["q"] <= 1 and spec["sources"], (name, k)
            assert set(spec["sources"]) <= sources, (name, k)
        for over in (e.get("forms_convey") or {}).values():
            assert set(over) <= kinds and all(0 <= q <= 1 for q in over.values()), name
    for f in c["floors"].values():
        assert f["source"] in sources
    assert (ROOT / "docs" / "solver" / "proposals" / "conveyance.md").is_file()


def test_the_grid_is_the_page_solvers():
    d = (UI / "lib" / "layout" / "description.ts").read_text()
    bands = cat.catalogue()["grid"]["bands"]
    for band, x in bands.items():
        assert re.search(rf"{band}: {x['width']}\b", re.search(r"BAND_MIN[^=]*= \{([^}]*)\}", d).group(1)), band
        assert re.search(rf"{band}: \{{ column: {x['column_gap']},", d), band
    assert cat.grid_px(12) == 1150 and cat.grid_px(6) == 563 and cat.grid_px(1) == 73


def test_the_size_rules_read_the_pages_own_numbers():
    css = (UI / "styles" / "plots.css").read_text() + (UI / "styles" / "panels.css").read_text()
    assert ".plot-form-body > .plot-legend { flex: 0 1 auto; max-width: 14rem;" in css
    assert cat.FAMILY_LEGEND_MAX == 14 * 16
    assert "height: var(--chat-h, 560px)" in css and cat.TRANSCRIPT_SCROLL == 560
    assert ".panel { --panel-h: calc(var(--sp-7) * 6);" in css and v.PANEL_H == 288
    style = (UI / "styles" / "style.css").read_text()
    assert f"--cell-flex-max: {cat.FLEX_MAX}ch;" in style
    sg = (UI / "components" / "StateGraph.tsx").read_text()
    assert f"const COL_GAP = {int(cat.GRAPH_COL_GAP)}, ROW_H = {int(cat.GRAPH_ROW)}, ROW_GAP = {int(cat.GRAPH_ROW_GAP)}, " \
           f"ENTRY = {int(cat.GRAPH_ENTRY)}, CH = 8.4, PAD = {int(cat.GRAPH_PAD)}, BACK = 16;" in sg
    assert f"const RANK_GAP = {int(cat.GRAPH_RANK_GAP)};" in sg
    frame = (UI / "components" / "panels" / "kinds" / "general.tsx").read_text()
    assert "function FamilyFrame" in frame and "its canvas follows its box" in frame


def test_size_comes_from_one_place_and_says_how_it_is_held():
    for name, e in COMPONENTS.items():
        s = e["size"]
        assert s["from"] in ("vocabulary", "rule") and s["held"], name
        if s["from"] == "vocabulary":
            assert s["vocabulary"] in v.KINDS, name
            assert (s["tolerance"] or 0) <= 2 or s["vocabulary"] in v.ESTIMATED, name   # (exact only when held)
        else:
            assert s["rule"] in cat.RULES, name


def test_the_gestures_a_form_keeps_are_the_vocabularys():
    """What a component says it emits is what the vocabulary's ladder says its whole form keeps."""
    table = {"shape": "table", "rows": 5, "columns": 2, "column": [{"name": "id", "type": "text", "chars": {"max": 8}},
                                                                    {"name": "n", "type": "number", "chars": {"max": 3}}]}
    whole = {f["id"]: f for f in cat.forms_at("table", {}, table, 800)}["whole"]
    assert "click" in whole["keeps"]
    tiny = {f["id"]: f for f in cat.forms_at("table", {}, table, 200)}["tiny"]
    assert "click" not in tiny["keeps"]                       # (its rows said as their count: no row to click)
    series = {"shape": "series", "series": 2, "measures": [{"name": "a"}, {"name": "b"}]}
    assert "drag" in cat.forms_at("time-chart", {}, series, 800)[0]["keeps"]
    assert "drag" not in cat.forms_at("time-chart", {}, series, 300)[0]["keeps"]


def test_a_family_is_the_pages_box_at_any_width_legible_from_80_px_a_side():
    c = {"shape": "points", "series": 1, "points": 40}
    for px in (150, 300, 1150):
        f = cat.forms_at("xy", {"form": "scatter"}, c, px)[0]
        assert f["height"] == v.PANEL_H
    assert not cat.forms_at("xy", {"form": "scatter"}, c, 120)[0]["legible"]
    assert cat.forms_at("xy", {"form": "scatter"}, c, 300)[0]["legible"]
    assert cat.forms_at("xy", {"form": "scatter", "height": "tall"}, c, 300)[0]["height"] == v.PANEL_TALL


def test_a_time_chart_has_a_pane_each_kind_and_unit():
    """Two units are never one axis (lib/timechart.ts panes): tickets and USD, both levels, are two panes."""
    from ergostat.layout import catalogue as cat
    from ergostat.layout.characteristics import characteristics
    a = {"shape": "series", "times": [0, 60, 120], "series": [
        {"name": "routed-tickets", "kind": "level", "unit": "tickets", "values": [1, 2, 3]},
        {"name": "router-spend", "kind": "level", "unit": "USD", "values": [0, 0, 0]},
        {"name": "solved", "kind": "level", "unit": "tickets", "values": [3, 2, 1]}]}
    _, _, st = cat.inputs("time-chart", {}, characteristics(a))
    assert st["panes"] == 2


def test_a_span_is_measured_on_the_pages_own_grid():
    """The page draws on its own width: a 4-span of a 1408 px grid is 453 px (a whole time chart), not the 1150 px
    band's 367 (sparklines)."""
    from ergostat.layout import catalogue as cat
    assert cat.grid_px(4, "wide") == 367 and cat.grid_px(4, "wide@1408") == 453
