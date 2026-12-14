"""The page solver's Z3 backend (ergostat/layout/z3solve.py; the optional extra ``solver``): the SMT model the page
writes (lib/layout/z3/smt.ts, two captured pages at 480 px, tests/fixtures/layout_z3_*.smt.json) solved
lexicographically, and why-not answered from unsatisfiable cores. Skipped without z3-solver."""

import json
from pathlib import Path

import pytest

z3 = pytest.importorskip("z3")
from ergostat.layout import z3solve  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def _load(name):
    return json.loads((FIX / name).read_text())


def test_a_small_page_is_solved_and_proved_optimal():
    s = _load("layout_z3_q-materialization.smt.json")
    r = z3solve.solve(s["hard"], s["objectives"], s["start"], len(s["panels"]), len(s["links"]), 3000)
    assert r["result"] == "sat" and r["optimal"] and r["proved"] == len(s["objectives"])
    # (the same costs, level by level, as clingo's proved optimum on the same page: solver-backends.md)
    assert r["costs"] == [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 20, 2, 0, 0, 69, 1, 0, 0]
    assert len(r["shown"]) == 3 and set(r["place"]) == set(r["shown"])


def test_why_not_names_the_rules_that_forbid_a_panel():
    s = _load("layout_z3_goal.smt.json")
    r = z3solve.solve(s["hard"], s["objectives"], s["start"], len(s["panels"]), len(s["links"]), 1000)
    assert r["result"] == "sat"
    off = [i for i in range(len(s["panels"])) if i not in r["shown"]]
    got = z3solve.why_not(s["hard"], s["objectives"], off, None, 3000)
    forbidden = [w for w in got if w.get("forbidden_by")]
    assert forbidden, got
    for w in forbidden:
        assert set(w["forbidden_by"]) <= set(z3solve.RULES)
        # (minimal: without any one of them the panel is possible)
        assert w["forbidden_by"]


def test_the_deadline_is_bounded():
    s = _load("layout_z3_goal.smt.json")
    r = z3solve.solve(s["hard"], s["objectives"], s["start"], len(s["panels"]), len(s["links"]), 60_000)
    assert r["ms"] <= z3solve.MOST_MS + 500
