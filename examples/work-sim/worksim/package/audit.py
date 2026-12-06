"""The plant audit: a program that checks the package against the FedRAMP Assignment text before a plant is frozen,
so that writing a plant by hand cannot plant defects nobody listed (the seed write-up: the first plant had AC-2(h) "one
business day" against the real 24 h assignment, caught only by eye).

Two checks:

1. **Parameters against the assignment.** For each control, the numbers in its ``[FedRAMP Assignment: ...]`` brackets
   (read from the real template's statement, or the fixture's copy of those brackets); every SSP parameter cell of
   that control may state only those numbers. A cell the answer key lists as a planted defect is expected to fail;
   ``ALLOWED`` holds the cells whose numbers are not a frequency or a period (a section number).
2. **Every fact agrees with its decision** at every location, except where the answer key plants a defect.

``audit(world)`` returns the findings not explained by the answer key; the honest tiers refuse to build with any.
"""
from __future__ import annotations

import re

ALLOWED = {"AC-2/Parameter AC-2(f)": "a section number, not a period",
           "AU-11/Parameter AU-11": "the assignment names M-21-31, whose 12 + 18 months the fact register checks (check 2)"}
ASSIGN = re.compile(r"\[FedRAMP Assignment: ([^\]]*)\]?")


def numbers(text: str) -> set[int]:
    from simctl import nums
    return {n[0] for n in nums(text)}


def assignments(appa: dict) -> dict[str, list[str]]:
    out = {}
    for ctl, a in appa.items():
        out[ctl] = a.get("assignments") or [m for s in a["statement"] for m in ASSIGN.findall(s)]
    return out


def audit(world: dict) -> list[str]:
    from simctl import fact_ok
    pl, truth = world["plant"], world["truth"]
    planted = {f"{doc}#{an}" for d in truth["defects"] for doc, an in (d.get("where") or [])}
    planted |= {f"SSP#{x}" for d in truth["defects"] for x in d.get("planted_at", [])}
    out = []
    for ctl, asg in assignments(pl["appa"]).items():
        allowed = set().union(*(numbers(x) for x in asg)) if asg else set()
        if not allowed:
            continue
        for p in pl["appa"][ctl]["params"]:
            key = f"{ctl}/{p}"
            v = pl["ssp"].get(key, "")
            extra = numbers(v) - allowed
            if extra and key not in ALLOWED and f"SSP#{key}" not in planted:
                out.append(f"{key}: states {sorted(extra)}; the FedRAMP assignment says {asg}")
    docs = {"SSP": pl["ssp"], "POL": {f"§{n}": t for n, _, t in pl["policy"]}}
    for fact, locs in truth["locations"].items():
        canon = truth["facts"][fact]["value"]
        for doc, an, kw in locs:
            if doc not in docs or f"{doc}#{an}" in planted:
                continue
            if not fact_ok(fact, docs[doc].get(an, ""), kw, canon):
                out.append(f"{doc} {an}: {fact} is not {canon} and no defect is planted there")
    return out
