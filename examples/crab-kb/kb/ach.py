"""Heuer's Analysis of Competing Hypotheses, for every ACH question in the base. A program: no AI.

The matrix: a question's evidence (rows) against its hypotheses (columns); each cell rated CC, C (consistent), N
(neutral), I, II (inconsistent) or NA (not applicable), by the researcher (or drafted, counted at half weight).

- Credibility of an evidence item comes from the assertion it rests on: supported by a primary source 1, stale 0.7,
  secondary sources only or not yet checked 0.5, broken or retracted 0.
- Diagnosticity of an evidence item: how far apart its ratings are across the hypotheses (the highest minus the
  lowest, on CC 2, C 1, N 0, I -1, II -2). Evidence consistent with every hypothesis has diagnosticity 0, and Heuer
  says it does not help: it is left out of the ranking.
- Ranking: least inconsistency first (a tie goes to the hypothesis tested against more evidence). A hypothesis's inconsistency is the sum, over the diagnostic evidence, of
  1 (I) or 2 (II) times the evidence's credibility. Consistency is never added up (Heuer: evidence fits many
  explanations; what eliminates is what does not fit).
- Sensitivity: each diagnostic evidence item is taken away in turn; when the leader changes, the ranking turns on it
  (critical), and a research item asks for it to be re-verified, closed once its assertion is re-verified or has two
  primary sources.
- The value of an empty cell: only the leader can lose its place by a new rating (an I or II adds to its
  inconsistency), so an empty cell is high value when rating it II could take the leader past the runner-up
  (2 x credibility >= margin), or when the top two are tied. Each high-value cell is a research item, valued
  2 x credibility / (margin + 0.5); a gap that no longer could change the leader is dropped, and a filled one done.
- The question is answered when its leader holds: a margin of at least 1, no high-value gap, no high-value cell that
  only an AI has drafted (a draft closes its research item but settles nothing), and no critical evidence left to
  re-verify; else it is being researched.
Each hypothesis's ranking says `because`: the cells that put it where it is, so "why is it first?" traces from the
hypothesis to its cells, their evidence, the assertions and the sources (and the run that wrote it: `set in`)."""

from __future__ import annotations

from collections import defaultdict

from kbase import by_id, f, ids, items, say

VALUE = {"CC": 2, "C": 1, "N": 0, "I": -1, "II": -2}
CRED = {"supported": 1.0, "stale": 0.7, "secondary-only": 0.5, "made": 0.5, "broken": 0.0, "retracted": 0.0}
MIN_MARGIN = 1.0
OPEN = {"wanted", "leased"}            # a research item an AI run has taken is still open: never opened again


def one(v):
    v = ids(v)
    return v[0] if v else None


def rank(hyps: list[str], rows: dict, ratings: dict, cred: dict, leave_out: str | None = None):
    """(scores, order): each hypothesis's weighted inconsistency over the diagnostic rows, least first."""
    score = {h: 0.0 for h in hyps}
    for e in rows:
        if e == leave_out or diag(e, hyps, ratings) <= 0:
            continue
        for h in hyps:
            r = ratings.get((h, e))
            if r and VALUE.get(r[0], 0) < 0:
                score[h] += -VALUE[r[0]] * cred[e] * r[1]
    tested = {h: sum(1 for e in rows if e != leave_out and (h, e) in ratings) for h in hyps}
    order = sorted(hyps, key=lambda h: (round(score[h], 6), -tested[h], h))
    return score, order


def diag(e: str, hyps: list[str], ratings: dict) -> float:
    vals = [VALUE[ratings[(h, e)][0]] for h in hyps if (h, e) in ratings and ratings[(h, e)][0] in VALUE]
    return float(max(vals) - min(vals)) if len(vals) >= 2 else 0.0


def main() -> None:
    questions = [q for q in items("question") if f(q, "ach", False)]
    hyps_all = items("hypothesis")
    evid_all = items("evidence")
    cells = items("cell")
    assertions = by_id(items("assertion"))
    research = by_id(items("research"))

    ratings: dict[tuple[str, str], tuple[str, float, str]] = {}
    for c in cells:
        h, e, r = one(f(c, "hypothesis")), one(f(c, "evidence")), f(c, "rating")
        if h and e and r:
            ratings[(h, e)] = (r, 1.0 if c["state"] == "judged" else 0.5, c["id"])

    want: dict[str, dict] = {}                     # research items that should be open now
    for q in questions:
        qid = q["id"]
        hyps = sorted(h["id"] for h in hyps_all if one(f(h, "question")) == qid)
        rows = {e["id"]: e for e in evid_all if one(f(e, "question")) == qid}
        cred = {}
        for eid, e in rows.items():
            a = assertions.get(one(f(e, "assertion")) or "")
            cred[eid] = CRED.get(a["state"], 0.5) if a else 0.5
        score, order = rank(hyps, rows, ratings, cred)
        judged = {h: sum(1 for e in rows if (h, e) in ratings) for h in hyps}
        empty = {h: sum(1 for e in rows if (h, e) not in ratings and cred[e] > 0) for h in hyps}
        any_judged = any(judged.values())
        leader = order[0] if order and any_judged else None
        runner = order[1] if len(order) > 1 else None
        margin = (score[runner] - score[leader]) if leader and runner else 0.0

        # each evidence item: credibility, diagnosticity, and whether the ranking turns on it
        critical = {}
        for eid, e in rows.items():
            d = diag(eid, hyps, ratings)
            flips = ""
            if leader and d > 0:
                _, o2 = rank(hyps, rows, ratings, cred, leave_out=eid)
                if o2[0] != leader:
                    flips = f"without it {o2[0]} leads"
            critical[eid] = bool(flips)
            label = {x["id"]: f(x, "label") or x["id"] for x in hyps_all}
            row = " · ".join(f"{label[h]} {ratings[(h, eid)][0] if (h, eid) in ratings else '–'}"
                             for h in sorted(hyps, key=lambda h: label[h]))
            new = {"credibility": cred[eid], "diagnosticity": d, "critical": bool(flips), "flips": flips,
                   "ratings": row}
            old = {k: f(e, k) for k in new}
            if e["state"] != "weighed" or old != new:
                say("kb.evidence.weighed", eid, new)
            if flips:
                a = assertions.get(one(f(e, "assertion")) or "")
                firm = a and (f(a, "reverified", False) or (f(a, "primary", 0) or 0) >= 2) and a["state"] == "supported"
                rid = f"research/sensitivity-{eid.split('/', 1)[1]}"
                if not firm:
                    want[rid] = {"kind": "sensitivity", "about": [eid], "high": True, "value": 2.0,
                                 "reason": f"the ranking of {qid} turns on {eid} ({flips}): re-verify it",
                                 "opened_by": "ach"}

        # the empty cells that could change the leader
        gaps = drafts = 0
        if leader:
            for eid in rows:
                if cred[eid] <= 0:
                    continue
                for h in (leader, runner):
                    if not h:
                        continue
                    could = h == leader and 2 * cred[eid] >= margin and margin > 0 or margin == 0
                    if (h, eid) in ratings:
                        if could and ratings[(h, eid)][1] < 1:      # only an AI's draft: not research, not settled
                            drafts += 1
                        continue
                    if could:
                        gaps += 1
                        hs, es = h.split("/", 1)[1], eid.split("/", 1)[1]
                        a = assertions.get(one(f(rows[eid], "assertion")) or "")
                        hyp = next(x for x in hyps_all if x["id"] == h)
                        want[f"research/cell-{hs}--{es}"] = {
                            "kind": "cell", "about": [h, eid], "high": True,
                            "brief": {"question": f(q, "words"), "hypothesis": f(hyp, "says"),
                                      "evidence": f(rows[eid], "says"),
                                      "assertion": f(a, "says") if a else None,
                                      "quotes": f(a, "cites") if a else None},
                            "value": round(2 * cred[eid] / (margin + 0.5), 2),
                            "reason": (f"rate {eid} against {h}: " + ("the top two are tied" if margin == 0 else
                                    f"an inconsistency could take the leader past {runner} (margin {margin:g})")),
                            "opened_by": "ach"}

        # the hypotheses, ranked, each with the cells that put it there
        for i, h in enumerate(order, 1):
            mine = [ratings[(h, e)][2] for e in rows if (h, e) in ratings and VALUE.get(ratings[(h, e)][0], 0) < 0
                    and diag(e, hyps, ratings) > 0]
            if h == leader and runner:          # what puts the leader ahead: where the runner-up fails and it does not
                mine = [ratings[(runner, e)][2] for e in rows if (runner, e) in ratings
                        and VALUE.get(ratings[(runner, e)][0], 0) < 0 and diag(e, hyps, ratings) > 0
                        and not ((h, e) in ratings and VALUE.get(ratings[(h, e)][0], 0) < 0)] + mine
            new = {"rank": i, "inconsistency": round(score[h], 2),
                   "consistent": round(sum(max(0, VALUE.get(ratings[(h, e)][0], 0)) * cred[e]
                                           for e in rows if (h, e) in ratings), 2),
                   "judged": judged[h], "empty": empty[h], "behind": round(score[h] - score[leader], 2) if leader else 0,
                   "because": mine[:6],
                   "state": "open" if not any_judged else ("leading" if h == leader else "trailing")}
            cur = next(x for x in hyps_all if x["id"] == h)
            old = {k: (cur["state"] if k == "state" else f(cur, k)) for k in new}
            if old != new:
                say("kb.hypothesis.ranked", h, new)

        # the question: answered while its leader holds
        holds = bool(leader) and margin >= MIN_MARGIN and gaps == 0 and drafts == 0 and not any(critical.values())
        if holds and (q["state"] in ("asked", "researching") or f(q, "leader") != leader):
            say("kb.question.answered", qid, {"answered_by": [leader], "leader": leader, "margin": round(margin, 2)})
        elif not holds and q["state"] != "researching":
            say("kb.question.researching", qid, {"leader": leader, "margin": round(margin, 2)})

    # open what is wanted, close what is not
    for rid, data in sorted(want.items()):
        cur = research.get(rid)
        if not cur or cur["state"] not in OPEN:
            say("kb.research.wanted", rid, data)
        elif f(cur, "value") != data["value"]:
            say("kb.research.revalued", rid, {"value": data["value"], "high": True, "reason": data["reason"]})
    for rid, r in sorted(research.items()):
        if r["state"] != "wanted" or f(r, "kind") not in ("cell", "sensitivity") or rid in want:   # (leased: its run's)
            continue
        about = sorted(ids(f(r, "about")), key=lambda x: not x.startswith("hypothesis/"))   # (hypothesis, evidence)
        if f(r, "kind") == "cell" and len(about) == 2 and tuple(about) in ratings:
            say("kb.research.done", rid, {"reason": f"rated {ratings[tuple(about)][0]} ({ratings[tuple(about)][2]})"})
        elif f(r, "kind") == "sensitivity":
            say("kb.research.done", rid, {"reason": "re-verified, or the ranking no longer turns on it"})
        else:
            say("kb.research.dropped", rid, {"reason": "it can no longer change which hypothesis leads"})


if __name__ == "__main__":
    main()
