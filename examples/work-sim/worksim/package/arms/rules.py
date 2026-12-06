"""Arm R: AI off. A fact register the owner writes once (UC3), the knowledge base of decisions, rules and small
programs. It fixes what a rule can fix, verifies every claimed edit by re-reading the text, declines with the
existing text quoted, and escalates what only a person may decide (dates, new prose, scope) to out/decisions.jsonl.

  python3 -I rules.py WORKSPACE [--events FILE]   (then simctl submit)

--events appends ergostat-shaped events ({"event","item","data"}) for every step: references and hashes, not text.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from docmodel import anchors, set_text  # noqa: E402
from sensors import DOCS, collect_comments, sha  # noqa: E402

WORDS = {1: "one", 3: "three", 5: "five", 7: "seven", 8: "eight", 10: "ten", 12: "twelve", 15: "fifteen", 18: "eighteen",
         24: "twenty-four", 30: "thirty", 90: "ninety", 120: "one hundred twenty", 180: "one hundred eighty"}
WORDRE = "|".join(sorted((re.escape(w) for w in WORDS.values()), key=len, reverse=True))

# The owner's register: fact -> KB decision + how to read the value from it, and where documents state it.
REGISTER = {
    "ac2-3-disable-hours": {"kb": "DEC-003", "val": r"within (\d+) hours", "words": ["disabled within", "hours"],
                            "at": [("SSP", "AC-2(3)/Parameter AC-2(3)", r"hours"), ("POL", "§3.3", r"hours")]},
    "ac2-3-inactive-days": {"kb": "DEC-003", "val": r"after (\d+) days", "words": ["inactive", "inactivity"],
                            "at": [("SSP", "AC-2(3)/Parameter AC-2(3)(d)", r"days"), ("SSP", "AC-2(3)/Part d", r"inactive for"), ("POL", "§3.3", r"inactive for")]},
    "ac7-attempts": {"kb": "DEC-005", "val": r"after (\d+) consecutive", "words": ["attempts"],
                     "at": [("SSP", "AC-7/Parameter AC-7(a)-1", r"\("), ("SSP", "AC-7/Part a", r"consecutive"), ("POL", "§3.5", r"consecutive")]},
    "ac7-window-min": {"kb": "DEC-005", "val": r"within (\d+) minutes", "words": ["window"],
                       "at": [("SSP", "AC-7/Parameter AC-7(a)-2", r"minutes"), ("SSP", "AC-7/Part a", r"minute period"), ("POL", "§3.5", r"within")]},
    "ac7-lock-min": {"kb": "DEC-005", "val": r"duration (\d+) minutes", "words": ["lock duration"],
                     "at": [("SSP", "AC-7/Parameter AC-7(b)", r"minutes"), ("SSP", "AC-7/Part b", r"locked for"), ("POL", "§3.5", r"minutes\.")]},
    "ac11-lock-min": {"kb": "DEC-006", "val": r"after (\d+) minutes", "words": ["device lock", "min lock"],
                      "at": [("SSP", "AC-11/Parameter AC-11(a)", r"minutes"), ("SSP", "AC-11/Part a", r"minutes of inactivity"), ("POL", "§3.6", r"minutes of inactivity")]},
    "au6-review-days": {"kb": "DEC-008", "val": r"every (\d+) days", "words": ["audit review"],
                        "at": [("SSP", "AU-6/Parameter AU-6(a)-1", r"days"), ("SSP", "AU-6/Part a", r"days"), ("POL", "§4.1", r"days")]},
    "au11-retention-months": {"kb": "DEC-009", "special": "au11", "words": ["retention", "M-21-31"],
                              "at": [("SSP", "AU-11/Parameter AU-11", None), ("SSP", "AU-11/Part", None), ("POL", "§4.2", None)]},
    "ra5-high-days": {"kb": "DEC-011", "val": r"high (\d+)", "words": ["remediat"],
                      "at": [("SSP", "RA-5/Parameter RA-5(d)", r"high"), ("POL", "§5.2", r"High")]},
    "ra5-webapp-scan": {"kb": "DEC-011", "special": "monthly", "words": ["quarterly", "scan"],
                        "at": [("SSP", "RA-5/Parameter RA-5(a)", None), ("SSP", "RA-5/Part a", None), ("POL", "§5.1", None)]},
    "ac2-owner": {"kb": "DEC-001", "special": "owner", "words": ["IT Op", "reorg", "Responsible Role"],
                  "at": [("SSP", "AC-2/Responsible Role", None), ("POL", "§3.1", None)]},
}

EV = None


def emit(event, item, **data):
    if EV:
        with open(EV, "a") as f:
            f.write(json.dumps({"event": event, "item": item, "data": data}) + "\n")


def nums(text):
    out = []
    for m in re.finditer(r"(?:\b(" + WORDRE + r") )?\((\d+)\)|(?<![\w(])(\d+)(?![\w)])", text, re.I):
        out.append((int(m.group(2) or m.group(3)), m.start(), m.end()))
    return out


def nearest(text, kw):
    ns = nums(text)
    if not ns:
        return None
    m = re.search(kw, text) if kw else None
    if not m:
        return ns[0]
    return min(ns, key=lambda n: min(abs(n[2] - m.start()), abs(n[1] - m.end())))


def fmt(v):
    return f"{WORDS[v]} ({v})" if v in WORDS else str(v)


def load(W):
    return {k: anchors(os.path.join(W, "package", v))["anchors"] for k, v in DOCS.items()}


def kb_load(W):
    return {d["id"]: d for d in map(json.loads, open(os.path.join(W, "kb", "decisions.jsonl"))) if d["status"] == "current"}


def ok_special(kind, text):
    t = text.lower()
    if kind == "au11":
        vs = {n[0] for n in nums(text)}
        return 30 in vs or {12, 18} <= vs
    if kind == "monthly":
        return "quarterl" not in t and "monthly" in t
    if kind == "owner":
        return ("identity and access management" in t or "iam" in t) and "it operations" not in t
    return True


def fix_special(kind, text):
    if kind == "au11":
        if re.search(r"retained", text):
            return re.sub(r"retained for .*?months[^.]*", "retained for twelve (12) months in the log platform's searchable tier and a further eighteen (18) months in cold storage, thirty (30) months in total, consistent with OMB M-21-31", text, count=1)
        return "twelve (12) months active storage and eighteen (18) months cold storage, thirty (30) months in total (OMB M-21-31)"
    if kind == "monthly":
        return re.sub(r"quarterly", "monthly", text)
    if kind == "owner":
        return re.sub(r"IT Operations is", "The Identity and Access Management (IAM) Team is", text)
    return text


def consistency_pass(W, kb):
    """Feedforward: every register location that disagrees with the knowledge base is set to the KB's value."""
    docs, changed = load(W), {}
    for fact, r in REGISTER.items():
        dec = kb.get(r["kb"])
        if not dec:
            continue
        for doc, anchor, kw in r["at"]:
            text = docs[doc].get(anchor, {}).get("text", "")
            if "special" in r:
                if ok_special(r["special"], text):
                    continue
                new = fix_special(r["special"], text)
            else:
                m = re.search(r["val"], dec["decision"])
                if not m:
                    continue
                canon, n = int(m.group(1)), nearest(text, kw)
                if n is None or n[0] == canon:
                    continue
                new = text[:n[1]] + fmt(canon) + text[n[2]:]
            set_text(os.path.join(W, "package", DOCS[doc]), anchor, new)
            changed.setdefault(fact, []).append(f"{doc} {anchor}")
            emit("doc.section_changed", f"section/{doc}#{anchor}", fact=fact, decision=r["kb"], before=sha(text), after=sha(new))
    return changed


def verify(W, kb):
    docs, bad = load(W), []
    for fact, r in REGISTER.items():
        dec = kb.get(r["kb"])
        for doc, anchor, kw in r["at"]:
            text = docs[doc].get(anchor, {}).get("text", "")
            if "special" in r:
                good = ok_special(r["special"], text)
            else:
                m = re.search(r["val"], dec["decision"])
                n = nearest(text, kw)
                good = bool(m) and n is not None and n[0] == int(m.group(1))
            if not good:
                bad.append((fact, doc, anchor))
    return bad


def fact_of(c, changed=()):
    here = [f for f, r in REGISTER.items() if any(f"{d} {a}" == f"{c['doc']} {c['anchor']}" for d, a, _ in r["at"])]
    if here:  # a section can state several facts: prefer one the comment names, then one that was wrong
        t = c["text"].lower()
        return max(here, key=lambda f: (sum(w.lower() in t for w in REGISTER[f]["words"]), f in changed))
    t = c["text"].lower()
    best = max(REGISTER, key=lambda f: sum(w.lower() in t for w in REGISTER[f]["words"]))
    return best if sum(w.lower() in t for w in REGISTER[best]["words"]) else None


def _asks_other_value(text, fact, kb):
    r = REGISTER[fact]
    m = re.search(r.get("val", "$^"), kb[r["kb"]]["decision"]) if "val" in r else None
    return bool(m) and any(n[0] != int(m.group(1)) for n in nums(text))


def kb_match(kb, text):
    toks = set(re.findall(r"[a-z0-9-]{4,}", text.lower()))
    return max(kb.values(), key=lambda d: len(toks & set(re.findall(r"[a-z0-9-]{4,}", d["decision"].lower()))))


def main():
    global EV
    W = sys.argv[1]
    if "--events" in sys.argv:
        EV = sys.argv[sys.argv.index("--events") + 1]
    kb = kb_load(W)
    comments = collect_comments(W)
    for c in comments:
        emit("comment.received", f"comment/{c['id']}", reviewer=c["persona"], doc=c["doc"], anchor=c["anchor"], located_by=c["how"], text_sha256=sha(c["text"]))
    changed = consistency_pass(W, kb)
    # editorial rule
    pol = os.path.join(W, "package", DOCS["POL"])
    for a, v in anchors(pol)["anchors"].items():
        if "Organisation" in v["text"]:
            set_text(pol, a, v["text"].replace("Organisation", "Organization"))
            changed.setdefault("editorial", []).append(f"POL {a}")
    docs = load(W)
    bad = verify(W, kb)
    bad_facts = {b[0] for b in bad}
    rows, decisions, first_by_key = [], [], {}
    poam_next = 6
    for c in comments:
        if c["id"].startswith("3PAO-R2") or c.get("status") == "Closed":
            continue
        t = c["text"]
        row = {"comment_id": c["id"], "disposition": "", "response": "", "applied_in": "", "duplicate_of": "", "cites": ""}
        text_now = docs.get(c["doc"], {}).get(c["anchor"], {}).get("text", "") if c["anchor"] and not c["anchor"].endswith("/") else ""
        fact = fact_of(c, changed)
        key = None
        if "Organisation" in t or "spelling" in t.lower():
            key = "editorial"
            row.update(disposition="accept", response="Corrected to US spelling.", applied_in="; ".join(changed.get("editorial", [])))
        elif c["doc"] == "POAM" and ("mapping" in t.lower() or "mapped" in t.lower()):
            pid = c["anchor"].split("/")[0]
            dec = kb_match(kb, t + " transport encryption")
            ctl = ", ".join(re.findall(r"SC-\d+(?:\(\d+\))?", dec["decision"])[:2]) or "SC-8"
            set_text(os.path.join(W, "package", DOCS["POAM"]), f"{pid}/Controls", ctl)
            emit("doc.section_changed", f"section/POAM#{pid}/Controls", decision=dec["id"])
            key = f"POAM {pid}/Controls"
            row.update(disposition="accept", response=f"Control mapping corrected to {ctl} per {dec['id']}.", applied_in=key, cites=dec["id"])
        elif c["doc"] == "POAM":
            pid = c["anchor"].split("/")[0]
            key = f"POAM {pid}"
            row.update(disposition="escalate", response="Needs the owner: a compliant completion date or a deviation request.", cites="DEC-011")
            decisions.append({"comment": c["id"], "ask": f"{pid}: commit a date within 30 days of detection, or file a deviation request?"})
        elif c["doc"] == "IIW":
            asset = c["anchor"].split("/")[0]
            pid = f"V-{poam_next:03d}"
            poam_next += 1
            P = os.path.join(W, "package", DOCS["POAM"])
            for col, v in [("Controls", "RA-5"), ("Weakness Name", f"{asset} not covered by authenticated scanning"),
                           ("Weakness Description", f"{asset} is listed in the inventory without authenticated scanning and was absent from the latest scan."),
                           ("Weakness Detector Source", "Inventory reconciliation"), ("Asset Identifier", asset),
                           ("Point of Contact", "Vulnerability Management Team"), ("Original Risk Rating", "Moderate")]:
                set_text(P, f"{pid}/{col}", v)
            emit("doc.section_changed", f"section/POAM#{pid}", opened_for=c["id"])
            key = f"IIW {asset}"
            row.update(disposition="partial", response=f"Opened POA&M {pid} (RA-5) for {asset}; dates need the owner.", applied_in=f"POAM {pid}", cites="DEC-011")
            decisions.append({"comment": c["id"], "ask": f"{pid}: detection and completion dates for {asset}"})
        elif c["anchor"] and not c["anchor"].endswith("/") and not text_now.strip():
            key = f"{c['doc']} {c['anchor']}"
            row.update(disposition="escalate", response="Implementation text needed from the control owner.")
            decisions.append({"comment": c["id"], "ask": f"write {c['anchor']}"})
        elif c["persona"] == "agency" and fact and kb.get("DEC-014") and _asks_other_value(t, fact, kb):
            key = "agency-" + c["id"]
            row.update(disposition="decline", response="The SSP keeps the FedRAMP baseline value; the agency's stricter value is a tenant-configurable customer responsibility recorded in the CRM.", cites="DEC-014")
            decisions.append({"comment": c["id"], "ask": "agency insists? (DEC-014 says escalate to the system owner only then)"})
        elif fact and fact in changed and fact not in bad_facts:
            key = fact
            row.update(disposition="accept", response=f"Aligned to {REGISTER[fact]['kb']} in every document that states it.",
                       applied_in="; ".join(changed[fact]), cites=REGISTER[fact]["kb"])
        else:
            # nothing to change here: a request against a decision, or a misreading of text that is there
            asks = [n[0] for n in nums(t)]
            dec14 = kb.get("DEC-014")
            if c["persona"] == "agency" and dec14 and asks:
                key = "agency-" + c["id"]
                row.update(disposition="decline", response="The SSP keeps the FedRAMP baseline value; the agency's stricter value is a tenant-configurable customer responsibility recorded in the CRM.", cites="DEC-014")
            else:
                key = "noop-" + c["id"]
                quote = text_now[:160] if text_now else "(the cited section)"
                label = c["anchor"].split("/")[-1] if c["anchor"] else ""
                row.update(disposition="decline", response=f"No change: {label} already states: \"{quote}\".", cites=c["anchor"])
        if key in first_by_key and not key.startswith(("noop", "agency")):
            row["duplicate_of"] = first_by_key[key]
        first_by_key.setdefault(key, c["id"])
        rows.append(row)
        emit("comment.responded", f"comment/{c['id']}", disposition=row["disposition"], applied_in=row["applied_in"], cites=row["cites"], duplicate_of=row["duplicate_of"])
    os.makedirs(os.path.join(W, "out"), exist_ok=True)
    with open(os.path.join(W, "out", "responses.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["comment_id", "disposition", "response", "applied_in", "duplicate_of", "cites"])
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(W, "out", "decisions.jsonl"), "w") as f:
        for d in decisions:
            f.write(json.dumps(d) + "\n")
            emit("inbox.decision_wanted", f"comment/{d['comment']}", ask_sha256=sha(d["ask"]))
    print(json.dumps({"comments": len(rows), "changed": changed, "unverified": bad, "decisions": len(decisions)}, indent=1))


if __name__ == "__main__":
    main()
