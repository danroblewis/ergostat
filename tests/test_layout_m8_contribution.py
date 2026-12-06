"""M8, contribution and coverage (ergostat/web/ui/src/lib/layout/readers/m8-contribution.ts; ARCHITECTURE §4.3 M8;
docs/solver/proposals/m8-contribution.md), run in node:

- what a question is about is read from its model query (its source, the fields it shows, over time or over rows) or
  from the elements a drawing draws; the kinds of question from the query's verbs;
- coverage is submodular: a second panel that says the same thing adds nothing, and each such panel is all redundant;
- a question whose answer is folded costs an unfold (A); one left off is a missing answer (E = 1) still looked for (F);
- a smaller form keeps less of the answer (E rises);
- the parts of one figure (fields of one source, a drawing's parts) each answer their share of the whole question;
- on a solved page the four terms are registered, proposed, explained and never voting;
- the budget (ARCHITECTURE §4.6): the page's table once a page, the score per layout within a page-level term's."""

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
import { tasksOf, infoOf, prepare, score, keptOf, M8_TERMS, m8Of, m8Panels, m8Questions } from "./src/lib/layout/readers/m8-contribution.ts";
import { inputOf } from "./src/lib/layout/registry.ts";
import { questionsOf } from "./src/lib/layout/questions.ts";
const ask = JSON.parse(require("fs").readFileSync(0, "utf8"));
const time = (f, n = 300) => { f(); const t = performance.now(); for (let i = 0; i < n; i++) f(); return ((performance.now() - t) / n) * 1000; };
const P = (id, kind, q, more = {}) => ({ id, kind, queries: [q], ...more });
const Q = (id, kind, q, more = {}) => ({ id, kind, queries: [q], weight: 1, own: [id], ...more });
const run = (ps, qs, state, hidden) => score(prepare(ps, qs), state, hidden || ps.map(() => 0));
const out = {};
out.tasks = {
  top: tasksOf(["$slice | blocks ran | sort -runs | first 8 | as table"], "table"),
  series: tasksOf(["$slice | stocks | as series"], "time-chart"),
  goals: tasksOf(["$slice | goals | show name, state | as table"], "table"),
};
out.info = {
  costs: infoOf(["$slice | costs | show spend | as series"]),
  goals: infoOf(["$slice | goals | show name, state, value | as table"]),
  drawn: infoOf(["$slice | as dynamics"], ["stock:a", "flow:b"]),
};
// a duplicate adds nothing, and both copies are all redundant; a unique panel none
{
  const ps = [P("a", "table", "$slice | goals | show state | as table"), P("b", "table", "$slice | goals | show state | as table"), P("c", "time-chart", "$slice | stocks | as series")];
  const qs = [Q("a", "table", ps[0].queries[0]), Q("c", "time-chart", ps[2].queries[0])];
  const one = run(ps, qs, ["shown", "dropped", "shown"]), two = run(ps, qs, ["shown", "shown", "shown"]);
  out.dup = { one: one.V, two: two.V, red: Object.fromEntries(two.redundancy.map((r) => [r.id, r.share])), Fred: two.Fred };
}
// folded: one unfold; left out: a missing answer, still looked for
{
  const ps = [P("a", "table", "$slice | goals | show state | as table"), P("c", "time-chart", "$slice | stocks | as series")];
  const qs = [Q("a", "table", ps[0].queries[0]), Q("c", "time-chart", ps[1].queries[0])];
  const s = run(ps, qs, ["folded", "dropped"]);
  out.states = Object.fromEntries(s.questions.map((q) => [q.id, { A: q.A, E: q.E, F: q.F, by: q.by }]));
  const h = run(ps, qs, ["shown", "shown"], [1 - keptOf(1), 0]);
  out.hidden = Object.fromEntries(h.questions.map((q) => [q.id, q.E]));
}
// one figure in parts: a source's fields, each a share of "all of it over time"; a drawing's parts, their elements
{
  const ps = ["spend", "cpu", "memory"].map((f) => P(f, "time-chart", `$slice | costs | show ${f} | as series`));
  const qs = [{ id: "all", kind: "time-chart", queries: ["$slice | costs | as series"], weight: 1, own: [] }];
  out.parts = [["shown", "shown", "shown"], ["shown", "shown", "dropped"], ["shown", "dropped", "dropped"]].map((st) => run(ps, qs, st).questions[0].E);
  const ds = [P("d0", "diagram", "$slice | as dynamics", { elements: ["s:a", "f:b"] }), P("d1", "diagram", "$slice | as dynamics", { elements: ["s:c", "f:d"] })];
  const dq = [{ id: "dyn", kind: "diagram", queries: ["$slice | as dynamics"], elements: ["f:b", "f:d", "s:a", "s:c"], weight: 2, own: ["d0", "d1"] }];
  out.drawn = [run(ds, dq, ["shown", "shown"]).questions[0].E, run(ds, dq, ["shown", "dropped"]).questions[0].E];
}
// a panel whose query says nothing readable (a note, a SQL or PromQL panel) answers its own part of its question only:
// never what a readable panel in the same question says, nor another unreadable panel's part
{
  const ps = [P("chart", "time-chart", "$slice | costs | show spend | as series"), { id: "note", kind: "document", queries: [] }, { id: "note2", kind: "document", queries: [] }];
  const qs = [{ id: "costs", kind: "time-chart", weight: 1, queries: ps[0].queries, own: ["chart", "note", "note2"] }];
  const prep = prepare(ps, qs);
  const both = score(prep, ["shown", "shown", "shown"], [0, 0, 0]), noChart = score(prep, ["dropped", "shown", "shown"], [0, 0, 0]);
  out.unreadable = { red: Object.fromEntries(both.redundancy.map((r) => [r.id, r.share])), E: both.questions[0].E, Eno: noChart.questions[0].E };
}
// submodularity on random subsets: the gain of a panel never grows as the set grows
{
  const qsrc = ["$slice | goals | show state | as table", "$slice | goals | show state, value | as table", "$slice | costs | show spend | as series",
    "$slice | costs | show cpu | as series", "$slice | costs | as series", "$slice | costs | first 8 | as table", "$slice | stocks | as series", "$slice | flows | as series"];
  const ps = qsrc.map((q, i) => P(`p${i}`, /as series/.test(q) ? "time-chart" : "table", q));
  const qs = ps.map((p) => ({ ...Q(p.id, p.kind, p.queries[0]), weight: 1 + (p.id.charCodeAt(1) % 3) }));
  const prep = prepare(ps, qs);
  const V = (set) => score(prep, ps.map((p) => (set.has(p.id) ? "shown" : "dropped")), ps.map(() => 0)).V;
  let seed = 7, bad = 0, n = 0;
  const rnd = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
  for (let k = 0; k < 400; k++) {
    const A = new Set(ps.filter(() => rnd() < 0.3).map((p) => p.id)), B = new Set([...A, ...ps.filter(() => rnd() < 0.4).map((p) => p.id)]);
    const x = ps[Math.floor(rnd() * ps.length)].id;
    if (B.has(x)) continue;
    n++;
    if (V(new Set([...A, x])) - V(A) < V(new Set([...B, x])) - V(B) - 1e-9) bad++;
  }
  out.submodular = { n, bad };
}
// on a solved page: registered, proposed, explained, never voting; and the budget
out.cases = [];
for (const c of ask) {
  const facts = c.panels.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, p.origin || "given"));
  const pg = { panels: facts, width: c.width, fold: 780 };
  const L = solve(pg, { budget: 20000 });
  const byId = new Map(facts.map((f) => [f.id, f]));
  const ctx = { page: { ...pg, panels: facts.filter((f) => L.placed[f.id]) }, all: facts, byId, writable: new Set(), importance: new Map(), totalImportance: 1 };
  const x = inputOf(L, ctx);
  const qs = questionsOf(L, facts);
  const evals = Object.fromEntries(M8_TERMS.map((t) => [t.id, t.eval(x)]));
  const rows = (L.reader ? L.reader.rows : []).filter((r) => r.id.startsWith("m8."));
  const panels = m8Panels(facts), mq = m8Questions(qs, byId);
  const prep = prepare(panels, mq);
  const st = prep.ids.map((i) => (L.placed[i] ? "shown" : "dropped")), hd = prep.ids.map(() => 0);
  out.cases.push({ width: c.width, rows: rows.map((r) => ({ id: r.id, votes: r.votes, status: r.status, error: r.error || null, why: r.why })),
    evals: Object.fromEntries(Object.entries(evals).map(([k, e]) => [k, { value: e.value, byQuestion: e.byQuestion || null, why: e.why }])),
    questions: qs.map((q) => q.id), queries: Object.fromEntries(facts.map((f) => [f.id, f.queries || null])),
    us: { prepare: time(() => prepare(panels, mq), 50), score: time(() => score(prep, st, hd)), term: time(() => M8_TERMS.forEach((t) => t.eval(inputOf(L, ctx)))) } });
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("m8")
    entry = UI / f".m8-test-{os.getpid()}.ts"        # (one per worker: a parallel run builds it in each)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "m8.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    cases = [page(1280), page(480), page(1280, bare=True)]
    out = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_the_kinds_of_question_are_read_from_the_query(got):
    t = got["tasks"]
    assert set(t["top"]) == {"Extremum", "Order", "Retrieve"}
    assert {"Range", "Anomalies", "Correlation"} <= set(t["series"])
    assert "Anomalies" in t["goals"] and "Retrieve" in t["goals"]
    assert all(abs(sum(v.values()) - 1) < 1e-9 for v in t.values())


def test_what_a_question_is_about(got):
    i = got["info"]
    assert i["costs"] == ["costs\u0000spend\u0000time"]
    # (a name identifies a row; it is not what the row says)
    assert i["goals"] == ["goals\u0000state\u0000rows", "goals\u0000value\u0000rows"]
    assert i["drawn"] == ["flow:b\u0000drawn\u0000dynamics", "stock:a\u0000drawn\u0000dynamics"]


def test_a_second_panel_saying_the_same_adds_nothing(got):
    d = got["dup"]
    assert abs(d["one"] - d["two"]) < 1e-9
    assert d["red"]["a"] == 1 and d["red"]["b"] == 1 and d["red"]["c"] == 0
    assert abs(d["Fred"] - 6) < 1e-9          # two panels × F0 looks that bring nothing new


def test_folded_costs_an_unfold_and_left_out_is_a_missing_answer(got):
    s = got["states"]
    assert s["a"]["A"] == 1 and s["a"]["E"] == 0 and s["a"]["by"] == "a"
    assert s["c"]["A"] == 0 and s["c"]["E"] == 1 and s["c"]["F"] == 3


def test_a_smaller_form_keeps_less(got):
    assert abs(got["hidden"]["a"] - 0.5) < 1e-9 and got["hidden"]["c"] == 0


def test_the_parts_of_one_figure_each_answer_their_share(got):
    full, two, one = got["parts"]
    assert full == 0 and abs(two - 1 / 3) < 1e-9 and abs(one - 2 / 3) < 1e-9
    assert got["drawn"] == [0, 0.5]


def test_an_unreadable_panel_answers_only_its_own_part(got):
    u = got["unreadable"]
    assert u["red"] == {"chart": 0, "note": 0, "note2": 0}
    assert u["E"] == 0 and abs(u["Eno"] - 1 / 3) < 1e-9


def test_coverage_is_submodular(got):
    assert got["submodular"]["n"] > 100 and got["submodular"]["bad"] == 0


def test_on_a_solved_page_the_terms_are_proposed_explained_and_never_vote(got):
    for c in got["cases"]:
        rows = {r["id"]: r for r in c["rows"]}
        assert set(rows) == {"m8.coverage", "m8.unfold", "m8.answer-looks", "m8.redundancy"}, c["width"]
        for r in rows.values():
            assert r["votes"] is False and r["status"] == "proposed" and r["error"] is None and r["why"], r
        e = c["evals"]["m8.coverage"]
        assert set(e["byQuestion"]) == set(c["questions"])
        assert all(0 <= v <= 1 for v in e["byQuestion"].values())
        assert c["queries"]["goals"] == ["$slice | goals | show name, system, state | as table"]


def test_within_its_budget(got):
    # (ARCHITECTURE §4.6: a page-level term ≤ 200 µs per layout; the table once a page. Generous: a loaded machine)
    for c in got["cases"]:
        assert c["us"]["score"] < 2000 and c["us"]["term"] < 4000 and c["us"]["prepare"] < 20000, c["us"]
