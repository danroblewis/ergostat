"""The page review: an automated check of every page the constraint model solves (z3page.solve puts its findings in
the result as ``review``; scripts/page_review.py prints them for a running page; tests hold them). It never changes the
page: each finding names what is wrong and where it comes from, so a fact or a rule is fixed, never a threshold
nudged to make a panel appear (the owner, 2026-12-06).

The checks:
- **a. most important not first**: a takeaway at or above ``imp_first`` (a stuck goal, a fault, a failing block)
  that the first screen does not convey, with why (no legible rendering conveys it; or the rules that kept its
  panels off);
- **b. internal on the page**: ergostat's own projection drawn on a system's page;
- **c. no data**: a panel drawn whose answer is empty;
- **d. header contradiction**: what the page's header counts (stuck goals, faults: ``header`` given by the caller)
  that no panel conveys (as a: the header says it, the page does not);
- **e. a hard rule against the important**: a panel rule (legible, dense, conveys something, relevant) that excludes
  every rendering of a candidate holding a takeaway at or above ``imp_first``: a modelling question for the owner
  (should that rule outrank that takeaway?), surfaced, never silently applied;
- **f. impossible facts**: a non-empty answer whose every rendering has 0 % data-ink, or whose words are under 3 px
  at every span (a size fact that is wrong, or a rendering missing: a wrapped or a part-by-part form);
- g (explain and eye-path anomalies) is the page's own (lib/layout/trace.ts); not checked here.

Pure, standard library."""

from __future__ import annotations

import re

WORDS_PX = re.compile(r"words ([0-9.]+) px")


def review(inst: dict, result: dict, settings: dict, header: dict | None = None) -> list[dict]:
    th = settings["thresholds"]
    out: list[dict] = []
    first = set(result.get("conveyed_first") or [])
    placed = result.get("placed") or {}
    by_id = {c["id"]: c for c in inst["candidates"]}
    holders: dict = {}
    for c in inst["candidates"]:
        for t in c["takeaways"]:
            holders.setdefault(t.get("key") or t["id"], {"t": t, "cands": []})["cands"].append(c)
    why_of = {c["panel"]: c for c in result.get("conflicts") or []}

    # a. the most important takeaways, on the first screen
    for k, x in holders.items():
        t = x["t"]
        if t["imp"] < th["imp_first"] or k in first:
            continue
        groups = sorted({c["group"] for c in x["cands"]})
        reasons = []
        for g in groups:
            w = why_of.get(g)
            if w:
                reasons.append(f"{g}: {', '.join(c['id'] for c in w['constraints']) or w['what']}")
        conv = any(t["id"] in o["conveys"] for c in x["cands"] for o in c["options"])
        out.append({"check": "a", "severity": "high", "takeaway": k, "says": t["says"], "imp": t["imp"],
                    "finding": f"the first screen does not convey \"{t['says']}\" (importance {t['imp']:g})",
                    "because": ("no rendering of its panels conveys it at any size (a rendering is missing)" if not conv
                                else "; ".join(reasons) or "the rules chose other panels"),
                    "panels": groups})
    # b. ergostat's own projections on a system's page
    for g, q in placed.items():
        c = by_id.get(q["candidate"]) or {}
        if c.get("internal"):
            out.append({"check": "b", "severity": "medium", "panel": g,
                        "finding": f"{g} is ergostat's own projection, drawn on the system's page"})
    # c. a panel drawn with no data
    for g, q in placed.items():
        c = by_id.get(q["candidate"]) or {}
        if c.get("empty") or q.get("form") == "empty":
            out.append({"check": "c", "severity": "medium", "panel": g, "finding": f"{g} is drawn with nothing in it"})
    # d. the header says what no panel conveys
    drawn_first = [q for q in placed.values() if q.get("top")]
    for what, names in (header or {}).items():
        for name in (names if isinstance(names, list) else [what] * int(names or 0))[:20]:
            # (read from what the first screen's panels draw: the parts their conveyed takeaways are about, or the
            # name in what they say; never from a takeaway's key alone)
            if not any(any(a.split(".", 1)[-1] == name for a in q.get("about") or [])
                       or any(name in w for w in q.get("conveys") or []) for q in drawn_first):
                out.append({"check": "d", "severity": "high", "takeaway": f"{what}:{name}",
                            "finding": f"the header counts {name} {what}; no panel on the first screen conveys it"})
    # e. a hard panel rule excludes a candidate holding an important takeaway
    for c in inst["candidates"]:
        top = max((t["imp"] for t in c["takeaways"]), default=0)
        if top < th["imp_first"] or c["group"] in placed:
            continue
        w = why_of.get(c["group"])
        rules = [x["id"] for x in (w or {}).get("constraints", []) if x.get("kind") == "hard"]
        if w and rules and w.get("what") == "on the page":
            out.append({"check": "e", "severity": "high", "panel": c["group"], "imp": top,
                        "finding": f"{c['group']} holds a takeaway of importance {top:g} and the hard rule(s) "
                                   f"{', '.join(rules)} exclude it: should those rules outrank it? (the owner's call)"})
    # f. impossible facts
    for c in inst["candidates"]:
        if c.get("empty") or not c["options"]:
            continue
        if all(o["data_ink"] == 0 for o in c["options"]):
            out.append({"check": "f", "severity": "medium", "panel": c["id"],
                        "finding": f"{c['id']}: 0 % data-ink in every rendering, for an answer with data (a size or "
                                   "ink fact is wrong)"})
        px = [float(m.group(1)) for o in c["options"] for m in [WORDS_PX.search(o.get("why") or "")] if m]
        if px and len(px) == len(c["options"]) and max(px) < 3:
            out.append({"check": "f", "severity": "medium", "panel": c["id"],
                        "finding": f"{c['id']}: its words at most {max(px):g} px at every span: no legible form (a "
                                   "wrapped or part-by-part rendering is missing)"})
    seen, uniq = set(), []
    for f in out:
        key = (f["check"], f.get("panel"), f.get("takeaway"))
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    return uniq
