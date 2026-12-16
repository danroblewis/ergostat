"""The vocabulary's two copies are one (the layout report's ARCHITECTURE.md rule 7: one specification, two
implementations): ergostat/layout/vocabulary.py, which `check`'s critic reads, and web/ui/src/lib/vocabulary, the
page's, give the same forms, reasons, sizes and skeletons for every fixture panel over a grid of widths and heights.
And the ladder's own rules: a form that cannot do what a panel declares is not legal, the proposed forms are chosen by
height, and the page's breakpoints are kept."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from ergostat.layout import vocabulary as v

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ergostat" / "web" / "ui"

PANELS = {
    "table": ({"title": "t", "writes": {"click": "x"}, "columns": [
        {"name": "id", "chars": 9, "format": "link"}, {"name": "state", "chars": 7}, {"name": "last", "chars": 7, "format": "ago"},
        {"name": "n", "chars": 3, "format": "number"}, {"name": "why", "chars": 30, "title": ""}]}, {"rows": 13, "columns": 5}),
    "table-fit": ({"title": "t", "fit": True, "size": "full", "note_lines": 1}, {"rows": 4, "columns": 2}),
    "table-empty": ({"title": "t", "fit": True}, {"rows": 0, "columns": 3}),
    "table-spark": ({"title": "t", "fit": True, "size": "l", "columns": [{"name": "goal", "chars": 12},
                    {"name": "over the window", "chars": 15, "format": "sparkline"}]}, {"rows": 3, "columns": 2}),
    "stat": ({"title": "s", "fit": True, "spark": True, "of": True}, {"tiles": 5}),
    "stat-one": ({"title": "s", "fit": True, "label": False}, {"tiles": 1}),
    "time-chart": ({"title": "c", "fit": True, "writes": {"drag": True}}, {"series": 3, "panes": 2, "said": 1}),
    "time-chart-end": ({"title": "c", "fit": True, "legend": "end", "writes": {"click": "s"}}, {"series": 11, "panes": 1}),
    "response": ({"title": "r", "fit": True, "mode": "response"}, {"series": 3}),
    "spans": ({"title": "p", "lane": True, "writes": {"drag": True, "click": "x"}}, {"lanes": 4, "lane_chars": 14}),
    "spans-one": ({"title": "p", "fit": True}, {"labels": 3}),
    "document-fields": ({"title": "d", "format": "fields"}, {"fields": 5, "chars": 240, "label_chars": 11}),
    "document-shape": ({"title": "d", "format": "shape"}, {"lede": 57, "chars": 210, "rows": 5, "pairs": 9, "heads": 2}),
    "document-head": ({"title": "", "format": "row", "head": True}, {"fields": 4, "chars": 40, "label_chars": 6}),
    "document-text": ({"title": "d", "format": "text", "lines": 6}, {"chars": 1400}),
    "document-code": ({"title": "d", "format": "code", "lines": 15}, {"lines": 40}),
    "diagram": ({"title": "g", "fit": True}, {"nodes": 15}),
    "diagram-big": ({"title": "g", "fit": True}, {"nodes": 60}),
    "log": ({"title": "l", "compact": True}, {"rows": 80}),
    "log-changes": ({"title": "l", "fit": True, "changes": True, "page": 25}, {"rows": 12}),
    "bars": ({"title": "b", "fit": True, "beside": 2, "writes": {"click": "x"}}, {"rows": 6, "label_chars": 14}),
    "decisions": ({"title": "x", "fit": True}, {"entries": 3, "chars": 900}),
    "decisions-none": ({"title": "x", "fit": True}, {"entries": 0}),
}
WIDTHS = (150, 259, 260, 300, 419, 420, 640, 1260)
HEIGHTS = (None, 40, 60, 90, 140, 300)


def kind_of(name: str) -> str:
    return "time-chart" if name.startswith("time-chart") or name == "response" else name.split("-")[0]


def cases() -> list:
    return [{"name": n, "kind": kind_of(n), "cfg": cfg, "stats": st, "w": w, "h": h}
            for n, (cfg, st) in PANELS.items() for w in WIDTHS for h in HEIGHTS]


def python_answers(cs: list) -> list:
    out = []
    for c in cs:
        forms = v.ladder(c["kind"], c["cfg"], c["stats"], c["w"], c["h"])
        out.append({"forms": forms, "chosen": v.choose(c["kind"], c["cfg"], c["stats"], c["w"], c["h"])["id"],
                    "sizes": {f["id"]: v.size(c["kind"], f["id"], c["cfg"], c["stats"], c["w"]) for f in forms},
                    "skeletons": {f["id"]: v.skeleton(c["kind"], f["id"], c["cfg"], c["stats"], c["w"], c["h"]) for f in forms}})
    return out


RUNNER = """
import { ladder, choose, size, skeleton } from "./src/lib/vocabulary/index.ts";
const cs = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = cs.map((c) => {
  const forms = ladder(c.kind, c.cfg, c.stats, c.w, c.h);
  return { forms, chosen: choose(c.kind, c.cfg, c.stats, c.w, c.h).id,
    sizes: Object.fromEntries(forms.map((f) => [f.id, size(c.kind, f.id, c.cfg, c.stats, c.w)])),
    skeletons: Object.fromEntries(forms.map((f) => [f.id, skeleton(c.kind, f.id, c.cfg, c.stats, c.w, c.h)])) };
});
process.stdout.write(JSON.stringify(out));
"""


def page_answers(cs: list, tmp: Path) -> list:
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's copy")
    entry = UI / f".vocabulary-golden-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "golden.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    got = subprocess.run(["node", str(bundle)], input=json.dumps(cs), capture_output=True, text=True, check=True)
    return json.loads(got.stdout)


def same(a, b, path="") -> list:
    """Where two answers differ (numbers within 0.011 px, the rounding of a hundredth)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [d for k in sorted(set(a) | set(b)) for d in (same(a.get(k), b.get(k), f"{path}.{k}"))]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{path}: {len(a)} against {len(b)}"]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in same(x, y, f"{path}[{i}]")]
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return [] if abs(a - b) <= 0.011 else [f"{path}: {a} against {b}"]
    return [] if a == b else [f"{path}: {a!r} against {b!r}"]


def test_the_page_s_copy_answers_as_check_s(tmp_path):
    cs = cases()
    py, js = python_answers(cs), page_answers(cs, tmp_path)
    diffs = [(c["name"], c["w"], c["h"], d) for c, a, b in zip(cs, py, js) for d in same(a, b)]
    assert not diffs, diffs[:10]


def test_a_form_that_drops_what_the_panel_declares_is_not_legal():
    cfg, st = PANELS["table"]
    forms = {f["id"]: f for f in v.ladder("table", cfg, st, 200)}
    assert forms["tiny"]["fits"] and not forms["tiny"]["legal"]          # what the page draws today
    assert v.choose("table", cfg, st, 200)["id"] == "pick-list"           # what it may draw
    cfg, st = PANELS["spans"]                                            # 22 px lanes: under the 24 px floor
    assert not v.ladder("spans", cfg, st, 900)[0]["legal"]
    assert "under the 24 px target floor" in v.ladder("spans", cfg, st, 900)[0]["reason"]


def test_the_proposed_forms_are_chosen_by_height():
    cfg, st = PANELS["spans"]
    assert v.choose("spans", cfg, st, 900)["id"] == "whole" or not v.ladder("spans", cfg, st, 900)[0]["legal"]
    strip = v.choose("spans", cfg, st, 900, 90)
    assert strip["id"] == "strip" and strip["built"] and "4 lanes merge into one row of ticks" in strip["reason"]
    assert v.choose("spans", cfg, st, 900, 40)["id"] == "title-word"
    cfg, st = PANELS["time-chart"]
    assert v.choose("time-chart", cfg, st, 900, 90)["id"] == "strip"
    assert v.choose("time-chart", cfg, st, 900)["id"] == "whole"
    sk = v.skeleton("time-chart", "strip", cfg, st, 900, 90)
    assert [t["gesture"] for t in sk["targets"]] == ["drag"] and sk["targets"][0]["box"][3] >= v.TARGET_FINE
