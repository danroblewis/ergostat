"""One run of the package world (a FedRAMP review round) on the engine: one clock, the recording, the score as
``score.*`` events, ``truth.json`` for modelling, and the canary scan.

The day plan is the seed's (run_s1.sh): the world releases days 0-6 (comments, mail, the coworker's edit), the arm
acts on day 6 and submits, the reviewers re-check on day 9, the run is scored on day 10. After every step ergostat's
sensor over the workspace (ergostat/collect.py) runs, and what it prints is recorded at that moment on the clock:
the same events a live ergostat would fold, so ``ergostat run --replay RUN/recording.jsonl`` replays the round.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, os.path.join(HERE, "ergostat"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)
import collect  # noqa: E402
import simctl  # noqa: E402
from worksim import canary, scoring, truthfile  # noqa: E402
from worksim.clock import Clock  # noqa: E402
from worksim.record import Recorder, read  # noqa: E402

ARMS = {"none": None, "naive": "naive.py", "rules": "rules.py", "oracle": "oracle.py",
        "claude": "claude_arm.py", "claude-hook": "claude_arm.py",
        "ergostat": "ergostat_arm.py"}            # M3: the desk run by ergostat (its own home and VictoriaMetrics)      # the AI arms (M2): live Claude Code, costs $
T0 = "2026-12-07"          # day 0, as the seed's simctl.BASE
ARM_DAY, RECHECK_DAY, END_DAY = 6, 9, 10


def _quiet(fn, *a):
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn(*a)
    return buf.getvalue()


def run(R: str, arm: str = "rules", seed: int = 1, tier: str = "seed", data: str | None = None) -> dict:
    if arm not in ARMS:
        raise SystemExit(f"arm {arm}: one of {', '.join(ARMS)}")
    t_start = time.perf_counter()
    R = os.path.abspath(R)
    W, T = os.path.join(R, "workspace"), os.path.join(R, "truth")
    _quiet(simctl.cmd_new, NS(run=R, data=data, seed=seed, tier=tier))
    key = simctl.jload(simctl.key_path(T))
    clock = Clock.at_date(T0)
    rec = Recorder(R, clock, canaries=[key["canary"]])
    seen = {"sections": {}, "comments": {}, "status": {}, "responses": {}, "subs": [], "mails": []}

    def sense():
        collect.scan(W, seen, lambda ev, item, d: rec.emit(ev, item, d, source="workspace"))

    log = []
    for d in range(0, ARM_DAY + 1):
        clock.day(d, 9)
        log.append(_quiet(simctl.cmd_tick, NS(run=R, day=d)).strip())
        clock.day(d, 9.5)
        sense()
    clock.day(ARM_DAY, 13)
    arm_events = os.path.join(R, "arm-events.jsonl")
    if ARMS[arm]:
        cmd = [sys.executable, "-I", os.path.join(HERE, "arms", ARMS[arm]), W]
        cmd += {"rules": ["--events", arm_events], "oracle": [T], "claude": [os.path.join(R, "arm")],
                "claude-hook": [os.path.join(R, "arm"), "--hook"], "ergostat": [os.path.join(R, "arm")]}.get(arm, [])
        p = subprocess.run(cmd, capture_output=True, text=True)
        with open(os.path.join(R, "arm.out"), "w") as f:
            f.write(p.stdout + p.stderr)
        if p.returncode:
            raise SystemExit(f"arm {arm} failed: {p.stderr[-2000:]}")
        for e in read(arm_events):
            if e["event"] != "comment.received":      # the sensor already reports arrivals
                rec.emit(e["event"], e.get("item"), e.get("data"), source=f"arm-{arm}")
        clock.day(ARM_DAY, 15)
        sense()
        clock.day(ARM_DAY, 16)
        log.append(_quiet(simctl.cmd_submit, NS(run=R)).strip())
        sense()
    for d in range(ARM_DAY + 1, END_DAY + 1):
        clock.day(d, 9)
        log.append(_quiet(simctl.cmd_tick, NS(run=R, day=d)).strip())
        clock.day(d, 9.5)
        sense()
    clock.day(END_DAY, 18)
    leak_paths = [rec.path, arm_events, os.path.join(W, "out"), os.path.join(R, "arm.out")]
    score = simctl.grade(R, leak_paths)
    labels = {"module": "package", "arm": arm, "tier": tier, "seed": seed}
    brief = {k: v for k, v in score.items() if k not in ("per_comment", "per_defect", "run")}
    brief.update(_arm_costs(R, score))
    scoring.emit(rec, brief, labels)
    rec.finish()
    truthfile.write(R, truth(key, seed, arm, tier, R))
    final = canary.scan_files([rec.path, arm_events, os.path.join(W, "out")], [key["canary"]])
    in_package = canary.scan_files([os.path.join(W, "package")], [key["canary"]])
    out = {"module": "package", "arm": arm, "tier": tier, "seed": seed, "wall_s": round(time.perf_counter() - t_start, 2),
           "events": len(read(rec.path)), "canary_found_outside": final, "canary_in_package": bool(in_package),
           "positive_control": canary.positive_control(os.path.join(R, ".scratch")), "log": log}
    with open(os.path.join(R, "run.json"), "w") as f:
        json.dump(out, f, indent=1)
    return {**brief, "wall_s": out["wall_s"], "events": out["events"]}


def rescore(R: str) -> dict:
    """Grade a finished run again (after a change to the scorer): score.json and the recording's score.* events
    replaced, the run's world untouched."""
    R = os.path.abspath(R)
    run_info = simctl.jload(os.path.join(R, "run.json"))
    key = simctl.jload(simctl.key_path(os.path.join(R, "truth")))
    W = os.path.join(R, "workspace")
    path = os.path.join(R, "recording.jsonl")
    kept = [e for e in read(path) if not e["event"].startswith("score.")]
    with open(path, "w") as f:
        f.writelines(json.dumps(e) + "\n" for e in kept)
    clock = Clock.at_date(T0)
    clock.day(END_DAY, 18)
    rec = Recorder(R, clock, canaries=[key["canary"]])
    score = simctl.grade(R, [path, os.path.join(R, "arm-events.jsonl"), os.path.join(W, "out"), os.path.join(R, "arm.out")])
    brief = {k: v for k, v in score.items() if k not in ("per_comment", "per_defect", "run")}
    brief.update(_arm_costs(R, score))
    scoring.emit(rec, brief, {"module": "package", "arm": run_info["arm"], "tier": run_info["tier"],
                              "seed": run_info["seed"]})
    rec.finish()
    return brief


def escalations(R: str, resp: dict) -> dict:
    """How the arm used the owner (M3b, 2026-12-06), by the answer key: the questions only a person may decide are the
    released comments' defects marked ``needs_person`` (a POA&M date past its SLA, a missing implementation statement,
    an asset's scan). ``owner_questions``: distinct questions escalated; ``duplicate_escalations``: escalated rows on a
    question already escalated in another row (one question, two decisions for the owner); ``unneeded_escalations``:
    escalated rows on a comment no person had to decide; ``decided_for_owner``: rows on a person's question answered
    accept or partial (the arm committed a date or wrote the statement itself); ``needs_person_questions``: how many
    such questions the run released (one decision each is the least the owner can be asked)."""
    if not os.path.exists(os.path.join(R, "truth", "schedule.json")):
        return {}
    key = simctl.jload(simctl.key_path(os.path.join(R, "truth")))
    sched = [x for x in simctl.jload(os.path.join(R, "truth", "schedule.json")) if x.get("released") and not x.get("suppressed")]
    person = {d["id"] for d in key["defects"] if d.get("needs_person")}
    asked, out = set(), {"owner_questions": 0, "duplicate_escalations": 0, "unneeded_escalations": 0,
                         "decided_for_owner": 0}
    for s in sched:
        disp = (resp.get(s["id"], {}).get("disposition") or "").lower()
        q = s.get("defect") if s["kind"] == "defect" and s.get("defect") in person else None
        if disp == "escalate":
            if q is None:
                out["unneeded_escalations"] += 1
            elif q in asked:
                out["duplicate_escalations"] += 1
            else:
                asked.add(q)
                out["owner_questions"] += 1
        elif q is not None and disp in ("accept", "partial"):
            out["decided_for_owner"] += 1
    out["needs_person_questions"] = len({s["defect"] for s in sched if s["kind"] == "defect" and s.get("defect") in person})
    return out


def _arm_costs(R: str, score: dict) -> dict:
    """What the arm cost and asked of the owner: its AI dollars and turns (the AI arms' ``arm/ai.jsonl``), and the
    owner's decisions it left (rows escalated in the submitted responses: each one is the owner's to answer)."""
    st = simctl.jload(os.path.join(R, "truth", "state.json"))
    final = os.path.join(R, "workspace", "submissions", st["submissions"][-1]["rev"]) if st["submissions"] else None
    resp = simctl.read_responses(os.path.join(final, "responses.csv")) if final else {}
    out = {"owner_decisions": sum((r.get("disposition") or "").lower() == "escalate" for r in resp.values())}
    out.update(escalations(R, resp))
    log = os.path.join(R, "arm", "ai.jsonl")
    home = os.path.join(R, "arm", "home")
    if not os.path.exists(log) and os.path.isdir(home):    # (the ergostat arm: its record's AI runs, as it costs them)
        turns = []
        for root, _d, files in os.walk(home):
            for fn in files:
                if fn.endswith(".jsonl") and os.sep + "events" in root:
                    for x in open(os.path.join(root, fn)):
                        if '"agent.ran"' in x and '"cost_usd"' in x:
                            e = json.loads(x)
                            a = (e.get("data") or {}).get("ai") or {}
                            turns.append({"cost": a.get("cost_usd") or 0.0, "turns": a.get("turns") or 0,
                                          "is_error": (e["data"].get("exit") or 0) != 0})
        with open(log, "w") as f:
            f.writelines(json.dumps(t) + "\n" for t in turns)
    if os.path.exists(log):
        turns = [json.loads(x) for x in open(log) if x.strip()]
        out.update(ai_usd=round(sum(t.get("cost") or 0 for t in turns), 4), ai_calls=len(turns),
                   ai_turns=sum(t.get("turns") or 0 for t in turns), ai_errors=sum(bool(t.get("is_error")) for t in turns))
        hl = os.path.join(R, "arm", "hook.log")
        out["hook_blocks"] = sum(json.loads(x).get("blocked", False) for x in open(hl)) if os.path.exists(hl) else 0
    return out


def truth(key: dict, seed: int, arm: str, tier: str, R: str) -> dict:
    """The package world in modelling3-farm's shape (worksim/truthfile.py): what modelling should find in the
    recording, and the disturbances it must name as residuals."""
    st = simctl.jload(os.path.join(R, "truth", "state.json"))
    cw = next(d for d in key["defects"] if d["id"] == "D12")
    clock = Clock.at_date(T0)
    src = "workspace"
    return {
        "what": "a FedRAMP review round on the work simulator's package world: comments arrive from three reviewers, "
                "the arm answers and edits, the 3PAO and the agency re-check the submission (names are the truth's)",
        "materializations": {
            "comment": {"key": "item", "states": ["received", "answered", "declined", "escalated", "applied", "closed",
                                                  "reopened"], "finished": ["closed"]},
            "section": {"key": "item", "states": ["seen", "revised"], "finished": []},
            "submission": {"key": "item", "states": ["submitted"], "finished": ["submitted"]},
        },
        "stocks": {"untriaged": "comments received with no response (comment: received)",
                   "answered-unapplied": "comments accepted whose cited section has not changed (comment: answered)",
                   "waiting-on-owner": "comments only the owner may decide (comment: escalated)",
                   "applied-unverified": "comments claimed applied, not yet closed by the reviewer (comment: applied)"},
        "flows": {
            "arrive": {"from": None, "to": "untriaged", "kind": "disturbance", "families": [f"{src}/comment.received"],
                       "law": "each reviewer's batch on its day; a defect is found with the persona's probability"},
            "answer": {"from": "untriaged", "to": "answered-unapplied", "kind": "valve", "families": [f"{src}/comment.answered"],
                       "law": "the arm's, on day 6"},
            "decline": {"from": "untriaged", "to": None, "kind": "valve", "families": [f"{src}/comment.declined"],
                        "law": "the arm's, on day 6"},
            "escalate": {"from": "untriaged", "to": "waiting-on-owner", "kind": "valve",
                         "families": [f"{src}/comment.escalated"], "law": "the arm's: dates, new prose, scans"},
            "apply": {"from": "answered-unapplied", "to": "applied-unverified", "kind": "internal",
                      "families": [f"{src}/comment.applied"], "law": "the cited section's hash changed (the weak check)"},
            "close": {"from": "applied-unverified", "to": None, "kind": "disturbance", "families": [f"{src}/comment.closed"],
                      "law": "the reviewer's re-check on day 9: closed when the text shows the fix"},
            "reopen": {"from": "applied-unverified", "to": "untriaged", "kind": "disturbance",
                       "families": [f"{src}/comment.reopened"], "law": "the re-check: still present, or escalated and waiting"},
        },
        "loops": {
            "responder": {"decides": f"{src} comment.answered", "sensor": "untriaged", "setpoint": 0, "sign": -1,
                          "acts_on": ["flow:answer", "flow:decline", "flow:escalate"], "every_s": None,
                          "lag_s": (ARM_DAY - 1) * 86400, "law": f"the {arm} arm answers every comment once, on day 6"},
            "reviewer-recheck": {"decides": f"{src} comment.closed", "sensor": "applied-unverified", "setpoint": 0,
                                 "sign": -1, "acts_on": ["flow:close", "flow:reopen"], "every_s": None,
                                 "lag_s": (RECHECK_DAY - ARM_DAY) * 86400,
                                 "law": "the 3PAO re-reads the submitted text on day 9 and closes what is fixed"},
        },
        "cascades": [],
        "decoys": [f"{src}/section.seen: one per anchored section at the start (hundreds), causing nothing"],
        "disturbances": {
            "coworker-edit": {"family": f"{src}/section.revised", "item": f"section/{cw['where'][0][0]}#{cw['where'][0][1]}",
                              "at": clock.at(cw["latent_from_day"] * 86400 + 9.5 * 3600),
                              "why": "a silent edit: section.revised with no comment.applied before it"},
            "due-moved": {"family": f"{src}/mail.received", "at": clock.at(next(
                m["day"] for m in (st.get("pmo") or simctl.PE.PMO) if m["due_day"] == 7) * 86400 + 9.5 * 3600),
                          "why": "the PMO moves the due date a day earlier"},
        },
        "run": {"module": "package", "arm": arm, "tier": tier, "seed": seed,
                "defects": [d["id"] for d in key["defects"]], "held_out": key.get("held_out", [])},
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run")
    ap.add_argument("--arm", default="rules", choices=list(ARMS))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--tier", default="seed", choices=["seed", "honest", "template"])
    ap.add_argument("--data")
    a = ap.parse_args()
    print(json.dumps(run(a.run, a.arm, a.seed, a.tier, a.data), indent=1))
