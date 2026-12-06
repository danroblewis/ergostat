"""The page-layout solver (ergostat/web/ui/src/lib/layout/solve.ts, a prototype), run in node on synthetic pages:

- deterministic: the same page solved twice, or given its panels in another order, gives the same layout (a work
  budget, never a wall clock; integer scores; ARCHITECTURE §5.4);
- the K-best fixed-order row breaker finds the exhaustive best's row cost on small pages (§5.4's property test);
- only legal forms: a panel that writes a filter is drawn in a form that keeps the gesture;
- a page of its base query alone is never laid out empty while its query has something to show;
- the quick layout (budget 0) does no search beyond the first candidates."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"

RUNNER = """
import { solve, breakRows, K_BEST } from "./src/lib/layout/solve.ts";
import { factsOf } from "./src/lib/layout/facts.ts";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const key = (L) => JSON.stringify([L.order, L.rows.map((r) => [r.ids, r.spans, r.height]), L.links.map((l) => [l.dim, l.writer, l.readers]),
  L.folded, L.added, Math.round(L.total * 1000)]);
const out = cases.map((c) => {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const page = { panels: facts, width: c.width, fold: 780 };
  const a = solve(page, { budget: c.budget ?? 100000 });
  const b = solve(page, { budget: c.budget ?? 100000 });
  const r = solve({ ...page, panels: [...facts].reverse() }, { budget: c.budget ?? 100000 });
  const q = solve(page, { budget: 0 });
  const order = facts.filter((f) => !f.silent).map((f) => f.id);
  return { first: a.order[0], same: key(a) === key(b), reversed: key(a) === key(r), quick: q.search, placed: Object.keys(a.placed).length,
    links: a.links.map((l) => ({ writer: l.writer, gesture: l.gesture, keeps: a.placed[l.writer].form.gestures.map((g) => g.kind) })),
    kbest: breakRows(page, order, K_BEST)[0], exhaustive: breakRows(page, order, 1e9)[0] };
});
process.stdout.write(JSON.stringify(out));
"""


def table(n_rows: int, cols: list[str], values) -> dict:
    return {"columns": [{"name": c, "type": "text"} for c in cols], "rows": [values(i) for i in range(n_rows)]}


def page(width: int, bare: bool = False, head: bool = False) -> dict:
    sys_of = lambda i: ["alpha", "beta", "gamma"][i % 3]
    goals = {"def": {"panel": "table", "id": "goals", "title": "Goals", "query": {"model": "$slice | goals | show name, system, state | as table"}},
             "answer": table(9, ["name", "system", "state"], lambda i: [f"g{i}", sys_of(i), ["met", "off"][i % 2]])}
    blocks = {"def": {"panel": "table", "id": "blocks", "title": "Blocks", "query": {"model": "$slice | blocks | show name, system | as table"}},
              "answer": table(14, ["name", "system"], lambda i: [f"b{i}", sys_of(i)])}
    stocks = {"def": {"panel": "time-chart", "id": "levels", "title": "Levels", "query": {"model": "$slice | stocks | as time-chart"}},
              "answer": {"series": [{"kind": "stock", "unit": "tasks", "name": f"s{i}"} for i in range(3)]}}
    runs = {"def": {"panel": "spans", "id": "runs", "title": "Runs", "draw": {"lane": "block"},
                    "query": {"model": "$slice | blocks | runs | as spans"}},
            "answer": table(12, ["block", "start", "end", "system"], lambda i: [f"b{i % 4}", str(1764900000 + 60 * i), str(1764900030 + 60 * i), sys_of(i)])}
    note = {"def": {"panel": "document", "id": "about", "title": "About", "query": {"model": "$slice | as document"}},
            "answer": {"columns": [{"name": "says", "type": "text"}], "rows": [["what this is, in a sentence or two of words."]]}}
    ps = [goals, blocks, stocks, runs, note]
    if head:                                       # (the base query's head among its candidates: solver v3)
        note = {**note, "def": {**note["def"], "draw": {"format": "fields", "crumbs": "address"}}}
        ps = [goals, blocks, stocks, runs, note]
    if bare:
        ps = [{**p, "origin": "candidate", "def": {**p["def"], "solverView": p["def"]["id"]}} for p in ps]
    return {"width": width, "panels": ps}


@pytest.fixture(scope="module")
def solved(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("solver")
    entry = UI / f".solver-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "solver.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    cases = [page(w) for w in (1280, 900, 480)] + [page(w, bare=True) for w in (1280, 480)] + [page(1280, bare=True, head=True)]
    got = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True)
    return json.loads(got.stdout)


def test_the_same_page_gives_the_same_layout(solved):
    assert all(c["same"] for c in solved)
    assert all(c["reversed"] for c in solved)


def test_the_k_best_row_breaker_finds_the_exhaustive_best(solved):
    assert [c["kbest"] for c in solved] == [c["exhaustive"] for c in solved]


def test_a_writer_keeps_its_gesture(solved):
    for c in solved:
        for link in c["links"]:
            assert link["gesture"] in link["keeps"], link


def test_a_page_of_its_query_alone_is_never_empty(solved):
    assert all(c["placed"] >= 1 for c in solved[3:])


def test_a_candidate_head_is_first_once_it_is_on_the_page(solved):
    # (a head not yet on the page asks nothing of the order: before solver v3 every order was refused, and none drawn)
    assert solved[5]["placed"] >= 1 and solved[5]["first"] == "about"


def test_the_quick_layout_does_no_search(solved):
    for c in solved:
        assert c["quick"]["ended"] == "quick"
