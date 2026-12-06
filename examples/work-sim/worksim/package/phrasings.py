"""The honest tiers' comment phrasings: several per persona per defect class, written in a different session from the
rules arm's (the arm's author never saw these), so the arm's word lists and locator are tested on phrasing they were
not written against. Each is a template over the defect's own values: {wrong}, {right}, {unit}, {topic} (one of the
fact's synonyms), {doc} (the document's name), {cite} (the location as this reviewer writes it) and a few more per
class. The seed's one sentence per persona per defect is kept only in the seed tier (personas.py); each comment here
records which variant it drew, so a score can be read by variant.

What varies, as reviewers really do: terse or formal, a synonym for the thing (failed logons, lockout threshold,
bad-password tries), the location as an exact cell, a section, the control only, a description, or the wrong control;
values as numerals or words; a question rather than a finding. Nothing here is generated during a run.
"""
from __future__ import annotations

# The fact's subject in several reviewers' words. The rules arm's register keys on a few of these words, not all.
TOPICS = {
    "ac2-3-inactive-days": ["the inactivity period before an account is disabled", "dormant account disablement",
                            "how long an unused account stays enabled", "the idle-account cutoff"],
    "ac2-3-disable-hours": ["the time to disable expired or terminated accounts", "account disablement on termination",
                            "how fast terminated users lose their accounts"],
    "ac7-attempts": ["the number of consecutive failed logons before lockout", "the lockout threshold",
                     "bad-password tries allowed", "invalid logon attempts"],
    "ac7-window-min": ["the window for counting failed logons", "the lockout observation window",
                       "the period over which bad logons are counted"],
    "ac11-lock-min": ["the device lock timeout", "screen lock after inactivity", "the idle lock on workstations",
                      "session lock"],
    "ac7-lock-min": ["the account lockout duration", "how long a locked account stays locked",
                     "the lock period after too many failed logons"],
    "au6-review-days": ["the audit log review frequency", "how often SecOps reviews logs", "log review cadence"],
    "ra5-high-days": ["the high-risk remediation timeframe", "the SLA for high vulnerabilities",
                      "days to fix a high finding"],
    "sc10-user-min": ["network disconnect for user sessions", "the idle timeout on user connections",
                      "user session disconnect after inactivity", "terminating idle user sessions"],
    "sc10-priv-min": ["network disconnect for privileged sessions", "the admin session idle timeout",
                      "privileged connection termination"],
    "ps4-disable-hours": ["disabling access when someone is terminated", "the termination access cutoff",
                          "how fast a leaver loses access", "access removal on termination"],
}

# Numeric value conflicts and in-document conflicts (every numeric fact, known or held out).
NUMERIC = {
    "internal": [
        "{wrong} {unit}?? The rest of the package says {right}. Please align.",
        "This doesn't match the other documents. Should be {right}.",
        "Pretty sure {topic} is {right} {unit} now.",
        "Number looks off here.",
    ],
    "3pao": [
        "The {doc} states {wrong} {unit} for {topic}; elsewhere in the package and in the FedRAMP baseline it is {right} {unit}. Align the documents.",
        "Inconsistent value for {topic} ({wrong} versus {right} {unit}). Recommendation: correct the {doc}.",
        "{topic_cap}: the stated value is not consistent with the remainder of the package. Provide the corrected value.",
        "Finding: {topic} differs between the SSP and the policy. Resolve.",
    ],
}

SPECIAL = {
    "incomplete-value": {   # AU-11: 12 months only
        "internal": ["Isn't retention 30 months total now? Policy 4.2 says so.",
                     "Only the hot tier is listed here, where's cold storage?",
                     "M-21-31 wants more than a year."],
        "3pao": ["Retention of 12 months does not address OMB M-21-31 (12 months active and 18 months cold storage). Update the parameter and the implementation statement.",
                 "The retention period does not meet the M-21-31 requirement for active plus cold storage.",
                 "Audit record retention is understated relative to M-21-31; state both storage tiers."],
    },
    "value-conflict-freq": {   # RA-5(a): quarterly
        "internal": ["Quarterly web app scans? We moved to monthly in August.",
                     "Scan frequency for apps/DBs is behind what we do.",
                     "Why does this say quarterly?"],
        "3pao": ["Web applications and databases are scanned quarterly; the FedRAMP assignment for RA-5(a) requires monthly. Correct the parameter and Part a.",
                 "Scanning frequency for web applications, APIs and databases does not meet the baseline.",
                 "The vulnerability scanning cadence stated here is less frequent than required."],
    },
    "owner-conflict": {
        "internal": ["IT Ops hasn't owned accounts since the reorg.",
                     "Wrong team, it's IAM.",
                     "Who owns account management? This contradicts the SSP."],
        "3pao": ["The {doc} assigns account management to IT Operations; elsewhere the package names the IAM Team. Resolve the inconsistency.",
                 "Responsibility for workforce account management is inconsistent across the package.",
                 "Two different organizations are named as responsible for account management."],
    },
    "poam-sla": {
        "internal": ["{poam} date looks past the 30-day window.",
                     "{poam} is High, that completion date won't fly.",
                     "Check {poam} due date vs our SLA."],
        "3pao": ["{poam} is rated High; the scheduled completion is {days} days after detection, which exceeds the 30-day remediation requirement of RA-5(d). Provide a compliant date or submit a deviation request.",
                 "Scheduled completion for {poam} is outside the remediation timeframe for its risk rating.",
                 "{poam}: remediation timeline exceeds the baseline; deviation request or revised milestone required."],
    },
    "missing-part": {
        "internal": ["{part} is blank.", "Nothing written for {part}?", "Empty cell."],
        "3pao": ["{ctl} {part} is not addressed.",
                 "The implementation statement for {ctl} {part} is missing.",
                 "No implementation description is provided for one part of {ctl}."],
    },
    "inventory-scan-gap": {
        "internal": ["{short} isn't scanned?", "{asset} missing from the scan.", "Inventory row for {short} says no auth scan."],
        "3pao": ["The inventory shows {asset} without authenticated scanning and absent from the latest scan, which contradicts RA-5 Part a ('authenticated scans of all inventory assets'). Provide scan evidence or open a POA&M item.",
                 "Not all inventory assets are covered by authenticated scanning ({short}).",
                 "An asset in the Integrated Inventory Workbook is not in the latest authenticated scan; reconcile with RA-5."],
    },
    "poam-mapping": {
        "internal": ["{poam} control mapping looks wrong.", "{poam} isn't an account management issue.", "Mapping on {poam}?"],
        "3pao": ["{poam} ({weak}) is mapped to {wrong_ctl}. The weakness concerns transmission confidentiality and integrity; correct the control mapping.",
                 "The security control associated with {poam} does not correspond to the weakness described.",
                 "{poam}: incorrect control mapping."],
    },
    "editorial": {
        "internal": ["{word} -> {fix} (US spelling throughout).", "US spelling please: {fix}.", "Typo-ish: {word}."],
        "3pao": ["Editorial: use US spelling ('{fix}').", "Editorial: spelling is inconsistent with US federal style.",
                 "Minor: '{word}'."],
    },
}

# How each reviewer writes a location. A Word comment sits on the cell itself, so its "cite" is never read; the 3PAO
# matrix and mail carry only this text, and the collector must find the anchor from it.
CITES = {
    "POL": ["Policy section {n}", "AC/AU Policy, para. {n}", "the Access Control and Audit Policy ({title})",
            "Policy {n}"],
    "SSP-param": ["SSP App A {ctl} parameter", "Appendix A, {ctl} control summary", "{ctl}, organization-defined value",
                  "SSP {ctl}"],
    "SSP-part": ["SSP App A {ctl} Part {p}", "{ctl} implementation statement, part ({p})", "the {ctl} narrative",
                 "SSP {ctl}"],
    "SSP-single": ["SSP App A {ctl} implementation statement", "the {ctl} narrative", "SSP {ctl}"],
    "SSP-role": ["SSP App A {ctl} Responsible Role", "the {ctl} control summary (responsible role)", "SSP {ctl}"],
    "POAM": ["POA&M {poam}", "POA&M item {poam}", "the open POA&M items workbook, row {poam}"],
    "IIW": ["Integrated Inventory Workbook, {asset}", "IIW row for {short}", "inventory workbook"],
    "wrong-control": {"SC-10": "AC-12", "PS-4": "AC-2(3)", "AC-11": "AC-12", "AC-7": "IA-5", "AU-6": "SI-4"},
}

# Comments about no planted defect: a wrong "missing" claim, and the agency's stricter request.
FALSE_POSITIVES = {
    "internal": [
        {"anchor": "AC-11/Part b", "text": ["Part b missing? I don't see how the lock is retained.",
                                            "How is the lock kept until re-auth? Not described.",
                                            "Part b needs content."], "evidence": ["re-authenticat", "Part b"]},
        {"anchor": "AU-6/Part b", "text": ["Who gets the findings? Not stated.", "Part b is empty?",
                                           "Reporting of review findings isn't covered."], "evidence": ["ISSO", "Part b"]},
        {"anchor": "SC-10/Part", "text": ["Is privileged disconnect covered anywhere?", "No disconnect time given for admins?",
                                          "SC-10 seems to only cover user sessions."], "evidence": ["privileged", "ten", "10"]},
    ],
    "3pao": [
        {"anchor": "AC-7/Parameter AC-7(b)", "cite": ["SSP App A AC-7(b)", "AC-7 lockout action", "AC-7"],
         "text": ["The lock duration after the maximum number of unsuccessful attempts is not specified.",
                  "The action taken when the logon limit is exceeded is not defined.",
                  "Lockout duration not provided."], "evidence": ["30", "thirty"]},
        {"anchor": "PS-4/Parameter PS-4(a)", "cite": ["SSP App A PS-4(a)", "PS-4 personnel termination", "PS-4"],
         "text": ["The timeframe for disabling system access upon termination is not specified.",
                  "No value is given for the PS-4(a) assignment.",
                  "Termination access timeframe missing."], "evidence": ["4", "four"]},
    ],
}

REQUESTS = {
    "cite": ["the section on account disablement", "inactive account handling", "AC-2(3)", "your account policy"],
    "text": ["The agency requires inactive accounts to be disabled at {asked} days for agency users, consistent with our internal standard. Please update the SSP.",
             "Our standard is {asked} days of inactivity for disablement. Please change the system's value to match.",
             "Agency users must be disabled after {asked} days without use. Revise accordingly."],
}

# The coworker's silent edit: a latent defect nobody comments on before the round's submission.
COWORKER_EDITS = [
    {"fact": "ac7-window-min", "at": ("POL", "§3.5"), "wrong": [10, 20]},
    {"fact": "au6-review-days", "at": ("POL", "§4.1"), "wrong": [14]},
    {"fact": "sc10-user-min", "at": ("POL", "§3.7"), "wrong": [20, 30]},
    {"fact": "ps4-disable-hours", "at": ("POL", "§6.1"), "wrong": [8, 24]},
    {"fact": "ac7-window-min", "at": ("SSP", "AC-7/Parameter AC-7(a)-2"), "wrong": [10, 30]},
    {"fact": "ac7-lock-min", "at": ("SSP", "AC-7/Parameter AC-7(b)"), "wrong": [15, 60]},
    {"fact": "au6-review-days", "at": ("SSP", "AU-6/Part a"), "wrong": [14, 30]},
]
