"""The solver's scope facts and its PROPOSED terms over the scope graph (lib/layout/terms.ts PROPOSED;
docs/solver/proposals/scope-terms.md), run in node: the default rule set never reads a scope; each proposed term
charges what it says it charges, on layouts written out (the critic), never on what a page comes out as."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"

RUNNER = """
import { critic, solve } from "./src/lib/layout/solve.ts";
import { factsOf } from "./src/lib/layout/facts.ts";
import { termsFor, TERMS } from "./src/lib/layout/terms.ts";
const c = JSON.parse(require("fs").readFileSync(0, "utf8"));
const facts = (ps) => ps.map((p, i) => factsOf(p.def, i, p.answer, { id: null, repeated: false, folded: false }, "given"));
const page = (ps) => ({ panels: facts(ps), width: 1280, fold: 780 });
const crit = (ps, order, span, terms) => critic(page(ps), { order, span, strip: [], links: [] }, terms).terms;
const strip = (ps) => ps.map((p) => ({ ...p, def: { ...p.def, solverScope: undefined } }));
const out = {};
const all6 = (ids) => Object.fromEntries(ids.map((i) => [i, 6]));
out.defaultSame = JSON.stringify(crit(c.four, ["a1", "b1", "a2", "b2"], all6(["a1", "a2", "b1", "b2"]), TERMS))
  === JSON.stringify(crit(strip(c.four), ["a1", "b1", "a2", "b2"], all6(["a1", "a2", "b1", "b2"]), TERMS));
out.defaultLength = termsFor(false).length === TERMS.length && termsFor(undefined) === TERMS;
const P = termsFor(true);
out.grouped = crit(c.four, ["a1", "a2", "b1", "b2"], all6(["a1", "a2", "b1", "b2"]), P);
out.interleaved = crit(c.four, ["a1", "b1", "a2", "b2"], all6(["a1", "a2", "b1", "b2"]), P);
out.mixedSpans = crit(c.four, ["a1", "a2", "b1", "b2"], { a1: 6, a2: 6, b1: 4, b2: 8 }, P);
out.spineDyn = crit(c.views, ["d1", "d2"], { d1: 6, d2: 6 }, P);
out.spineCtl = crit(c.views, ["c1", "d1"], { c1: 6, d1: 6 }, P);
out.same = crit(c.twins, ["t1", "t2"], { t1: 6, t2: 6 }, P);
out.spineWhole = crit(c.whole, ["all", "d1"], { all: 6, d1: 6 }, P);
const links = (proposed) => solve(page(c.links), { budget: 60000, proposed }).links.map((l) => ({ dim: l.dim, writer: l.writer, readers: l.readers }));
out.linksProposed = links(true);
out.linksDefault = links(false);
process.stdout.write(JSON.stringify(out));
"""


def chart(id_, scope, view="system:stocks"):
    return {"def": {"panel": "time-chart", "id": id_, "title": id_, "query": {"model": f"$slice | scope {scope['id']} | stocks | as series"},
                    "solverView": view, "solverScope": scope},
            "answer": {"series": [{"kind": "stock", "unit": "t", "name": f"{id_}-{k}", "points": [[1, k], [2, k + 1]]} for k in range(2)]}}


def sc(id_, view, elements, parts):
    return {"id": id_, "view": view, "elements": elements, "parts": parts}


def tbl(id_, scope, sys_):
    rows = [[f"x{i}", ["open", "done", "held"][i % 3], sys_] for i in range(9)]
    return {"def": {"panel": "table", "id": id_, "title": id_, "query": {"model": f"$slice | scope {scope['id']} | items | as table"},
                    "solverScope": scope},
            "answer": {"columns": [{"name": "id", "type": "text"}, {"name": "state", "type": "text"}, {"name": "system", "type": "text"}],
                       "rows": rows}}


@pytest.fixture(scope="module")
def got(tmp_path_factory):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here to run the page's solver")
    tmp = tmp_path_factory.mktemp("scopes")
    entry = UI / f".scope-terms-test-{os.getpid()}.ts"     # (one a process: a parallel run's workers each bundle their own)
    entry.write_text(RUNNER)
    try:
        bundle = tmp / "scopes.cjs"
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={bundle}", "--log-level=error"],
                       check=True, cwd=UI)
    finally:
        entry.unlink()
    A, B = sc("model:a", "model", ["stock.a", "flow.a"], ["model:a"]), sc("model:b", "model", ["stock.b", "flow.b"], ["model:b"])
    A2 = sc("dynamics:a", "dynamics", ["stock.a", "flow.a"], ["model:a"])
    B2 = sc("dynamics:b", "dynamics", ["stock.b", "flow.b"], ["model:b"])
    four = [chart("a1", A), chart("a2", A2, "dynamics"), chart("b1", B), chart("b2", B2, "dynamics")]
    views = [chart("d1", A2, "dynamics"), chart("d2", B2, "dynamics"),
             chart("c1", sc("control:x", "control", ["goal.x", "stock.a"], ["model:a"]), "control"),
             chart("c2", sc("control:y", "control", ["goal.y", "stock.b"], ["model:b"]), "control"),
             chart("c3", sc("control:z", "control", ["goal.z", "stock.b"], ["model:b"]), "control")]
    twins = [chart("t1", A), chart("t2", A2)]
    lk = [tbl("w", A, "s1"), tbl("r-same", A2, "s1"), tbl("r-apart", B, "s2")]
    whole = [chart("all", sc("dynamics:*", "dynamics", ["stock.a", "flow.a", "stock.b", "flow.b"], ["model:a", "model:b"]), "dynamics"),
             chart("d1", A2, "dynamics"), chart("d2", B2, "dynamics")]
    cases = {"four": four, "views": views, "twins": twins, "links": lk, "whole": whole}
    out = subprocess.run(["node", str(bundle)], input=json.dumps(cases), capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_the_default_rule_set_never_reads_a_scope(got):
    assert got["defaultSame"] and got["defaultLength"]


def test_together_charges_a_separable_part_interleaved(got):
    assert got["interleaved"]["together"] > got["grouped"]["together"]
    assert got["grouped"]["together"] == 0


def test_multiples_charges_like_parts_drawn_unlike(got):
    assert got["grouped"]["multiples"] == 0
    assert got["mixedSpans"]["multiples"] > 0


def test_spine_takes_the_view_best_covered(got):
    assert got["spineDyn"]["spine"] == 0                       # (every dynamics part shown: that view's the spine)
    assert 0 < got["spineCtl"]["spine"] < 1                     # (one of each: the best view still misses a part)


def test_a_drawing_of_the_whole_view_is_about_each_of_its_parts(got):
    assert got["spineWhole"]["spine"] == 0


def test_same_parts_charges_one_question_of_the_same_parts_twice(got):
    assert got["same"]["sameParts"] > 0
    assert got["grouped"]["sameParts"] == 0


def test_with_the_proposed_rule_no_filter_links_separable_parts_except_on_time(got):
    for l in got["linksProposed"]:
        if l["dim"] != "time":
            assert "r-apart" not in l["readers"] or l["writer"] == "r-apart"
            assert not (l["writer"] == "r-apart" and set(l["readers"]) & {"w", "r-same"})


def test_the_link_case_has_links_to_rule_on(got):
    # (the case is one where the default rule set links a separable part's panel: else the test above says nothing)
    crosses = lambda ls: [l for l in ls if l["dim"] != "time" and ("r-apart" in l["readers"]) != (l["writer"] == "r-apart")]  # noqa: E731
    assert crosses(got["linksDefault"]) and not crosses(got["linksProposed"])


def test_a_part_of_a_view_is_worth_its_share_of_the_whole(tmp_path):
    esbuild = UI / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists() or not shutil.which("node"):
        pytest.skip("no esbuild or node here")
    entry = UI / ".scope-share-test.ts"
    entry.write_text("""
import { factsOf } from "./src/lib/layout/facts.ts";
const c = JSON.parse(require("fs").readFileSync(0, "utf8"));
const f = (p) => factsOf(p.def, 0, p.answer, { id: null, repeated: false, folded: false }, "candidate").importance;
process.stdout.write(JSON.stringify([f(c.whole), f(c.part)]));
""")
    try:
        subprocess.run([str(esbuild), str(entry), "--bundle", "--platform=node", f"--outfile={tmp_path / 'x.cjs'}",
                        "--log-level=error"], check=True, cwd=UI)
    finally:
        entry.unlink()
    whole = chart("w", sc("x", "dynamics", ["stock.a"], ["model:a"]))
    whole["def"].pop("solverScope")
    part = chart("p", {**sc("dynamics:a", "dynamics", ["stock.a"], ["model:a"]), "share": 0.25})
    out = subprocess.run(["node", str(tmp_path / "x.cjs")], input=json.dumps({"whole": whole, "part": part}),
                         capture_output=True, text=True, check=True)
    w, p = json.loads(out.stdout)
    assert abs(p - 0.25 * w) < 1e-9
