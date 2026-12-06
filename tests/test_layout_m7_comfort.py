"""M7 comfort, visual complexity (lib/layout/readers/m7-comfort.ts; its post-paint critic ergostat/layout/comfort.py;
docs/solver/proposals/m7-comfort.md), run in node on the solver tests' synthetic pages:

- the term is registered, proposed (never voting), and says the first screen's predicted edge density;
- its value is the share of excess over the ceiling, zero below it, deterministic, within the page budget (200 µs);
- a busier first screen (more drawn above the fold) is predicted busier;
- the Python critic's prediction equals the page's on the same geometry (one specification, two implementations);
- the critic's PNG decoder and edge map: a step edge is one thinned line of edges, a flat image has none."""

from __future__ import annotations

import json
import os
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

from ergostat.layout import comfort
from tests.test_layout_solver import page

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"

RUNNER = """
import { solve } from "./src/lib/layout/solve.ts";
import { factsOf } from "./src/lib/layout/facts.ts";
import { inputOf, statusOf, voting } from "./src/lib/layout/registry.ts";
import { complexity, firstScreen, densityOf } from "./src/lib/layout/readers/m7-comfort.ts";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const time = (f, n = 2000) => { for (let i = 0; i < 500; i++) f(); const t = performance.now(); for (let i = 0; i < n; i++) f(); return ((performance.now() - t) / n) * 1000; };
const out = { status: statusOf(complexity), votes: voting("currency").some((t) => t.id === complexity.id), cases: [] };
for (const c of cases) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const pg = { panels: facts, width: c.width, fold: 780 };
  const L = solve(pg, { budget: 20000 });
  const byId = new Map(facts.map((f) => [f.id, f]));
  const ctx = { page: { ...pg, panels: facts.filter((f) => L.placed[f.id]) }, all: facts, byId, writable: new Set(), importance: new Map(), totalImportance: 1 };
  const x = inputOf(L, ctx);
  const e = complexity.eval(x), e2 = complexity.eval(inputOf(L, ctx));
  const g = x.geometry();
  const fs = firstScreen(g, (id) => byId.get(id)?.title ?? "", Math.min(g.fold, 780));
  // (the same page with everything pushed below the fold: nothing on the first screen)
  const low = { ...L, placed: Object.fromEntries(Object.entries(L.placed).map(([k, v]) => [k, { ...v, y: v.y + 5000 }])) };
  const lowFs = firstScreen(inputOf(low, ctx).geometry(), (id) => byId.get(id)?.title ?? "", 780);
  const row = L.reader && L.reader.rows.find((r) => r.id === "m7.complexity");
  out.cases.push({ width: c.width, value: e.value, raw: e.raw, why: e.why, same: JSON.stringify(e) === JSON.stringify(e2), density: fs.density, low: lowFs.density,
    row: row ? { votes: row.votes, status: row.status, error: row.error || null } : null,
    geometry: { width: g.width, fold: g.fold, panels: g.panels.map((p) => ({ id: p.id, kind: p.kind, box: p.box, parts: p.parts.map((q) => ({ role: q.role, box: q.box, font: q.font ?? null, est: q.est ?? null })) })) },
    titles: Object.fromEntries(facts.map((f) => [f.id, f.title ?? ""])),
    densities: Object.fromEntries(g.panels.map((p) => [p.id, densityOf(p, byId.get(p.id)?.title ?? "")])),
    us: time(() => complexity.eval(x)), usWithGeometry: time(() => complexity.eval(inputOf(L, ctx))) });
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("m7")
    entry = UI / f".m7-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "m7.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    cases = [page(w) for w in (1280, 900, 480)] + [page(1280, bare=True)]
    out = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_it_is_proposed_and_never_votes(got):
    assert got["status"] in ("proposed", "component-validated")
    assert got["votes"] is False
    for c in got["cases"]:
        assert c["row"] is not None and c["row"]["votes"] is False and c["row"]["error"] is None


def test_its_value_is_the_excess_over_the_ceiling_and_it_says_why(got):
    p = comfort.params()
    for c in got["cases"]:
        assert c["same"]
        assert "first screen edge density" in c["why"]
        want = max(0.0, c["density"] - p["ceiling"]) / p["ceiling"]
        assert abs(c["raw"] - want) < 1e-9 and c["value"] == round(want * 1000)


def test_nothing_on_the_first_screen_is_not_busy(got):
    for c in got["cases"]:
        assert c["density"] > 0
        assert c["low"] == 0


def test_it_runs_within_the_page_budget(got):
    # ARCHITECTURE §4.6: page level ≤ 200 µs at panel level; the geometry is built once per candidate and shared by
    # every term (inputOf), so the term's own cost is counted with it built
    for c in got["cases"]:
        print("m7.complexity us", c["width"], round(c["us"], 1), "with geometry", round(c["usWithGeometry"], 1))
        assert c["us"] < 200, c["us"]


def test_the_critic_predicts_what_the_page_predicts(got):
    p = comfort.params()
    for c in got["cases"]:
        for q in c["geometry"]["panels"]:
            assert abs(comfort.density_of(q, c["titles"].get(q["id"], ""), p) - c["densities"][q["id"]]) < 1e-12, q["id"]
        assert abs(comfort.predicted(c["geometry"], c["titles"], p)["density"] - c["density"]) < 1e-12


def _png(rows: list[list[int]]) -> bytes:
    """A grey 8-bit RGB PNG of the given rows (0..255), each row filtered differently to exercise the decoder."""
    h, w = len(rows), len(rows[0])
    raw = b""
    prev = [0] * (w * 3)
    for y, r in enumerate(rows):
        px = [v for g in r for v in (g, g, g)]
        f = y % 5
        if f == 0:
            line = bytes(px)
        elif f == 1:
            line = bytes((px[i] - (px[i - 3] if i >= 3 else 0)) & 255 for i in range(len(px)))
        elif f == 2:
            line = bytes((px[i] - prev[i]) & 255 for i in range(len(px)))
        elif f == 3:
            line = bytes((px[i] - ((px[i - 3] if i >= 3 else 0) + prev[i]) // 2) & 255 for i in range(len(px)))
        else:
            def pa(i):
                a = px[i - 3] if i >= 3 else 0; b = prev[i]; c = prev[i - 3] if i >= 3 else 0
                p_ = a + b - c; da, db, dc = abs(p_ - a), abs(p_ - b), abs(p_ - c)
                return a if da <= db and da <= dc else b if db <= dc else c
            line = bytes((px[i] - pa(i)) & 255 for i in range(len(px)))
        raw += bytes([f]) + line
        prev = px
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def test_the_critic_reads_a_png_and_finds_a_step_edge():
    rows = [[255 if x < 12 else 0 for x in range(24)] for _ in range(16)]
    w, h, L = comfort.decode_png(_png(rows))
    assert (w, h) == (24, 16)
    assert all(abs(L[y][x] - (1.0 if x < 12 else 0.0)) < 1e-9 for y in range(h) for x in range(w))
    E = comfort.edges(L)
    cols = {x for y in range(h) for x in range(w) if E[y][x]}
    # (one thinned line of edges at the step, wherever the image's wrap-around does not reach)
    assert cols and all(10 <= x <= 13 for x in cols - {0, w - 1}), cols
    assert 0 < comfort.density(E, (0, 0, w, h)) < 0.25
    flat = comfort.edges([[0.5] * 10 for _ in range(10)])
    assert comfort.density(flat, (0, 0, 10, 10)) == 0
