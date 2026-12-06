"""The ergostat arm's verifier (a rule, no AI): after each run of the drafter, every row of out/responses.csv is held
against the documents and against itself, and what does not hold is reopened with why.

- every comment that has arrived has a row;
- a row that says the change was made (accept or partial, or "updated", "corrected", "aligned" ...) names in
  applied_in a document and anchor that exists and whose text changed since the drafter started (the package as it
  was: BEFORE);
- a row that says the change was made does not also say that work remains ("still needs", "not yet", "cannot be done
  from here", "pending" ...): a claim its own words take back is a false "applied" waiting to happen; if a person must
  act, it is the owner's decision (escalate), else the change is to be made.

At most two rounds of reopening (``.verify/state.json``), then it gives up and says so (the owner's to look at).
Prints event lines (comment.reopened, verify.passed, verify.gave_up) and writes ``.verify/reopened.json`` for the
drafter and ``.verify/done`` for the harness. Reads the workspace only, never the truth."""
import argparse
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [PKG, os.path.join(PKG, "arms")]
from pkg_stophook import CLAIM, problems  # noqa: E402

ROUNDS = 2
REMAINS = re.compile(r"\b(still (?:needs?|has to|have to|must|requires?)|not yet|cannot be (?:done|made|run|fixed)|"
                     r"can't be (?:done|made|run)|has not been|have not been|pending|awaiting|will need to|"
                     r"needs? to be (?:run|done|scheduled|filed|approved))\b", re.I)


def contradictions(W: str) -> list[str]:
    path = os.path.join(W, "out", "responses.csv")
    if not os.path.exists(path):
        return []
    out = []
    for r in csv.DictReader(open(path, newline="")):
        disp, text = (r.get("disposition") or "").strip().lower(), r.get("response") or ""
        claims = disp in ("accept", "partial") or (disp not in ("decline", "escalate") and CLAIM.search(text))
        m = REMAINS.search(text)
        if claims and m:
            out.append(f"{r.get('comment_id', '').strip()}: says the change was made ({disp}) but also that work "
                       f"remains (\"{m.group(0)}\"): if a person must act, escalate it and name the decision; else make "
                       "the change")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--before", required=True)
    a = ap.parse_args()
    try:
        inp = json.load(sys.stdin)
    except ValueError:
        inp = {}
    ev = inp.get("event") or {}
    if ev and ev.get("item") not in ("drafter", None):
        return                                   # (another block's run: not the drafter's work to re-check)
    W = a.workspace
    d = os.path.join(W, ".verify")
    os.makedirs(d, exist_ok=True)
    st_path = os.path.join(d, "state.json")
    st = json.load(open(st_path)) if os.path.exists(st_path) else {"rounds": 0}
    bad = problems(W, json.load(open(a.before))) + contradictions(W)
    by: dict = {}
    for b in bad:
        cid, _, why = b.partition(": ")
        if cid and " " not in cid:
            by.setdefault(cid, []).append(why)
    if not bad:
        print(json.dumps({"event": "verify.passed", "item": "verify/rows", "data": {"rounds": st["rounds"]}}))
        open(os.path.join(d, "done"), "w").write("passed\n")
    elif st["rounds"] >= ROUNDS:
        print(json.dumps({"event": "verify.gave_up", "item": "verify/rows",
                          "data": {"rounds": st["rounds"], "left": len(bad)}}))
        open(os.path.join(d, "done"), "w").write("gave up: " + "; ".join(bad)[:2000] + "\n")
    else:
        st["rounds"] += 1
        json.dump([{"comment_id": c, "why": w} for c, w in by.items()] or [{"comment_id": None, "why": bad}],
                  open(os.path.join(d, "reopened.json"), "w"), indent=1)
        for c, w in by.items():
            print(json.dumps({"event": "comment.reopened", "item": f"comment/{c}",
                              "data": {"by": "verifier", "round": st["rounds"], "why": w[0][:180]}}))
        if not by:                                # (a problem with no comment to reopen: the file itself)
            print(json.dumps({"event": "comment.reopened", "item": "comment/responses",
                              "data": {"by": "verifier", "round": st["rounds"], "why": bad[0][:180]}}))
    json.dump(st, open(st_path, "w"))


if __name__ == "__main__":
    main()
