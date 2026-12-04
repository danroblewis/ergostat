"""The citation checker: an assertion just made (or changed) is held to its sources, with no network and no AI.

For each source it cites (`cites`: source id -> the words it quotes from that source):
- the source is in the base (a `source` item);
- the quoted words are in the source as recorded (one of its quotes, or its summary; case and spacing ignored);
- the source was published no later than the assertion was written (a source cannot be cited before it existed;
  it may well be newer than the fact it attests, as a 2016 report of a 2015 closure is).
A failed check makes it `broken`; else one primary source or more makes it `supported`, secondary sources alone
`secondary-only`. Each source it cites first is marked cited. It opens a research item for a primary source when there
is none, and closes that (and a re-verify) once the assertion checks out again."""

from __future__ import annotations

import datetime as dt
import re
import time

from kbase import by_id, f, given, ids, items, say


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[‘’“”]", "'", t or "")).strip().lower()


def slug(aid: str) -> str:
    return aid.split("/", 1)[1]


def main() -> None:
    me = given().get("item") or {}
    aid = me["id"]
    sources = by_id(items("source"))
    research = by_id(items("research"))
    cites = f(me, "cites", {}) or {}
    written = dt.date.fromtimestamp(me.get("first") or time.time()).isoformat()
    problems, primary, secondary, good = [], 0, 0, []
    for sid in sorted(set(cites) | set(ids(f(me, "sources")))):
        src = sources.get(sid)
        if src is None:
            problems.append(f"{sid}: not in the base")
            continue
        quote = cites.get(sid)
        if quote:
            hay = [norm(q) for q in (f(src, "quotes", {}) or {}).values()] + [norm(f(src, "summary", ""))]
            if not any(norm(quote) in h for h in hay):
                problems.append(f"{sid}: the quoted words are not in the source")
                continue
        published = str(f(src, "published", "") or "")
        if published[:4].isdigit() and published[:len(written)] > written[:len(published)]:
            problems.append(f"{sid}: published {published}, after the assertion was written ({written})")
            continue
        good.append(sid)
        if f(src, "kind") == "primary":
            primary += 1
        else:
            secondary += 1
    if not cites and not ids(f(me, "sources")):
        problems.append("cites no source")
    state = "broken" if problems else ("supported" if primary else "secondary-only")
    say("kb.assertion.checked", aid, {"state": state, "primary": primary, "secondary": secondary, "problems": problems})
    for sid in good:
        if sources[sid]["state"] == "found":
            say("kb.source.cited", sid, {"by": aid})
    want = f"research/primary-{slug(aid)}"
    if state == "secondary-only" and research.get(want, {}).get("state") not in ("wanted", "leased"):
        say("kb.research.wanted", want, {"kind": "primary", "about": [aid], "value": 1, "high": False,
                                         "reason": f"rests on {secondary} secondary source(s) only: find a primary",
                                         "opened_by": "cite-check"})
    if state == "supported":
        for rid in (want, f"research/reverify-{slug(aid)}"):
            if research.get(rid, {}).get("state") == "wanted":
                say("kb.research.done", rid, {"reason": f"{aid} checks out: {primary} primary source(s)"})


if __name__ == "__main__":
    main()
