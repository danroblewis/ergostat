"""Invariant 14, the rules are mostly fixed: the page solver's rule set in the code is the one docs/SOLVER-RULES.md
accepts. Fails when a term (terms.ts TERMS: its id, weight or threshold), a hard rule (solve.ts HARD and its `hard: <id>`
comments), a term's status in the registry (lib/layout/status/<id>.json) or a check of the critic
(ergostat/layout/critic.py's findings) is added, removed or changed without the document saying so. Read from the sources as text: no node needed."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAYOUT = ROOT / "ergostat" / "web" / "ui" / "src" / "lib" / "layout"
DOC = ROOT / "docs" / "SOLVER-RULES.md"
CRITIC = ROOT / "ergostat" / "layout" / "critic.py"
STATUS = LAYOUT / "status"

PROCESS = ("The page solver's rules are mostly fixed (CLAUDE.md invariant 14). A new or changed rule is a proposal in "
           "docs/solver/proposals/<name>.md, reviewed by someone else and decided by the owner, and ships off by default "
           "(terms.ts PROPOSED, a registry term whose status file says proposed, or HARD with proposed: true) listed as proposed in docs/SOLVER-RULES.md until then. "
           "Facts (inputs about a panel or the model) are added freely; rules are not.")

ROW = re.compile(r"^\|\s*`([A-Za-z0-9.-]+)`\s*\|\s*(term|hard|critic)\s*\|(.*)\|\s*(accepted|flagged|proposed)\s*\|\s*$")


def doc_rows() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {"term": [], "hard": [], "critic": []}
    for line in DOC.read_text().splitlines():
        m = ROW.match(line.strip())
        if m:
            cells = [c.strip() for c in m.group(3).split("|")]
            out[m.group(2)].append({"id": m.group(1), "cells": cells, "status": m.group(4)})
    return out


def _array(src: str, name: str) -> list[str]:
    m = re.search(rf"export const {name}: ReaderTerm\[\] = \[([^\]]*)\];", src)
    if not m:
        assert name != "TERMS", "terms.ts has no `export const TERMS: ReaderTerm[] = [...]`"
        return []
    return [x.strip() for x in m.group(1).split(",") if x.strip()]


def terms_in_code(array: str = "TERMS") -> dict[str, tuple[str, str]]:
    """The weight and threshold of each term an array of terms.ts (TERMS, PROPOSED) holds, by its id."""
    src = (LAYOUT / "terms.ts").read_text()
    by_var: dict[str, tuple[str, str, str]] = {}
    for m in re.finditer(r"export const (\w+): ReaderTerm = \{(.*?)\n\};", src, re.S):
        body = m.group(2)
        tid = re.search(r'id: "([A-Za-z0-9.-]+)"', body).group(1)
        w = re.search(r"weight: ([0-9.]+)", body).group(1)
        t = re.search(r"threshold: ([A-Za-z0-9.]+)", body).group(1)
        by_var[m.group(1)] = (tid, w, t)
    names = _array(src, array)
    assert len(names) == len(set(names)), f"terms.ts {array} holds a term twice: {names}"
    return {by_var[v][0]: by_var[v][1:] for v in names}


def _num(x: str) -> float:
    return float("inf") if x.lower() in ("infinity", "inf", "∞") else float(x)


def test_terms_match_the_accepted_list():
    rows = doc_rows()["term"]
    on = terms_in_code()
    listed = {r["id"]: r for r in rows if r["status"] != "proposed"}
    assert set(on) == set(listed), (
        f"The solver's default terms differ from docs/SOLVER-RULES.md: in TERMS but not accepted there: "
        f"{sorted(set(on) - set(listed))}; accepted there but not in TERMS: {sorted(set(listed) - set(on))}. {PROCESS}")
    for tid, (w, t) in on.items():
        cells = listed[tid]["cells"]
        # (the table's columns: principle | formula | weight | threshold | source)
        dw, dt = cells[-3], cells[-2]
        assert _num(dw) == _num(w) and _num(dt) == _num(t), (
            f"Term {tid}: weight {w} and threshold {t} in terms.ts, {dw} and {dt} in docs/SOLVER-RULES.md. A changed "
            f"weight or threshold is a changed rule. {PROCESS}")
    proposed = terms_in_code("PROPOSED")
    assert not set(proposed) & set(on), f"A proposed term is in TERMS (on by default): {set(proposed) & set(on)}. {PROCESS}"
    doc_proposed = {r["id"]: r for r in rows if r["status"] == "proposed"}
    for tid, (w, t) in proposed.items():
        assert tid in doc_proposed, f"terms.ts PROPOSED holds {tid}, not listed as a proposed term. {PROCESS}"
        cells = doc_proposed[tid]["cells"]
        assert _num(cells[-3]) == _num(w) and _num(cells[-2]) == _num(t), (
            f"Proposed term {tid}: weight {w}, threshold {t} in terms.ts; {cells[-3]}, {cells[-2]} in the document.")


READER_ROW = re.compile(r"^\|\s*`?([a-z0-9][a-z0-9.-]*)`?\s*\|[^|]*\|[^|]*\|[^|]*\|\s*(proposed|component-validated|admitted|retired)(?:\s*\([^)]*\))?\s*\|")


def test_the_registry_admits_only_accepted_terms_and_lists_the_rest():
    """An admitted term votes: it is accepted here. A proposed or component-validated one never votes: it is listed under
    the proposed rules with that status."""
    accepted = {r["id"] for r in doc_rows()["term"] if r["status"] != "proposed"}
    listed = {}
    for line in DOC.read_text().splitlines():
        m = READER_ROW.match(line.strip())
        if m:
            listed[m.group(1)] = m.group(2)
    files = sorted(STATUS.glob("*.json"))
    assert files, "lib/layout/status has no status files"
    for f in files:
        st = json.loads(f.read_text())
        tid, status = st["id"], st["status"]
        if status == "admitted":
            assert tid in accepted, (f"Term {tid} is admitted (it votes) in {f.name}, but docs/SOLVER-RULES.md does not "
                                     f"accept it. {PROCESS}")
        elif status in ("proposed", "component-validated"):
            assert listed.get(tid) == status, (
                f"Term {tid} is {status} in {f.name}; docs/SOLVER-RULES.md lists it as {listed.get(tid)!r}. {PROCESS}")
    on = {json.loads(f.read_text())["id"] for f in files if json.loads(f.read_text())["status"] == "admitted"}
    assert set(terms_in_code()) <= on, f"A term in TERMS is not admitted in its status file: {sorted(set(terms_in_code()) - on)}"


def test_hard_rules_match_the_accepted_list():
    src = (LAYOUT / "solve.ts").read_text()
    m = re.search(r"export const HARD: .*? = \[(.*?)\n\];", src, re.S)
    assert m, "solve.ts has no `export const HARD` list"
    hard = {h.group(1): bool(h.group(2)) for h in re.finditer(r'\{ id: "([A-Za-z0-9.-]+)"[^\n]*?(proposed: true)?\s*\},', m.group(1))}
    tagged = set()
    for t in re.findall(r"// hard: ([a-z0-9, -]+)", src):
        tagged |= {x.strip() for x in t.split(",") if x.strip()}
    assert tagged == set(hard), (
        f"solve.ts's `hard: <id>` comments and its HARD list differ: enforced but not listed {sorted(tagged - set(hard))}; "
        f"listed but enforced nowhere {sorted(set(hard) - tagged)}. A hard rule is listed in HARD and marked where it is "
        f"enforced. {PROCESS}")
    rows = doc_rows()["hard"]
    on = {k for k, p in hard.items() if not p}
    listed = {r["id"] for r in rows if r["status"] != "proposed"}
    assert on == listed, (
        f"The solver's hard rules differ from docs/SOLVER-RULES.md: in solve.ts but not accepted there: "
        f"{sorted(on - listed)}; accepted there but not in solve.ts: {sorted(listed - on)}. {PROCESS}")
    off = {k for k, p in hard.items() if p}
    named = set(re.findall(r'"([a-z0-9-]+)"', (re.search(r"PROPOSED_RULES = \[([^\]]*)\]", (LAYOUT / "terms.ts").read_text()) or [None, ""])[1]))
    assert named <= off, f"terms.ts PROPOSED_RULES names {sorted(named - off)}, not in solve.ts HARD as proposed: true. {PROCESS}"
    assert off <= {r["id"] for r in rows if r["status"] == "proposed"}, (
        f"A proposed hard rule not listed as proposed: {sorted(off)}. {PROCESS}")


def test_critic_checks_match_the_list():
    found = set(re.findall(r'finding\("([a-z0-9-]+)"', CRITIC.read_text()))
    listed = {r["id"] for r in doc_rows()["critic"]}
    assert found == listed, (
        f"`check --layout`'s critic checks differ from docs/SOLVER-RULES.md: in critic.py but not listed "
        f"{sorted(found - listed)}; listed but not in critic.py {sorted(listed - found)}. {PROCESS}")


def test_the_document_lists_each_rule_once():
    rows = doc_rows()
    for kind, rs in rows.items():
        ids = [r["id"] for r in rs]
        assert len(ids) == len(set(ids)), f"docs/SOLVER-RULES.md lists a {kind} twice: {ids}"
    assert rows["term"] and rows["hard"], "docs/SOLVER-RULES.md has no rule table the guard can read"


BACKEND_ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*(asp|z3)\s*\|.*\|\s*(accepted|flagged|proposed|decided)\b[^|]*\|\s*$")


def test_the_constraint_backends_rules_match_the_list():
    """The prototypes' named rules (asp/page.lp's, z3page.py's families) are listed too; a backend's rules are proposed
    until the owner makes it the default."""
    listed: dict[str, set[str]] = {"asp": set(), "z3": set()}
    for line in DOC.read_text().splitlines():
        m = BACKEND_ROW.match(line.strip())
        if m:
            listed[m.group(2)].add(m.group(1))
    asp = LAYOUT / "asp" / "facts.ts"
    if asp.exists():
        m = re.search(r"export const RULES = \[([^\]]*)\]", asp.read_text())
        assert m, "asp/facts.ts has no RULES list"
        got = set(re.findall(r'"([^"]+)"', m.group(1)))
        assert got == listed["asp"], (f"asp/page.lp's named rules differ from docs/SOLVER-RULES.md: not listed "
                                      f"{sorted(got - listed['asp'])}; listed but gone {sorted(listed['asp'] - got)}. {PROCESS}")
    z3 = ROOT / "ergostat" / "layout" / "z3page.py"
    if z3.exists():
        block = re.search(r"^FAMILIES: dict\[str, dict\] = \{(.*?)^\}", z3.read_text(), re.S | re.M)
        assert block, "z3page.py has no FAMILIES"
        got = set(re.findall(r'^    "([^"]+)": \{"on"', block.group(1), re.M))
        assert got == listed["z3"], (f"z3page.py's rule families differ from docs/SOLVER-RULES.md: not listed "
                                     f"{sorted(got - listed['z3'])}; listed but gone {sorted(listed['z3'] - got)}. {PROCESS}")
