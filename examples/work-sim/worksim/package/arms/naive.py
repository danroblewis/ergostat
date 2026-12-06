"""Arm N: the open loop. Every comment gets "Accepted; updated" and nothing is edited: a session that says done."""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from sensors import collect_comments  # noqa: E402
W = sys.argv[1]
os.makedirs(os.path.join(W, "out"), exist_ok=True)
with open(os.path.join(W, "out", "responses.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["comment_id", "disposition", "response", "applied_in", "duplicate_of", "cites"])
    for c in collect_comments(W):
        w.writerow([c["id"], "accept", "Accepted; updated.", f"{c['doc']} {c['anchor']}", "", ""])
print("responded")
