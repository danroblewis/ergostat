"""Heuer's Analysis of Competing Hypotheses for one question, as a fold (the model's own function, `functions:`).

The question's `ach` field is its matrix and what it adds up to. Each `cell.rated` event (about the paper's doc item, `doc/QUESTION/PAPER`: one abstract rated
against one hypothesis by the reader: CC, C, N, I, II or NA) is folded in, and the ranking worked out again:

- a paper is diagnostic when its ratings differ across the hypotheses (the highest minus the lowest, on CC 2, C 1,
  N 0, I -1, II -2, over its ratings that are not NA); a paper consistent with every hypothesis does not help (Heuer);
- a hypothesis's inconsistency is the sum, over the diagnostic papers, of 1 (I) or 2 (II) times the paper's
  credibility (1 for every arXiv abstract here); consistency is never added up;
- the leader has the least inconsistency (a tie goes to the hypothesis tested against more papers, then by name);
  the margin is the runner-up's inconsistency less the leader's.

The arithmetic is crab-kb's kb/ach.py, for one question. Deciding what the margin means (answered, contested, ...)
is the model's: the question's computed state."""

VALUE = {"CC": 2, "C": 1, "N": 0, "I": -1, "II": -2}


def ach(current, kind, paper, data):
    m = dict(current or {})
    hyps = list(m.get("hyps") or [])
    cells = {p: dict(r) for p, r in (m.get("cells") or {}).items()}
    if kind == "declared":
        hyps = list(data.get("hypotheses") or [])
    elif kind == "cell":
        h, p, r = data.get("hypothesis"), paper, data.get("rating")
        if not (h and p and r in (*VALUE, "NA")):
            return m
        cells.setdefault(p, {})[h] = r
        if h not in hyps:
            hyps.append(h)
    score = {h: 0.0 for h in hyps}
    tested = {h: 0 for h in hyps}
    diagnostic, relevant = [], []
    for p, row in sorted(cells.items()):
        vals = {h: VALUE[r] for h, r in row.items() if r in VALUE}
        for h in vals:
            tested[h] = tested.get(h, 0) + 1
        if vals:
            relevant.append(p)
        if len(vals) >= 2 and max(vals.values()) > min(vals.values()):
            diagnostic.append(p)
            for h, v in vals.items():
                if v < 0:
                    score[h] = score.get(h, 0.0) - v
    order = sorted(score, key=lambda h: (score[h], -tested.get(h, 0), h))
    leader = order[0] if order and relevant else None
    runner = order[1] if leader and len(order) > 1 else None
    margin = score[runner] - score[leader] if runner else 0.0
    because = [p for p in diagnostic if leader and runner
               and VALUE.get(cells[p].get(runner), 0) < 0 and VALUE.get(cells[p].get(leader), 0) >= 0]
    return {"hyps": hyps, "cells": cells, "scores": score, "tested": tested, "order": order,
            "leader": leader, "runner": runner, "margin": margin, "relevant": len(relevant),
            "diagnostic": len(diagnostic), "because": because[-8:]}


def put(current, key, value):
    """A map field with one more entry: `says: put(data.hypothesis, data.says)`."""
    return {**(current or {}), key: value}
