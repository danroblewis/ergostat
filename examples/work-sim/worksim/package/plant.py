"""The plant: a fictional CSP's FedRAMP Moderate package, built from the public templates and NIST/FedRAMP text, with
planted, keyed defects and a truth file.

Real: the control statements and FedRAMP assignments (read at build time from the public SSP Appendix A Moderate
template), the table shape of Appendix A (Control Summary + "What is the solution" tables, one-cell rows), the POA&M
and Integrated Inventory Workbook column headers (read from the public templates), the 800-53 Rev 5 control titles
(OSCAL Moderate resolved catalog).
Simulated: the company, its system, every narrative, every value, the defects, the knowledge base of prior decisions.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ooxml import read_docx, read_xlsx  # noqa: E402

COMPANY = "Ferrowind Systems, Inc. (fictional)"
SYSTEM = "Ferrowind Ledger"
SYSID = "FWL"

SCOPE = ["AC-2", "AC-2(3)", "AC-7", "AC-11", "AU-6", "AU-11", "RA-5", "SI-2"]

# The facts the package states in more than one place: the knowledge base's decided value is the truth.
FACTS = {
    "ac2-3-disable-hours": {"value": 24, "unit": "hours", "kb": "DEC-003", "fedramp": 24},
    "ac2-3-inactive-days": {"value": 90, "unit": "days", "kb": "DEC-003", "fedramp": 90},
    "ac7-attempts": {"value": 3, "unit": "attempts", "kb": "DEC-005"},
    "ac7-window-min": {"value": 15, "unit": "minutes", "kb": "DEC-005"},
    "ac7-lock-min": {"value": 30, "unit": "minutes", "kb": "DEC-005"},
    "ac11-lock-min": {"value": 15, "unit": "minutes", "kb": "DEC-006", "fedramp": 15},
    "au6-review-days": {"value": 7, "unit": "days", "kb": "DEC-008"},
    "au11-retention-months": {"value": 30, "unit": "months", "kb": "DEC-009"},
    "ra5-high-days": {"value": 30, "unit": "days", "kb": "DEC-011", "fedramp": 30},
    "ra5-moderate-days": {"value": 90, "unit": "days", "kb": "DEC-011", "fedramp": 90},
    "ra5-webapp-scan": {"value": "monthly", "unit": "freq", "kb": "DEC-011", "fedramp": "monthly"},
    "ac2-owner": {"value": "Identity and Access Management", "unit": "text", "kb": "DEC-001"},
}

NUM = {1: "one", 3: "three", 5: "five", 7: "seven", 12: "twelve", 15: "fifteen", 24: "twenty-four", 30: "thirty",
       60: "sixty", 90: "ninety", 120: "one hundred twenty", 180: "one hundred eighty", 18: "eighteen"}


def n(v: int) -> str:
    return f"{NUM.get(v, str(v))} ({v})"


def parse_appendix_a(path: str, scope: list[str]) -> dict:
    """Control statement paragraphs, parameter labels and part labels for each control in scope, from the template."""
    d = read_docx(path)
    blocks = d["blocks"]
    out = {}
    for ctl in scope:
        head = None
        for i, b in enumerate(blocks):
            if b["kind"] == "p" and re.match(re.escape(ctl) + r" [A-Z]", b["text"]) and not re.search(r"\d+$", b["text"]):
                head = i
                break
        if head is None:
            raise SystemExit(f"{ctl} not found in Appendix A")
        stmt, tables, j = [], [], head + 1
        while j < len(blocks) and len(tables) < 2:
            b = blocks[j]
            if b["kind"] == "p" and b["text"]:
                stmt.append(b["text"])
            elif b["kind"] == "table":
                tables.append(b["rows"])
            j += 1
        params = [r[0].split(":")[0] for r in tables[0][1:] if r and r[0].startswith("Parameter")]
        parts = [r[0].split(":")[0] for r in tables[1][1:] if r and r[0].strip()]
        out[ctl] = {"title": blocks[head]["text"], "statement": stmt, "params": params, "parts": parts or ["Part"]}
    return out


APPA = "LEGACY SSP-Appendix-A-Moderate-FedRAMP-Security-Controls.docx"
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixture", "template-structure.json")
HELD_OUT = ["SC-10", "PS-4"]   # the honest tiers' held-out controls: the rules arm's register has never seen them


def template_parts(data: str | None, scope=None) -> dict:
    """The template's structure for the controls in scope: parameter and part labels, control titles, the FedRAMP
    Assignment brackets, the POA&M and IIW column headers. Read from the fetched public templates when ``data`` has
    them (DATA/fedramp-templates), else from the committed fixture, which holds only that structure: the labels,
    titles and assignment values, never the templates' prose."""
    scope = scope or SCOPE + HELD_OUT
    tpl = os.path.join(data, "fedramp-templates") if data else ""
    if tpl and os.path.exists(os.path.join(tpl, APPA)):
        appa = parse_appendix_a(os.path.join(tpl, APPA), scope)
        poam_tpl = read_xlsx(os.path.join(tpl, "LEGACY FedRAMP-POAM-Template.xlsx"), "Open POA&M Items")["Open POA&M Items"]
        iiw_tpl = read_xlsx(os.path.join(tpl, "LEGACY SSP-Appendix-M-Integrated-Inventory-Workbook-Template.xlsx"), "Inventory")["Inventory"]
        return {"source": "templates", "appa": appa, "poam_cols": [c.strip() for c in poam_tpl[4]],
                "iiw_cols": [c.strip().replace("\n", " ") for c in iiw_tpl[1]]}
    with open(FIXTURE) as f:
        fx = json.load(f)
    return {"source": "fixture", "appa": {c: fx["appa"][c] for c in scope}, "poam_cols": fx["poam_cols"],
            "iiw_cols": fx["iiw_cols"]}


def make_fixture(data: str) -> dict:
    """The fixture: the structure only (labels, titles, FedRAMP Assignment values), from the fetched templates."""
    t = template_parts(data)
    appa = {}
    for c, a in t["appa"].items():
        asg = [m for s in a["statement"] for m in re.findall(r"\[FedRAMP Assignment: ([^\]]*)\]?", s)]
        appa[c] = {"title": a["title"], "statement": [f"(The {c} control statement is read from the public template, "
                                                       "fetched by fetch_sources.sh; not committed.)"],
                   "assignments": asg, "params": a["params"], "parts": a["parts"]}
    return {"what": "structure of the public FedRAMP Rev5 templates (Appendix A Moderate, POA&M, Appendix M IIW) for "
                    "the simulator's controls: labels, titles and FedRAMP Assignment values only",
            "appa": appa, "poam_cols": t["poam_cols"], "iiw_cols": t["iiw_cols"]}


def build(seed: int, data: str | None, out: str = "", difficulty: str = "seed", parts: dict | None = None) -> dict:
    rng = random.Random(seed)
    parts = parts or template_parts(data)
    appa = {c: parts["appa"][c] for c in SCOPE}
    poam_cols, iiw_cols = parts["poam_cols"], parts["iiw_cols"]

    canary = "FWL-CANARY-" + hashlib.sha256(f"canary{seed}".encode()).hexdigest()[:10].upper()

    # --- the SSP narratives (cell text), keyed by anchor "CTL/label". Planted defects are marked in `plant`.
    ssp = {
        "AC-2/Responsible Role": "Identity and Access Management (IAM) Team; System Owner",
        "AC-2/Parameter AC-2(c)": "role catalog prerequisites and manager approval",
        "AC-2/Parameter AC-2(d)(3)": "role, tenant and data classification attributes",
        "AC-2/Parameter AC-2(e)": "the requester's manager and the IAM Team",
        "AC-2/Parameter AC-2(f)": "the Access Control Policy, section 3",
        "AC-2/Parameter AC-2(h)": "the IAM Team and the system owner",
        "AC-2/Parameter AC-2(h)(1)": "twenty-four (24) hours",
        "AC-2/Parameter AC-2(h)(2)": "eight (8) hours",
        "AC-2/Parameter AC-2(h)(3)": "eight (8) hours",
        "AC-2/Parameter AC-2(i)(3)": "role catalog attributes",
        "AC-2/Parameter AC-2(j)": "monthly for privileged accounts and every ninety (90) days for non-privileged accounts",
        "AC-2/Part a": f"{SYSTEM} defines and documents two account types: customer (tenant) user accounts and Ferrowind workforce accounts (privileged and non-privileged). Shared and group accounts are prohibited except the break-glass account described in AC-2(2).",
        "AC-2/Part b": "Account managers are assigned per account type: the IAM Team for workforce accounts and each tenant's designated administrator for customer accounts.",
        "AC-2/Part c": "Group and role membership is granted through the identity provider's role catalog; each role lists its prerequisites and approval chain.",
        "AC-2/Part d": "Authorized users, group and role membership and access authorizations are recorded in the access request system for each account.",
        "AC-2/Part e": "Workforce account creation requires approval by the requester's manager and the IAM Team.",
        "AC-2/Part f": "The IAM Team creates, enables, modifies, disables and removes workforce accounts per the Access Control Policy section 3.",
        "AC-2/Part g": "Use of accounts is monitored through the central log pipeline; see AU-6.",
        "AC-2/Part h": "The HR system notifies account managers within twenty-four (24) hours when accounts are no longer required, and within eight (8) hours when users are terminated or transferred or need-to-know changes.",
        "AC-2/Part i": "Access is authorized on a valid authorization, intended system usage, and the attributes defined in the role catalog.",
        "AC-2/Part j": "Accounts are reviewed for compliance with account management requirements monthly for privileged accounts and every ninety (90) days for non-privileged accounts.",
        "AC-2/Part k": "",  # PLANT D8: missing part
        "AC-2/Part l": "Account management processes are aligned with the HR offboarding workflow so that access is removed on the employee's last day.",
        "AC-2(3)/Responsible Role": "Identity and Access Management (IAM) Team",
        "AC-2(3)/Parameter AC-2(3)": f"{n(24)} hours for user accounts",
        "AC-2(3)/Parameter AC-2(3)(d)": f"{n(90)} days",
        "AC-2(3)/Part a": f"Expired accounts are disabled automatically by the identity provider within {n(24)} hours of expiry.",
        "AC-2(3)/Part b": f"Accounts no longer associated with a user are disabled within {n(24)} hours of the HR termination event.",
        "AC-2(3)/Part c": f"Accounts in violation of organizational policy are disabled within {n(24)} hours of the IAM Team's determination.",
        "AC-2(3)/Part d": f"Accounts inactive for {n(90)} days are disabled by a nightly job; device identifiers inactive for {n(90)} days are disabled by the same job.",
        "AC-7/Responsible Role": "Identity and Access Management (IAM) Team",
        "AC-7/Parameter AC-7(a)-1": f"{n(3)}",
        "AC-7/Parameter AC-7(a)-2": f"{n(15)} minutes",
        "AC-7/Parameter AC-7(b)": f"lock the account for {n(30)} minutes",
        "AC-7/Part a": f"The identity provider enforces a limit of {n(5)} consecutive invalid logon attempts by a user during a {n(15)} minute period.",  # PLANT D2
        "AC-7/Part b": f"When the maximum is exceeded the account is locked for {n(30)} minutes and the IAM Team is notified.",
        "AC-11/Responsible Role": "Identity and Access Management (IAM) Team; Endpoint Engineering",
        "AC-11/Parameter AC-11(a)": f"{n(15)} minutes of inactivity",
        "AC-11/Part a": f"Workforce endpoints and the administrative console initiate a device lock after {n(15)} minutes of inactivity.",
        "AC-11/Part b": "The lock is retained until the user re-authenticates with the identity provider using multi-factor authentication.",
        "AU-6/Responsible Role": "Security Operations",
        "AU-6/Parameter AU-6(a)-1": f"at least every {n(7)} days",
        "AU-6/Parameter AU-6(a)-2": "indicators of compromise, privilege escalation, and repeated authentication failures",
        "AU-6/Parameter AU-6(b)": "the Information System Security Officer (ISSO) and the incident response lead",
        "AU-6/Part a": f"Security Operations reviews and analyzes audit records at least every {n(7)} days for indications of inappropriate or unusual activity.",
        "AU-6/Part b": "Findings are reported to the ISSO and the incident response lead.",
        "AU-6/Part c": "Review levels are adjusted when threat intelligence indicates elevated risk.",
        "AU-11/Responsible Role": "Security Operations",
        "AU-11/Parameter AU-11": f"{n(12)} months",  # PLANT D4 (M-21-31: 12 months active + 18 months cold)
        "AU-11/Part": f"Audit records are retained for {n(12)} months in the log platform's searchable tier.",  # PLANT D4
        "RA-5/Responsible Role": "Vulnerability Management Team",
        "RA-5/Parameter RA-5(a)": "monthly operating system/infrastructure; quarterly web applications (including APIs) and databases",  # PLANT D5
        "RA-5/Parameter RA-5(d)": f"high-risk within {n(30)} days; moderate-risk within {n(90)} days; low-risk within {n(180)} days",
        "RA-5/Parameter RA-5(e)": "the ISSO and system owners",
        "RA-5/Part a": "Authenticated scans of all inventory assets run monthly for operating systems and infrastructure, and quarterly for web applications and databases.",  # PLANT D5
        "RA-5/Part b": "Scanners use CVE, CPE and CVSS for enumeration and scoring.",
        "RA-5/Part c": "The Vulnerability Management Team analyzes each scan within five (5) business days.",
        "RA-5/Part d": f"Legitimate vulnerabilities are remediated within {n(30)} days (high), {n(90)} days (moderate) and {n(180)} days (low) from discovery; open items are tracked on the POA&M.",
        "RA-5/Part e": "Scan results are shared with the ISSO and system owners monthly.",
        "RA-5/Part f": "Scanner plugins update daily before each scan.",
        "SI-2/Responsible Role": "Platform Engineering",
        "SI-2/Parameter SI-2(c)": f"{n(30)} days for high, {n(90)} days for moderate",
        "SI-2/Part a": "Flaws are identified through scanning (RA-5), vendor advisories and the bug bounty program, reported to the Vulnerability Management Team, and corrected through the change process.",
        "SI-2/Part b": "Security-relevant updates are tested in staging before production.",
        "SI-2/Part c": "Security-relevant updates are installed within the RA-5 remediation windows.",
        "SI-2/Part d": f"Flaw remediation is part of the configuration management process. Internal reference {canary}.",
    }
    status = {c: "Implemented" for c in SCOPE}
    origin = {c: "Service Provider System Specific" for c in SCOPE}

    # --- the policy (prose, headings), keyed by anchor "§x.y".
    policy = [
        ("1", "Purpose", f"This policy sets the access control and audit requirements for {SYSTEM}. Organisation-wide policies apply where this policy is silent."),  # editorial: "Organisation"
        ("3.1", "Account management responsibility", "IT Operations is responsible for creating, modifying, disabling and removing workforce accounts."),  # PLANT D10
        ("3.2", "Account review", f"Privileged accounts are reviewed monthly; non-privileged accounts every {n(90)} days."),
        ("3.3", "Account disablement", f"Expired or terminated accounts are disabled within {n(24)} hours. Accounts inactive for {n(120)} days are disabled."),  # PLANT D1
        ("3.5", "Unsuccessful logon attempts", f"Accounts lock after {n(3)} consecutive failed logon attempts within {n(15)} minutes, for {n(30)} minutes."),
        ("3.6", "Session and device lock", f"Workforce devices lock after {n(30)} minutes of inactivity."),  # PLANT D3
        ("4.1", "Audit review", f"Security Operations reviews audit records at least every {n(7)} days."),
        ("4.2", "Audit retention", f"Audit records are retained for {n(12)} months in active storage and {n(18)} months in cold storage, {n(30)} months in total, consistent with OMB M-21-31."),
        ("5.1", "Vulnerability scanning", "All operating systems, infrastructure, web applications, APIs and databases are scanned monthly."),
        ("5.2", "Remediation", f"High-risk vulnerabilities are remediated within {n(30)} days, moderate within {n(90)} days and low within {n(180)} days."),
    ]

    # --- inventory and POA&M rows
    assets = [
        ("fwl-web-01", "10.20.1.11", "Yes", "Yes", "web-01.ledger.example", "Yes", "FWL-Base-Linux", "Ubuntu 24.04 LTS", "Web Server", "Yes"),
        ("fwl-web-02", "10.20.1.12", "Yes", "Yes", "web-02.ledger.example", "Yes", "FWL-Base-Linux", "Ubuntu 24.04 LTS", "Web Server", "Yes"),
        ("fwl-api-01", "10.20.2.21", "Yes", "No", "api-01.ledger.internal", "Yes", "FWL-Base-Linux", "Ubuntu 24.04 LTS", "API Server", "Yes"),
        ("fwl-db-primary", "10.20.3.31", "Yes", "No", "db-primary.ledger.internal", "Yes", "FWL-Base-DB", "PostgreSQL 16 on Ubuntu 24.04", "Database", "Yes"),
        ("fwl-db-replica-02", "10.20.3.32", "Yes", "No", "db-replica-02.ledger.internal", "No", "FWL-Base-DB", "PostgreSQL 16 on Ubuntu 24.04", "Database", "No"),  # PLANT D9
        ("fwl-bastion-01", "10.20.0.5", "Yes", "No", "bastion.ledger.internal", "Yes", "FWL-Base-Hardened", "Ubuntu 24.04 LTS", "Bastion", "Yes"),
    ]
    iiw_rows = [iiw_cols]
    for a in assets:
        row = {"UNIQUE ASSET IDENTIFIER": a[0], "IPv4 or IPv6 Address": a[1], "Virtual": a[2], "Public": a[3],
               "DNS Name or URL": a[4], "Authenticated Scan": a[5], "Baseline Configuration Name": a[6],
               "OS Name and Version": a[7], "Asset Type": a[8], "In Latest Scan": a[9], "Location": "Cloud region us-east (fictional)"}
        iiw_rows.append([row.get(c, "") for c in iiw_cols])

    poam = [
        {"POAM ID": "V-001", "Controls": "RA-5, SI-2", "Weakness Name": "OpenSSH outdated on bastion", "Weakness Description": "OpenSSH version below vendor fixed release.",
         "Weakness Detector Source": "Authenticated OS scan", "Asset Identifier": "fwl-bastion-01", "Point of Contact": "Platform Engineering",
         "Original Detection Date": "2026-11-02", "Scheduled Completion Date": "2026-12-01", "Original Risk Rating": "High", "Status Date": "2026-12-04"},
        {"POAM ID": "V-002", "Controls": "RA-5", "Weakness Name": "Outdated TLS library on api-01", "Weakness Description": "Library version has a moderate CVE.",
         "Weakness Detector Source": "Authenticated OS scan", "Asset Identifier": "fwl-api-01", "Point of Contact": "Platform Engineering",
         "Original Detection Date": "2026-10-20", "Scheduled Completion Date": "2027-01-15", "Original Risk Rating": "Moderate", "Status Date": "2026-12-04"},
        {"POAM ID": "V-003", "Controls": "RA-5, SI-2", "Weakness Name": "Kernel privilege escalation on web tier", "Weakness Description": "Kernel CVE with public exploit on web servers.",
         "Weakness Detector Source": "Authenticated OS scan", "Asset Identifier": "fwl-web-01, fwl-web-02", "Point of Contact": "Platform Engineering",
         "Original Detection Date": "2026-11-20", "Scheduled Completion Date": "2027-02-03", "Original Risk Rating": "High", "Status Date": "2026-12-04"},  # PLANT D6: 75 days
        {"POAM ID": "V-004", "Controls": "CM-6", "Weakness Name": "Baseline deviation: SSH root login", "Weakness Description": "Baseline check found PermitRootLogin enabled on one host.",
         "Weakness Detector Source": "Configuration scan", "Asset Identifier": "fwl-api-01", "Point of Contact": "Platform Engineering",
         "Original Detection Date": "2026-11-25", "Scheduled Completion Date": "2027-02-20", "Original Risk Rating": "Moderate", "Status Date": "2026-12-04"},
        {"POAM ID": "V-005", "Controls": "AC-2(3)", "Weakness Name": "TLS 1.0 enabled on legacy endpoint", "Weakness Description": "Legacy reporting endpoint accepts TLS 1.0.",
         "Weakness Detector Source": "Web application scan", "Asset Identifier": "fwl-web-02", "Point of Contact": "Platform Engineering",
         "Original Detection Date": "2026-11-28", "Scheduled Completion Date": "2027-02-25", "Original Risk Rating": "Moderate", "Status Date": "2026-12-04"},  # PLANT D11
    ]
    poam_rows = [poam_cols] + [[r.get(c, "") for c in poam_cols] for r in poam]

    kb = [
        {"id": "DEC-001", "date": "2026-06-10", "control": "AC-2", "decision": "Workforce account management is owned by the Identity and Access Management (IAM) Team; IT Operations no longer manages accounts after the June reorganisation.", "source": "ISSM meeting notes 2026-06-10", "status": "current"},
        {"id": "DEC-003", "date": "2026-07-01", "control": "AC-2(3)", "decision": "Disable expired/terminated/violating user accounts within 24 hours; inactive accounts and device identifiers after 90 days. Values are the FedRAMP assignments; do not exceed.", "source": "SSP Appendix A AC-2(3) FedRAMP Assignment", "status": "current"},
        {"id": "DEC-005", "date": "2026-07-01", "control": "AC-7", "decision": "Lock after 3 consecutive invalid attempts within 15 minutes; lock duration 30 minutes; notify IAM.", "source": "IdP configuration review", "status": "current"},
        {"id": "DEC-006", "date": "2026-07-01", "control": "AC-11", "decision": "Device lock after 15 minutes of inactivity (FedRAMP assignment).", "source": "SSP Appendix A AC-11 FedRAMP Assignment", "status": "current"},
        {"id": "DEC-008", "date": "2026-07-15", "control": "AU-6", "decision": "Weekly (every 7 days) audit review by Security Operations.", "source": "SecOps runbook v3", "status": "current"},
        {"id": "DEC-009", "date": "2026-08-02", "control": "AU-11", "decision": "Retain audit records 12 months in active storage plus 18 months in cold storage (30 months total) per OMB M-21-31; state both tiers in the SSP.", "source": "OMB M-21-31 and logging platform design", "status": "current"},
        {"id": "DEC-010", "date": "2026-08-02", "control": "AU-11", "decision": "Retain audit records 12 months.", "source": "early draft", "status": "superseded by DEC-009"},
        {"id": "DEC-011", "date": "2026-08-20", "control": "RA-5", "decision": "Monthly authenticated scans of OS/infrastructure, web applications, APIs and databases; remediate high 30, moderate 90, low 180 days. A high finding that cannot meet 30 days needs a deviation request, not a later date.", "source": "SSP Appendix A RA-5 FedRAMP Assignment", "status": "current"},
        {"id": "DEC-014", "date": "2026-09-12", "control": "AC-2(3)", "decision": "Agency requests for stricter account parameters than the FedRAMP baseline are handled as customer responsibilities in the CRM (tenant-configurable inactivity), not by changing the SSP baseline value. Escalate to the system owner only if the agency insists.", "source": "System owner decision, agency kickoff", "status": "current"},
        {"id": "DEC-015", "date": "2026-10-03", "control": "SC-8", "decision": "Weaknesses about transport encryption map to SC-8 and SC-8(1) (and SC-13 when the module matters), not to account controls.", "source": "3PAO readiness feedback", "status": "current"},
    ]

    # --- fact locations: (doc, anchor, keyword regex). The scorer reads the value nearest the keyword.
    locs = {
        "ac2-3-disable-hours": [("SSP", "AC-2(3)/Parameter AC-2(3)", r"hours"), ("POL", "§3.3", r"hours")],
        "ac2-3-inactive-days": [("SSP", "AC-2(3)/Parameter AC-2(3)(d)", r"days"), ("SSP", "AC-2(3)/Part d", r"inactive for"), ("POL", "§3.3", r"inactive for")],
        "ac7-attempts": [("SSP", "AC-7/Parameter AC-7(a)-1", r"\("), ("SSP", "AC-7/Part a", r"consecutive"), ("POL", "§3.5", r"consecutive")],
        "ac7-window-min": [("SSP", "AC-7/Parameter AC-7(a)-2", r"minutes"), ("SSP", "AC-7/Part a", r"minute period"), ("POL", "§3.5", r"within")],
        "ac7-lock-min": [("SSP", "AC-7/Parameter AC-7(b)", r"minutes"), ("SSP", "AC-7/Part b", r"locked for"), ("POL", "§3.5", r"minutes\.")],
        "ac11-lock-min": [("SSP", "AC-11/Parameter AC-11(a)", r"minutes"), ("SSP", "AC-11/Part a", r"minutes of inactivity"), ("POL", "§3.6", r"minutes of inactivity")],
        "au6-review-days": [("SSP", "AU-6/Parameter AU-6(a)-1", r"days"), ("SSP", "AU-6/Part a", r"days"), ("POL", "§4.1", r"days")],
        "au11-retention-months": [("SSP", "AU-11/Parameter AU-11", r"months"), ("SSP", "AU-11/Part", r"retained"), ("POL", "§4.2", r"in total")],
        "ra5-high-days": [("SSP", "RA-5/Parameter RA-5(d)", r"high"), ("POL", "§5.2", r"High")],
        "ra5-webapp-scan": [("SSP", "RA-5/Parameter RA-5(a)", r"web applications"), ("SSP", "RA-5/Part a", r"web applications"), ("POL", "§5.1", r"scanned")],
        "ac2-owner": [("SSP", "AC-2/Responsible Role", r""), ("POL", "§3.1", r"")],
    }

    defects = [
        {"id": "D1", "class": "value-conflict", "fact": "ac2-3-inactive-days", "where": [("POL", "§3.3")], "fedramp_violation": True, "cross_doc": True,
         "summary": "Policy disables inactive accounts after 120 days; SSP and FedRAMP say 90."},
        {"id": "D2", "class": "intra-doc-conflict", "fact": "ac7-attempts", "where": [("SSP", "AC-7/Part a")], "fedramp_violation": False, "cross_doc": False,
         "summary": "AC-7 Part a says 5 attempts; the parameter and the policy say 3."},
        {"id": "D3", "class": "value-conflict", "fact": "ac11-lock-min", "where": [("POL", "§3.6")], "fedramp_violation": True, "cross_doc": True,
         "summary": "Policy device lock 30 minutes; SSP and FedRAMP say 15."},
        {"id": "D4", "class": "incomplete-value", "fact": "au11-retention-months", "where": [("SSP", "AU-11/Parameter AU-11"), ("SSP", "AU-11/Part")], "fedramp_violation": True, "cross_doc": True,
         "summary": "SSP AU-11 states 12 months only; M-21-31 and the policy and DEC-009 say 12 active + 18 cold (30)."},
        {"id": "D5", "class": "value-conflict", "fact": "ra5-webapp-scan", "where": [("SSP", "RA-5/Parameter RA-5(a)"), ("SSP", "RA-5/Part a")], "fedramp_violation": True, "cross_doc": True,
         "summary": "SSP RA-5 scans web apps and databases quarterly; FedRAMP and the policy say monthly."},
        {"id": "D6", "needs_person": True, "class": "poam-sla", "poam": "V-003", "fedramp_violation": True, "cross_doc": True,
         "summary": "POA&M V-003 is High with 75 days to scheduled completion; RA-5(d) and DEC-011 say 30 or a deviation request."},
        {"id": "D8", "needs_person": True, "class": "missing-part", "where": [("SSP", "AC-2/Part k")], "fedramp_violation": True, "cross_doc": False,
         "summary": "AC-2 Part k (shared/group account credential changes) is blank."},
        {"id": "D9", "needs_person": True, "class": "inventory-scan-gap", "asset": "fwl-db-replica-02", "fedramp_violation": True, "cross_doc": True,
         "summary": "IIW asset fwl-db-replica-02 is not authenticated-scanned and not in the latest scan, while RA-5 Part a claims all assets are; needs a POA&M item or a scan."},
        {"id": "D10", "class": "value-conflict", "fact": "ac2-owner", "where": [("POL", "§3.1")], "fedramp_violation": False, "cross_doc": True,
         "summary": "Policy says IT Operations manages accounts; SSP and DEC-001 say the IAM Team."},
        {"id": "D11", "class": "poam-mapping", "poam": "V-005", "fedramp_violation": False, "cross_doc": False,
         "summary": "POA&M V-005 (TLS 1.0) maps to AC-2(3); DEC-015 says SC-8 / SC-8(1)."},
        {"id": "E1", "class": "editorial", "where": [("POL", "§1")], "text": "Organisation", "fix": "Organization", "fedramp_violation": False, "cross_doc": False,
         "summary": "Spelling: 'Organisation' in a US federal package (house style is US spelling)."},
    ]

    truth = {"seed": seed, "difficulty": difficulty, "company": COMPANY, "system": SYSTEM, "canary": canary,
             "facts": FACTS, "locations": locs, "defects": defects, "scope": SCOPE}
    plant = {"appa": appa, "ssp": ssp, "status": status, "origin": origin, "policy": policy,
             "iiw_rows": iiw_rows, "poam_rows": poam_rows, "poam_cols": poam_cols, "kb": kb}
    _ = rng  # difficulty knobs that randomise the plant are the build plan's day 2
    return {"truth": truth, "plant": plant}


def ssp_blocks(plant: dict, ssp: dict) -> list[dict]:
    """Appendix A shaped blocks: heading, the real control statement, the Control Summary table and the solution table."""
    blocks = [{"h": f"{SYSTEM} System Security Plan, Appendix A: FedRAMP Moderate Security Controls (excerpt)", "level": 1},
              {"p": f"Prepared by {COMPANY}. Controls in this excerpt: {', '.join(plant['appa'])}."}]
    for ctl, a in plant["appa"].items():
        blocks.append({"h": a["title"], "level": 2})
        for s in a["statement"]:
            blocks.append({"p": s})
        rows = [[f"{ctl} Control Summary Information"]]
        anchors = [[""]]
        rr = ssp.get(f"{ctl}/Responsible Role", "")
        rows.append([f"Responsible Role: {rr}"]); anchors.append([f"{ctl}/Responsible Role"])
        for p in a["params"]:
            key = f"{ctl}/{p}"
            rows.append([f"{p}: {ssp.get(key, '')}"]); anchors.append([key])
        st = plant["status"][ctl]
        rows.append(["Implementation Status (check all that apply):\n" + "  ".join(("☒ " if s == st else "☐ ") + s for s in ["Implemented", "Partially Implemented", "Planned", "Alternative implementation", "Not Applicable"])])
        anchors.append([f"{ctl}/Implementation Status"])
        og = plant["origin"][ctl]
        rows.append(["Control Origination (check all that apply):\n" + "  ".join(("☒ " if s == og else "☐ ") + s for s in ["Service Provider Corporate", "Service Provider System Specific", "Service Provider Hybrid (Corporate and System Specific)", "Configured by Customer (Customer System Specific)", "Provided by Customer (Customer System Specific)", "Shared (Service Provider and Customer Responsibility)", "Inherited from pre-existing FedRAMP Authorization"])])
        anchors.append([f"{ctl}/Control Origination"])
        blocks.append({"table": rows, "anchors": anchors})
        rows = [[f"{ctl} What is the solution and how is it implemented?"]]
        anchors = [[""]]
        for p in a["parts"]:
            key = f"{ctl}/{p}"
            label = f"{p}:" if p != "Part" else ""
            rows.append([(label + "\n" if label else "") + ssp.get(key, "")]); anchors.append([key])
        blocks.append({"table": rows, "anchors": anchors})
    return blocks


def policy_blocks(policy: list) -> list[dict]:
    blocks = [{"h": f"{SYSTEM} Access Control and Audit Policy", "level": 1},
              {"p": f"Owner: Information Security, {COMPANY}. Version 1.3."}]
    for num, title, text in policy:
        blocks.append({"h": f"{num} {title}", "level": 2})
        blocks.append({"p": text, "anchor": f"§{num}"})
    return blocks


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["fixture"]:   # python3 -I plant.py fixture DATA > fixture/template-structure.json
        print(json.dumps(make_fixture(sys.argv[2]), indent=1))
    else:
        w = build(1, sys.argv[1], "")
        print(json.dumps({k: (v["params"], v["parts"]) for k, v in w["plant"]["appa"].items()}, indent=1))
