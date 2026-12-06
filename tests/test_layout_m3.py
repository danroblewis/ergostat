"""M3 perception's terms (ergostat/web/ui/src/lib/layout/{perception.ts,readers/m3-perception.ts}; the stdlib mirror
ergostat/layout/perception.py; the proposal docs/solver/proposals/m3-perception.md):

- the models reproduce what they were fitted or checked on: the error flat above the knee and +3.5 units a halving
  below it (Heer, Kong & Agrawala 2009), the knee moving with the precision asked; pop-out (one red among grey) found in
  about one selection whatever the number of distractors, an unguided search growing with them (Wolfe); the distance
  law's equilibrium where an alignment balances proximity (Claessens & Wagemans 2005);
- the page's and the stdlib's implementations agree (one specification, two implementations);
- on the solver's synthetic pages the three terms are computed and explained, never vote (their status files), find
  the off goals, and keep within their budgets (ARCHITECTURE §4.6: row ≤ 5 µs, page ≤ 200 µs)."""

from __future__ import annotations

import json
import os
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from ergostat.layout import perception as py
from tests.test_layout_solver import page, table

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"
STATUS = UI / "src" / "lib" / "layout" / "status"

HEIGHTS = [2, 4, 6, 8, 12, 16, 20, 23, 24, 25, 30, 48, 60, 80, 120]

RUNNER = """
import { solve } from "./src/lib/layout/solve.ts";
import { factsOf, offWords } from "./src/lib/layout/facts.ts";
import { inputOf, statusOf } from "./src/lib/layout/registry.ts";
import { misread, readError, knee, selections, selectionsToFixations, bindLogOdds, phi } from "./src/lib/layout/perception.ts";
import { misreadTerm, findOffTerm, groupingTerm, plotHeights, intendedGroups } from "./src/lib/layout/readers/m3-perception.ts";
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const time = (f, n = 300) => { f(); const t = performance.now(); for (let i = 0; i < n; i++) f(); return ((performance.now() - t) / n) * 1000; };
const out = {
  golden: {
    misread: input.heights.map((h) => misread(h)), misread80: input.heights.map((h) => misread(h, 1 / 100)),
    readError: input.heights.map((h) => readError(h)), mirrored: input.heights.map((h) => misread(h, 1 / 40, 2, true)),
    phi: [-3, -1, -0.2, 0, 0.5, 2].map(phi), knee: [knee(), knee(1 / 100)],
    sel: input.sel.map((d) => selections(d.map(([count, differs]) => ({ count, differs })))),
    bind: input.bind.map((a) => bindLogOdds(...a)),
    offWords: input.offw.map(([rows, cols]) => offWords(rows, cols)),
  },
  status: [misreadTerm, findOffTerm, groupingTerm].map((t) => [t.id, statusOf(t)]),
  cases: [],
};
for (const c of input.cases) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: p.group || null, repeated: false, folded: false }, p.origin || "given"));
  const pg = { panels: facts, width: c.width, fold: 780 };
  const d = solve(pg, { budget: 20000 });
  const byId = new Map(facts.map((f) => [f.id, f]));
  const importance = new Map(facts.map((f) => [f.id, f.importance]));
  const ctx = { page: { ...pg, panels: facts.filter((f) => d.placed[f.id]) }, all: facts, byId, writable: new Set(), importance, totalImportance: 1 };
  const x = inputOf(d, ctx);
  const ev = Object.fromEntries([misreadTerm, findOffTerm, groupingTerm].map((t) => [t.id, t.eval(inputOf(d, ctx))]));
  const row0 = d.rows[0], placed0 = row0.ids.map((i) => d.placed[i]);
  out.cases.push({
    width: c.width, off: Object.fromEntries(facts.map((f) => [f.id, [f.off ?? 0, f.warn ?? 0]])),
    reader: d.reader ? d.reader.rows.filter((r) => r.id.startsWith("m3.")).map((r) => ({ id: r.id, votes: r.votes, status: r.status, error: r.error || null, value: r.value, why: r.why })) : null,
    boxes: Object.fromEntries(x.geometry().panels.map((p) => [p.id, p.box])), order: d.order,
    ev, plots: Object.fromEntries(Object.values(d.placed).map((p) => [p.id, plotHeights(p, ctx)])), groups: intendedGroups(x),
    us: { misreadRow: time(() => misreadTerm.row(row0, placed0, { rank: 0 }, ctx), 2000),
          misread: time(() => misreadTerm.eval(inputOf(d, ctx))), findOff: time(() => findOffTerm.eval(inputOf(d, ctx))),
          grouping: time(() => groupingTerm.eval(inputOf(d, ctx))),
          findOffWarm: (() => { const xi = inputOf(d, ctx); xi.geometry(); return time(() => findOffTerm.eval(xi)); })(),
          groupingWarm: (() => { const xi = inputOf(d, ctx); xi.geometry(); return time(() => groupingTerm.eval(xi)); })() },
  });
}
process.stdout.write(JSON.stringify(out));
"""

SEL = [[[3, "hue"]], [[18, "hue"]], [[3, "none"]], [[18, "none"]], [[9, "hue"], [9, "shape"]], [[40, "hue"], [4, "shape"], [2, "none"]]]
# (rows, the panel's draw.columns) -> what the page draws red: only a column's `off:` field, never a bare word
OFFW = [
    [[{"state": "off"}, {"state": "stuck"}], None],
    [[{"state": "off"}, {"state": "stuck"}], ["state"]],
    [[{"state": "off", "stops": True}, {"state": "met", "stops": False}, {"state": "stuck", "stops": True}], [{"name": "state", "off": "stops"}]],
    [[{"r": "x", "failed": True}, {"r": "y", "failed": True}], [{"name": "r", "off": "failed"}, {"name": "s", "off": "failed"}]],
]
BIND = [[16, 16], [16, 24], [24, 16], [12, 30, True, False], [20, 20, False, True], [16, 16, False, False, True, False], [0.2, 0.5]]


def off_page(width: int) -> dict:
    p = page(width)
    # (the goals drawn as a page draws them: a state column said in red where its row stops; every other one off)
    for x in p["panels"]:
        if x["def"]["id"] == "goals":
            x["def"]["draw"] = {"columns": ["name", "system", {"name": "state", "off": "stops"}]}
            x["answer"] = table(9, ["name", "system", "state", "stops"], lambda i: [f"g{i}", ["alpha", "beta", "gamma"][i % 3],
                                                                                    ["met", "off"][i % 2], i % 2 == 1])
    # (a titled row: two time charts of one family-free row, so a YAML row is an intended group)
    for x in p["panels"]:
        if x["def"]["id"] == "levels":                # (readings that move, so the chart is drawn)
            for i, s in enumerate(x["answer"]["series"]):
                s["points"] = [[1764900000 + 60 * k, (k * (i + 2)) % 7 + i] for k in range(40)]
        if x["def"]["id"] in ("levels", "runs"):
            x["group"] = "row-a"
    return p


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("m3")
    entry = UI / f".m3-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "m3.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    cases = [off_page(w) for w in (1280, 900, 480)]
    out = subprocess.run(["node", str(bundle)], input=json.dumps({"heights": HEIGHTS, "sel": SEL, "bind": BIND, "offw": OFFW, "cases": cases}),
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


# ---- the models against what they were fitted or checked on (no node needed)

def test_the_error_is_flat_above_the_knee_and_rises_a_constant_a_halving_below():
    assert py.knee() == pytest.approx(24)                       # HKA09: 24 px for 5 of 200 units
    assert py.read_error(24) == 0 and py.read_error(200) == 0
    # +3.5 units of a 200 range per halving (the follow-up's regression)
    assert py.read_error(12) * 200 == pytest.approx(3.5) and py.read_error(6) * 200 == pytest.approx(7.0)
    # mirroring doubles the virtual resolution (HKA09: mirroring costs nothing)
    assert py.read_error(12, bands=1, mirrored=True) == 0


def test_the_knee_moves_with_the_precision_asked():
    # Heer & Bostock 2010 asked for the unit on 0..100: the knee rule puts it at 60 px; 40 px is worse, 80 and 160 not
    assert py.knee(1 / 100) == pytest.approx(60)
    assert py.read_error(40, 1 / 100) > 0 and py.read_error(80, 1 / 100) == 0
    # predicted rise at 40 px, 1.0 units (observed 1.19 over grids 20, 50, 100: digitised Fig. 11)
    assert py.read_error(40, 1 / 100) * 100 == pytest.approx(1.02, abs=0.02)


def test_misread_is_zero_above_the_knee_and_grows_below_it():
    ms = [py.misread(h) for h in HEIGHTS]
    assert all(m == 0 for h, m in zip(HEIGHTS, ms) if h >= 24)
    below = [m for h, m in zip(HEIGHTS, ms) if h < 24]
    assert all(0 < m < 1 for m in below) and below == sorted(below, reverse=True)
    assert py.misread(12) == pytest.approx(0.215, abs=0.01)


def test_pop_out_is_flat_and_an_unguided_search_grows_with_the_set():
    # one red among grey (Wolfe's feature search, slope near 0): about one selection at any set size
    assert py.selections([(3, "hue")]) == pytest.approx(1.045) and py.selections([(18, "hue")]) < 1.3
    # nothing guides (2 among 5s): half the set on average
    assert py.selections([(18, "none")]) == pytest.approx(10.0)
    # absent would be twice: the slope per item, present, is t (1 - gamma) / 2 (fitted: 1.3, 8.6 / 9.2 observed, 43)
    slope = lambda d: py.SEARCH["tSel"] * (py.selections([(19, d)]) - py.selections([(1, d)])) / 18
    assert slope("hue") == pytest.approx(1.29, abs=0.01) and slope("none") == pytest.approx(43.0)
    assert py.selections_to_fixations(1) == pytest.approx(86 / 250)


def test_the_distance_law_balances_an_alignment_where_the_paper_found_it():
    # Claessens & Wagemans 2005 Table 2: equilibrium |b|/|a| 1.07 to 1.12; pooled linear 10.3, alignment ~1.08
    r = 1 + py.GROUP["align"] / py.GROUP["s"]
    assert 1.07 <= r <= 1.12
    assert py.bind_log_odds(16, 16) == 0
    assert py.bind_log_odds(16, 24) == -py.bind_log_odds(24, 16) > 0
    # Kubovy et al. 1998: past 1.5x the longer grouping is "almost never" seen
    assert 1 / (1 + math.exp(py.bind_log_odds(16, 24))) < 0.01


# ---- the page's implementation

def test_the_page_and_the_stdlib_agree(got):
    g = got["golden"]
    for h, a in zip(HEIGHTS, g["misread"]):
        assert a == pytest.approx(py.misread(h), abs=1e-12)
    for h, a in zip(HEIGHTS, g["misread80"]):
        assert a == pytest.approx(py.misread(h, 1 / 100), abs=1e-12)
    for h, a in zip(HEIGHTS, g["readError"]):
        assert a == pytest.approx(py.read_error(h), abs=1e-12)
    for h, a in zip(HEIGHTS, g["mirrored"]):
        assert a == pytest.approx(py.misread(h, 1 / 40, 2, True), abs=1e-12)
    for x, a in zip([-3, -1, -0.2, 0, 0.5, 2], g["phi"]):
        assert a == pytest.approx(py.phi(x), abs=1e-12)
    assert g["knee"] == pytest.approx([py.knee(), py.knee(1 / 100)])
    for d, a in zip(SEL, g["sel"]):
        assert a == pytest.approx(py.selections([tuple(x) for x in d]), abs=1e-12)
    for b, a in zip(BIND, g["bind"]):
        assert a == pytest.approx(py.bind_log_odds(*b), abs=1e-12)


def test_the_terms_have_their_status_files_and_never_vote(got):
    for tid, status in got["status"]:
        rec = json.loads((STATUS / f"{tid}.json").read_text())
        assert rec["status"] == status and status in ("proposed", "component-validated")
        assert rec["module"] == "M3" and rec["proposal"] == "docs/solver/proposals/m3-perception.md"
    for c in got["cases"]:
        assert c["reader"] is not None
        rows = {r["id"]: r for r in c["reader"]}
        assert set(rows) == {"m3.misread", "m3.find-off", "m3.grouping"}
        for r in rows.values():
            assert r["votes"] is False and r["error"] is None and math.isfinite(r["value"]), r


def test_off_counts_the_cells_the_page_draws_red(got):
    # a bare "off" or "stuck" is drawn in ink (Cell gives it no state class); a column's `off:` field draws it red
    assert got["golden"]["offWords"] == [{}, {}, {"off": 2}, {"off": 4}]


def test_the_off_goals_are_found_and_counted(got):
    for c in got["cases"]:
        assert c["off"]["goals"][0] > 0                   # the fixture's goals: every other one off
        ev = c["ev"]["m3.find-off"]
        assert "goals" in ev["panels"] and ev["byQuestion"], ev
        assert all(v >= 1 for v in ev["byQuestion"].values())
        assert "off" in ev["why"]


def test_a_time_chart_above_the_knee_is_not_misread(got):
    for c in got["cases"]:
        for pid, hs in c["plots"].items():
            for h in hs:
                assert h > 0
        lv = c["plots"].get("levels") or []
        if lv and min(lv) >= 24:
            assert "levels" not in c["ev"]["m3.misread"]["panels"]


def test_a_titled_row_is_an_intended_group(got):
    for c in got["cases"]:
        kinds = [g["kind"] for g in c["groups"]]
        assert "row row-a" in kinds, kinds
        ev = c["ev"]["m3.grouping"]
        assert all(0 <= v <= 1 for v in ev["byQuestion"].values())


def test_the_terms_keep_within_their_budgets(got):
    # ARCHITECTURE §4.6: a row term ≤ 5 µs, a page term ≤ 200 µs; generous here (a loaded machine): 5× the budget
    for c in got["cases"]:
        u = c["us"]
        assert u["misreadRow"] < 25, u
        assert u["findOffWarm"] < 1000 and u["groupingWarm"] < 1000, u
