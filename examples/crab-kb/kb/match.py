"""The matcher: a question is matched to the live notes and assertions by BM25. At or over the threshold (the goal
matching-honest's setting, raised when the owner marks matches wrong) it is answered by the best few (each within 70%
of the best); under it, research is opened for it. With --again it matches every question waiting for research once
more (new notes came), and closes the research of those it answers. An answer the owner rejected is never offered
again for that question."""

from __future__ import annotations

import argparse

from kbase import BM25, f, given, ids, items, say

LIVE_NOTES = {"draft", "leased", "linked"}
CHECKED = {"supported", "secondary-only", "stale"}     # never one the citation check has not passed (or has broken)


def corpus() -> BM25:
    docs = {}
    for n in items("note"):
        if n["state"] in LIVE_NOTES:
            docs[n["id"]] = f"{f(n, 'title', '')} {f(n, 'title', '')} {f(n, 'body', '')}"
    for a in items("assertion"):
        if a["state"] in CHECKED:
            docs[a["id"]] = f(a, "says", "")
    return BM25(docs)


def match(q: dict, bm: BM25, threshold: float, again: bool, research: dict) -> None:
    qid, slug = q["id"], q["id"].split("/", 1)[1]
    ranked = bm.rank(f(q, "words", ""), skip=set(ids(f(q, "rejected"))))
    best = round(ranked[0][1], 2) if ranked else 0.0
    rid = f"research/question-{slug}"
    if best >= threshold:
        answers = [d for d, s in ranked[:3] if s >= 0.7 * ranked[0][1]]
        say("kb.question.answered", qid, {"answered_by": answers, "best_score": best, "threshold": threshold})
        if research.get(rid, {}).get("state") == "wanted":
            say("kb.research.done", rid, {"reason": f"answered by {', '.join(answers)} (BM25 {best})"})
    elif not again:
        say("kb.question.researching", qid, {"best_score": best, "threshold": threshold})
        if research.get(rid, {}).get("state") not in ("wanted", "leased"):
            say("kb.research.wanted", rid, {"kind": "question", "about": [qid], "value": 1, "high": False,
                                            "reason": f"no note or assertion matches at {threshold} (best {best})",
                                            "opened_by": "matcher"})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, required=True)
    ap.add_argument("--again", action="store_true")
    args = ap.parse_args()
    inp = given()
    bm = corpus()
    research = {r["id"]: r for r in items("research")}
    if args.again:
        for q in items("question"):
            if q["state"] == "researching" and not f(q, "ach", False):
                match(q, bm, args.threshold, True, research)
    else:
        match(inp["item"], bm, args.threshold, False, research)


if __name__ == "__main__":
    main()
