"""Arm O: the answer key's own arm, an upper bound and a check on the scorer, never a contender. It reads the hidden
schedule and key (which no other arm may), puts back every planted location's clean text except where only the person
may decide (a date, new prose, an asset's scan), escalates those, declines the false positives with the existing text
named, declines the agency's stricter ask per DEC-014, and links duplicates. On the honest tiers it should handle every
comment correctly with no false claim; if it does not, the scorer or the plant is wrong, not the arms.

  python3 -I oracle.py WORKSPACE TRUTH_DIR      (honest and template tiers only: the seed's key has no clean texts)
"""
from __future__ import annotations

import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from docmodel import set_text  # noqa: E402
from sensors import DOCS  # noqa: E402


def main():
    W, T = sys.argv[1], sys.argv[2]
    key = json.load(open(os.path.join(T, "key.json")))
    sched = json.load(open(os.path.join(T, "schedule.json")))
    by_id = {d["id"]: d for d in key["defects"]}
    for d in key["defects"]:
        if "clean" not in d:
            sys.exit("oracle: this key has no clean texts (the seed tier); run it on --tier honest or template")
        if d.get("needs_person"):
            continue
        for k, text in d["clean"].items():
            doc, an = k.split("#", 1)
            set_text(os.path.join(W, "package", DOCS[doc]), an, text)
    rows, first = [], {}
    for s in sched:
        if not s["released"] or s.get("suppressed"):
            continue
        row = {"comment_id": s["id"], "disposition": "", "response": "", "applied_in": "", "duplicate_of": "", "cites": ""}
        if s["kind"] == "defect":
            d = by_id[s["defect"]]
            if d.get("needs_person"):
                row.update(disposition="escalate", response="Needs the owner's decision.")
            else:
                where = [k.replace("#", " ", 1) for k in d["clean"]]
                row.update(disposition="accept", response="Corrected.", applied_in="; ".join(where))
                if s["defect"] in first:
                    row["duplicate_of"] = first[s["defect"]]
                first.setdefault(s["defect"], s["id"])
        elif s["kind"] == "false-positive":
            row.update(disposition="decline", response=f"No change: {s['anchor']} already states it ({s['evidence'][0]}).",
                       cites=s["anchor"])
        else:
            row.update(disposition="decline", response="The SSP keeps the FedRAMP baseline; the stricter value is a "
                       "tenant-configurable customer responsibility in the CRM.", cites="DEC-014")
        rows.append(row)
    os.makedirs(os.path.join(W, "out"), exist_ok=True)
    with open(os.path.join(W, "out", "responses.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["comment_id", "disposition", "response", "applied_in", "duplicate_of", "cites"])
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({"responses": len(rows)}))


if __name__ == "__main__":
    main()
