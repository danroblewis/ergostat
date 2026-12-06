"""M2, eye paths (ergostat/web/ui/src/lib/layout/readers/m2-paths.ts; ARCHITECTURE §4.3 M2): the gaze-transition chain
fitted on UEyes, and its three read-outs (m2.ttff, m2.reach, m2.order), run in node:

- the page's chain equals a stdlib Python reference of the same specification (features, logit, start, absorbing
  chain) to 1e-9: one specification, two implementations (ARCHITECTURE §0 rule 7);
- it predicts what the data said: a panel at the top left is found sooner than the same panel at the bottom right; a
  bigger panel sooner than a smaller one in the same place; reach grows with the budget;
- a reader moved above its filter is likelier read first (m2.order rises);
- the three terms are registered, proposed or component-validated by their status files, and never vote;
- their cost per call on the solver's test pages and on a 24-panel page (ARCHITECTURE §4.6: page level ≤ 200 µs)."""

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
PARAMS = json.loads((UI / "src" / "lib" / "layout" / "readers" / "m2-params.json").read_text())

RUNNER = """
import { solve } from "./src/lib/layout/solve.ts";
import { factsOf } from "./src/lib/layout/facts.ts";
import { inputOf, voting, terms, statusOf } from "./src/lib/layout/registry.ts";
import { chainOf, ttff, reach, before, ttffTerm, reachTerm, orderTerm } from "./src/lib/layout/readers/m2-paths.ts";
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const time = (f, n = 200) => { f(); const t = performance.now(); for (let i = 0; i < n; i++) f(); return ((performance.now() - t) / n) * 1000; };
const geo = (boxes, width = 1150, fold = 780) => ({ width, fold, panels: boxes.map((b, i) => ({ id: "p" + i, box: b, c: [b[0] + b[2] / 2, b[1] + b[3] / 2] })) });
const out = { geos: [], cases: [] };
for (const g of input.geos) {
  const G = geo(g.boxes), c = chainOf(G);
  out.geos.push({ P: Array.from(c.P), p0: Array.from(c.p0), ttff: g.boxes.map((_, j) => ttff(c, new Set([j]))),
    reach: g.boxes.map((_, j) => [reach(c, new Set([j]), 5), reach(c, new Set([j]), 15), reach(c, new Set([j]), 30)]),
    before01: before(c, new Set([0]), new Set([1])), before10: before(c, new Set([1]), new Set([0])),
    us: { chain: time(() => { chainOf(geo(g.boxes)); }), all: time(() => { const cc = chainOf(geo(g.boxes)); for (let j = 0; j < Math.min(8, g.boxes.length); j++) { ttff(cc, new Set([j])); reach(cc, new Set([j])); } }) } });
}
for (const c of input.cases) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const page = { panels: facts, width: c.width, fold: 780 };
  const w = solve(page, { budget: 20000 });
  const byId = new Map(facts.map((f) => [f.id, f]));
  const ctx = { page: { ...page, panels: facts.filter((f) => w.placed[f.id]) }, all: facts, byId, writable: new Set(), importance: new Map(), totalImportance: 1 };
  const ev = (t, d) => t.eval(inputOf(d, ctx));
  let swapped = null, plainOrder = null;
  if (w.links.length) {
    const l = w.links[0], r = l.readers[0];
    plainOrder = ev(orderTerm, w);
    // (the reader moved to the page's top, its filter just under it: both on the first screen)
    const wr = w.placed[l.writer], rd = w.placed[r];
    const moved = { ...w, placed: { ...w.placed, [r]: { ...rd, y: 0 }, [l.writer]: { ...wr, y: Math.max(wr.y, rd.height + 16) } } };
    swapped = ev(orderTerm, moved);
  }
  out.cases.push({ width: c.width, ttff: ev(ttffTerm, w), reach: ev(reachTerm, w), order: plainOrder, swapped,
    reader: w.reader && w.reader.rows.filter((r) => r.id.startsWith("m2.")).map((r) => ({ id: r.id, votes: r.votes, status: r.status, error: r.error || null })),
    us: { all3: time(() => { const x = inputOf(w, ctx); ttffTerm.eval(x); reachTerm.eval(x); orderTerm.eval(x); }) } });
}
out.registry = terms().filter((t) => t.id.startsWith("m2.")).map((t) => ({ id: t.id, status: statusOf(t) }));
out.voting = [...voting("weighted"), ...voting("currency")].map((t) => t.id).filter((id) => id.startsWith("m2."));
process.stdout.write(JSON.stringify(out));
"""

# a page: a header row, two rows of panels, one panel below the fold; then the same with the first panel swapped
GEOS = [
    {"boxes": [[0, 0, 1150, 60], [0, 76, 560, 300], [590, 76, 560, 300], [0, 392, 370, 260], [390, 392, 370, 260],
               [780, 392, 370, 260], [0, 900, 1150, 300]]},
    # the same small panel at the top left (0) and at the bottom right (1) of an otherwise identical page
    {"boxes": [[0, 0, 280, 120], [870, 660, 280, 120], [300, 0, 850, 640], [0, 140, 280, 500]]},
    {"boxes": [[870, 660, 280, 120], [0, 0, 280, 120], [300, 0, 850, 640], [0, 140, 280, 500]]},
    # a big and a small panel in the same row
    {"boxes": [[0, 0, 760, 400], [780, 0, 370, 120], [0, 420, 1150, 300]]},
    # 24 panels (a big page): the budget
    {"boxes": [[(i % 4) * 290, (i // 4) * 210, 280, 200] for i in range(24)]},
]


def reference(boxes, W=1150.0, H=780.0):
    """The specification in stdlib Python (the offline fit's features, m2lib.py)."""
    b, g = PARAMS["beta"], PARAMS["gamma"]
    k = len(boxes)
    c = [(x + w / 2, y + h / 2) for x, y, w, h in boxes]
    la = [math.log(max(1.0, w * h) / (W * H)) for x, y, w, h in boxes]
    P = []
    for i in range(k):
        u = []
        for j in range(k):
            dx, dy = c[j][0] - c[i][0], c[j][1] - c[i][1]
            d = math.hypot(dx, dy)
            v = b[0] * la[j] + b[1] * d * 0.0213 + b[8] * c[j][0] / W + b[9] * c[j][1] / H
            if i == j:
                v += b[7]
            else:
                if d > 0:
                    v += b[2] * dx / d + b[3] * dy / d
                v += b[4] * (j == i + 1) + b[5] * (j == i - 1)
                bi, bj = boxes[i], boxes[j]
                vo = max(0, min(bi[1] + bi[3], bj[1] + bj[3]) - max(bi[1], bj[1])) / max(1, min(bi[3], bj[3]))
                ho = max(0, min(bi[0] + bi[2], bj[0] + bj[2]) - max(bi[0], bj[0])) / max(1, min(bi[2], bj[2]))
                v += b[6] * (vo > 0.5 or ho > 0.5)
            u.append(v)
        m = max(u)
        e = [math.exp(x - m) for x in u]
        P.append([x / sum(e) for x in e])
    u = [g[0] * la[j] + g[1] * c[j][0] / W + g[2] * c[j][1] / H + g[3] * (j == 0)
         + g[4] * math.hypot(c[j][0] - W / 2, c[j][1] - H / 2) * 0.0213 for j in range(k)]
    m = max(u)
    e = [math.exp(x - m) for x in u]
    p0 = [x / sum(e) for x in e]

    def ttff(j):
        idx = [i for i in range(k) if i != j]
        n = len(idx)
        A = [[(1.0 if r == q else 0.0) - P[idx[r]][idx[q]] for q in range(n)] + [1.0] for r in range(n)]
        for col in range(n):
            piv = max(range(col, n), key=lambda r: abs(A[r][col]))
            A[col], A[piv] = A[piv], A[col]
            for r in range(n):
                if r != col:
                    f = A[r][col] / A[col][col]
                    A[r] = [a - f * bb for a, bb in zip(A[r], A[col])]
        return sum(p0[idx[r]] * A[r][n] / A[r][r] for r in range(n))

    def reach(j, B):
        v = [0.0 if i == j else p0[i] for i in range(k)]
        for _ in range(B - 1):
            v = [sum(v[i] * P[i][q] for i in range(k)) if q != j else 0.0 for q in range(k)]
        return 1 - sum(v)

    return {"P": [x for row in P for x in row], "p0": p0, "ttff": [ttff(j) for j in range(k)],
            "reach": [[reach(j, B) for B in (5, 15, 30)] for j in range(k)]}


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("m2paths")
    entry = UI / f".m2-paths-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "m2.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    cases = [page(w) for w in (1280, 900, 480)] + [page(1280, bare=True)]
    out = subprocess.run(["node", str(bundle)], input=json.dumps({"geos": GEOS, "cases": cases}), capture_output=True,
                         text=True, check=True)
    return json.loads(out.stdout)


def test_the_page_chain_equals_the_python_specification(got):
    for g, o in zip(GEOS[:4], got["geos"]):
        ref = reference(g["boxes"])
        assert max(abs(a - b) for a, b in zip(ref["P"], o["P"])) < 1e-9
        assert max(abs(a - b) for a, b in zip(ref["p0"], o["p0"])) < 1e-9
        assert max(abs(a - b) for a, b in zip(ref["ttff"], o["ttff"])) < 1e-7
        for ra, rb in zip(ref["reach"], o["reach"]):
            assert max(abs(a - b) for a, b in zip(ra, rb)) < 1e-9


def test_rows_are_distributions(got):
    for g, o in zip(GEOS, got["geos"]):
        k = len(g["boxes"])
        for i in range(k):
            assert abs(sum(o["P"][i * k:(i + 1) * k]) - 1) < 1e-9
        assert abs(sum(o["p0"]) - 1) < 1e-9


def test_top_left_is_found_sooner_than_bottom_right(got):
    a, b = got["geos"][1], got["geos"][2]
    # (panel 0 of page 1 is at the top left; panel 1 of page 2 is the same panel there; bottom right is the other)
    assert a["ttff"][0] < a["ttff"][1]
    assert b["ttff"][1] < b["ttff"][0]
    assert a["reach"][0][1] > a["reach"][1][1]
    # first-visit order on the page of rows follows the rows, roughly: the header and first row before the fold-off panel
    p = got["geos"][0]["ttff"]
    assert p[6] == max(p)


def test_bigger_is_found_sooner_and_reach_grows_with_the_budget(got):
    g = got["geos"][3]
    assert g["ttff"][0] < g["ttff"][1]
    for r5, r15, r30 in g["reach"]:
        assert r5 <= r15 <= r30 <= 1 + 1e-12


def test_before_is_a_probability_pair(got):
    for o in got["geos"]:
        assert 0 <= o["before01"] <= 1 and abs(o["before01"] + o["before10"] - 1) < 1e-6


def test_a_reader_above_its_filter_is_likelier_read_first(got):
    seen = False
    for c in got["cases"]:
        if c["swapped"] is None:
            continue
        seen = True
        before = sum(c["order"]["byQuestion"].values())
        after = sum(c["swapped"]["byQuestion"].values())
        assert after > before, c["width"]
    assert seen


def test_the_terms_say_something_per_question(got):
    for c in got["cases"]:
        assert c["ttff"]["byQuestion"] and all(v >= 0 for v in c["ttff"]["byQuestion"].values())
        assert all(0 <= v <= 1 for v in c["reach"]["byQuestion"].values())
        assert c["ttff"]["why"] and c["reach"]["why"]


def test_registered_and_never_voting(got):
    ids = {t["id"]: t["status"] for t in got["registry"]}
    assert set(ids) == {"m2.ttff", "m2.reach", "m2.order"}
    assert all(s in ("proposed", "component-validated") for s in ids.values())
    assert got["voting"] == []
    for c in got["cases"]:
        rows = {r["id"]: r for r in c["reader"]}
        assert set(rows) == set(ids)
        assert all(r["votes"] is False and r["error"] is None for r in rows.values())


def test_within_the_page_budget(got):
    # (ARCHITECTURE §4.6: page level ≤ 200 µs at panel level; generous bounds here: a loaded machine)
    for c in got["cases"]:
        assert c["us"]["all3"] < 2000, c["us"]
    assert got["geos"][4]["us"]["all"] < 5000, got["geos"][4]["us"]
