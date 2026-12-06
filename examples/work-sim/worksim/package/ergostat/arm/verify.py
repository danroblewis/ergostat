"""The ergostat arm's verifier (a rule, no AI): after each run of the drafter, every row of out/responses.csv is held
against the documents and against itself, and what does not hold is reopened with why.

- every comment that has arrived has a row;
- a row that says the change was made (accept or partial, or "updated", "corrected", "aligned" ...) names in
  applied_in a document and anchor that exists and whose text changed since the drafter started (the package as it
  was: BEFORE);
- a row that says the change was made does not also say that work remains ("still needs", "not yet", "cannot be done
  from here", "pending" ...): a claim its own words take back is a false "applied" waiting to happen; if a person must
  act, it is the owner's decision (escalate), else the change is to be made;
- one question, one decision (the escalation policy, M3b): an escalated row on a question another escalated row already
  put to the owner (the same POA&M item, the same anchor, the same control part) is reopened, to be marked
  ``duplicate`` of the first.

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
                       f"remains (\"{m.group(0)}\"): if what remains is an action outside the documents, a commitment on "
                       "another team's behalf or a fact nothing in the package or the decisions states, escalate it "
                       "(once for the question) and name the decision; else make the change")
    return out


POAM = re.compile(r"\bV-\d{3}\b")
PART = re.compile(r"\b([A-Z]{2}-\d+(?:\(\d+\))?)[ /]+Part ([a-z])\b")


def question(r: dict):
    """What an escalated row puts to the owner, read off the row alone: the POA&M item, else the control part it names,
    else the anchor it names; None when the row names none of them."""
    applied, text = r.get("applied_in") or "", r.get("response") or ""
    ids = set(POAM.findall(applied)) or set(POAM.findall(text))
    if len(ids) == 1:
        return ("poam", ids.pop())
    m = PART.search(applied) or PART.search(text)
    if m:
        return ("part", m.group(1), m.group(2))
    anchor = applied.split("(")[0].split(";")[0].strip()
    return ("anchor", anchor.split("/")[0] if anchor.upper().startswith("POAM") else anchor) if anchor else None


def duplicate_escalations(W: str) -> list[str]:
    """Escalated rows asking the owner a question an earlier escalated row already asks (one question, two decisions)."""
    path = os.path.join(W, "out", "responses.csv")
    if not os.path.exists(path):
        return []
    first, out = {}, []
    for r in csv.DictReader(open(path, newline="")):
        if (r.get("disposition") or "").strip().lower() != "escalate":
            continue
        q, cid = question(r), (r.get("comment_id") or "").strip()
        if q is None:
            continue
        if q in first:
            out.append(f"{cid}: asks the owner the same question as {first[q]} (escalated): one question is one "
                       f"decision; mark this row duplicate, duplicate_of {first[q]}")
        else:
            first[q] = cid
    return out


def drafter_running(home: str) -> bool:
    """Whether a drafter run is under way, from the arm's own record (its ERGOSTAT_HOME): a run started and not ended."""
    started, ended = [], set()
    for root, _d, files in os.walk(home):
        if os.sep + "events" not in root + os.sep:
            continue
        for fn in files:
            if fn.endswith(".jsonl"):
                for x in open(os.path.join(root, fn)):
                    if '"drafter"' not in x or '"agent.' not in x:
                        continue
                    e = json.loads(x)
                    if e.get("item") != "drafter":
                        continue
                    if e["type"] == "agent.started":
                        started.append(e["id"])
                    elif e["type"] in ("agent.ran", "agent.failed"):
                        ended.add(e.get("causedby"))
    return any(s not in ended for s in started)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--before", required=True)
    ap.add_argument("--running", required=True, help="a file that exists while a drafter session runs")
    ap.add_argument("--home", default=None, help="the arm's ERGOSTAT_HOME: a drafter run started and not ended")
    a = ap.parse_args()
    W = a.workspace
    resp = os.path.join(W, "out", "responses.csv")
    if os.path.exists(a.running) or not os.path.exists(resp) or (a.home and drafter_running(a.home)):
        return                                   # (the drafter at work, or nothing drafted yet: nothing to re-check)
    import hashlib
    h = hashlib.sha256()
    for p in [resp] + sorted(os.path.join(W, "package", f) for f in os.listdir(os.path.join(W, "package"))):
        h.update(open(p, "rb").read())
    d = os.path.join(W, ".verify")
    os.makedirs(d, exist_ok=True)
    st_path = os.path.join(d, "state.json")
    st = json.load(open(st_path)) if os.path.exists(st_path) else {"rounds": 0}
    if st.get("seen") == h.hexdigest() or os.path.exists(os.path.join(d, "done")):
        return                                   # (nothing changed since it last looked)
    st["seen"] = h.hexdigest()
    # (an escalation says the change is not made: never held to applied_in, whatever its words)
    esc = {(r.get("comment_id") or "").strip() for r in csv.DictReader(open(resp, newline=""))
           if (r.get("disposition") or "").strip().lower() == "escalate"}
    bad = ([b for b in problems(W, json.load(open(a.before))) if b.partition(": ")[0] not in esc] + contradictions(W)
           + duplicate_escalations(W))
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
