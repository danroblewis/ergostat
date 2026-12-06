"""M6, motor, interaction and foraging (ergostat/web/ui/src/lib/layout/{motor.ts, readers/m6-motor.ts};
docs/solver/proposals/m6-motor.md), run in node on the solver tests' synthetic pages:

- the laws give the published values: Fitts at the shipped constants, Hick-Hyman, a tap's miss rate at the floors;
- m6.targets: no violation on the wide page; the narrow band's 44 px floor finds a 28 px row target;
- m6.reach and m6.scroll: a reader moved off its writer's screen costs a scroll there and back (m6.scroll), not
  more pointing or choosing (m6.reach); a drag costs more than a click at the same place;
- m6.forage: a filter's link lowers it (the diet rule's other side); with no link the panels that split are counted,
  and folding them does not lower it (a solver must not hide panels to avoid it);
- all four are computed and explained, never voting, in either scoring (proposed, or component-validated: never
  admitted but by the owner);
- each costs under the page-level budget (ARCHITECTURE §4.6: 200 µs), measured on a warm input."""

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

RUNNER = """
import { solve } from "./src/lib/layout/solve.ts";
import { factsOf } from "./src/lib/layout/facts.ts";
import { inputOf, explain, voting } from "./src/lib/layout/registry.ts";
import { fitts, hick, pMissTouch, gestureCost, scrollCost, MOTOR } from "./src/lib/layout/motor.ts";
import { targets, reach, scroll, forage, useOf, searchAmong } from "./src/lib/layout/readers/m6-motor.ts";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const time = (f, n = 400) => { for (let i = 0; i < 50; i++) f(); const ts = []; for (let k = 0; k < 5; k++) { const t = performance.now(); for (let i = 0; i < n; i++) f(); ts.push(((performance.now() - t) / n) * 1000); } return ts.sort((a, b) => a - b)[2]; };
const out = { laws: { fitts400_24: fitts(400, 24), fitts800_24: fitts(800, 24), fitts0: fitts(0, 24), hick1: hick(1), hick7: hick(7),
  touch44: pMissTouch(44, 0.156), touch24: pMissTouch(24, 0.192), click: gestureCost("click", 400, 24, 24).s, drag: gestureCost("drag", 400, 400, 24, 133, 24).s,
  scroll: scrollCost(900, 300), search1: searchAmong(1), search3: searchAmong(3), search30: searchAmong(30), fixS: MOTOR.fixS },
  voting: { weighted: voting("weighted").map((t) => t.id), currency: voting("currency").map((t) => t.id) }, cases: [] };
for (const c of cases) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const page = { panels: facts, width: c.width, fold: 780 };
  const w = solve(page, { budget: 20000 });
  const byId = new Map(facts.map((f) => [f.id, f]));
  const writable = new Set(facts.flatMap((f) => f.emits.map((e) => e.dim)));
  const ctx = { page: { ...page, panels: facts.filter((f) => w.placed[f.id]) }, all: facts, byId, writable, importance: new Map(), totalImportance: 1 };
  const ev = (t, d) => { const e = t.eval(inputOf(d, ctx)); return { value: e.value, sum: Object.values(e.byQuestion || {}).reduce((a, b) => a + b, 0), why: e.why }; };
  const r = { width: c.width, band: w.band, links: w.links.length, targets: ev(targets, w), reach: ev(reach, w), scroll: ev(scroll, w), forage: ev(forage, w) };
  if (w.links.length) {
    const l = w.links[0], rd = l.readers[0];
    const far = { ...w, placed: { ...w.placed, [rd]: { ...w.placed[rd], y: w.placed[rd].y + 3000 } }, height: w.height + 3000 };
    r.far = ev(reach, far);
    const farther = { ...w, placed: { ...w.placed, [rd]: { ...w.placed[rd], y: w.placed[rd].y + 6000 } }, height: w.height + 6000 };
    r.farther = ev(reach, farther);
    r.farScroll = ev(scroll, far);
    r.farUse = useOf(l, inputOf(far, ctx)).parts;
    r.nearUse = useOf(l, inputOf(w, ctx)).parts;
    r.unlinked = ev(forage, { ...w, links: [] });
    r.unlinkedReach = ev(reach, { ...w, links: [] });
    r.unlinkedScroll = ev(scroll, { ...w, links: [] });
  }
  // (folding the panels that split: never cheaper to find a value in them)
  const splitting = facts.filter((f) => f.splits.length && w.placed[f.id] && !(w.links[0] && w.links[0].writer === f.id)).map((f) => f.id);
  const placedLess = Object.fromEntries(Object.entries(w.placed).filter(([k]) => !splitting.includes(k)));
  r.foldedForage = ev(forage, { ...w, links: [], placed: placedLess, order: w.order.filter((i) => !splitting.includes(i)), folded: [...w.folded, ...splitting] });
  const ex = explain(w, ctx, "currency");
  r.explain = ex.rows.filter((x) => x.id.startsWith("m6.")).map((x) => ({ id: x.id, votes: x.votes, status: x.status, error: x.error || null }));
  const x = inputOf(w, ctx); x.geometry(); x.questions();
  r.us = { targets: time(() => targets.eval(x)), reach: time(() => reach.eval(x)), scroll: time(() => scroll.eval(x)), forage: time(() => forage.eval(x)),
    cold: time(() => { const y = inputOf(w, ctx); targets.eval(y); reach.eval(y); scroll.eval(y); forage.eval(y); }, 100) };
  out.cases.push(r);
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("m6")
    entry = UI / f".m6-motor-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "m6.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink(missing_ok=True)
    cases = [page(1280), page(900), page(480)]
    run = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=120)
    return json.loads(run.stdout)


def test_the_laws_give_the_published_values(got):
    L = got["laws"]
    assert L["fitts400_24"] == pytest.approx(0.25 * math.log2(400 / 24 + 1))       # about KLM's P (1.1 s)
    assert L["fitts800_24"] - L["fitts400_24"] < 0.25                        # a doubling of distance: under one bit
    assert L["fitts0"] == 0 and L["hick1"] == 0
    assert L["hick7"] == pytest.approx(0.45)                                 # 0.15 × log2(8)
    assert L["touch44"] < 0.02 and L["touch24"] > 0.1                        # the floors, from the fitted tap scatter
    assert L["drag"] > L["click"]
    assert 1.8 < L["scroll"] < 3.0                                           # M + a scroll + two fixations: about 2 s
    assert L["search1"] == 0 and L["search3"] < L["search30"]


def test_the_terms_are_proposed_and_never_vote(got):
    for mode in ("weighted", "currency"):
        assert not [t for t in got["voting"][mode] if t.startswith("m6.")]
    for c in got["cases"]:
        assert {r["id"] for r in c["explain"]} == {"m6.targets", "m6.reach", "m6.scroll", "m6.forage"}
        for r in c["explain"]:
            # (a passed component gate is not admission: only the owner admits, invariant 14)
            assert r["status"] in ("proposed", "component-validated") and not r["votes"] and r["error"] is None


def test_targets_hold_the_floor_by_band(got):
    by = {c["width"]: c for c in got["cases"]}
    assert by[1280]["targets"]["value"] == 0
    narrow = by[480]
    assert narrow["band"] == "narrow"
    assert narrow["targets"]["value"] >= 1000 and "under 44" in narrow["targets"]["why"]


def test_a_reader_off_its_writer_s_screen_costs_a_scroll_there_and_back(got):
    for c in got["cases"]:
        if not c["links"]:
            continue
        assert c["nearUse"]["nScreens"] == 0 and c["farUse"]["nScreens"] == 1
        assert c["scroll"]["sum"] == 0
        # (two scrolls, each about two actions of 1.25 s, for each question its readers answer)
        assert c["farScroll"]["sum"] > 2.5
        # (the use itself barely changes: pointing from farther is logarithmic)
        assert abs(c["far"]["sum"] - c["reach"]["sum"]) < 0.5 * c["reach"]["sum"]
        # (the pointer never travels across a scroll: past the viewport, farther costs no more pointing, since
        # m6.scroll already pays for the distance)
        assert c["farther"]["sum"] == pytest.approx(c["far"]["sum"])
        assert c["unlinkedReach"]["sum"] == 0 and c["unlinkedScroll"]["sum"] == 0


def test_a_filter_lowers_what_finding_a_value_costs(got):
    for c in got["cases"]:
        if c["links"]:
            assert c["unlinked"]["sum"] > c["forage"]["sum"]
            # (folding the panels that split is no way out: the search is still owed)
            assert c["foldedForage"]["sum"] >= c["unlinked"]["sum"] - 1e-9


def test_each_term_is_within_the_page_level_budget(got):
    for c in got["cases"]:
        for k in ("targets", "reach", "scroll", "forage"):
            assert c["us"][k] < 200, (k, c["us"])
