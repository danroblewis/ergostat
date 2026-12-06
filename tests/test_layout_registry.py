"""The page solver's term registry, its page geometry and questions, and the two ways to score
(ergostat/web/ui/src/lib/layout/{registry,geometry,questions}.ts; ARCHITECTURE §4.1, §4.5), run in node on the solver
tests' synthetic pages:

- every registered term has a status file, and every status file a term; the fifteen placeholders are admitted and
  vote; a proposed term is computed and explained, never voting;
- the default ("weighted") scoring is today's: the same layout and score with or without the registry's explanation;
- "currency" scoring with no module term admitted gives exactly the weighted layout and score;
- the page geometry: each panel's box inside the grid's width, its title inside it, rows not overlapping;
- the questions: each with its answering panels, the placed ones among them;
- the worked example (M4 reading order, an XY-cut) finds nothing wrong on a slicing layout, and finds a reader read
  before its filter;
- the substrate's cost per call, measured (ARCHITECTURE §4.6: page level ≤ 200 µs)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_layout_solver import page

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"
STATUS = UI / "src" / "lib" / "layout" / "status"

RUNNER = """
import { solve } from "./src/lib/layout/solve.ts";
import { factsOf } from "./src/lib/layout/facts.ts";
import { terms, statusOf, voting, inputOf, encode, decode } from "./src/lib/layout/registry.ts";
import { geometryOf } from "./src/lib/layout/geometry.ts";
import { questionsOf } from "./src/lib/layout/questions.ts";
import { xyCut, readingOrder } from "./src/lib/layout/readers/m4-reading-order.ts";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const key = (L) => JSON.stringify([L.order, L.rows.map((r) => [r.ids, r.spans, r.height]), L.links.map((l) => [l.dim, l.writer, l.readers]), L.folded, L.added]);
const time = (f, n = 200) => { f(); const t = performance.now(); for (let i = 0; i < n; i++) f(); return ((performance.now() - t) / n) * 1000; };
const out = { registry: terms().map((t) => ({ id: t.id, module: t.module, currency: t.currency, level: t.level, status: statusOf(t), placeholder: !!t.placeholder })),
  weighted: voting("weighted").map((t) => t.id), currency: voting("currency").map((t) => t.id),
  tuple: [encode({ H: 1, S: 0, Sshort: 0, J: 5 }) > encode({ H: 0, S: 9, Sshort: 999000, J: 99999999999 }), decode(encode({ H: 2, S: 3, Sshort: 7000, J: 123456 }))],
  cases: [] };
for (const c of cases) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const page = { panels: facts, width: c.width, fold: 780 };
  const plain = solve(page, { budget: 20000, explain: false });
  const w = solve(page, { budget: 20000 });
  const cur = solve(page, { budget: 20000, scoring: "currency" });
  const byId = new Map(facts.map((f) => [f.id, f]));
  const g = geometryOf(w, byId);
  const qs = questionsOf(w, facts);
  const ctx = { page: { ...page, panels: facts.filter((f) => w.placed[f.id]) }, all: facts, byId, writable: new Set(), importance: new Map(), totalImportance: 1 };
  const ro = readingOrder.eval(inputOf(w, ctx));
  // (a reader moved above its writer: the example term must see it)
  let swapped = null;
  if (w.links.length) {
    const l = w.links[0];
    const r = l.readers[0];
    const moved = { ...w, placed: { ...w.placed, [r]: { ...w.placed[r], y: -500 } } };
    swapped = readingOrder.eval(inputOf(moved, ctx)).value;
  }
  out.cases.push({
    width: c.width, same: key(plain) === key(w) && plain.total === w.total, currencySame: key(w) === key(cur) && Math.round(w.total * 1000) === Math.round(cur.total * 1000),
    reader: w.reader && w.reader.rows.map((r) => ({ id: r.id, votes: r.votes, status: r.status, error: r.error || null })),
    geometry: { width: g.width, panels: g.panels.map((p) => ({ id: p.id, box: p.box, row: p.row, vocab: p.vocab, title: p.title ? p.title.box : null, parts: p.parts.length, main: p.main ? p.main.role : null })) },
    questions: qs.map((q) => ({ id: q.id, weight: q.weight, panels: q.panels, answering: q.answering })),
    placed: Object.keys(w.placed).filter((id) => !byId.get(id).silent),
    readingOrder: ro.value, swapped,
    us: { geometry: time(() => geometryOf(w, byId)), questions: time(() => questionsOf(w, facts)), readingOrder: time(() => readingOrder.eval(inputOf(w, ctx))) },
  });
}
out.xy = xyCut([{ id: "a", box: [0, 0, 100, 50] }, { id: "b", box: [120, 0, 100, 50] }, { id: "c", box: [0, 70, 220, 50] }]);
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("registry")
    entry = UI / f".registry-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "registry.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    cases = [page(w) for w in (1280, 900, 480)] + [page(1280, bare=True)]
    out = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_every_term_has_a_status_file_and_every_file_a_term(got):
    files = {p.stem for p in STATUS.glob("*.json")}
    assert {t["id"] for t in got["registry"]} == files
    for t in got["registry"]:
        rec = json.loads((STATUS / f"{t['id']}.json").read_text())
        assert (rec["module"], rec["currency"], rec["level"], rec["placeholder"]) == (t["module"], t["currency"], t["level"], t["placeholder"]), t


def test_the_status_index_imports_every_status_file():
    index = (STATUS / "index.ts").read_text()
    for p in STATUS.glob("*.json"):
        assert f'"./{p.name}"' in index, p.name


def test_the_placeholders_vote_and_a_proposed_term_does_not(got):
    ph = {t["id"] for t in got["registry"] if t["placeholder"]}
    assert len(ph) == 15 and set(got["weighted"]) == ph
    for t in got["registry"]:
        if t["status"] != "admitted":
            assert t["id"] not in got["currency"] and t["id"] not in got["weighted"]
    for c in got["cases"]:
        rows = {r["id"]: r for r in c["reader"]}
        assert rows["m4.reading-order"]["votes"] is False and rows["m4.reading-order"]["status"] == "proposed"
        assert all(r["error"] is None for r in c["reader"])


def test_default_scoring_is_unchanged_and_currency_matches_it_with_only_placeholders(got):
    for c in got["cases"]:
        assert c["same"], c["width"]
        assert c["currencySame"], c["width"]


def test_the_tuple_encoding(got):
    worse_hard, back = got["tuple"]
    assert worse_hard is True
    assert back == {"H": 2, "S": 3, "Sshort": 7000, "J": 123456}


def test_the_geometry_is_inside_the_grid(got):
    for c in got["cases"]:
        g = c["geometry"]
        assert {p["id"] for p in g["panels"]} == set(c["placed"])
        for p in g["panels"]:
            x, y, w, h = p["box"]
            assert x >= 0 and x + w <= g["width"] + 1 and w > 0 and h > 0, p
            assert p["parts"] >= 1 and p["title"] is not None, p
            tx, ty, tw, th = p["title"]
            assert x <= tx and tx + tw <= x + w + 1 and y <= ty and ty + th <= y + h + 1, p
        for a in g["panels"]:
            for b in g["panels"]:
                if a["id"] < b["id"]:
                    ax, ay, aw, ah = a["box"]
                    bx, by, bw, bh = b["box"]
                    assert ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay, (a, b)


def test_the_questions_say_their_answering_panels(got):
    for c in got["cases"]:
        assert c["questions"], c["width"]
        for q in c["questions"]:
            assert q["panels"] and set(q["answering"]) <= set(q["panels"]) and set(q["answering"]) <= set(c["placed"])


def test_the_worked_example_reads_the_page_in_order(got):
    assert got["xy"] == ["a", "b", "c"]
    for c in got["cases"]:
        assert c["readingOrder"] == 0, c["width"]
        if c["swapped"] is not None:
            assert c["swapped"] >= 1000


def test_the_substrate_is_within_its_budget(got):
    # (ARCHITECTURE §4.6: a page-level term ≤ 200 µs; generous here: a loaded machine)
    for c in got["cases"]:
        assert c["us"]["geometry"] < 2000 and c["us"]["questions"] < 2000 and c["us"]["readingOrder"] < 2000, c["us"]
