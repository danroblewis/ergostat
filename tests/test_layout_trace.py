"""The solve trace (ergostat/web/ui/src/lib/layout/trace.ts): why the page solver chose a layout, for the explain view.
Run in node on the solver tests' synthetic pages:

- recorded only when asked (`why`), and asking never changes the layout or its score;
- the chosen layout scored again by the probe scores as chosen (the counterfactuals are on its scale);
- every panel on the page has a line: its value (the best nearby page without it), its moves, a note in words, the
  low-value marker exactly when its value is under LOW_VALUE; every panel not on the page says why;
- the score by term sums to the total."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_layout_solver import page

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"

RUNNER = """
import { solve } from "./src/lib/layout/solve.ts";
import { factsOf } from "./src/lib/layout/facts.ts";
import { LOW_VALUE } from "./src/lib/layout/trace.ts";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const key = (L) => JSON.stringify([L.order, L.rows.map((r) => [r.ids, r.spans, r.height]), L.links.map((l) => [l.dim, l.writer, l.readers]), L.folded, L.added, Math.round(L.total * 1000)]);
const out = [];
for (const c of cases) for (const budget of [0, 20000]) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const page = { panels: facts, width: c.width, fold: 780 };
  const plain = solve(page, { budget });
  const why = solve(page, { budget, why: true });
  out.push({ width: c.width, budget, same: key(plain) === key(why), plainTrace: !!plain.trace, trace: why.trace, placed: Object.keys(why.placed),
    silent: facts.filter((f) => f.silent || f.head).map((f) => f.id), all: facts.map((f) => f.id), total: why.total, low: LOW_VALUE });
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("trace")
    entry = UI / f".trace-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "trace.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    cases = [page(w) for w in (1280, 900, 480)] + [page(1280, bare=True)]
    out = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_the_trace_is_recorded_only_when_asked_and_never_moves_the_page(got):
    for c in got:
        assert c["same"], (c["width"], c["budget"])
        assert not c["plainTrace"] and c["trace"], (c["width"], c["budget"])


def test_the_chosen_layout_rescores_as_chosen(got):
    for c in got:
        assert c["trace"]["rescored"], (c["width"], c["budget"])


def test_every_panel_on_the_page_says_why_and_its_value(got):
    for c in got:
        t = c["trace"]
        shown = [i for i in c["placed"] if i not in c["silent"]]
        assert set(t["panels"]) == set(shown)
        for line in t["panels"].values():
            assert len(line["note"]) >= 3 and all(isinstance(s, str) and s for s in line["note"])
            if line["value"] is None:
                assert line["note"][0].startswith("required")
            else:
                assert line["low"] == (line["value"] < c["low"])
                # (a low-value panel is marked, unless a hard rule requires it: the head, what the page is for)
                head = line["note"][0]
                assert head.startswith(("low value", "required")) if line["low"] else head.startswith("worth")
                assert line["low"] is False or line["keptBy"]


def test_every_panel_not_on_the_page_says_why(got):
    for c in got:
        t = c["trace"]
        lines = {x["id"]: x for x in t["candidates"]}
        for i in c["all"]:
            if i in c["silent"]:
                continue
            assert i in lines, i
            assert lines[i]["because"], lines[i]
            assert (lines[i]["decision"] == "shown") == (i in c["placed"])


def test_the_score_by_term_sums_to_the_total(got):
    for c in got:
        t = c["trace"]
        assert abs(sum(x["contribution"] for x in t["terms"] if x["votes"]) - c["total"]) < 0.01 * max(1, len(t["terms"]))
        assert t["unit"] == "demerits" and t["search"]["traceMs"] >= 0


def test_the_explain_switch_is_read_only_through_the_pages_environment_variables():
    # (lib/env.ts: one place for the page's switches kept in localStorage; DESIGNING-PAGES.md lists them. There is no
    # layout switch: every page is laid out by the solver, tests/test_every_page_solved.py)
    src = UI / "src"
    for key in ('"ergostat.explain"', "'ergostat.explain'"):
        users = [p for p in src.rglob("*.ts*") if key in p.read_text() and p.name != "env.ts"]
        assert not users, (key, users)
    env = (src / "lib" / "env.ts").read_text()
    docs = (UI.parent.parent.parent / "docs" / "DESIGNING-PAGES.md").read_text()
    import re
    for name in re.findall(r'"(ergostat\.[a-z.-]+)"', env):
        assert f"`{name}`" in docs, name


def test_the_trace_carries_each_panels_answer_constants_from_predicted_elements(got):
    """MODEL.md §1.6: per panel, its answer elements' looks (within B) and P(seen in the glance), from the PREDICTED
    elements (readers/eyes-elements.ts elementConstants), so a rendering never drawn can be priced."""
    seen = 0
    for c in got:
        e = (c["trace"] or {}).get("eyes") or {}
        for pid, a in (e.get("elements") or {}).items():
            seen += 1
            assert a["ids"] and all(i.startswith(pid + "|") for i in a["ids"])
            assert 0 <= a["looks"] <= 15 and 0 <= a["seen"] <= 1
    assert seen
