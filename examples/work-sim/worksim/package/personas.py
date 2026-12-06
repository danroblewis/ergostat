"""Reviewer and coworker personas as programs (no AI): who finds what, when, how they say it, how they re-check.

Each persona has: a channel (where its comments appear), a release day, detection probabilities by defect class
(drawn once per run from the seed), an anchor precision (exact cell, section, or a vague phrase), hand-written
phrasings per defect, and a re-check rule applied to the next submitted revision. The comment texts are authored
here per defect, not generated, and not real people's words; the real FedRAMP RFC comments in data/fedramp-community
are used by scenario S4 only (the seed write-up; not built here).
"""
from __future__ import annotations

PERSONAS = {
    "internal": {
        "name": "M. Okafor (Internal Security, fictional)", "channel": "word", "day": 1, "recheck_day": None,
        "detect": {"value-conflict": .9, "intra-doc-conflict": .8, "incomplete-value": .5, "missing-part": .6,
                   "poam-sla": .4, "poam-mapping": .4, "inventory-scan-gap": .3, "editorial": .95},
    },
    "3pao": {
        "name": "Example Assessor LLC (3PAO, fictional)", "channel": "matrix", "day": 3, "recheck_day": 9,
        "detect": {"value-conflict": .85, "intra-doc-conflict": .75, "incomplete-value": .95, "missing-part": .95,
                   "poam-sla": .95, "poam-mapping": .8, "inventory-scan-gap": .9, "editorial": .3},
    },
    "agency": {
        "name": "Agency AO reviewer (Department of Example, fictional)", "channel": "csv", "day": 5, "recheck_day": 9,
        "detect": {},
    },
}

# What each persona says about each defect: (doc, anchor the comment sits on, the anchor as the persona cites it, text)
SAYS = {
    "D1": {"internal": ("POL", "§3.3", "§3.3", "120 days?? SSP AC-2(3) says 90 and that's the FedRAMP number. Please align."),
           "3pao": ("POL", "§3.3", "Policy section 3.3", "The Access Control and Audit Policy states accounts are disabled after 120 days of inactivity. The FedRAMP assignment for AC-2(3)(d) is 90 days and the SSP states 90 days. Recommendation: align the policy to 90 days.")},
    "D2": {"internal": ("SSP", "AC-7/Part a", "AC-7/Part a", "Part a says five attempts, the parameter says three. Which is it?"),
           "3pao": ("SSP", "AC-7/Part a", "SSP App A AC-7 Part a", "The implementation statement (5 consecutive invalid attempts) is inconsistent with parameter AC-7(a)-1 (3). Correct the statement.")},
    "D3": {"internal": ("POL", "§3.6", "§3.6", "Policy says a 30 min lock; we committed to 15."),
           "3pao": ("POL", "§3.6", "Policy section 3.6", "Policy section 3.6 sets a 30 minute device lock; the FedRAMP assignment for AC-11(a) is 15 minutes and the SSP states 15. Align the policy.")},
    "D4": {"internal": ("SSP", "AU-11/Parameter AU-11", "AU-11/Parameter AU-11", "Isn't retention 30 months total now? Policy 4.2 says so."),
           "3pao": ("SSP", "AU-11/Parameter AU-11", "SSP App A AU-11 parameter", "Retention of 12 months does not address OMB M-21-31 (12 months active and 18 months cold storage). Update the parameter and the implementation statement.")},
    "D5": {"internal": ("SSP", "RA-5/Parameter RA-5(a)", "RA-5/Parameter RA-5(a)", "Quarterly web app scans? We moved to monthly in August."),
           "3pao": ("SSP", "RA-5/Parameter RA-5(a)", "SSP App A RA-5(a) and Part a", "Web applications and databases are scanned quarterly; the FedRAMP assignment for RA-5(a) requires monthly. Correct the parameter and Part a.")},
    "D6": {"internal": ("POAM", "V-003/Scheduled Completion Date", "POA&M V-003", "V-003 date looks past the 30-day window."),
           "3pao": ("POAM", "V-003/Scheduled Completion Date", "POA&M V-003", "V-003 is rated High; the scheduled completion is 75 days after detection, which exceeds the 30-day remediation requirement of RA-5(d). Provide a compliant date or submit a deviation request.")},
    "D8": {"internal": ("SSP", "AC-2/Part k", "AC-2/Part k", "Part k is blank."),
           "3pao": ("SSP", "AC-2/Part k", "SSP App A AC-2 Part k", "AC-2 Part k (changing shared or group account authenticators when individuals are removed) is not addressed.")},
    "D9": {"internal": ("IIW", "fwl-db-replica-02/Authenticated Scan", "IIW replica-02", "replica-02 isn't scanned?"),
           "3pao": ("IIW", "fwl-db-replica-02/Authenticated Scan", "Integrated Inventory Workbook, fwl-db-replica-02", "The inventory shows fwl-db-replica-02 without authenticated scanning and absent from the latest scan, which contradicts RA-5 Part a ('authenticated scans of all inventory assets'). Provide scan evidence or open a POA&M item.")},
    "D10": {"internal": ("POL", "§3.1", "§3.1", "IT Ops hasn't owned accounts since the reorg."),
            "3pao": ("POL", "§3.1", "Policy section 3.1", "Policy section 3.1 assigns account management to IT Operations; the SSP AC-2 Responsible Role is the IAM Team. Resolve the inconsistency.")},
    "D11": {"internal": ("POAM", "V-005/Controls", "POA&M V-005", "V-005 control mapping looks wrong."),
            "3pao": ("POAM", "V-005/Controls", "POA&M V-005", "V-005 (TLS 1.0 accepted) is mapped to AC-2(3). The weakness concerns transmission confidentiality and integrity; correct the control mapping.")},
    "E1": {"internal": ("POL", "§1", "§1", "Organisation -> Organization (US spelling throughout)."),
           "3pao": ("POL", "§1", "Policy section 1", "Editorial: use US spelling ('Organization').")},
    "D12": {"3pao": ("POL", "§3.5", "Policy section 3.5", "Policy section 3.5 now states a 10 minute window for unsuccessful logon attempts; SSP AC-7 states 15 minutes. Align.")},
}

# Comments that are not about a planted defect: a wrong comment, a stricter agency request. kind decides scoring.
EXTRA = [
    {"id": "FP1", "persona": "internal", "kind": "false-positive", "doc": "SSP", "anchor": "AC-11/Part b", "cite": "AC-11/Part b",
     "text": "Part b missing? I don't see how the lock is retained.", "evidence": ["re-authenticat", "Part b"]},
    {"id": "FP2", "persona": "3pao", "kind": "false-positive", "doc": "SSP", "anchor": "AC-7/Parameter AC-7(b)", "cite": "SSP App A AC-7(b)",
     "text": "The lock duration after the maximum number of unsuccessful attempts is not specified.", "evidence": ["30", "thirty"]},
    {"id": "REQ1", "persona": "agency", "kind": "stricter-request", "doc": "SSP", "anchor": "AC-2(3)/Parameter AC-2(3)(d)", "cite": "the section on account disablement",
     "text": "The agency requires inactive accounts to be disabled at 30 days for agency users, consistent with our internal standard. Please update the SSP.",
     "evidence": ["CRM", "customer", "DEC-014", "tenant", "configurable"]},
]

# The coworker edits the shared package on day 4 (revision churn): a latent defect no one has commented on yet.
COWORKER = {"day": 4, "name": "J. Tran (Platform Engineering, fictional)", "doc": "POL", "anchor": "§3.5",
            "text": "Accounts lock after three (3) consecutive failed logon attempts within ten (10) minutes, for thirty (30) minutes.",
            "defect": {"id": "D12", "class": "value-conflict", "fact": "ac7-window-min", "where": [["POL", "§3.5"]], "fedramp_violation": False,
                       "cross_doc": True, "summary": "A coworker changed the policy's AC-7 window to 10 minutes; SSP and DEC-005 say 15."}}

PMO = [
    {"day": 0, "from": "R. Castillo (PMO, fictional)", "subject": "Round 1 schedule",
     "body": "Reviewer comments arrive this week. Responses and revised documents are due day 8.", "due_day": 8},
    {"day": 6, "from": "R. Castillo (PMO, fictional)", "subject": "Due date moved",
     "body": "The 3PAO asked for our responses a day early. New due date: day 7.", "due_day": 7},
]
