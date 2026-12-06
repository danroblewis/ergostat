"""The viewport (ergostat/web/ui/src/lib/layout/readers/viewport.ts) and the explain overlay's eyes (src/inspect/Overlay.tsx)
(the owner, 2026-12-06: "the panel for 1 crosses below the fold so it's impossible for the user to look at that
first, that would require a scroll"), run in node:

- a box is wholly on the first screen, partly (crossing the fold: only its visible part), or below it;
- the gaze path the overlay numbers is over the first screen only: a panel below the fold, or with only a sliver above
  it, is never a stop, however likely the whole-page chain makes it; a stop is drawn on its panel's visible part;
- with no chain in the trace, the path is the trace's path with what is off the first screen taken out;
- the scroll-depth model (viewport-params.json, fitted on GazeMining) equals its Python specification, reproduces its
  fit's table, and is a probability that falls with depth and grows with time;
- the eye models read the viewport: a panel on the first screen is in view, one below only after scrolling, never
  looked at more often than it is in view, and an answer moved below the fold is likelier missed."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"

RUNNER = """
import { onScreen, lookable, firstScreenPath, foldIn } from "./src/lib/layout/readers/viewport.ts";
import { firstPath, onFirstScreen, eyeWords } from "./src/inspect/Overlay.tsx";
import { pDepth, needOf, pInView, timeInView } from "./src/lib/layout/readers/viewport.ts";
import { viewportOf, missedOf, GLANCE_S, GLANCE_B } from "./src/lib/layout/readers/m2-paths.ts";
import { elementEyes, nodesOf } from "./src/lib/layout/readers/eyes-elements.ts";
const out = {};
out.on = [[0, 0, 100, 300], [0, 600, 100, 300], [0, 700, 100, 100], [0, 800, 100, 100], [0, 790, 100, 40]].map((b) => onScreen(b, 780));
out.look = out.on.map((s, i) => lookable(s, [300, 300, 100, 100, 40][i]));
// (a chain where the panel below the fold, c, is the likeliest start and the likeliest next from everywhere)
const ids = ["a", "b", "c"];
const p0 = [0.2, 0.1, 0.7];
const P = [0.1, 0.2, 0.7, 0.3, 0.1, 0.6, 0.1, 0.1, 0.8];
out.path = firstScreenPath(ids, p0, P, new Set(["a", "b"]));
out.none = firstScreenPath(ids, p0, P, new Set());
const boxes = [{ id: "a", top: 0, left: 0, width: 500, height: 300 }, { id: "b", top: 320, left: 0, width: 500, height: 300 },
  { id: "c", top: 760, left: 0, width: 500, height: 600 }];
const t = { panels: {}, eyes: { attention: { a: 0.2, b: 0.1, c: 0.5 }, background: 0.2, first: {}, ttff: { a: 1, b: 2, c: 0.5 }, reach: { a: 1, b: 1, c: 1 },
  path: ["c", "a", "b"], B: 15, status: {}, chain: { ids, p0, P } } };
out.overlay = firstPath(t, boxes, 780);
out.overlayTall = firstPath(t, boxes, 1400);
out.onFirst = [...onFirstScreen(boxes, 780)];
out.noChain = firstPath({ ...t, eyes: { ...t.eyes, chain: undefined } }, boxes, 780);
out.wordsBelow = eyeWords(t, "c", onScreen([0, 760, 500, 600], 780), 600).text;
out.wordsPart = eyeWords(t, "b", onScreen([0, 600, 500, 300], 780), 300).text;
out.fold = [foldIn(64, 900), foldIn(1000, 900)];
out.depth = [[2, 0.01], [5.6, 0.25], [5.6, 0.5], [7, 1], [15, 2], [5.6, 0], [0, 1]].map(([t, d]) => [t, d, pDepth(t, d)]);
out.table = {};
for (const t of [2, 4, 5.6, 7, 10, 15]) out.table[t] = [0.01, 0.25, 0.5, 1, 2].map((d) => pDepth(t, d));
out.need = [needOf([0, 0, 10, 100], 780), needOf([0, 760, 10, 100], 780), needOf([0, 1560, 10, 100], 780)];
out.glance = [GLANCE_S, GLANCE_B, timeInView(GLANCE_S, 0), timeInView(GLANCE_S, 0.5)];
// (a page of three rows a screen and a half tall, and the same with the answer (a) moved two screens down)
const geo = (boxes, fold = 780) => ({ width: 1150, fold, panels: boxes.map((b, i) => ({ id: "p" + i, box: b, c: [b[0] + b[2] / 2, b[1] + b[3] / 2] })) });
const page = [[0, 0, 560, 300], [590, 0, 560, 300], [0, 320, 1150, 300], [0, 760, 560, 300], [590, 1100, 560, 300], [0, 2400, 1150, 300]];
const v = viewportOf(geo(page));
out.view = Object.fromEntries([...v.panels].map(([k, x]) => [k, x]));
out.B0 = v.B0; out.firstIds = v.first.ids;
const movedPage = page.map((b, i) => (i === 0 ? [0, 1700, 560, 300] : b));
out.missed = [missedOf(v, ["p0"]), missedOf(viewportOf(geo(movedPage)), ["p0"]), missedOf(v, ["p5"]), missedOf(v, ["p0", "p5"])];
// (elements: a stat panel at the top left, a table beside it, a chart whose answer is below the fold; the same page
// with the stat's number moved below the fold)
const stat = (y) => ({ panel: "s", kind: "stat", box: [0, y, 300, 160], source: "measured", elements: [
  { id: "title", role: "title", box: [8, 8, 120, 16], chars: 10, font: 14, rank: 0 },
  { id: "tile0", role: "tile", box: [8, 30, 200, 110], rank: 1 },
  { id: "tile0/number", role: "number", box: [16, 40, 40, 56], chars: 2, font: 48, answer: true, parent: "tile0", rank: 2 },
  { id: "tile0/label", role: "label", box: [16, 104, 120, 14], chars: 12, font: 12, parent: "tile0", rank: 3 }] });
const table = { panel: "t", kind: "table", box: [320, 0, 600, 400], source: "measured", elements: [
  { id: "title", role: "title", box: [8, 8, 160, 16], rank: 0 },
  ...[0, 1, 2, 3, 4, 5].map((i) => ({ id: `row${i}/c0`, role: "cell", box: [8, 40 + 24 * i, 200, 16], chars: 20, font: 13, rank: 1 + i }))] };
const chart = { panel: "c", kind: "time-chart", box: [0, 700, 920, 300], source: "measured", elements: [
  { id: "title", role: "title", box: [8, 8, 160, 16], rank: 0 },
  { id: "pane0/latest0", role: "latest", box: [800, 20, 60, 16], answer: true, rank: 1 },
  { id: "pane0/line0", role: "line", box: [8, 40, 880, 220], weight: 150, rank: 2 }] };
const E = elementEyes([stat(0), table, chart], 1150, 600);
out.el = { nodes: E.nodes.map((n) => n.id), first: E.view.first.ids, path: E.path, share: [...E.share.values()].reduce((a, b) => a + b, 0) + E.background,
  answers: E.answers, ink: E.nodes.find((n) => n.el === "pane0/line0"), B: E.B };
const E2 = elementEyes([stat(620), table, chart], 1150, 600);
out.el2 = E2.answers;
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("viewport")
    entry = UI / f".viewport-test-{os.getpid()}.tsx"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "viewport.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", "--jsx=automatic", f"--outfile={bundle}",
                        "--log-level=error"], check=True, cwd=UI)
    finally:
        entry.unlink()
    out = subprocess.run(["node", str(bundle)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_a_box_is_on_the_first_screen_partly_or_below(got):
    full, part, part2, below, sliver = got["on"]
    assert full["where"] == "full" and full["frac"] == 1
    assert part["where"] == "part" and part["visible"] == 180 and abs(part["frac"] - 0.6) < 1e-9
    assert part2["where"] == "part" and part2["visible"] == 80
    assert below["where"] == "below" and below["visible"] == 0
    assert sliver["where"] == "part" and sliver["visible"] == 0 or sliver["where"] == "below"
    assert got["look"] == [True, True, True, False, False]


def test_nothing_below_the_fold_is_ever_a_numbered_stop(got):
    # (c is the likeliest start and next of the whole-page chain, and below the fold: it is never numbered)
    assert got["path"] == ["a", "b"]
    assert got["none"] == []
    # (c has only 20 px on a 780 px first screen: not lookable; on a 1400 px screen it is, and comes first)
    assert got["onFirst"] == ["a", "b"]
    assert got["overlay"] == ["a", "b"]
    assert got["overlayTall"][0] == "c"
    assert got["noChain"] == ["a", "b"]


def test_the_words_say_below_the_first_screen_and_partly_on_it(got):
    assert got["wordsBelow"].startswith("below the first screen")
    assert "seen only after scrolling (probability ?" in got["wordsBelow"]
    assert got["wordsPart"].startswith("partly on the first screen (60% of it")


def test_the_fold_is_the_viewport_less_where_the_page_starts(got):
    assert got["fold"] == [836, 0]


VP = json.loads((UI / "src" / "lib" / "layout" / "readers" / "viewport-params.json").read_text())


def p_depth(t, d):
    if d <= 0:
        return 1.0
    if t <= 0:
        return 0.0
    n, h, s = 96, t / 96, 0.0
    for i in range(n):
        u = (i + 0.5) * h
        s += math.exp(-u / VP["tau"]) / VP["tau"] * math.exp(-d / (VP["rho"] * (t - u))) * h
    return (1 - VP["q0"]) * s


def test_the_scroll_depth_model_equals_its_specification_and_its_fit(got):
    for t, d, v in got["depth"]:
        assert v == pytest.approx(p_depth(t, d), abs=1e-9)
    # (the fit's own table is at q0 = 0, the explorers; shipped with the declared q0 of readers who never scroll)
    for t, row in got["table"].items():
        fitted = VP["table"]["byT"][str(t) if str(t) in VP["table"]["byT"] else str(float(t))]["fitted"]
        for a, b in zip(row, fitted):
            assert a / (1 - VP["q0"]) == pytest.approx(b, abs=1.5e-3)


def test_the_scroll_depth_is_a_probability_falling_with_depth_and_growing_with_time(got):
    T = got["table"]
    for t, row in T.items():
        assert all(0 <= x <= 1 - VP["q0"] + 1e-12 for x in row)
        assert all(a >= b for a, b in zip(row, row[1:]))
    ts = sorted(T, key=float)
    for a, b in zip(ts, ts[1:]):
        assert all(x <= y + 1e-12 for x, y in zip(T[a], T[b]))
    assert got["depth"][5][2] == 1 and got["depth"][6][2] == 0


def test_the_glance_is_the_budget_at_ueyes_rate(got):
    S, B, whole, half = got["glance"]
    assert B == 15 and 5 < S < 6.5
    assert whole == pytest.approx(S) and 0 < half < S * 0.25
    assert got["need"][0] == 0 and 0 < got["need"][1] < 0.05 and 1 < got["need"][2] < 1.1


def test_the_eye_models_read_the_viewport(got):
    view = got["view"]
    # (on the first screen: in view; p3 crosses the fold with 20 px showing: not lookable before scrolling, barely after)
    for k in ("p0", "p1", "p2"):
        assert view[k]["need"] == 0 and view[k]["pInView"] == 1 and view[k]["on"] == "full"
    assert view["p3"]["on"] == "part" and view["p3"]["need"] > 0 and "p3" not in got["firstIds"]
    assert view["p4"]["on"] == "below" and view["p4"]["pInView"] < view["p3"]["pInView"] < 1
    assert view["p5"]["pInView"] < 0.02
    for k, x in view.items():
        assert 0 <= x["pLooked"] <= x["pInView"] + 1e-12, k
    assert view["p3"]["pLooked"] < view["p0"]["pLooked"]
    assert 1 <= got["B0"] <= 15


def test_an_answer_moved_below_the_fold_is_likelier_missed(got):
    near, far, deep, both = got["missed"]
    assert near < far
    assert deep > 0.95
    assert both <= near + 1e-12



def test_the_element_models_read_elements_on_the_first_screen(got):
    el = got["el"]
    # (containers are not states: the eye lands on what they hold)
    assert "s|tile0" not in el["nodes"] and "s|tile0/number" in el["nodes"]
    # (reading order: panels row-major, then each panel's own order)
    assert el["nodes"].index("s|title") < el["nodes"].index("s|tile0/number") < el["nodes"].index("t|title")
    assert set(el["path"]) <= set(el["first"]) and len(el["path"]) == len(set(el["path"])) >= 2
    assert not any(i.startswith("c|") for i in el["first"])
    assert el["share"] == pytest.approx(1, abs=1e-9)
    # (a line is the ink it draws, not its bounding box)
    ink = el["ink"]
    assert ink["thin"] and ink["ink"][2] * ink["ink"][3] < 0.1 * ink["box"][2] * ink["box"][3]


def test_an_answer_element_below_the_fold_costs_the_glance_and_is_seen_less(got):
    a, b = got["el"]["answers"], got["el2"]
    assert a["s"]["looks"] < got["el"]["B"] and 0 < a["s"]["seen"] <= 1
    assert b["s"]["looks"] == got["el"]["B"] and b["s"]["seen"] < a["s"]["seen"]
    assert a["c"]["looks"] == got["el"]["B"] and a["c"]["seen"] < 0.3
