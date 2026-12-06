"""The viewport (ergostat/web/ui/src/lib/layout/readers/viewport.ts) and the explain overlay's eyes (src/inspect/Overlay.tsx)
(the owner, 2026-12-06: "the panel for 1 crosses below the fold so it's impossible for the user to look at that
first, that would require a scroll"), run in node:

- a box is wholly on the first screen, partly (crossing the fold: only its visible part), or below it;
- the gaze path the overlay numbers is over the first screen only: a panel below the fold, or with only a sliver above
  it, is never a stop, however likely the whole-page chain makes it; a stop is drawn on its panel's visible part;
- with no chain in the trace, the path is the trace's path with what is off the first screen taken out."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"

RUNNER = """
import { onScreen, lookable, firstScreenPath, foldIn } from "./src/lib/layout/readers/viewport.ts";
import { firstPath, onFirstScreen, eyeWords } from "./src/inspect/Overlay.tsx";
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
    assert "only if the reader scrolls" in got["wordsBelow"]
    assert got["wordsPart"].startswith("partly on the first screen (60% of it")


def test_the_fold_is_the_viewport_less_where_the_page_starts(got):
    assert got["fold"] == [836, 0]
