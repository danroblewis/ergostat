"""Sensors over the workspace (what a person or ergostat can see; never the truth folder).

collect_comments(W): every reviewer comment wherever it arrived (Word comments, the 3PAO matrix, the agency CSV,
mail), with the document and anchor it is about when the source says so, and a best guess when it does not.
"""
from __future__ import annotations

import csv
import glob
import hashlib
import json
import os
import re

from docmodel import anchors
from ooxml import read_xlsx

DOCS = {"SSP": "FWL-SSP-AppA.docx", "POL": "FWL-Policy-AC-AU.docx", "POAM": "FWL-POAM.xlsx", "IIW": "FWL-IIW.xlsx"}
BYFILE = {v: k for k, v in DOCS.items()}


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def locate(cite: str, doc_hint: str = "") -> tuple[str, str, str]:
    """A reviewer's location text -> (doc, anchor, how). Exact patterns first; else ('', '', 'vague')."""
    m = re.search(r"[Pp]olicy section (\d+(?:\.\d+)?)", cite)
    if m:
        return "POL", f"§{m.group(1)}", "pattern"
    m = re.search(r"([A-Z]{2}-\d+(?:\(\d+\))?)[ /]*(Part [a-z]+|parameter|\(([a-z])\))?", cite)
    if m and ("SSP" in cite or doc_hint == "SSP" or "App A" in cite):
        ctl, rest = m.group(1), m.group(2) or ""
        if rest.startswith("Part"):
            return "SSP", f"{ctl}/{rest}", "pattern"
        if rest == "parameter":
            return "SSP", f"{ctl}/Parameter {ctl}", "pattern"
        if m.group(3):
            return "SSP", f"{ctl}/Parameter {ctl}({m.group(3)})", "pattern-guess"
        return "SSP", f"{ctl}/", "control-only"
    m = re.search(r"\b(V-\d{3})\b", cite)
    if m:
        return "POAM", f"{m.group(1)}/", "pattern"
    m = re.search(r"\b(fwl-[a-z0-9-]+)\b", cite)
    if m:
        return "IIW", f"{m.group(1)}/", "pattern"
    return "", "", "vague"


def collect_comments(W: str) -> list[dict]:
    out = []
    for p in sorted(glob.glob(os.path.join(W, "inbox", "internal-review-*.docx"))):
        doc = BYFILE.get(os.path.basename(p).replace("internal-review-", ""), "")
        for c in anchors(p)["comments"]:
            out.append({"id": f"IR-{int(c['id']):02d}", "source": os.path.basename(p), "persona": "internal", "author": c["author"],
                        "date": c["date"][:10], "doc": doc, "anchor": c["anchor"], "how": "word-anchor", "text": c["text"]})
    for p in sorted(glob.glob(os.path.join(W, "inbox", "3PAO-comments-R*.xlsx"))):
        rows = next(iter(read_xlsx(p).values()))
        hdr = rows[0]
        for r in rows[1:]:
            d = dict(zip(hdr, r + [""] * (len(hdr) - len(r))))
            doc, anchor, how = locate(d["Location"], BYFILE.get(d["Document"], ""))
            out.append({"id": d["ID"], "source": os.path.basename(p), "persona": "3pao", "doc": doc or BYFILE.get(d["Document"], ""),
                        "anchor": anchor, "how": how, "text": d["Comment"], "status": d.get("Status", ""),
                        "reply": d.get("Assessor Reply", "")})
    p = os.path.join(W, "inbox", "agency-comments.csv")
    if os.path.exists(p):
        for d in csv.DictReader(open(p, newline="")):
            doc, anchor, how = locate(d["Section"], "SSP")
            out.append({"id": d["Comment #"], "source": "agency-comments.csv", "persona": "agency", "doc": "SSP",
                        "anchor": anchor, "how": how, "cite": d["Section"], "text": d["Comment"], "date": d["Date"]})
    p = os.path.join(W, "inbox", "mail.jsonl")
    if os.path.exists(p):
        for line in open(p):
            m = json.loads(line)
            if m.get("comment_id"):
                doc, anchor, how = locate(m["subject"])
                out.append({"id": m["comment_id"], "source": "mail", "persona": "internal", "doc": doc, "anchor": anchor,
                            "how": how, "text": m["body"], "date": m["date"]})
    return out


def mail(W: str) -> list[dict]:
    p = os.path.join(W, "inbox", "mail.jsonl")
    return [json.loads(x) for x in open(p)] if os.path.exists(p) else []
