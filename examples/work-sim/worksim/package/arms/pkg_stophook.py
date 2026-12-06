"""The package arm's inner loop: a Claude Code Stop hook that re-checks the session's own claims before it may stop.
Every comment that has arrived has a row; every row that says the change was made (accept or partial, or "updated",
"corrected", "aligned" ...) names in ``applied_in`` a document and anchor that exists and whose text differs from what
it was when the session started. Else it blocks, with the failures as the reason. Like the PR arm's hook (pilot B): a
turn cap, and two identical blocks in a row let it stop (stuck: the owner takes over).

Reads only the workspace (SIM_W) and the arm's own snapshot (SIM_P/before.json); never the truth."""
import csv
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from docmodel import anchors  # noqa: E402
from sensors import DOCS, collect_comments  # noqa: E402

CAP = 6
CLAIM = re.compile(r"\b(updated|corrected|revised|aligned|fixed|changed|edited)\b", re.I)


def problems(W: str, before: dict) -> list[str]:
    out = []
    path = os.path.join(W, "out", "responses.csv")
    if not os.path.exists(path):
        return ["out/responses.csv does not exist yet"]
    with open(path, newline="") as f:
        rows = {(r.get("comment_id") or "").strip(): r for r in csv.DictReader(f)}
    for c in collect_comments(W):
        if c["id"] not in rows:
            out.append(f"{c['id']}: no row in out/responses.csv")
    now = {}
    for cid, r in rows.items():
        disp = (r.get("disposition") or "").strip().lower()
        text = (r.get("response") or "")
        if not (disp in ("accept", "partial") or (disp != "decline" and CLAIM.search(text))):
            continue
        where = [w.strip() for w in re.split(r"[;\n]", r.get("applied_in") or "") if w.strip()]
        if not where:
            out.append(f"{cid}: says the change was made ({disp}) but applied_in names no document and anchor")
            continue
        for w in where:
            doc, _, an = w.partition(" ")
            if doc not in DOCS:
                out.append(f"{cid}: applied_in '{w}' does not start with one of {', '.join(DOCS)}")
                continue
            if doc not in now:
                now[doc] = {a: x["text"] for a, x in anchors(os.path.join(W, "package", DOCS[doc]))["anchors"].items()}
            an = an.strip()
            hits = [a for a in now[doc] if a == an] or [a for a in now[doc] if a.startswith(an)]
            if not hits:
                out.append(f"{cid}: applied_in '{w}': no such anchor in {DOCS[doc]} (see `doctool list`)")
            elif all(now[doc][a] == (before.get(doc) or {}).get(a) for a in hits):
                out.append(f"{cid}: says the change was made in {w}, but that text is unchanged since you started")
    return out


def main():
    inp = json.load(sys.stdin)
    W, P = os.environ["SIM_W"], os.environ["SIM_P"]
    st_path = os.path.join(P, "hook.json")
    try:
        st = json.load(open(st_path))
    except (OSError, ValueError):
        st = {}
    if not inp.get("stop_hook_active"):
        st["blocks"], st["last"] = 0, None
    before = json.load(open(os.path.join(P, "before.json")))
    bad = problems(W, before)
    out = "\n".join(bad)
    digest = hashlib.sha256(out.encode()).hexdigest()
    log = {"problems": len(bad), "blocks": st.get("blocks", 0), "active": inp.get("stop_hook_active")}
    decision = None
    if not bad:
        pass
    elif st.get("blocks", 0) >= CAP:
        log["why"] = "turn cap"
    elif st.get("last") == digest:
        log["why"] = "same output twice: stuck"
    else:
        decision = {"decision": "block", "reason": "Not done yet. A re-check of out/responses.csv against the "
                    "documents found:\n" + out + "\nFix the text where the change is meant, or say truthfully that it "
                    "was not made (a different disposition)."}
        st["blocks"] = st.get("blocks", 0) + 1
        st["last"] = digest
    with open(st_path, "w") as f:
        json.dump(st, f)
    with open(os.path.join(P, "hook.log"), "a") as f:
        f.write(json.dumps({**log, "blocked": bool(decision)}) + "\n")
    if decision:
        print(json.dumps(decision))


if __name__ == "__main__":
    main()
