"""The predicted elements (ergostat/web/ui/src/lib/layout/elements/predict.ts), run in node: a panel's visual elements
before it is drawn, from its component's skeleton and its answer's characteristics, for the generator to price a
rendering it never draws.

- every component gives its elements: a table its header cells, rows and a cell a column (a red cell where its row
  says off); stat tiles a number, unit and label each; a time chart its pane, plot, a line, latest value and peak a
  series, ticks, axis and the brush when it writes the window; bars, spans, a drawing's nodes;
- the same input gives the same elements (deterministic), each inside its panel's width, ranked 0..n-1 in its
  component's reading order (a table row by row), the answer marked (a stat's number, a red cell);
- the features the eye models read (features.ts) are there for each: area, ink, font, hue, place, rank;
- the comparison (compare.ts) of a prediction with itself matches everything."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"

RUNNER = """
import { predictElements } from "./src/lib/layout/elements/predict.ts";
import { featuresOf } from "./src/lib/layout/elements/features.ts";
import { compareElements } from "./src/lib/layout/elements/compare.ts";
import { elementCharsOf } from "./src/lib/layout/elements/chars.ts";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = {};
for (const [name, c] of Object.entries(cases)) {
  const chars = c.answer ? elementCharsOf(c.kind, c.draw || {}, c.answer) : (c.chars || {});
  const els = predictElements(c.kind, c.form, c.cfg, c.stats, chars, c.w, c.h ?? null);
  const again = predictElements(c.kind, c.form, c.cfg, c.stats, chars, c.w, c.h ?? null);
  const p = { panel: name, kind: c.kind, box: [0, 0, c.w, 400], source: "predicted", elements: els };
  out[name] = { els, same: JSON.stringify(els) === JSON.stringify(again), chars,
    feats: els.map((e) => featuresOf(e, [0, 0, c.w, 400])), self: compareElements(p, { ...p, source: "measured" }) };
}
console.log(JSON.stringify(out));
"""

COLS = [{"name": "id", "chars": 9}, {"name": "state", "chars": 7}, {"name": "events", "chars": 6, "format": "number"}]
CASES = {
    "table": {"kind": "table", "form": "whole", "w": 640, "cfg": {"title": "Tickets", "fit": True, "columns": COLS},
              "stats": {"rows": 4, "columns": 3}, "draw": {"columns": [{"name": "id"}, {"name": "state", "off": "late"}, {"name": "events"}]},
              "answer": {"id": "q", "columns": [{"name": "id", "type": "text"}, {"name": "state", "type": "text"}, {"name": "events", "type": "number"},
                                                {"name": "late", "type": "number"}],
                         "rows": [["t/1", "open", 3, 0], ["t/2", "stuck", 12, 1], ["t/3", "done", 1, 0], ["t/4", "open", 4, 0]]}},
    "stat": {"kind": "stat", "form": "whole", "w": 640, "cfg": {"title": "By state", "fit": True, "label": True}, "stats": {"tiles": 3},
             "chars": {"tiles": [{"num": 2, "unit": 1, "label": 4, "of": 0}, {"num": 3, "unit": 1, "label": 7, "of": 0}, {"num": 1, "unit": 0, "label": 5, "of": 0}]}},
    "chart": {"kind": "time-chart", "form": "whole", "w": 900, "cfg": {"title": "Events", "fit": True, "writes": {"drag": True}},
              "stats": {"series": 2, "panes": 1},
              "answer": {"id": "q", "series": [{"name": "a", "values": [1, 5, 2, 3]}, {"name": "b", "values": [0, 1, 1, 2]}]}},
    "bars": {"kind": "bars", "form": "whole", "w": 600, "cfg": {"title": "Stays", "fit": True}, "stats": {"rows": 3, "label_chars": 8},
             "chars": {"bars": [1, 0.5, 0.2]}},
    "spans": {"kind": "spans", "form": "whole", "w": 700, "cfg": {"title": "Lanes", "lane": True}, "stats": {"lanes": 2, "lane_chars": 6},
              "chars": {"spans": [3, 2]}},
    "diagram": {"kind": "diagram", "form": "whole", "w": 900, "cfg": {"title": "Loop"}, "stats": {"nodes": 4, "layers": 2, "breadth": 2},
                "chars": {"nodeIds": ["a", "b", "c", "d"], "edges": 4}},
}


@pytest.fixture(scope="module")
def got():
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here")
    entry = UI / f".elements-test-{os.getpid()}.ts"
    entry.write_text(RUNNER)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "elements.cjs"
            subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                           check=True, cwd=UI, timeout=120)
            run = subprocess.run(["node", str(bundle)], input=json.dumps(CASES), capture_output=True, text=True, check=True, timeout=120)
    finally:
        entry.unlink(missing_ok=True)
    return json.loads(run.stdout)


def roles(els):
    out = {}
    for e in els:
        out[e["role"]] = out.get(e["role"], 0) + 1
    return out


def test_each_component_predicts_its_elements(got):
    t = roles(got["table"]["els"])
    # (no title drawn over a panel since 2026-12-06: its headings say what it is)
    assert t["header-cell"] == 3 and t["row"] == 4 and t["cell"] == 12 and "title" not in t
    red = [e for e in got["table"]["els"] if e.get("hue") == "off"]
    assert [e["id"] for e in red] == ["row1/c1"] and red[0]["answer"]
    s = roles(got["stat"]["els"])
    assert s["tile"] == 3 and s["number"] == 3 and s["unit"] == 2 and s["label"] == 3
    c = roles(got["chart"]["els"])
    assert c["pane"] == 1 and c["plot"] == 1 and c["line"] == 2 and c["latest"] == 2 and c["peak"] == 2
    assert c["tick"] >= 4 and c["axis"] == 1 and c["brush"] == 1
    # the peak of series a (5, its second of four) is a third of the way along and at the top of the plot
    els = {e["id"]: e for e in got["chart"]["els"]}
    plot = els["pane0/plot"]["box"]
    assert els["pane0/peak0"]["box"][0] < plot[0] + plot[2] / 2 and els["pane0/peak0"]["box"][1] < els["pane0/peak1"]["box"][1]
    assert roles(got["bars"]["els"])["bar"] == 3
    sp = roles(got["spans"]["els"])
    assert sp["lane"] == 2 and sp["span"] == 5 and sp["lane-label"] == 2
    d = roles(got["diagram"]["els"])
    assert d["node"] == 4 and d["edge"] == 4 and d["node-label"] == 8


def test_predictions_are_deterministic_inside_the_panel_and_ranked(got):
    for name, g in got.items():
        w = CASES[name]["w"]
        assert g["same"], name
        assert sorted(e["rank"] for e in g["els"]) == list(range(len(g["els"]))), name
        for e in g["els"]:
            x, y, ew, eh = e["box"]
            assert x >= 0 and y >= 0 and ew >= 0 and eh >= 0 and x + ew <= w + 1, (name, e)
    # a table is read row by row: the header, then row 0's cells left to right, then row 1's
    r = {e["id"]: e["rank"] for e in got["table"]["els"]}
    assert "title" not in r and r["h0"] < r["row0/c0"] < r["row0/c2"] < r["row1/c0"]
    # a stat tile: its number before its label, tile by tile
    r = {e["id"]: e["rank"] for e in got["stat"]["els"]}
    assert r["tile0/number"] < r["tile0/label"] < r["tile1/number"]
    assert all(e["answer"] for e in got["stat"]["els"] if e["role"] == "number")


def test_features_are_there_for_the_eye_models(got):
    for g in got.values():
        for f in g["feats"]:
            assert set(f) >= {"area", "ink", "contrast", "font", "answer", "hue", "px", "py", "rank", "kind", "container"}
            assert 0 <= f["px"] <= 1 and 0 <= f["py"] <= 1 and f["area"] >= 0
    big = max((f for f in got["stat"]["feats"] if f["role"] == "number"), key=lambda f: f["font"])
    assert big["font"] > 20 and big["kind"] == "number"


def test_a_prediction_compared_with_itself_matches_everything(got):
    for g in got.values():
        s = g["self"]
        assert s["matched"] == s["predicted"] == s["measured"] and s["heldOk"] == s["held"] and s["iouMedian"] == 1
