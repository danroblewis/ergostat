"""The owner's first read of a solved page (2026-12-06), as the solver's and the critic's rules:

- a panel with nothing to draw ("nothing to draw", "not measurable yet", "has no states") is never on the page, and its
  space goes to what has something to say; a page whose every question is empty keeps its most important one;
- what an answer says is measured (a table of blanks, a chart with no reading: nothing; a flat line a third; a drawing's
  parts wired to nothing), and prose with no figure is worth less;
- one figure in parts (the costs' AI spend, CPU and memory) is shown, folded and laid out together;
- a table drawn whole in less than its columns' width (a sideways scroll) is avoided;
- what the page is for (a system's work done) is read first;
- a drawing's parts that are not connected are found by graph analysis, and what is wired to nothing and says nothing
  (a cloud, a collector) is left out and named;
- the critic says each of these on a page, and its drawing-size estimate reads the same layers as the page's;
- the system's purpose questions are offered from the model: its materializations that reach an end."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from ergostat.layout import critic

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"

RUNNER = """
import { solve } from "./src/lib/layout/solve.ts";
import { factsOf, informationOf } from "./src/lib/layout/facts.ts";
import { partsOf, layeredOf, looseLine } from "./src/lib/layout/split.ts";
const ask = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = {};
for (const [name, c] of Object.entries(ask.pages)) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, p.group || { id: null, repeated: false, folded: false }, p.origin || "given"));
  const L = solve({ panels: facts, width: c.width || 1280, fold: 780 }, { budget: c.budget ?? 200000 });
  out[name] = { order: L.order, rows: L.rows.map((r) => r.ids), dropped: L.dropped, folded: L.folded,
    span: Object.fromEntries(Object.entries(L.placed).map(([k, v]) => [k, v.span])),
    facts: Object.fromEntries(facts.map((f) => [f.id, { empty: f.empty, info: f.info, prose: !!f.prose, importance: f.importance, family: f.family || null }])) };
}
out.info = ask.info.map((x) => informationOf(x.def, x.def.panel, x.answer, (x.answer.rows || []).map((r) => Object.fromEntries((x.answer.columns || []).map((c, i) => [c.name, r[i]]))), (x.answer.columns || []).map((c) => c.name)));
out.parts = ask.drawings.map((d) => { const p = partsOf(d); return { parts: p.parts.map((x) => ({ n: x.nodes.length, label: x.label, rest: !!x.rest })), loose: p.loose.map((l) => l.id), line: looseLine(p.loose), layered: layeredOf(d) }; });
process.stdout.write(JSON.stringify(out));
"""


def table(cols, rows):
    return {"columns": [{"name": c, "type": "text"} for c in cols], "rows": rows}


def series(*values):
    return {"series": [{"name": f"s{i}", "kind": "stock", "unit": "x", "values": v} for i, v in enumerate(values)]}


def panel(id_, kind, query, answer, **more):
    return {"def": {"id": id_, "panel": kind, "title": id_, "query": {"model": query}, **more}, "answer": answer}


MOVING = series([1, 2, 3, 2, 4])
GOALS = panel("goals", "table", "$slice | goals | show name, state | as table", table(["name", "state"], [["a", "met"], ["b", "off"]]))
GLANCE = panel("glance", "stat", "$slice | materializations | show name, open | as table", table(["name", "open"], [["t", 4]]))
CHART = panel("levels", "time-chart", "$slice | stocks | as series", MOVING)
EMPTY_CHART = panel("runs", "time-chart", "$slice | blocks | runs | count by time, outcome | as time-chart", {"series": []})
BLANKS = panel("quiet-ish", "table", "$slice | materializations | show title, quiet | as table",
               table(["id", "title", "quiet"], [["materialization.x", None, True]]), draw={"columns": [{"name": "name"}]})
PROSE = panel("note", "document", "all | say says = \"x\" | as document",
              table(["says"], [["Modelling's drafting is off: events are recorded but not sorted or drafted. Set ai: true "
                                "to turn it on, within its daily cap."]]), draw={"format": "markdown", "column": "says"})

COSTS = [panel(f"costs-{k}", "time-chart", f"$slice | costs | show {k} | as series", MOVING, size="s", inRow="costs")
         for k in ("spend", "cpu", "memory")]
for c in COSTS:
    c["group"] = {"id": "costs", "repeated": False, "folded": False}

WIDE = panel("wide", "table", "$slice | goals | show a, b, c, d, e, f, g, h | as table",
             table(list("abcdefgh"), [["x" * 18] * 8 for _ in range(3)]))
PURPOSE = {"def": {"id": "q-purpose", "panel": "stat", "title": "Its work done", "solverLead": True, "solverImportance": 3.2,
                   "solverView": "system:purpose", "query": {"model": "all | materializations | where name in (t) | as table"}},
           "answer": table(["name", "finished"], [["t", 12]]), "origin": "candidate"}

PAGES = {
    "empties": {"panels": [GOALS, GLANCE, CHART, EMPTY_CHART, BLANKS]},
    "all-empty": {"panels": [EMPTY_CHART, {**EMPTY_CHART, "def": {**EMPTY_CHART["def"], "id": "runs2"}}]},
    "prose": {"panels": [GOALS, PROSE, CHART]},
    "costs": {"panels": [GOALS, GLANCE, *COSTS, CHART]},
    "wide": {"panels": [WIDE, GLANCE]},
    "lead": {"panels": [GOALS, GLANCE, CHART, PURPOSE]},
}

INFO = [
    {"def": {"panel": "table", "draw": {"columns": [{"name": "name"}]}}, "answer": table(["id", "title"], [["x", None]])},
    {"def": {"panel": "time-chart"}, "answer": series([None, None])},
    {"def": {"panel": "time-chart"}, "answer": series([0, 0, 0], [5, 5, 5])},
    {"def": {"panel": "time-chart"}, "answer": series([0, 1, 0])},
    {"def": {"panel": "diagram"}, "answer": {"nodes": [{"id": "a"}, {"id": "b"}, {"id": "c"}], "edges": [{"source": "a", "target": "b"}]}},
    {"def": {"panel": "document", "draw": {"format": "fields", "columns": [{"name": "root"}, {"name": "how"}]}},
     "answer": table(["root", "how"], [[None, ""]])},
]

# the Overview's control diagram in small: a loop (r, comparator, controller, process, sensor back), a subsystem's box
# with its r and y, and two collectors wired to nothing
CONTROL = {"nodes": [{"id": "ref:g", "kind": "input"}, {"id": "sum:g", "kind": "sum", "role": "comparator"},
                     {"id": "blk:gate", "kind": "block", "role": "controller"}, {"id": "proc:x", "kind": "block", "role": "process"},
                     {"id": "sen:x", "kind": "block", "role": "sensor"},
                     {"id": "ref:top:t", "kind": "input"}, {"id": "sys:t", "kind": "block", "role": "subsystem", "label": "tickets"},
                     {"id": "out:top:t", "kind": "output"},
                     {"id": "blk:feed-a", "kind": "block", "role": "collector", "label": "feed-a"},
                     {"id": "blk:feed-b", "kind": "block", "role": "collector", "label": "feed-b"}],
           "edges": [{"source": "ref:g", "target": "sum:g"}, {"source": "sum:g", "target": "blk:gate"},
                     {"source": "blk:gate", "target": "proc:x"}, {"source": "proc:x", "target": "sen:x"},
                     {"source": "sen:x", "target": "sum:g"},
                     {"source": "ref:top:t", "target": "sys:t"}, {"source": "sys:t", "target": "out:top:t"}]}
STOCKS = {"nodes": [{"id": "cloud:in", "kind": "cloud"}, {"id": "flow:f", "kind": "valve"}, {"id": "stock:s", "kind": "stock", "label": "s"},
                    {"id": "stock:alone", "kind": "stock", "label": "alone"}, {"id": "cloud:x", "kind": "cloud"}],
          "edges": [{"source": "cloud:in", "target": "flow:f"}, {"source": "flow:f", "target": "stock:s"}]}

BOXED = {"nodes": [{"id": "cloud:a", "kind": "cloud"}, {"id": "system:t", "kind": "system"}, {"id": "cloud:b", "kind": "cloud"}],
         "edges": [{"source": "cloud:a", "target": "system:t"}, {"source": "system:t", "target": "cloud:b"}]}


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("owner-read")
    entry = UI / f".owner-read-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "owner.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    ask = {"pages": PAGES, "info": INFO, "drawings": [CONTROL, STOCKS, BOXED]}
    out = subprocess.run(["node", str(bundle)], input=json.dumps(ask), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_a_panel_with_nothing_to_draw_is_never_on_the_page(got):
    p = got["empties"]
    assert p["facts"]["runs"]["empty"] and p["facts"]["quiet-ish"]["empty"]
    assert "runs" not in p["order"] and "quiet-ish" not in p["order"]
    assert {"runs", "quiet-ish"} <= set(p["dropped"]) and not {"runs", "quiet-ish"} & set(p["folded"])
    assert {"goals", "glance", "levels"} <= set(p["order"])


def test_a_page_whose_every_question_is_empty_keeps_one_to_say_why(got):
    assert len(got["all-empty"]["order"]) == 1


def test_what_an_answer_says_is_measured(got):
    blanks, unread, flat, moving, loose, fields = got["info"]
    assert fields["info"] == 0 and "every field" in fields["said"]
    assert blanks["info"] == 0 and "blank" in blanks["said"]
    assert unread["info"] == 0 and "no reading" in unread["said"]
    assert flat["info"] == pytest.approx(0.35) and "flat" in flat["said"]
    assert moving["info"] == 1
    assert 0 < loose["info"] < 1 and "1 of its 3 parts wired to nothing" == loose["said"]


def test_prose_with_no_figure_is_worth_less(got):
    f = got["prose"]["facts"]
    assert f["note"]["prose"] and f["note"]["importance"] < 1.0 < f["levels"]["importance"]


def test_one_figure_in_parts_is_laid_out_together(got):
    p = got["costs"]
    fams = {p["facts"][f"costs-{k}"]["family"] for k in ("spend", "cpu", "memory")}
    assert len(fams) == 1 and None not in fams
    shown = [k for k in ("spend", "cpu", "memory") if f"costs-{k}" in p["order"]]
    assert len(shown) in (0, 3)                       # (shown or folded together, never split)
    if shown:
        rows = {i for i, r in enumerate(p["rows"]) for x in r if x.startswith("costs-")}
        assert len(rows) == 1


def test_a_table_is_not_drawn_narrower_than_its_columns(got):
    # (eight columns of 18 characters want about 1,100 px: at 1280 it is given the page's width, never a sideways scroll)
    assert got["wide"]["span"]["wide"] == 12


def test_what_the_page_is_for_is_read_first(got):
    assert got["lead"]["order"][0] == "q-purpose"


def test_a_drawing_s_parts_and_what_is_wired_to_nothing(got):
    control, stocks, _ = got["parts"]
    assert [p["n"] for p in control["parts"]] == [5, 3]
    assert control["parts"][0]["label"] == "g" and control["parts"][1]["label"] == "tickets"
    assert control["loose"] == ["blk:feed-a", "blk:feed-b"] and "2 collectors: feed-a, feed-b" in control["line"]
    # (a stock wired to nothing is content, kept as the rest; a cloud wired to nothing is left out)
    assert stocks["parts"][-1]["rest"] and stocks["parts"][-1]["label"] == "alone" and stocks["loose"] == ["cloud:x"]


def test_the_critic_reads_layers_as_the_page_does(got):
    control, stocks, boxed = got["parts"]
    assert critic.layered_of(CONTROL) == control["layered"]
    assert critic.layered_of(STOCKS) == stocks["layered"]
    # (a system's open box is about three layers wide)
    assert critic.layered_of(BOXED) == boxed["layered"] == {"layers": 5, "breadth": 1}


def test_the_critic_says_the_owner_s_read():
    blank = {"id": "q", "name": "Nothing in the window", "_kind": "table", "draw": {"columns": [{"name": "name"}]},
             "query": {"model": "x"}}
    assert critic.information_of(blank, [table(["id", "title"], [["x", None]])])[0] == 0
    prose = {"_kind": "document", "draw": {"format": "markdown", "column": "says"}, "query": {"model": "x"}}
    assert critic.information_of(prose, [PROSE["answer"]])[2]
    placed = [{**blank, "_answered": True, "_info": (0.0, "every cell it shows is blank", False), "_empty": False,
               "_sk": None, "_form": None, "_w": 1248, "_h": 80},
              {**prose, "id": "note", "name": "Modelling", "_answered": True, "_info": (1.0, "", True), "_empty": False,
               "_sk": None, "_form": None, "_w": 600, "_h": 80}]
    rules = {f["rule"]: f for f in critic._owner_read(placed, 1280)}
    assert {"empty", "prose"} <= set(rules) and "opposite of information" in rules["empty"]["says"]
    assert critic.SOURCES["empty"][2] == "owner's read"


def test_a_system_s_purpose_is_its_materializations_that_reach_an_end():
    from ergostat.modelquery.candidates import candidates
    from ergostat.modelquery.parse import parse  # noqa: F401  (the candidates parse their base)
    got = candidates(None, "$slice", "$system", within="all", work=["ticket"])
    ids = [c["id"] for c in got["candidates"]]
    assert ids[:2] == ["purpose", "purpose-rate"]
    first = got["candidates"][0]
    assert first["query"].startswith("all | materializations | where name in (ticket)") and first.get("lead") and first["importance"] > 3
    assert "purpose" not in [c["id"] for c in candidates(None, "$slice", "$system", within="all", work=[])["candidates"]]
