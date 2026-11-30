"""Story 1 at 15 minutes: the four AWS simulators' project, seeded at the mockups' moment, with no AI called and no
block run. ``build(dest)`` copies the project into dest and writes its record:

- about 18k aws.eventbridge events from the simulators in batch mode (seeds 1 to 4, --speed 60), six and a quarter
  hours of AWS time, recorded as the live run records them: the backfill at the run's start, the rest as delivered;
- the unexplained-events items modelling raises for them (two of them moved on: sent back, reviewing);
- three model changes (one accepted, one sent back, one under review), and a fourth, the fixer's goal suggested on the
  chain of task (tasks-pending-held, kind control), passed by the judge: the one decision waiting in the Inbox;
- two drafter sessions with their transcripts (one finished, one running);
- fifteen minutes of stock readings, stepped every 30 s (60 s for the flows).

The run started 15 minutes before ``now``; every record time lies between then and now.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from ergostat import model as mdl
from ergostat import transcripts as tr
from ergostat.inbox.entries import entries
from ergostat.numbers import chaindraft as cd
from ergostat.numbers import improve
from ergostat.numbers import proposals as pr
from ergostat.numbers import unexplained as ux
from ergostat.numbers import version as ver
from ergostat.numbers import yamledit as ye
from ergostat.store import Project

HERE = Path(__file__).resolve().parent
RUN = 15 * 60                     # the run's age at the moment shown
HISTORY = 6 * 3600 + RUN          # the AWS time the simulators cover
FEEDS = (("ec2-feed", "ec2_stream.py", 1), ("ebs-feed", "ebs_stream.py", 2),
         ("ecs-feed", "ecs_stream.py", 3), ("rds-feed", "rds_stream.py", 4))
UX = "ergostat.unexplained/"
DRAFT = "projections:\n  instance:\n    query: source == 'ec2-feed'\n    key: [account, region, instance_id]\n    time: data.time\n"


def _iso(t: float) -> str:
    return datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _when(s: str) -> float:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def _simulate(dest: Path, now: float) -> list[dict]:
    """Each feed's events, as the simulators print them, recorded at max(the run's start, AWS's time)."""
    start, t0 = _iso(now - HISTORY), now - RUN
    events = []
    with tempfile.TemporaryDirectory() as tmp:
        for source, script, seed in FEEDS:
            out = Path(tmp) / f"{source}.jsonl"
            cmd = [sys.executable, str(dest / script), "batch", "--seed", str(seed), "--speed", "60",
                   "--start", start, "--days", str(HISTORY / 86400), "--events", str(out),
                   "--expected", str(Path(tmp) / f"{source}.expected.json")]
            if source == "ec2-feed":
                cmd += ["--state", str(Path(tmp) / "ec2.json")]
            if source == "ebs-feed":
                cmd += ["--ec2", str(Path(tmp) / "ec2.json")]
            subprocess.run(cmd, check=True, cwd=tmp, capture_output=True)
            for n, raw in enumerate(out.read_text().splitlines()):
                w = json.loads(raw)
                at = min(now, max(t0 + (n % 400) / 100, _when(w["data"]["time"])))   # the backfill: its first 4 s
                events.append({"at": at, "type": w["event"], "source": source, "data": w["data"]})
    events.sort(key=lambda e: e["at"])
    return events


def _readings(p: Project, now: float) -> None:
    t0 = now - RUN

    def stepped(name, f, every=30):
        t = t0
        while t <= now:
            p.measurements.add(f"sensor/{name}.main", float(f((t - t0) / 60)), t)
            t += every

    stepped("unexplained-events", lambda m: 0 if m < 0.5 else (17500 if m < 7.5 else 9244 + int(m * 3)))
    stepped("pending-changes", lambda m: 1 if 2 <= m < 4 or 5 <= m < 6 or 9 <= m < 10 else 0)
    stepped("changes-testing", lambda m: 1 if 4 <= m < 5 or 6 <= m < 7 or 10 <= m < 11 else 0)
    stepped("passed-changes", lambda m: (1 if 5 <= m < 8 else 0) + (1 if 7 <= m < 7.5 else 0) + (1 if m >= 11 else 0))
    stepped("accepted-changes", lambda m: 1 if m >= 8 else 0)
    stepped("unanswered-requests", lambda m: 0)
    stepped("changes-made-by-drafter", lambda m: 1 if int(m) in (2, 5, 9) else 0, every=60)
    stepped("events-taken", lambda m: 8191 if 7.5 <= m < 8.5 else 0, every=60)
    # the fixer's chain of task (ergostat.yaml's system tasks): its stocks about the simulated cluster's levels (within
    # tasks-provisioning-held's 3), and every flow it drafted: the main path's moves a few an hour, the rest about one
    for state, f in (("provisioning", lambda m: int((m * 3) % 3)), ("pending", lambda m: int((m * 5) % 3)),
                     ("activating", lambda m: int((m * 7) % 2)), ("running", lambda m: 15 + int(3 * ((m * 7) % 3) / 3)),
                     ("deactivating", lambda m: int((m * 4) % 2)), ("stopping", lambda m: int((m * 6) % 2)),
                     ("deprovisioning", lambda m: int((m * 2) % 2)), ("stopped", lambda m: 936 + int(m * 2.5))):
        stepped(f"tasks-{state}", f)
    stepped("oldest-task-running", lambda m: 0.12 + 0.004 * (m % 6))      # hours: within tasks-running-on-time's 21 min
    main = {"tasks-arrived", "tasks-provisioning-to-pending", "tasks-pending-to-activating", "tasks-activating-to-running",
            "tasks-running-to-deactivating", "tasks-deactivating-to-stopping", "tasks-stopping-to-deprovisioning",
            "tasks-deprovisioning-to-stopped"}
    chain = sorted(n for n, x in p.model.spec.flows.items() if n.startswith("tasks-"))
    for i, name in enumerate(chain):
        stepped(name, (lambda m, i=i: 2 + (int(m * (2 + i % 4)) % 2)) if name in main else
                (lambda m, i=i: int(m * (1 + i % 3)) % 2), every=60)
    p.measurements.flush()


def build(dest: Path, now: float | None = None) -> Project:
    """The fixture's project in dest (emptied first), its record written at ``now`` (default: the present)."""
    now = time.time() if now is None else now
    t0 = now - RUN

    def at(m):                     # minutes after the run started
        return t0 + 60 * m

    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for f in HERE.glob("*_stream.py"):
        shutil.copy(f, dest)
    shutil.copy(HERE / "sim_common.py", dest)
    shutil.copy(HERE / "ergostat.yaml", dest)
    events = _simulate(dest, now)
    p = Project(mdl.load(dest))
    p.events.add_many(events)

    for _ in range(3):
        ux.update(p)
    # (raised as the first tick's backfill arrived, before they moved on: the sync's events recorded at that time)
    add = p.events.add
    p.events.add = lambda *a, **k: add(*a, **{"at": at(0.5), **k})
    try:
        ux.sync(p, now=at(0.5))
    finally:
        p.events.add = add
    # ecs-feed's events, explained by task at 8 min: its item's whole journey, the value stream's step-by-step ladder
    ecs = UX + "ecs0000001"
    for state, m, data in (("unexplained", 0.5, {"source": "ecs-feed", "type": "aws.eventbridge", "count": 8327}),
                           ("judging", 6, {"round": 1, "change": "ergostat.model-change/3a11c0"}), ("reviewing", 7, {"round": 1}),
                           ("explained", 8, {"count": 0, "latest": "written by policy (accept: all)"})):
        p.events.add(f"ergostat.unexplained.{state}", item=ecs, source="ergostat", at=at(m), data=data)
    for i in sorted(x for x in p.events.item_ids() if x.startswith(UX) and x != ecs):
        e = p.events.query(n=1, item=i)
        src = ((e[0].get("data") or {}).get("source")) if e else None
        # (each along modelling's path: drafted while unexplained, judged, reviewed; ec2-feed's sent back from review)
        if src == "ec2-feed":
            p.events.add("ergostat.unexplained.judging", item=i, source="ergostat", at=at(6),
                         data={"round": 1, "change": "ergostat.model-change/7f3a9c"})
            p.events.add("ergostat.unexplained.reviewing", item=i, source="ergostat", at=at(7.5), data={"round": 1})
            p.events.add("ergostat.unexplained.sent-back", item=i, source="ergostat", at=at(8.6),
                         data={"round": 2, "latest": "fold by the event's time", "change": "ergostat.model-change/7f3a9c"})
        if src == "ebs-feed":
            p.events.add("ergostat.unexplained.judging", item=i, source="ergostat", at=at(10),
                         data={"round": 1, "change": "ergostat.model-change/b41e07"})
            p.events.add("ergostat.unexplained.reviewing", item=i, source="ergostat", at=at(12),
                         data={"round": 1, "latest": "the judge passed it", "change": "ergostat.model-change/b41e07"})

    for cid, proj, made, steps in (("3a11c0", "task", 2, [("testing", 4), ("passed", 5), ("accepted", 8)]),
                                   ("7f3a9c", "instance", 5, [("testing", 6), ("passed", 7), ("reviewing", 7.5),
                                                              ("sent-back", 8.6)]),
                                   ("b41e07", "volume", 9, [("testing", 10), ("passed", 11), ("reviewing", 12)])):
        c = "ergostat.model-change/" + cid
        p.events.add("ergostat.model-change.made", item=c, source="drafter", at=at(made),
                     data={"title": f"projection {proj} drafted", "kind": "structure", "made_by": "drafter",
                           "drafted": {proj: DRAFT.replace("instance", proj)}})
        for s, m in steps:
            data = {}
            if s == "passed":
                data = {"verdict": {"verdict": "passed", "why": "all of its events taken", "by": "judge"}}
            if s == "sent-back":
                data = {"review": {"verdict": "revise", "summary": "two findings", "by": "model-reviewer",
                                   "findings": [{"check": "time", "says": "fold by the event's time"}]}}
            p.events.add(f"ergostat.model-change.{s}", item=c,
                         source="judge" if s != "sent-back" else "model-reviewer", at=at(m), data=data)

    def line(kind, content, uid, t, parent=None, usage=None, mid=None):
        msg = {"role": kind, "content": content}
        if usage:
            msg.update(usage=usage, id=mid, model="claude-haiku-4-5")
        return {"type": kind, "uuid": uid, "parentUuid": parent, "timestamp": _iso(t), "message": msg}

    for sid, start, end in (("drafter-d7c1", 2, 6.2), ("drafter-e02b", 12, None)):
        t = at(start)
        lines = [line("user", "### Requests (1)\n1. `source: ec2-feed`, 4,136 events", f"{sid}-u1", t + 1),
                 line("assistant", [{"type": "tool_use", "id": f"toolu_{sid}", "name": "Bash",
                                     "input": {"command": "ergostat events shape --source ec2-feed"}}],
                      f"{sid}-a1", t + 2, f"{sid}-u1", {"input_tokens": 200, "output_tokens": 180}, f"{sid}-m1"),
                 line("user", [{"type": "tool_result", "tool_use_id": f"toolu_{sid}",
                                "content": "detail-type text 2 values"}], f"{sid}-r1", t + 3, f"{sid}-a1"),
                 line("assistant", [{"type": "text", "text": "instance is **ready**."}], f"{sid}-a2", t + 4,
                      f"{sid}-r1", {"input_tokens": 10, "output_tokens": 60}, f"{sid}-m2")]
        run = p.events.add("agent.started", item="drafter", source="ergostat", at=t, data={"trigger": "schedule"})["id"]
        s = "session/" + sid
        p.events.add("session.started", item=s, source="drafter", causedby=run, at=t,
                     data={"role": "drafter", "model": "haiku"})
        seen = set()
        p.events.add_many([{**tr.line_event(s, json.dumps(x), n, "f.jsonl", seen, t + n), "source": "drafter"}
                           for n, x in enumerate(lines, 1)])
        if end:
            p.events.add("session.ran", item=s, source="drafter", at=at(end), data={"cost_usd": 0.38, "turns": 22})
            p.events.add("agent.ran", item="drafter", source="ergostat", causedby=run, at=at(end), data={"exit": 0})

    _readings(p, now)
    _decision(p, at(13))
    entries(p)                     # the Inbox worked out once: its waiting decision kept as an ergostat.inbox item
    return p


def _decision(p: Project, t: float) -> None:
    """One decision waiting for the owner: a goal on the chain the fixer suggested (a change of kind control, which no
    policy writes), checked, tested and passed by the judge, so the Inbox asks to accept or dismiss it."""
    goal = ["  tasks-pending-held:", "    stock: tasks-pending",
            "    hold: \"<= 2\"   # suggested from the record: the owner's to set", "    tolerance: 0", "    system: tasks",
            "    description: tasks waiting in pending, at most as many as the record held 90% of the time"]
    merged = ye.merge(cd._section_edits(p.model.path, {"goals": [goal]}))
    edit = merged.as_dict()
    raw = {"kind": "control", "title": "Goal tasks-pending-held: stock.tasks-pending <= 2 (suggested from the record)",
           "parts": ["stock.tasks-pending"], "edit": {"files": [edit]}, "confidence": 0.6,
           "reasons": [{"says": "a goal worth holding on task's chain: tasks waiting in pending, at most as many as the "
                                "record held 90% of the time; the setpoint is the owner's to set, suggested from the "
                                "record (p90 2, max 17, now 0)",
                        "evidence": "fit:stock.tasks-pending.r2"}]}
    # (recorded as improve.submit records a change it checked, without its check: the check replays and refits the
    #  model, a minute and more on this record, and says what is written here)
    pid = "c9d2e1"
    made = {**raw, "made_by": "fixer", "made_by_rung": "program", "made": t, "created": t, "run": None,
            "version": ver.version(p.model.spec), "structure": ver.structure(p.model.spec)}
    pr.event(p, pid, "made", made, source="fixer")
    reason = raw["reasons"][0]["says"]
    pr.event(p, pid, "checked", {
        "kind": "control", "said_kind": "control", "made_by": "fixer", "title": raw["title"], "confidence": 0.6,
        "parts": ["goal.tasks-pending-held", "stock.tasks-pending"], "touched": ["stock.tasks-pending"],
        "reasons": [{"says": reason, "evidence": ["fit:stock.tasks-pending.r2"], "supported": True}],
        "refused_reasons": [], "reason": reason, "edit": improve.stamped({"files": [edit], "diff": merged.diff()}, pid),
        "made_by_rung": "program",
        "method": "made by fixer (program); checked by ergostat on a scratch copy: compiled, checked, replayed and "
                  "refitted on the reference window"}, source="fixer")
    got = {"id": pid}
    pr.event(p, got["id"], "testing", source="judge")
    pr.event(p, got["id"], "passed", {"verdict": {"verdict": "passed", "why": "the fit no worse on the hold-out windows",
                                                  "by": "judge"}}, source="judge")
