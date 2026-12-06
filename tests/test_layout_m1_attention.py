"""M1, the eye's attention density (ergostat/web/ui/src/lib/layout/readers/m1-attention.ts and m1-params.json;
docs/solver/proposals/m1-attention.md), run in node on the solver tests' synthetic pages:

- erf and a box's prior mass agree with a stdlib Python mirror (math.erf) of the same formula and the shipped
  parameters: the viewport's mass is one, the second screen's is the fold factor;
- the fitted prior is the UI prior UEyes found: more mass top-left than bottom-right, the first second more so;
- the content model's shares and the background sum to one; a panel moved a screen down gets less of the glance,
  and so does its question's chance of being missed rise (both terms);
- both terms are computed and explained, never voting (proposed or component-validated, never admitted but by the
  owner), and the parameters say their dataset and licence;
- budgets (ARCHITECTURE §4.6): m1.prior's row value under 5 µs a row, m1.glance's page value under 200 µs."""

from __future__ import annotations

import json
import os
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_layout_solver import page

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"
PARAMS = json.loads((UI / "src/lib/layout/readers/m1-params.json").read_text())

RUNNER = """
import { solve } from "./src/lib/layout/solve.ts";
import { factsOf } from "./src/lib/layout/facts.ts";
import { inputOf, explain, voting } from "./src/lib/layout/registry.ts";
import { erf, priorMass, attention, pMissed, kendall, prior, glance, PARAMS } from "./src/lib/layout/readers/m1-attention.ts";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const time = (f, n = 400) => { for (let i = 0; i < 50; i++) f(); const ts = []; for (let k = 0; k < 5; k++) { const t = performance.now(); for (let i = 0; i < n; i++) f(); ts.push(((performance.now() - t) / n) * 1000); } return ts.sort((a, b) => a - b)[2]; };
const W = 1150, V = 780;
const out = {
  erf: [-2, -0.7, 0, 0.3, 1.1, 3].map((x) => [x, erf(x)]),
  mass: {
    viewport: priorMass("7", W, V, [0, 0, W, V]),
    second: priorMass("7", W, V, [0, V, W, V]),
    tl7: priorMass("7", W, V, [0, 0, W / 2, V / 2]), br7: priorMass("7", W, V, [W / 2, V / 2, W / 2, V / 2]),
    tl1: priorMass("1", W, V, [0, 0, W / 2, V / 2]), br1: priorMass("1", W, V, [W / 2, V / 2, W / 2, V / 2]),
    box: priorMass("3", W, V, [100, 200, 300, 150]),
  },
  pMissed: [pMissed(0.1, 3), pMissed(0, 5), pMissed(1, 5)],
  kendall: [kendall([1, 2, 3], [1, 2, 3]), kendall([1, 2, 3], [3, 2, 1])],
  voting: { weighted: voting("weighted").map((t) => t.id), currency: voting("currency").map((t) => t.id) },
  cases: [],
};
for (const c of cases) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const page = { panels: facts, width: c.width, fold: 780 };
  const w = solve(page, { budget: 20000 });
  const byId = new Map(facts.map((f) => [f.id, f]));
  const writable = new Set(facts.flatMap((f) => f.emits.map((e) => e.dim)));
  const ctx = { page: { ...page, panels: facts.filter((f) => w.placed[f.id]) }, all: facts, byId, writable, importance: new Map(), totalImportance: 1 };
  const ev = (t, d) => { const e = t.eval(inputOf(d, ctx)); return { value: e.value, byQuestion: e.byQuestion, why: e.why }; };
  const x = inputOf(w, ctx);
  const a = attention(x.geometry(), "7");
  const r = { width: c.width, band: w.band, prior: ev(prior, w), glance: ev(glance, w),
    sum: [...a.panels.values()].reduce((s, v) => s + v, 0) + a.background, panels: Object.fromEntries(a.panels) };
  // (the first panel moved three screens down, the page made that much longer)
  const first = w.order.find((i) => w.placed[i] && !byId.get(i).silent && !byId.get(i).head);
  const far = { ...w, placed: { ...w.placed, [first]: { ...w.placed[first], y: w.placed[first].y + 3 * 780 } }, height: w.height + 3 * 780 };
  const af = attention(inputOf(far, ctx).geometry(), "7");
  r.moved = { id: first, near: a.panels.get(first), far: af.panels.get(first), prior: ev(prior, far), glance: ev(glance, far) };
  // (the row breaker's value of the solved layout's rows, and of the same rows a screen lower)
  const rowsOf = (d) => d.rows.map((row) => prior.row(row, row.ids.map((i) => d.placed[i]), { rank: 0 }, ctx));
  r.rowValues = rowsOf(w);
  // (each panel's row value against the page term's mass for the same panel: the row breaker and the page agree on
  // where a panel is at every window width, both at the band's judging width)
  const g7 = x.geometry(), k7 = PARAMS.fixations["7"];
  r.rowVsPage = w.rows.flatMap((row) => row.ids.filter((i) => g7.byId.get(i)).map((i) => {
    const one = new Map([[i, 1]]);
    const v = prior.row({ ...row, ids: [i] }, [w.placed[i]], { rank: 0 }, { ...ctx, importance: one });
    return [i, v, pMissed(priorMass("7", g7.width, g7.fold, g7.byId.get(i).box), k7)];
  }));
  r.rowValuesLow = w.rows.map((row) => prior.row({ ...row, y: row.y + 780 }, row.ids.map((i) => ({ ...w.placed[i], y: w.placed[i].y + 780 })), { rank: 0 }, ctx));
  const ex = explain(w, ctx, "currency");
  r.explain = ex.rows.filter((q) => q.id.startsWith("m1.")).map((q) => ({ id: q.id, votes: q.votes, status: q.status, error: q.error || null }));
  x.geometry(); x.questions();
  const row0 = w.rows[0], placed0 = row0.ids.map((i) => w.placed[i]);
  r.nparts = x.geometry().parts.length;
  r.usGeo = time(() => { const y = inputOf(w, ctx); y.geometry(); y.questions(); });
  r.us = { prior: time(() => prior.eval(x)), glance: time(() => { const y = inputOf(w, ctx); y.geometry(); y.questions(); glance.eval(y); }),
    row: time(() => prior.row(row0, placed0, { rank: 0 }, ctx), 4000) };
  out.cases.push(r);
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("m1")
    entry = UI / f".m1-attention-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "m1.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink(missing_ok=True)
    cases = [page(1280), page(900), page(480)]
    run = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=120)
    return json.loads(run.stdout)


VP = json.loads((UI / "src" / "lib" / "layout" / "readers" / "viewport-params.json").read_text())


def p_depth(t: float, d: float) -> float:
    """The Python mirror of viewport.ts pDepth: P(scrolled at least d viewport heights by t seconds)."""
    if d <= 0:
        return 1.0
    n, h, s = 96, t / 96, 0.0
    for i in range(n):
        u = (i + 0.5) * h
        s += math.exp(-u / VP["tau"]) / VP["tau"] * math.exp(-d / (VP["rho"] * (t - u))) * h
    return (1 - VP["q0"]) * s


def _mass(d: str, W: float, V: float, box) -> float:
    """The Python mirror: a box's prior mass, the first screen normalised to one; a part on a later screen at its place
    there, times the chance it is in view within d seconds (the scroll it needs)."""
    comps = PARAMS["prior"][d]

    def screen(x0, x1, y0, y1):
        h = W / 2
        s = 0.0
        for c in comps:
            fx = 0.5 * (math.erf(((x1 - h) / h - c["mx"]) / (math.sqrt(2) * c["sx"])) - math.erf(((x0 - h) / h - c["mx"]) / (math.sqrt(2) * c["sx"])))
            fy = 0.5 * (math.erf(((y1 - V / 2) / h - c["my"]) / (math.sqrt(2) * c["sy"])) - math.erf(((y0 - V / 2) / h - c["my"]) / (math.sqrt(2) * c["sy"])))
            s += c["w"] * fx * fy
        return s

    x, y, w, hh = box
    m, s = 0.0, int(y // V)
    while s * V < y + hh:
        a, b = max(y, s * V) - s * V, min(y + hh, (s + 1) * V) - s * V
        if b > a:
            need = 0 if s == 0 else max(0.0, (s * V + a + min(VP["minVisiblePx"], b - a) - V) / V)
            m += screen(x, x + w, a, b) * p_depth(float(d), need)
        s += 1
    return m / screen(0, W, 0, V)


def test_erf_and_the_box_mass_match_the_python_mirror(got):
    for x, v in got["erf"]:
        assert v == pytest.approx(math.erf(x), abs=2e-7)
    M = got["mass"]
    assert M["viewport"] == pytest.approx(1, abs=1e-6)
    # (the whole second screen: its mass is the chance the reader has scrolled to see 48 px of it within 7 s)
    assert M["second"] == pytest.approx(p_depth(7.0, 48 / 780), abs=1e-6)
    assert 0 < M["second"] < 0.5
    assert M["box"] == pytest.approx(_mass("3", 1150, 780, (100, 200, 300, 150)), abs=1e-6)
    assert M["tl7"] == pytest.approx(_mass("7", 1150, 780, (0, 0, 575, 390)), abs=1e-6)


def test_the_prior_is_top_left_and_more_so_at_first_glance(got):
    M = got["mass"]
    # (UEyes: "instead of a center bias, there is a strong top-left bias"; stronger early)
    assert M["tl7"] > 1.5 * M["br7"]
    assert M["tl1"] / M["br1"] > M["tl7"] / M["br7"]


def test_the_fitted_parameters_say_where_they_are_from():
    assert PARAMS["licence"] == "CC BY 4.0" and "UEyes" in PARAMS["dataset"]
    for d in ("1", "3", "7"):
        L = PARAMS["logit"][d]
        # (what the gate showed, held out: words draw the eye more than the background, and so do coloured parts)
        assert L["text"] > 0 and L["kappa"] > 0
        assert PARAMS["heldOut"][d]["ueyes-test"]["ig_model_prior"] > 0
        assert PARAMS["heldOut"][d]["fiwi"]["ig_model_prior"] > 0


def test_shares_are_a_density_and_moving_a_panel_down_loses_the_glance(got):
    assert got["pMissed"][0] == pytest.approx(0.9 ** 3) and got["pMissed"][1] == 1 and got["pMissed"][2] == 0
    assert got["kendall"] == [1, -1]
    for c in got["cases"]:
        assert c["sum"] == pytest.approx(1, abs=1e-9)
        mv = c["moved"]
        assert mv["far"] < mv["near"]
        for t in ("prior", "glance"):
            assert sum(mv[t]["byQuestion"].values()) > sum(c[t]["byQuestion"].values()), t
            assert all(0 <= p <= 1 for p in c[t]["byQuestion"].values())
        assert all(lo >= hi for lo, hi in zip(c["rowValuesLow"], c["rowValues"]))
        assert "first second" in c["glance"]["why"]


def test_the_row_value_and_the_page_value_agree_at_every_width(got):
    # (the row breaker placed rows at the band's judging width; the row term once read them at the window's width,
    # so at 1280 or 900 it judged a different box on a different screen than the page term did)
    for c in got["cases"]:
        assert c["rowVsPage"], c["width"]
        for pid, row, pg in c["rowVsPage"]:
            assert row == pytest.approx(pg, abs=1e-9), (c["width"], pid)


def test_the_terms_are_computed_and_never_vote(got):
    for mode in ("weighted", "currency"):
        assert not [t for t in got["voting"][mode] if t.startswith("m1.")]
    for c in got["cases"]:
        assert {r["id"] for r in c["explain"]} == {"m1.prior", "m1.glance"}
        for r in c["explain"]:
            assert r["status"] in ("proposed", "component-validated") and not r["votes"] and r["error"] is None


def test_each_term_is_within_its_budget(got):
    for c in got["cases"]:
        assert c["us"]["row"] < 5, c["us"]
        assert c["us"]["prior"] < 200 and c["us"]["glance"] < 200, (c["us"], c["usGeo"], c["nparts"])

