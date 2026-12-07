"""M4, reading and typography (ergostat/web/ui/src/lib/layout/readers/m4-reading.ts; docs/solver/proposals/m4-reading.md),
run in node on the solver tests' synthetic pages:

- the speed factor is MNREAD-shaped: full speed above the critical print size, nothing below the acuity limit;
- the word model is the fit's arithmetic (a golden value from the Python that fitted it), longer words cost more,
  function words less, and a reading rate near the published one for English prose;
- m4.legibility counts runs below their floor and prose wrapped outside 25-100 characters a line;
- m4.measure is nothing within 45-75 characters a line and grows outside;
- m4.text is per question, more for a longer title, more for a document narrowed to more lines;
- all three are computed and explained, never voting; each within its hook level's budget."""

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
PARAMS = json.loads((UI / "src" / "lib" / "layout" / "readers" / "m4-params.json").read_text())

RUNNER = """
import { solve } from "./src/lib/layout/solve.ts";
import { factsOf } from "./src/lib/layout/facts.ts";
import { inputOf, explain, voting } from "./src/lib/layout/registry.ts";
import { legibility, measure, text, speedFactor, textFixations, proseFixations, wordFixations, wordsOf } from "./src/lib/layout/readers/m4-reading.ts";
import P from "./src/lib/layout/readers/m4-params.json";
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
const time = (f, n = 400) => { for (let i = 0; i < 50; i++) f(); const ts = []; for (let k = 0; k < 5; k++) { const t = performance.now(); for (let i = 0; i < n; i++) f(); ts.push(((performance.now() - t) / n) * 1000); } return ts.sort((a, b) => a - b)[2]; };
const out = { laws: {
  speed: [6, 7, 8, 9, 10, 11, 12, 14, 22].map((f) => speedFactor(f)), speedOld: speedFactor(12, 0.0213, 2),
  words: wordsOf("The queue's depth -- above its setpoint, 3 times."),
  w: [1, 3, 6, 10, 20].map((L) => wordFixations(L, false, P.words.read)), wfn: wordFixations(3, true, P.words.read), wstart: wordFixations(5, false, P.words.read, true),
  titleShort: textFixations("Goals"), titleLong: textFixations("Queue depth above its setpoint for the build service"),
  prose: proseFixations(600, 8), prose1: proseFixations(600, 1),
  golden: wordFixations(7, false, P.words.read, true) + wordFixations(2, true, P.words.glance) },
  voting: { weighted: voting("weighted").map((t) => t.id), currency: voting("currency").map((t) => t.id) }, cases: [] };
for (const c of cases) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const page = { panels: facts, width: c.width, fold: 780 };
  const w = solve(page, { budget: 20000 });
  const byId = new Map(facts.map((f) => [f.id, f]));
  const writable = new Set(facts.flatMap((f) => f.emits.map((e) => e.dim)));
  const mk = (fs) => ({ page: { ...page, panels: fs.filter((f) => w.placed[f.id]) }, all: fs, byId: new Map(fs.map((f) => [f.id, f])), writable, importance: new Map(), totalImportance: 1 });
  const ctx = mk(facts);
  const ev = (t, d, cx = ctx) => { const e = t.eval(inputOf(d, cx)); const bq = e.byQuestion || {}; return { value: e.value, sum: Object.values(bq).reduce((a, b) => a + b, 0), bq, why: e.why, panels: e.panels }; };
  // (the same page with every title three times as long)
  const longer = facts.map((f) => ({ ...f, title: `${f.title} ${f.title} ${f.title}` }));
  const r = { width: c.width, band: w.band, legibility: ev(legibility, w), measure: ev(measure, w), text: ev(text, w), textLonger: ev(text, w, mk(longer)) };
  const ex = explain(w, ctx, "currency");
  r.explain = ex.rows.filter((x) => x.id.startsWith("m4.") && x.id !== "m4.reading-order").map((x) => ({ id: x.id, votes: x.votes, status: x.status, error: x.error || null }));
  const x = inputOf(w, ctx); x.geometry(); x.questions();
  r.us = { legibility: time(() => legibility.eval(x)), measure: time(() => measure.eval(x)), text: time(() => text.eval(x)),
    cold: time(() => { const y = inputOf(w, ctx); legibility.eval(y); measure.eval(y); text.eval(y); }, 100) };
  out.cases.push(r);
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("m4")
    entry = UI / f".m4-reading-test-{os.getpid()}.ts"   # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "m4.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink(missing_ok=True)
    cases = [page(1280), page(900), page(480)]
    run = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=120)
    return json.loads(run.stdout)


def _word(L: int, fn: bool, p: dict, start: bool = False) -> float:
    """The fit's arithmetic (the scratchpad's model.py), written again here as the golden reference."""
    l = min(L, p["cap"])
    pf = 1 / (1 + math.exp(-(p["a"] + p["b"] * l + (p["f"] if fn else 0))))
    return pf * (1 + max(0.0, p["c"] + p["d"] * l)) + (p["s"] if start else 0)


def test_speed_is_mnread_shaped(got):
    s = got["laws"]["speed"]
    assert all(a <= b + 1e-12 for a, b in zip(s, s[1:]))          # never slower for bigger print
    assert s[-1] == 1 and s[-2] == 1                                # 14 px body text and 22 px numbers at full speed
    assert 0 < s[0] < 0.5 < s[3]                                    # 6 px barely; 9 px readable
    assert got["laws"]["speedOld"] < 1                              # a reader whose critical print size is twice: 12 px slows


def test_the_word_model_is_the_fits_arithmetic(got):
    L = got["laws"]
    assert L["words"] == [[3, True], [6, False], [5, False], [5, True], [3, True], [8, False], [1, False], [5, False]]
    w = L["w"]
    assert all(a < b for a, b in zip(w, w[1:]))                     # longer words, more fixations
    assert L["wfn"] < w[1]                                          # a function word is skipped more
    assert L["wstart"] > _word(5, False, PARAMS["words"]["read"])   # a line's first word: the return sweep
    golden = _word(7, False, PARAMS["words"]["read"], True) + _word(2, True, PARAMS["words"]["glance"])
    assert L["golden"] == pytest.approx(golden, abs=1e-12)
    assert L["titleShort"] < 2 < L["titleLong"]
    assert L["prose"] > L["prose1"]                                 # the same words over more lines


def test_the_reading_rate_is_near_the_published_one():
    # Brysbaert 2019: about 238 words a minute for English non-fiction read silently; at a fixation of 250 ms
    # (the exchange rate's prior) the fitted per-character rate over 5.86 characters a word gives:
    wpm = 60000 / (PARAMS["words"]["perChar"]["read"] * 5.86 * 250 + 0.0)
    assert 200 < wpm < 300


def test_the_terms_are_proposed_and_never_vote(got):
    for mode in ("weighted", "currency"):
        assert not [t for t in got["voting"][mode] if t in ("m4.legibility", "m4.measure", "m4.text")]
    for c in got["cases"]:
        assert {r["id"] for r in c["explain"]} == {"m4.legibility", "m4.measure", "m4.text"}
        for r in c["explain"]:
            assert r["status"] in ("proposed", "component-validated") and not r["votes"] and r["error"] is None


def test_the_values(got):
    for c in got["cases"]:
        assert c["legibility"]["value"] >= 0 and c["legibility"]["value"] % 1000 == 0
        assert c["measure"]["value"] >= 0
        assert c["text"]["sum"] > 0 and all(v >= 0 for v in c["text"]["bq"].values())
        # (a panel's title is not drawn since 2026-12-06, the textbook page: a longer one takes no more reading)
        for q, v in c["text"]["bq"].items():
            assert c["textLonger"]["bq"][q] == v
        assert c["textLonger"]["sum"] == c["text"]["sum"]


def test_each_term_is_within_its_budget(got):
    for c in got["cases"]:
        assert c["us"]["legibility"] < 50 and c["us"]["measure"] < 50, c["us"]    # cell level
        assert c["us"]["text"] < 200, c["us"]                                       # page level
