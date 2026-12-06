"""Ergostat's sensor over the simulator's workspace (or, later, over his real comment ledger): prints one event per
change, references and hashes only, never document or comment text.

  python3 -I collect.py --workspace W [--every 5] [--once]

Events: mail.received (a mail that is not a comment: the PMO's, by hash), comment.received, comment.answered / comment.declined / comment.escalated (from out/responses.csv),
comment.applied (the cited section's text changed since the comment arrived: the weak check; the fact register's
verifier is the strong one), package.submitted, comment.closed / comment.reopened (from the reviewer's next matrix),
section.revised (a section's hash changed).
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from docmodel import anchors  # noqa: E402
from sensors import DOCS, collect_comments, sha  # noqa: E402


def section_hashes(folder):
    out = {}
    for k, v in DOCS.items():
        p = os.path.join(folder, v)
        if os.path.exists(p):
            for a, x in anchors(p)["anchors"].items():
                out[f"{k}#{a}"] = sha(x["text"])
    return out


def scan(W, seen, emit):
    hashes = section_hashes(os.path.join(W, "package"))
    for s, h in hashes.items():
        if seen["sections"].get(s) != h:
            if s in seen["sections"]:
                emit("section.revised", f"section/{s}", {"hash": h, "before": seen["sections"][s]})
            else:
                emit("section.seen", f"section/{s}", {"hash": h, "doc": s.split("#")[0]})
            seen["sections"][s] = h
    for c in collect_comments(W):
        cid = c["id"]
        if cid not in seen["comments"]:
            sec = f"{c['doc']}#{c['anchor']}" if c["anchor"] and not c["anchor"].endswith("/") else ""
            emit("comment.received", f"comment/{cid}", {"reviewer": c["persona"], "doc": c["doc"], "section": sec,
                                                        "located_by": c["how"], "text_sha256": sha(c["text"]),
                                                        "on": [f"section/{sec}"] if sec else []})
            seen["comments"][cid] = {"section": sec, "hash_at_receipt": hashes.get(sec, "")}
        st = c.get("status")
        if st and seen["status"].get(cid) != st and c["source"].endswith("R2.xlsx"):
            emit("comment.closed" if st == "Closed" else "comment.reopened", f"comment/{cid}", {"by": c["persona"]})
            seen["status"][cid] = st
    p = os.path.join(W, "out", "responses.csv")
    if os.path.exists(p):
        for r in csv.DictReader(open(p, newline="")):
            cid, disp = r["comment_id"], r["disposition"]
            key = sha(json.dumps(r, sort_keys=True))
            if seen["responses"].get(cid) == key:
                continue
            seen["responses"][cid] = key
            ev = {"accept": "comment.answered", "partial": "comment.answered", "duplicate": "comment.answered",
                  "decline": "comment.declined", "escalate": "comment.escalated"}.get(disp, "comment.answered")
            emit(ev, f"comment/{cid}", {"disposition": disp, "cites": r.get("cites", ""), "applied_in": r.get("applied_in", ""),
                                        "duplicate_of": [f"comment/{r['duplicate_of']}"] if r.get("duplicate_of") else []})
            if disp in ("accept", "partial", "duplicate") and r.get("applied_in"):
                secs = [x.strip().replace(" ", "#", 1) for x in r["applied_in"].split(";") if x.strip()]
                if secs and all(hashes.get(s) and hashes.get(s) != seen["comments"].get(cid, {}).get("hash_at_receipt") for s in secs):
                    emit("comment.applied", f"comment/{cid}", {"sections": [f"section/{s}" for s in secs]})
    mp = os.path.join(W, "inbox", "mail.jsonl")
    if os.path.exists(mp):
        mails = seen.setdefault("mails", [])
        for n, line in enumerate(open(mp)):
            m = json.loads(line)
            if n < len(mails) or m.get("comment_id"):
                if n >= len(mails):
                    mails.append(n)
                continue
            mails.append(n)
            emit("mail.received", f"mail/{n + 1}", {"text_sha256": sha(m.get("subject", "") + "\n" + m.get("body", ""))})
    for d in sorted(glob.glob(os.path.join(W, "submissions", "r*"))):
        rev = os.path.basename(d)
        if rev not in seen["subs"]:
            emit("package.submitted", f"submission/{rev}", {"rev": rev})
            seen["subs"].append(rev)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", default=os.environ.get("SIM_WORKSPACE", "workspace"))
    ap.add_argument("--every", type=float, default=5)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--state", default=".state/collect.json")
    a = ap.parse_args()
    seen = json.load(open(a.state)) if os.path.exists(a.state) else {"sections": {}, "comments": {}, "status": {}, "responses": {}, "subs": []}

    def emit(event, item, data):
        print(json.dumps({"event": event, "item": item, "data": data}), flush=True)

    while True:
        scan(a.workspace, seen, emit)
        os.makedirs(os.path.dirname(a.state) or ".", exist_ok=True)
        json.dump(seen, open(a.state, "w"))
        if a.once:
            return
        time.sleep(a.every)


if __name__ == "__main__":
    main()
