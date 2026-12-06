"""M5, memory (ergostat/web/ui/src/lib/layout/readers/m5-memory.ts; docs/solver/proposals/m5-memory.md), run in node
on the solver tests' synthetic pages:

- the trace: a place is learnt over sightings and forgotten over visits away (ACT-R, the fitted τ);
- m5.chunks: a probability per question, 0 within four chunks; a filter set beside its panel is read, not held;
- m5.split: a reader moved far from its writer, across the fold, costs look-backs it did not before;
- m5.relearn: nothing for a first visit or an unchanged layout; a reorder costs in proportion to what was learnt;
  rescaling (spans only) costs nothing (Scarr 2013);
- all three are computed and explained, never voting, in either scoring;
- each costs under the page-level budget (ARCHITECTURE §4.6: 200 µs), measured on a warm input."""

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
import { inputOf, explain, voting } from "./src/lib/layout/registry.ts";
import { chunks, split, relearn, pLoc, activation, relearnCost, namesInForce } from "./src/lib/layout/readers/m5-memory.ts";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const time = (f, n = 400) => { for (let i = 0; i < 50; i++) f(); const ts = []; for (let k = 0; k < 5; k++) { const t = performance.now(); for (let i = 0; i < n; i++) f(); ts.push(((performance.now() - t) / n) * 1000); } return ts.sort((a, b) => a - b)[2]; };
const daily = (n, gap = 1) => Array.from({ length: n }, (_, i) => gap + i);
const out = { laws: { p0: pLoc([]), p1: pLoc([1]), p5: pLoc(daily(5)), p20: pLoc(daily(20)), p20gap: pLoc(daily(20, 60)), b1: activation([1]),
  r0: relearnCost(daily(20), 0, 3), r1: relearnCost([1], 1, 3), r20: relearnCost(daily(20), 1, 3), r20far: relearnCost(daily(20), 1, 8),
  chain: namesInForce([{ dim: "a", names: ["a"], writer: "w1", readers: ["w2"] }, { dim: "b", names: ["b"], writer: "w2", readers: ["r"] }], "r") },
  voting: { weighted: voting("weighted").map((t) => t.id), currency: voting("currency").map((t) => t.id) }, cases: [] };
for (const c of cases) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const page = { panels: facts, width: c.width, fold: 780 };
  const w = solve(page, { budget: 20000 });
  const byId = new Map(facts.map((f) => [f.id, f]));
  const writable = new Set(facts.flatMap((f) => f.emits.map((e) => e.dim)));
  const mk = (pg) => ({ page: { ...pg, panels: facts.filter((f) => w.placed[f.id]) }, all: facts, byId, writable, importance: new Map(), totalImportance: 1 });
  const ctx = mk(page);
  const ev = (t, d, cx = ctx) => { const e = t.eval(inputOf(d, cx)); const bq = e.byQuestion || {}; return { value: e.value, sum: Object.values(bq).reduce((a, b) => a + b, 0), max: Math.max(0, ...Object.values(bq)), why: e.why }; };
  const order = w.order.filter((i) => w.placed[i]);
  const remember = (o, extra = {}) => ({ band: w.band, shown: o, order: o, row: Object.fromEntries(order.map((i) => [i, w.placed[i].row])), span: Object.fromEntries(order.map((i) => [i, w.placed[i].span])), fit: Object.fromEntries(order.map((i) => [i, w.placed[i].fit])), links: [], ...extra });
  const rev = [...order].reverse();
  const revRows = Object.fromEntries(rev.map((i, k) => [i, k]));
  const trace = (n) => Object.fromEntries(order.map((i) => [i, daily(n)]));
  const r = { width: c.width, band: w.band, links: w.links.length, n: order.length, chunks: ev(chunks, w), split: ev(split, w),
    relearnFirst: ev(relearn, w),
    relearnSame: ev(relearn, w, mk({ ...page, last: remember(order), trace: trace(20) })),
    relearnScaled: ev(relearn, w, mk({ ...page, last: remember(order, { span: Object.fromEntries(order.map((i) => [i, 12])) }), trace: trace(20) })),
    relearnMoved1: ev(relearn, w, mk({ ...page, last: remember(rev, { row: revRows }), trace: trace(1) })),
    relearnMoved20: ev(relearn, w, mk({ ...page, last: remember(rev, { row: revRows }), trace: trace(20) })),
    relearnNoTrace: ev(relearn, w, mk({ ...page, last: remember(rev, { row: revRows }) })) };
  if (w.links.length) {
    const l = w.links[0], rd = l.readers[0];
    const far = { ...w, placed: { ...w.placed, [rd]: { ...w.placed[rd], y: w.placed[rd].y + 3000 } }, height: w.height + 3000 };
    r.splitFar = ev(split, far);
    r.splitUnlinked = ev(split, { ...w, links: [] });
    r.chunksUnlinked = ev(chunks, { ...w, links: [] });
    r.chunksFar = ev(chunks, far);
  }
  const ex = explain(w, ctx, "currency");
  r.explain = ex.rows.filter((x) => x.id.startsWith("m5.")).map((x) => ({ id: x.id, votes: x.votes, status: x.status, error: x.error || null }));
  const cm = mk({ ...page, last: remember(rev, { row: revRows }), trace: trace(20) });
  const x = inputOf(w, cm); x.geometry(); x.questions();
  r.us = { chunks: time(() => chunks.eval(x)), split: time(() => split.eval(x)), relearn: time(() => relearn.eval(x)),
    cold: time(() => { const y = inputOf(w, cm); chunks.eval(y); split.eval(y); relearn.eval(y); }, 100) };
  out.cases.push(r);
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("m5")
    entry = UI / f".m5-memory-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "m5.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink(missing_ok=True)
    cases = [page(1280), page(900), page(480)]
    run = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=120)
    return json.loads(run.stdout)


def test_a_place_is_learnt_over_sightings_and_forgotten_away(got):
    L = got["laws"]
    assert L["p0"] == 0 and L["p1"] < 0.05                 # one look teaches little
    assert L["p1"] < L["p5"] < L["p20"] < 1                 # learnt over about five to twenty visits
    assert 0.1 < L["p5"] < 0.35 and 0.45 < L["p20"] < 0.7   # the CC BY fit (tau 1.885, s 0.5)
    assert L["p20gap"] < 0.5 * L["p20"]                     # forgotten over sixty visits away
    assert L["b1"] == 0                                     # ln(1^-0.5)
    assert L["r0"] == 0 and 0 <= L["r1"] < L["r20"]         # moving costs what was learnt
    assert L["r20far"] > L["r20"]                           # and more, the further a search must go
    assert [n["name"] for n in L["chain"]] == ["b", "a"]    # a chain of filters: the deepest reader holds both


def test_the_terms_are_proposed_and_never_vote(got):
    for mode in ("weighted", "currency"):
        assert not [t for t in got["voting"][mode] if t.startswith("m5.")]
    for c in got["cases"]:
        assert {r["id"] for r in c["explain"]} == {"m5.chunks", "m5.split", "m5.relearn"}
        for r in c["explain"]:
            assert r["status"] in ("proposed", "component-validated") and not r["votes"] and r["error"] is None


def test_chunks_are_a_probability_and_a_filter_beside_its_panel_is_read(got):
    for c in got["cases"]:
        assert 0 <= c["chunks"]["max"] <= 1
        if c["links"]:
            # (taking the filter away never adds a chunk; moving its reader away never removes one)
            assert c["chunksUnlinked"]["sum"] <= c["chunks"]["sum"] + 1e-9
            assert c["chunksFar"]["sum"] >= c["chunks"]["sum"] - 1e-9


def test_a_reader_far_from_its_filter_costs_look_backs(got):
    for c in got["cases"]:
        if not c["links"]:
            continue
        assert c["splitFar"]["sum"] > c["split"]["sum"] and "across the fold" in c["splitFar"]["why"]
        assert c["splitUnlinked"]["sum"] <= c["split"]["sum"]


def test_relearning_costs_what_was_learnt_and_scaling_costs_nothing(got):
    for c in got["cases"]:
        assert c["relearnFirst"]["sum"] == 0 and c["relearnSame"]["sum"] == 0
        assert c["relearnScaled"]["sum"] == 0
        if c["n"] >= 2:
            assert c["relearnMoved20"]["sum"] > c["relearnMoved1"]["sum"] > 0
            assert c["relearnNoTrace"]["sum"] == pytest.approx(c["relearnMoved1"]["sum"])


def test_each_term_is_within_the_page_level_budget(got):
    for c in got["cases"]:
        for k in ("chunks", "split", "relearn"):
            assert c["us"][k] < 200, (k, c["us"])
