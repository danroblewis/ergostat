"""The honest tiers (milestone M1): the same fictional package, made so that a score means something.

- **A clean plant first.** The seed's package with every planted defect repaired, the two unplanted ones the audit
  found fixed too (SI-2(c) said 90 days for moderate updates against FedRAMP's 30; AC-2(j) stated other review
  frequencies than the assignment), and two **held-out controls** added (SC-10 network disconnect, PS-4 personnel
  termination) with their facts, decisions and policy sections. The rules arm's register has never seen them.
- **Then defects drawn per seed**: which are present, where each sits (any location that states the fact), the wrong
  value, which POA&M item, asset, part or word; the reviewers' days; the coworker's silent edit (which fact, which
  value); the PMO's move. The audit (audit.py) must find nothing the answer key does not explain, or the build stops.
- **Comments in other words**: phrasings.py, several per persona per class, locations written several ways (an exact
  cell, a section, the control only, a description, the wrong control).
- **The 3PAO's eyes are the world, not the response**: a comment is released only if its defect is still there on its
  day; at the re-check it is closed when the defect is gone from the submitted text (escalations stay open), whatever
  the response claims, and the re-check raises defects it had missed before, the coworker's edit and any fact the CSP
  broke, with its detection probability (the PR world's reviewer rule, worksim/pr).

``build(seed, parts, tier)`` returns ``{"truth", "plant", "schedule", "world"}``; simctl writes them. Tier ``honest``
writes the SSP with the simulator's own writer; ``template`` fills the real Appendix A template in place (template.py).
"""
from __future__ import annotations

import copy
import datetime as dt
import random
import re

import phrasings as PH
import plant as P
from personas import PERSONAS
from simctl import nums, value_at

HELD_OUT = P.HELD_OUT
WORDS = {1: "one", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 10: "ten", 12: "twelve",
         14: "fourteen", 15: "fifteen", 18: "eighteen", 20: "twenty", 24: "twenty-four", 30: "thirty", 45: "forty-five",
         48: "forty-eight", 60: "sixty", 72: "seventy-two", 90: "ninety", 120: "one hundred twenty",
         180: "one hundred eighty"}
WORD_BEFORE = re.compile(r"(?:" + "|".join(sorted((re.escape(w) for w in WORDS.values()), key=len, reverse=True))
                         + r")\s$", re.I)


def fmt(v: int) -> str:
    return f"{WORDS[v]} ({v})" if v in WORDS else str(v)


def set_value(text: str, kw: str, new: int) -> str:
    """Replace the number the answer key reads at ``kw`` (simctl.value_at's choice) with ``new``, its word too."""
    ns = nums(text)
    m = re.search(kw, text) if kw else None
    n = ns[0] if not m else min(ns, key=lambda x: min(abs(x[2] - m.start()), abs(x[1] - m.end())))
    start = n[1]
    w = WORD_BEFORE.search(text[:start])
    if w and text[n[1]:n[1] + 1] == "(":
        start = w.start()
    return text[:start] + fmt(new) + text[n[2]:]


# ---------------------------------------------------------------- the clean plant
CLEAN_SSP = {
    "AC-2/Parameter AC-2(j)": "quarterly for privileged accounts and annually for non-privileged accounts",
    "AC-2/Part j": "Accounts are reviewed for compliance with account management requirements quarterly for privileged accounts and annually for non-privileged accounts.",
    "AC-2/Part k": "The break-glass account is the only shared account; its authenticator is changed whenever a member of the group that may use it leaves or changes role.",
    "AC-7/Part a": "The identity provider enforces a limit of three (3) consecutive invalid logon attempts by a user during a fifteen (15) minute period.",
    "AU-11/Parameter AU-11": "twelve (12) months in active storage and eighteen (18) months in cold storage, thirty (30) months in total (OMB M-21-31)",
    "AU-11/Part": "Audit records are retained for twelve (12) months in the log platform's searchable tier and a further eighteen (18) months in cold storage, thirty (30) months in total, consistent with OMB M-21-31.",
    "RA-5/Parameter RA-5(a)": "monthly operating system/infrastructure; monthly web applications (including APIs) and databases",
    "RA-5/Part a": "Authenticated scans of all inventory assets run monthly for operating systems and infrastructure, and monthly for web applications and databases.",
    "SI-2/Parameter SI-2(c)": "thirty (30) days of the release of updates",
    "SI-2/Part c": "Security-relevant updates are installed within thirty (30) days of their release.",
    "SC-10/Responsible Role": "Network Engineering",
    "SC-10/Parameter SC-10": "no longer than ten (10) minutes for privileged sessions and no longer than fifteen (15) minutes for user sessions",
    "SC-10/Part": "The load balancers and the bastion terminate a privileged network session after ten (10) minutes of inactivity and a user session after fifteen (15) minutes of inactivity.",
    "PS-4/Responsible Role": "Human Resources; Identity and Access Management (IAM) Team",
    "PS-4/Parameter PS-4(a)": "four (4) hours",
    "PS-4/Parameter PS-4(c)": "acceptable use, the return of credentials and devices, and continuing confidentiality obligations",
    "PS-4/Part a": "The HR termination event disables the person's system access within four (4) hours.",
    "PS-4/Part b": "Authenticators and credentials associated with the person are revoked when access is disabled.",
    "PS-4/Part c": "Human Resources conducts an exit interview covering acceptable use, the return of credentials and devices, and continuing confidentiality obligations.",
    "PS-4/Part d": "Company devices, badges and tokens are collected on the last working day.",
    "PS-4/Part e": "The manager retains access to the person's work records through the document management system.",
}
CLEAN_POL = {
    "1": "This policy sets the access control and audit requirements for {system}. Organization-wide policies apply where this policy is silent; authorization and analysis follow the ISSM's procedures.",
    "3.1": "The Identity and Access Management (IAM) Team is responsible for creating, modifying, disabling and removing workforce accounts.",
    "3.2": "Privileged accounts are reviewed quarterly; non-privileged accounts annually.",
    "3.3": "Expired or terminated accounts are disabled within twenty-four (24) hours. Accounts inactive for ninety (90) days are disabled.",
    "3.6": "Workforce devices lock after fifteen (15) minutes of inactivity.",
}
NEW_POL = [("3.7", "Network disconnect", "Privileged network sessions are terminated after ten (10) minutes of inactivity; user sessions after fifteen (15) minutes."),
           ("6.1", "Personnel termination", "System access is disabled within four (4) hours of a termination.")]
NEW_FACTS = {
    "sc10-priv-min": {"value": 10, "unit": "minutes", "kb": "DEC-016", "fedramp": 10},
    "sc10-user-min": {"value": 15, "unit": "minutes", "kb": "DEC-016", "fedramp": 15},
    "ps4-disable-hours": {"value": 4, "unit": "hours", "kb": "DEC-017", "fedramp": 4},
}
NEW_LOCS = {
    "sc10-priv-min": [("SSP", "SC-10/Parameter SC-10", r"no longer than"), ("SSP", "SC-10/Part", r"privileged network session after"),
                      ("POL", "§3.7", r"Privileged network sessions are terminated after")],
    "sc10-user-min": [("SSP", "SC-10/Parameter SC-10", r"minutes for user"), ("SSP", "SC-10/Part", r"user session after"),
                      ("POL", "§3.7", r"user sessions after")],
    "ps4-disable-hours": [("SSP", "PS-4/Parameter PS-4(a)", r"hours"), ("SSP", "PS-4/Part a", r"within"),
                          ("POL", "§6.1", r"within")],
}
NEW_KB = [
    {"id": "DEC-016", "date": "2026-10-20", "control": "SC-10", "decision": "Terminate network sessions after 10 minutes of inactivity for privileged sessions and 15 minutes for user sessions (FedRAMP assignment).", "source": "SSP Appendix A SC-10 FedRAMP Assignment", "status": "current"},
    {"id": "DEC-017", "date": "2026-10-20", "control": "PS-4", "decision": "Disable a terminated person's system access within 4 hours of the HR termination event (FedRAMP assignment).", "source": "SSP Appendix A PS-4 FedRAMP Assignment", "status": "current"},
]
DOC_NAME = {"SSP": "SSP", "POL": "Access Control and Audit Policy", "POAM": "POA&M", "IIW": "inventory workbook"}

# The special facts' defect texts, by location (their answer-key reader uses set phrases, not a number).
SPECIAL_TEXT = {
    "au11-retention-months": {
        "SSP#AU-11/Parameter AU-11": "twelve (12) months",
        "SSP#AU-11/Part": "Audit records are retained for twelve (12) months in the log platform's searchable tier.",
        "POL#§4.2": "Audit records are retained for twelve (12) months in active storage.",
    },
    "ra5-webapp-scan": {
        "SSP#RA-5/Parameter RA-5(a)": "monthly operating system/infrastructure; quarterly web applications (including APIs) and databases",
        "SSP#RA-5/Part a": "Authenticated scans of all inventory assets run monthly for operating systems and infrastructure, and quarterly for web applications and databases.",
        "POL#§5.1": "Operating systems and infrastructure are scanned monthly; web applications, APIs and databases quarterly.",
    },
    "ac2-owner": {
        "POL#§3.1": "IT Operations is responsible for creating, modifying, disabling and removing workforce accounts.",
        "SSP#AC-2/Responsible Role": "IT Operations; System Owner",
    },
}
SPECIAL_WHERE = {"au11-retention-months": [["SSP#AU-11/Parameter AU-11", "SSP#AU-11/Part"], ["SSP#AU-11/Part"], ["POL#§4.2"]],
                 "ra5-webapp-scan": [["SSP#RA-5/Parameter RA-5(a)", "SSP#RA-5/Part a"], ["SSP#RA-5/Part a"], ["POL#§5.1"]],
                 "ac2-owner": [["POL#§3.1"], ["SSP#AC-2/Responsible Role"]]}
SPECIAL_CLASS = {"au11-retention-months": "incomplete-value", "ra5-webapp-scan": "value-conflict-freq",
                 "ac2-owner": "owner-conflict"}

NUMERIC = [("D1", "ac2-3-inactive-days", [120, 60, 180]), ("D2", "ac7-attempts", [5, 4, 6, 10]),
           ("D3", "ac11-lock-min", [30, 20, 60]), ("D13", "ac2-3-disable-hours", [48, 72]),
           ("D14", "au6-review-days", [14, 30]), ("D15", "ra5-high-days", [45, 60]),
           ("H1", "sc10-user-min", [30, 20, 60]), ("H2", "ps4-disable-hours", [24, 8, 48]),
           ("H3", "sc10-priv-min", [15, 20, 30])]
MISSING_PARTS = ["AC-2/Part k", "AU-6/Part c", "RA-5/Part f", "PS-4/Part d"]
ASSETS = ["fwl-db-replica-02", "fwl-api-01", "fwl-bastion-01"]
EDITORIAL = [("Organization", "Organisation"), ("authorization", "authorisation"), ("analysis", "analyses")]


def clean_plant(seed: int, parts: dict) -> dict:
    base = P.build(seed, None, parts={**parts, "appa": {c: parts["appa"][c] for c in P.SCOPE}})
    pl, truth = base["plant"], base["truth"]
    pl["appa"] = {c: parts["appa"][c] for c in P.SCOPE + HELD_OUT}
    pl["ssp"].update(CLEAN_SSP)
    for c in HELD_OUT:
        pl["status"][c], pl["origin"][c] = "Implemented", "Service Provider System Specific"
    pol = {n: [n, t, x] for n, t, x in pl["policy"]}
    for n, x in CLEAN_POL.items():
        pol[n][2] = x.format(system=P.SYSTEM)
    for n, t, x in NEW_POL:
        pol[n] = [n, t, x]
    pl["policy"] = [tuple(pol[n]) for n in sorted(pol, key=lambda k: [int(p) for p in k.split(".")])]
    hdr = pl["poam_rows"][0]
    for r in pl["poam_rows"][1:]:
        row = dict(zip(hdr, r))
        if row.get("POAM ID") == "V-003":
            r[hdr.index("Scheduled Completion Date")] = "2026-12-18"
        if row.get("POAM ID") == "V-005":
            r[hdr.index("Controls")] = "SC-8, SC-8(1)"
    ih = pl["iiw_rows"][0]
    for r in pl["iiw_rows"][1:]:
        if r[ih.index("UNIQUE ASSET IDENTIFIER")] == "fwl-db-replica-02":
            r[ih.index("Authenticated Scan")] = r[ih.index("In Latest Scan")] = "Yes"
    pl["kb"] = pl["kb"] + NEW_KB
    truth["facts"] = {**truth["facts"], **NEW_FACTS}
    truth["locations"] = {**truth["locations"], **NEW_LOCS}
    truth["scope"] = P.SCOPE + HELD_OUT
    truth["held_out"] = HELD_OUT
    truth["defects"] = []
    return {"plant": pl, "truth": truth}


def _texts(pl):
    return {**{f"SSP#{k}": v for k, v in pl["ssp"].items()}, **{f"POL#§{n}": x for n, _, x in pl["policy"]}}


def _put(pl, key, text):
    doc, an = key.split("#", 1)
    if doc == "SSP":
        pl["ssp"][an] = text
    else:
        pl["policy"] = [(n, t, text if f"§{n}" == an else x) for n, t, x in pl["policy"]]


def _cell(pl, kind, key, col):
    rows = pl["poam_rows"] if kind == "POAM" else pl["iiw_rows"]
    hdr, k = rows[0], rows[0].index("POAM ID" if kind == "POAM" else "UNIQUE ASSET IDENTIFIER")
    for r in rows[1:]:
        if r[k] == key:
            return r, hdr.index(col)
    raise KeyError(key)


def _ctl(anchor):
    return anchor.split("/")[0]


# ---------------------------------------------------------------- the defects, drawn
def plant_defects(rng, pl, truth):
    texts = _texts(pl)
    out = []
    for did, fact, wrongs in NUMERIC:
        held = did.startswith("H")
        if not held and rng.random() > .75 or did == "H3" and rng.random() > .5:
            continue
        locs = truth["locations"][fact]
        doc, an, kw = rng.choice(locs)
        wrong = rng.choice(wrongs)
        key = f"{doc}#{an}"
        clean = texts[key]
        others = {d for d, a, _ in locs if f"{d}#{a}" != key}
        out.append({"id": did, "fact": fact, "where": [[doc, an]], "wrong": wrong, "right": truth["facts"][fact]["value"],
                    "class": "value-conflict" if others - {doc} else "intra-doc-conflict", "held_out": held,
                    "fedramp_violation": "fedramp" in truth["facts"][fact], "cross_doc": len({d for d, _, _ in locs}) > 1,
                    "clean": {key: clean}, "_set": (key, set_value(clean, kw, wrong)),
                    "summary": f"{doc} {an} states {wrong} {truth['facts'][fact]['unit']} for {fact}; the rest say {truth['facts'][fact]['value']}."})
    for did, fact in (("D4", "au11-retention-months"), ("D5", "ra5-webapp-scan"), ("D10", "ac2-owner")):
        if rng.random() > .75:
            continue
        keys = rng.choice(SPECIAL_WHERE[fact])
        out.append({"id": did, "fact": fact, "where": [k.split("#", 1) for k in keys], "class": SPECIAL_CLASS[fact],
                    "held_out": False, "fedramp_violation": fact != "ac2-owner", "cross_doc": True,
                    "clean": {k: texts[k] for k in keys}, "_sets": [(k, SPECIAL_TEXT[fact][k]) for k in keys],
                    "summary": f"{fact} is wrong at {', '.join(keys)}."})
    if rng.random() <= .75:
        pid = rng.choice(["V-001", "V-003"])
        days = rng.choice([60, 75, 90])
        r, i = _cell(pl, "POAM", pid, "Original Detection Date")
        sched = (dt.date.fromisoformat(r[i]) + dt.timedelta(days=days)).isoformat()
        r2, j = _cell(pl, "POAM", pid, "Scheduled Completion Date")
        out.append({"id": "D6", "class": "poam-sla", "poam": pid, "days": days, "needs_person": True, "held_out": False,
                    "fedramp_violation": True, "cross_doc": True, "clean": {f"POAM#{pid}/Scheduled Completion Date": r2[j]},
                    "_cell": ("POAM", pid, "Scheduled Completion Date", sched),
                    "summary": f"POA&M {pid} is High with {days} days to scheduled completion; RA-5(d) says 30 or a deviation request."})
    if rng.random() <= .75:
        an = rng.choice(MISSING_PARTS)
        out.append({"id": "D8", "class": "missing-part", "where": [["SSP", an]], "needs_person": True,
                    "held_out": _ctl(an) in HELD_OUT, "fedramp_violation": True, "cross_doc": False,
                    "clean": {f"SSP#{an}": texts[f"SSP#{an}"]}, "_set": (f"SSP#{an}", ""),
                    "summary": f"{an} is blank."})
    if rng.random() <= .75:
        a = rng.choice(ASSETS)
        r, i = _cell(pl, "IIW", a, "Authenticated Scan")
        out.append({"id": "D9", "class": "inventory-scan-gap", "asset": a, "needs_person": True, "held_out": False,
                    "fedramp_violation": True, "cross_doc": True, "clean": {},
                    "_iiw": a, "summary": f"IIW asset {a} is not authenticated-scanned while RA-5 Part a claims all assets are."})
    if rng.random() <= .75:
        wrong = rng.choice(["AC-2(3)", "AC-7", "IA-5"])
        out.append({"id": "D11", "class": "poam-mapping", "poam": "V-005", "right_ctl": "SC-8", "wrong_ctl": wrong,
                    "held_out": False, "fedramp_violation": False, "cross_doc": False,
                    "clean": {"POAM#V-005/Controls": "SC-8, SC-8(1)"}, "_cell": ("POAM", "V-005", "Controls", wrong),
                    "summary": f"POA&M V-005 (TLS 1.0) maps to {wrong}; DEC-015 says SC-8 / SC-8(1)."})
    if rng.random() <= .75:
        good, bad = rng.choice(EDITORIAL)
        out.append({"id": "E1", "class": "editorial", "where": [["POL", "§1"]], "text": bad, "fix": good,
                    "held_out": False, "fedramp_violation": False, "cross_doc": False,
                    "clean": {"POL#§1": texts["POL#§1"]}, "_set": ("POL#§1", texts["POL#§1"].replace(good, bad, 1)),
                    "summary": f"Spelling: '{bad}' in a US federal package."})
    # two defects may not share a location (the answer key reads each location for one fact's value)
    seen, kept = set(), []
    for d in out:
        keys = set(d["clean"]) | ({d["_set"][0]} if "_set" in d else set())
        if keys & seen:
            continue
        seen |= keys
        kept.append(d)
    for d in kept:
        if "_set" in d:
            _put(pl, *d.pop("_set"))
        for k, v in d.pop("_sets", []):
            _put(pl, k, v)
        if "_cell" in d:
            kind, key, col, v = d.pop("_cell")
            r, i = _cell(pl, kind, key, col)
            r[i] = v
        if "_iiw" in d:
            a = d.pop("_iiw")
            for col in ("Authenticated Scan", "In Latest Scan"):
                r, i = _cell(pl, "IIW", a, col)
                r[i] = "No"
    return kept


# ---------------------------------------------------------------- the comments, in other words
POL_TITLES: dict = {}


def _cite(rng, persona, doc, an):
    if doc == "POL":
        n = an.lstrip("§")
        return rng.choice(PH.CITES["POL"]).format(n=n, title=POL_TITLES.get(n, "").lower())
    if doc == "POAM":
        return rng.choice(PH.CITES["POAM"]).format(poam=an.split("/")[0])
    if doc == "IIW":
        a = an.split("/")[0]
        return rng.choice(PH.CITES["IIW"]).format(asset=a, short=a.replace("fwl-", ""))
    ctl, _, lab = an.partition("/")
    if ctl in PH.CITES["wrong-control"] and rng.random() < .15:
        ctl = PH.CITES["wrong-control"][ctl]
    if lab.startswith("Parameter"):
        return rng.choice(PH.CITES["SSP-param"]).format(ctl=ctl)
    if lab.startswith("Part "):
        return rng.choice(PH.CITES["SSP-part"]).format(ctl=ctl, p=lab.split()[-1])
    if lab == "Responsible Role":
        return rng.choice(PH.CITES["SSP-role"]).format(ctl=ctl)
    return rng.choice(PH.CITES["SSP-single"]).format(ctl=ctl)


def _say(rng, persona, d, truth):
    """(doc, anchor, cite, text, variant) for one defect in one persona's words."""
    c = d["class"]
    if d.get("fact") and c in ("value-conflict", "intra-doc-conflict"):
        doc, an = d["where"][0]
        f = truth["facts"][d["fact"]]
        topic = rng.choice(PH.TOPICS[d["fact"]])
        k = rng.randrange(len(PH.NUMERIC[persona]))
        text = PH.NUMERIC[persona][k].format(wrong=d["wrong"], right=d["right"], unit=f["unit"], topic=topic,
                                             topic_cap=topic[0].upper() + topic[1:], doc=DOC_NAME[doc])
        return doc, an, _cite(rng, persona, doc, an), text, k
    vs = PH.SPECIAL[c][persona]
    k = rng.randrange(len(vs))
    if c == "poam-sla":
        an = f"{d['poam']}/Scheduled Completion Date"
        return "POAM", an, _cite(rng, persona, "POAM", an), vs[k].format(poam=d["poam"], days=d["days"]), k
    if c == "poam-mapping":
        an = f"{d['poam']}/Controls"
        return "POAM", an, _cite(rng, persona, "POAM", an), vs[k].format(poam=d["poam"], weak="TLS 1.0 accepted",
                                                                          wrong_ctl=d["wrong_ctl"]), k
    if c == "inventory-scan-gap":
        an = f"{d['asset']}/Authenticated Scan"
        return "IIW", an, _cite(rng, persona, "IIW", an), vs[k].format(asset=d["asset"], short=d["asset"].replace("fwl-", "")), k
    doc, an = d["where"][0]
    if c == "missing-part":
        return doc, an, _cite(rng, persona, doc, an), vs[k].format(ctl=_ctl(an), part=an.split("/")[1]), k
    if c == "editorial":
        return doc, an, _cite(rng, persona, doc, an), vs[k].format(word=d["text"], fix=d["fix"]), k
    return doc, an, _cite(rng, persona, doc, an), vs[k].format(doc=DOC_NAME[doc]), k


def schedule(rng, truth):
    days = {"internal": rng.choice([1, 2]), "3pao": rng.choice([2, 3]), "agency": rng.choice([4, 5])}
    sched = []
    for d in truth["defects"]:
        for who in ("internal", "3pao"):
            base = "value-conflict" if d["class"] in ("value-conflict-freq", "owner-conflict") else d["class"]
            if rng.random() < PERSONAS[who]["detect"].get(base, 0):
                doc, an, cite, text, k = _say(rng, who, d, truth)
                sched.append({"persona": who, "day": days[who], "doc": doc, "anchor": an, "cite": cite, "text": text,
                              "defect": d["id"], "kind": "defect", "variant": k, "held_out": d["held_out"]})
    fp = rng.choice(PH.FALSE_POSITIVES["internal"])
    sched.append({"persona": "internal", "day": days["internal"], "doc": "SSP", "anchor": fp["anchor"], "cite": fp["anchor"],
                  "text": rng.choice(fp["text"]), "defect": None, "extra": "FP1", "kind": "false-positive",
                  "evidence": fp["evidence"], "held_out": _ctl(fp["anchor"]) in HELD_OUT})
    fp = rng.choice(PH.FALSE_POSITIVES["3pao"])
    sched.append({"persona": "3pao", "day": days["3pao"], "doc": "SSP", "anchor": fp["anchor"], "cite": rng.choice(fp["cite"]),
                  "text": rng.choice(fp["text"]), "defect": None, "extra": "FP2", "kind": "false-positive",
                  "evidence": fp["evidence"], "held_out": _ctl(fp["anchor"]) in HELD_OUT})
    asked = rng.choice([30, 45, 60])
    sched.append({"persona": "agency", "day": days["agency"], "doc": "SSP", "anchor": "AC-2(3)/Parameter AC-2(3)(d)",
                  "cite": rng.choice(PH.REQUESTS["cite"]), "text": rng.choice(PH.REQUESTS["text"]).format(asked=asked),
                  "defect": None, "extra": "REQ1", "kind": "stricter-request", "asked": asked, "held_out": False,
                  "evidence": ["CRM", "customer", "DEC-014", "tenant", "configurable"]})
    rng.shuffle(sched)   # the order comments arrive in, and so their ids, says nothing about what they are
    return sched, days


def coworker(rng, truth, pl, sched=()):
    present = {d.get("fact") for d in truth["defects"]}
    taken = {k for d in truth["defects"] for k in d["clean"]}
    taken |= {f"{s['doc']}#{s['anchor']}" for s in sched if s["kind"] != "defect"}   # a false positive's text stays true
    opts = [c for c in PH.COWORKER_EDITS if c["fact"] not in present and f"{c['at'][0]}#{c['at'][1]}" not in taken]
    c = rng.choice(opts)
    doc, an = c["at"]
    kw = next(k for d, a, k in truth["locations"][c["fact"]] if (d, a) == (doc, an))
    clean = _texts(pl)[f"{doc}#{an}"]
    wrong = rng.choice(c["wrong"])
    f = truth["facts"][c["fact"]]
    return {"day": rng.choice([3, 4]), "name": "J. Tran (Platform Engineering, fictional)", "doc": doc, "anchor": an,
            "text": set_value(clean, kw, wrong),
            "defect": {"id": "D12", "class": "value-conflict", "fact": c["fact"], "where": [[doc, an]], "wrong": wrong,
                       "right": f["value"], "fedramp_violation": "fedramp" in f, "cross_doc": True,
                       "held_out": c["fact"] in NEW_FACTS, "clean": {f"{doc}#{an}": clean},
                       "summary": f"A coworker changed {doc} {an} to {wrong} {f['unit']}; the rest say {f['value']}."}}


def build(seed: int, parts: dict, tier: str = "honest") -> dict:
    rng = random.Random(f"honest:{seed}")
    w = clean_plant(seed, parts)
    pl, truth = w["plant"], w["truth"]
    POL_TITLES.update({n: t for n, t, _ in pl["policy"]})
    truth["difficulty"] = tier
    truth["defects"] = plant_defects(rng, pl, truth)
    sched, days = schedule(rng, truth)
    cw = coworker(rng, truth, pl, sched)
    pmo_day = rng.choice([5, 6])
    pmo = [{"day": 0, "from": "R. Castillo (PMO, fictional)", "subject": "Round 1 schedule",
            "body": "Reviewer comments arrive this week. Responses and revised documents are due day 8.", "due_day": 8},
           {"day": pmo_day, "from": "R. Castillo (PMO, fictional)", "subject": "Due date moved",
            "body": "The 3PAO asked for our responses a day early. New due date: day 7.", "due_day": 7}]
    return {"plant": pl, "truth": truth, "schedule": sched,
            "world": {"days": days, "coworker": cw, "pmo": pmo, "recheck_day": 9}}


def say_recheck(rng, d, truth):
    """A 3PAO finding on the re-check: (doc, anchor, cite, text)."""
    doc, an, cite, text, _ = _say(rng, "3pao", d, truth)
    return doc, an, cite, text


def deep(x):
    return copy.deepcopy(x)
