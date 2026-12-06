"""Currency scoring end to end (ergostat/web/ui/src/lib/layout/registry.ts; ARCHITECTURE §4.5), run in node on the
solver tests' synthetic pages:

- the default ("weighted") is unchanged, and "currency" with no module term admitted scores exactly as it does;
- "validated", the experiment, votes the admitted terms and the component-validated ones (never a proposed one),
  admits nothing, and drops the placeholders a voting term replaces;
- a validated solve is deterministic, has no hard violation and no term that throws;
- estimates of one way of failing (Term.failure, "unseen": m1.prior, m1.glance, m2.reach) enter a question's noisy-OR
  once, as their mean, while different ways of failing still combine as independent;
- m2.ttff counted within the glance budget: an answer taken off the page is never cheaper to find than one on it."""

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
import { terms, statusOf, voting, evaluateTerms, inputOf, byTuple } from "./src/lib/layout/registry.ts";
import { chainOf, ttff, ttffWithin, reach, GLANCE_B } from "./src/lib/layout/readers/m2-paths.ts";
import { geometryOf } from "./src/lib/layout/geometry.ts";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const key = (L) => JSON.stringify([L.order, L.rows.map((r) => [r.ids, r.spans, r.height]), L.links.map((l) => [l.dim, l.writer, l.readers]), L.folded, L.added]);
const out = { registry: terms().map((t) => ({ id: t.id, status: statusOf(t), placeholder: !!t.placeholder, replaces: t.replaces || [], failure: t.failure || null })),
  weighted: voting("weighted").map((t) => t.id), currency: voting("currency").map((t) => t.id), validated: voting("validated").map((t) => t.id),
  byTuple: [byTuple("weighted"), byTuple("currency"), byTuple("validated")], cases: [] };
for (const c of cases) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const pg = { panels: facts, width: c.width, fold: 780 };
  const w = solve(pg, { budget: 20000 }), cur = solve(pg, { budget: 20000, scoring: "currency" });
  const v1 = solve(pg, { budget: 20000, scoring: "validated" }), v2 = solve(pg, { budget: 20000, scoring: "validated" });
  // (the eye chain on the validated layout: each placed panel's truncated and untruncated first-visit times)
  const byId = new Map(facts.map((f) => [f.id, f]));
  const ch = chainOf(geometryOf(v1, byId));
  const per = ch.ids.map((_, j) => ({ within: ttffWithin(ch, new Set([j])), full: ttff(ch, new Set([j])), big: ttffWithin(ch, new Set([j]), 4000), reach: reach(ch, new Set([j])) }));
  out.cases.push({ width: c.width, weightedSame: key(w) === key(cur) && Math.round(w.total * 1000) === Math.round(cur.total * 1000),
    v: { same: key(v1) === key(v2) && v1.total === v2.total, mode: v1.reader.mode, tuple: v1.reader.tuple,
      rows: v1.reader.rows.map((r) => ({ id: r.id, votes: r.votes, status: r.status, error: r.error || null })) },
    per, missing: ttffWithin(ch, new Set()), B: GLANCE_B });
}
// (one question, three made-up E terms: two estimates of "unseen" and one other way of failing)
const mk = (id, p, failure) => ({ id, module: "M1", currency: "E", level: "page", status: "admitted", failure, says: id,
  provenance: { kind: "declared", sources: [] }, eval: () => ({ value: 0, byQuestion: { q: p }, panels: [], why: "" }) });
const d = { band: "wide", width: 1280, fold: 780, order: ["a"], rows: [], placed: {}, links: [], gap: {}, height: 0, folded: [], dropped: [], added: [] };
const ctx = { page: { panels: [] }, all: [{ id: "a", view: "q", importance: 1, silent: false, empty: false }], byId: new Map(), writable: new Set(), importance: new Map(), totalImportance: 1 };
const list = [mk("e.a", 0.2, "unseen"), mk("e.b", 0.6, "unseen"), mk("e.c", 0.5, undefined)];
const q = inputOf(d, ctx).questions();
out.noisy = { weight: q.length ? q[0].weight : null, J: evaluateTerms(d, ctx, list, new Set(list.map((t) => t.id))).tuple.J };
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("currency")
    entry = UI / f".currency-test-{os.getpid()}.ts"
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "currency.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    cases = [page(w) for w in (1280, 900, 480)] + [page(1280, bare=True)]
    out = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_weighted_stays_the_default_and_currency_matches_it(got):
    assert got["byTuple"] == [False, True, True]
    for c in got["cases"]:
        assert c["weightedSame"], c["width"]


def test_validated_votes_admitted_and_component_validated_terms_only(got):
    reg = {t["id"]: t for t in got["registry"]}
    v = set(got["validated"])
    ok = {i for i, t in reg.items() if t["status"] in ("admitted", "component-validated")}
    assert v <= ok
    replaced = {r for i in v if not reg[i]["placeholder"] for r in reg[i]["replaces"]}
    assert v == {i for i in ok if not (reg[i]["placeholder"] and i in replaced)}
    assert not any(reg[i]["status"] == "proposed" for i in v)
    # (the experiment admits nothing: currency still votes only admitted terms)
    assert all(reg[i]["status"] == "admitted" for i in got["currency"])
    assert any(reg[i]["status"] == "component-validated" for i in v)


def test_a_validated_solve_is_deterministic_and_clean(got):
    for c in got["cases"]:
        v = c["v"]
        assert v["same"], c["width"]
        assert v["mode"] == "validated"
        assert v["tuple"]["H"] == 0, c["width"]
        assert all(r["error"] is None for r in v["rows"]), [r for r in v["rows"] if r["error"]]
        votes = {r["id"] for r in v["rows"] if r["votes"]}
        assert votes == set(got["validated"])


def test_estimates_of_one_failure_enter_the_noisy_or_once(got):
    w = got["noisy"]["weight"]
    assert w
    # unseen: mean(0.2, 0.6) = 0.4; the other way of failing 0.5: 1 − 0.6 × 0.5 = 0.7; × λ_E 10 × w
    assert got["noisy"]["J"] == round(10 * w * 0.7 * 1000)
    eye = {t["id"] for t in got["registry"] if t["failure"] == "unseen"}
    assert eye == {"m1.prior", "m1.glance", "m2.reach"}


def test_ttff_within_the_glance_never_rewards_a_missing_answer(got):
    for c in got["cases"]:
        assert c["missing"] == pytest.approx(c["B"])
        for p in c["per"]:
            assert 0 <= p["within"] <= c["B"] + 1e-9
            assert p["within"] <= p["full"] + 1e-6
            assert p["big"] == pytest.approx(p["full"], rel=1e-4)
