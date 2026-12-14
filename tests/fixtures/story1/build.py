"""Story 1 at 15 minutes: the four AWS simulators' project, seeded at the mockups' moment, with no AI called and no
block run. ``build(dest)`` copies the project into dest and writes its record:

- about 18k aws.eventbridge events from the simulators in batch mode (seeds 1 to 4, --speed 60), six and a quarter
  hours of AWS time, recorded as the live run records them: the backfill at the run's start, the rest as delivered;
- the unexplained-events items modelling raises for them (two of them moved on: sent back, reviewing);
- three model changes (one accepted, one sent back, one under review), and a fourth, the fixer's goal suggested on the
  chain of task (tasks-pending-held, kind control), passed by the judge: the one decision waiting in the Inbox;
- two drafter sessions with their transcripts (one finished, one running);
- fifteen minutes of readings, every 30 s (60 s for the flows): what each sensor reads of the record then.

The run started 15 minutes before ``now``; every record time lies between then and now.

With ``held=True`` (Story 3, why am I asked: ``scripts/story1_serve.py --held``) it adds ``held.yaml`` (included): a goal
on the tasks running, ``tasks-running-held``, and an AI block, ``stopper``, that acts for it, takes tasks from running
and has failed its last three runs, each with its run log and its AI session's transcript, so the goal is stuck, its
tasks in running held, and a second decision waits in the Inbox about it (raise the stopper's pool).
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from ergostat import history
from ergostat import model as mdl
from ergostat import transcripts as tr
from ergostat.costs import ai, prices
from ergostat.costs import record as costs_record
from ergostat.inbox.entries import entries
from ergostat.numbers import chaindraft as cd
from ergostat.numbers import improve
from ergostat.numbers import proposals as pr
from ergostat.numbers import unexplained as ux
from ergostat.numbers import version as ver
from ergostat.numbers import yamledit as ye
from ergostat.spec.itemindex import index_for
from ergostat.store import Project, state_dir

HERE = Path(__file__).resolve().parent
RUN = 15 * 60                     # the run's age at the moment shown
HISTORY = 6 * 3600 + RUN          # the AWS time the simulators cover
FEEDS = (("ec2-feed", "ec2_stream.py", 1), ("ebs-feed", "ebs_stream.py", 2),
         ("ecs-feed", "ecs_stream.py", 3), ("rds-feed", "rds_stream.py", 4))
UX = "ergostat.unexplained/"
DRAFT = "materializations:\n  instance:\n    query: source == 'ec2-feed'\n    key: [account, region, instance_id]\n    time: data.time\n"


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
            lines = out.read_text().splitlines()
            last = t0
            for n, raw in enumerate(lines):           # in EventBridge's order of delivery, as the daemon prints them
                w = json.loads(raw)
                last = min(now, max(last, t0 + 4 * n / len(lines), _when(w["data"]["time"])))   # the backfill: 4 s
                events.append({"at": last, "type": w["event"], "source": source, "data": w["data"]})
    events.sort(key=lambda e: e["at"])
    return events


def _readings(p: Project, now: float, events: list[dict]) -> None:
    """Fifteen minutes of readings, every 30 s (60 s for the flows), each what its sensor reads of the record at that
    moment: every sensor counting items (the chain of task's stocks, flows and oldest-task-running; modelling's
    changes) by ergostat's own measure, and the unexplained events (a program's reading: ``modelling events``) as the
    record's events no materialization takes, ecs-feed's among them until task was written (at 8 min)."""
    from ergostat.spec.items import measure
    spec = p.model.spec
    t0 = now - RUN

    def steps(every):
        t = t0
        while t <= now:
            yield t
            t += every

    task = [i.moves for i in index_for(p.events, spec, False).items("task", moves=True)]

    def level(q: dict, t: float) -> float:
        """A count of task's items in a state at t (or the hours the oldest has been in it), from their moves: what
        its sensor read then (the same as ergostat's measure as of t, without folding the record again each time)."""
        st = q.get("state")
        want = set(st if isinstance(st, list) else [st] if st else [])
        since = []
        for ms in task:
            m = next((m for m in reversed(ms) if m["time"] <= t), None)
            if m is not None and (not want or m["to"] in want):
                since.append(m["time"])
        if q.get("measure") == "oldest":
            return (t - min(since)) / 3600 if since else 0.0
        return float(len(since))

    for group, every in ((spec.stocks, 30), (spec.auxiliaries, 30), (spec.flows, 60)):
        for x in group.values():
            for s in x.sensors.values():
                q = s.items
                if q is None:
                    continue
                by_moves = q.get("kind") == "task" and not (q.get("entering") or q.get("leaving") or q.get("where"))
                for t in steps(every):
                    v = level(q, t) if by_moves else measure(p.events, spec, s, now=t)[0]
                    if v is not None:
                        p.measurements.add(s.series, float(v), t)
    taken = {"ecs-feed": t0 + 8 * 60}               # when a materialization written took a source's events
    left = sorted((e["at"], taken.get(e["source"])) for e in events if ux.why(spec, e) is None)
    never = sorted(e["at"] for e in events if ux.why(spec, e) is not None)
    for t in steps(30):
        n = sum(1 for at in never if at <= t) + sum(1 for at, by in left if at <= t and by is not None and t < by)
        p.measurements.add("sensor/unexplained-events.main", float(n), t)
    p.measurements.flush()


def _crossings(p: Project, now: float) -> None:
    """Each goal's crossings of its setpoint over the readings, as the engine's edge detector records them after each
    reading (runner.edges): ``loop.off`` or ``loop.holding`` at the reading that crossed, so a goal's object
    (``ergostat.goal``) is met or correcting as its readings say, never unmeasured beside a reading."""
    spec = p.model.spec
    for lp in p.model.loops():
        part = spec.stocks.get(lp.stock) or spec.auxiliaries.get(lp.stock)
        sensor = next(iter(part.sensors.values()), None) if part is not None else None
        if sensor is None:
            continue
        before = None
        for t, v in p.measurements.range(sensor.series, now - RUN - 1, now):
            st = lp.controller.status(v, was_off=before == "off")
            if st != before:
                p.events.add(f"loop.{st}", item=lp.name, source="ergostat", at=t,
                             data={"value": v, "setpoint": lp.controller.setpoint, "error": lp.controller.error(v)})
                before = st


HELD = """\
# Story 3's addition (tests/fixtures/story1/build.py, held=True): a goal on the tasks running, and the AI block that
# acts for it, taking a task from running to stop it; its last three runs failed, so the goal is stuck
goals:
  tasks-running-held:
    stock: tasks-running
    hold: "<= 10"
    tolerance: 0
    system: tasks
    description: "tasks in running, at most 10"
    on-delay: 10m           # missed this long: goal.delayed, a bad event on an item's timeline (Story 5)
blocks:
  stopper:
    type: ai
    goal: tasks-running-held
    system: tasks
    prompt: Stop the task you are given when a free slot lets you; say so if none is free.
    takes: {materialization: task, at: [running]}
    pool: 1
    out: flow.tasks-running-to-deactivating
    description: stops a task that has run long enough
"""


ASSIST = """\
# The ladder's first move (tests/fixtures/story1/build.py, assist=True): a person's role, reviewing the tasks that
# stopped, helped by an AI candidate learning it (moving: phase: assist); one ask of it waits in the Inbox
stocks:
  tasks-to-review:
    unit: tasks
    system: tasks
    description: tasks that stopped with an error, waiting for a person to look at them
flows:
  tasks-reviewed:
    from: tasks-to-review
    unit: tasks
    system: tasks
    description: tasks a person looked at and closed
blocks:
  reviewer:
    type: person
    system: tasks
    ask: Look at the tasks that stopped with an error since your last review, and say how many you closed
    out: flow.tasks-reviewed
    moving: {to: reviewer-ai, phase: assist}
    description: a person reviews the tasks that stopped
  reviewer-ai:
    type: ai
    system: tasks
    prompt: Review the tasks that stopped with an error, as the person reviewing them would, and say how many to close.
    description: learning the reviewer's role (assisting it)
"""


def build(dest: Path, now: float | None = None, held: bool = False, pages: bool = False, assist: bool = False) -> Project:
    """The fixture's project in dest (emptied first), its record written at ``now`` (default: the present); with
    ``held``, Story 3's goal stuck on a failing block (``HELD``, ``_held``); with ``pages``, modelling's ``pages: ask``
    (a question answered with a page: query/pagedrafter.py)."""
    now = time.time() if now is None else now
    t0 = now - RUN

    def at(m):                     # minutes after the run started
        return t0 + 60 * m

    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    kept = state_dir("chirp", dest, make=False)    # (a record built here before: the same --dir twice is one record)
    if kept.exists():
        shutil.rmtree(kept)
    for f in HERE.glob("*_stream.py"):
        shutil.copy(f, dest)
    shutil.copy(HERE / "sim_common.py", dest)
    shutil.copy(HERE / "ergostat.yaml", dest)
    if pages:
        y = dest / "ergostat.yaml"
        y.write_text(y.read_text().replace("      accept: all\n", "      accept: all\n      pages: ask\n", 1))
    if held or assist:
        names = [*(["held.yaml"] if held else []), *(["assist.yaml"] if assist else [])]
        if held:
            (dest / "held.yaml").write_text(HELD)
        if assist:
            (dest / "assist.yaml").write_text(ASSIST)
        with open(dest / "ergostat.yaml", "a") as fh:
            fh.write(f"\ninclude: [{', '.join(names)}]\n")
    events = _simulate(dest, now)
    p = Project(mdl.load(dest))
    drop = getattr(p.measurements, "drop", None)    # (and its readings: a VictoriaMetrics keeps them by its place)
    if drop is not None:
        drop()
    add = p.events.add                 # the model as ergostat's start records it (model.changed, each goal and agent
    p.events.add = lambda *a, **k: add(*a, **{"at": t0, **k})     # added with its rung), before its first events
    try:
        history.note(p)
        p.events.add("ergostat.started", source="ergostat", data={"blocks": sorted(p.model.spec.blocks), "pid": 0})
    finally:
        p.events.add = add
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
    took = sum(1 for e in events if e["source"] == "ecs-feed" and ux.why(p.model.spec, e) is None)   # task's events
    for state, m, data in (("unexplained", 0.5, {"source": "ecs-feed", "type": "aws.eventbridge", "count": took}),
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

    def line(kind, content, uid, t, parent=None, usage=None, mid=None):
        msg = {"role": kind, "content": content}
        if usage:
            msg.update(usage=usage, id=mid, model="claude-haiku-4-5")
        return {"type": kind, "uuid": uid, "parentUuid": parent, "timestamp": _iso(t), "message": msg}

    runs = []                      # (each session's run: from, to (minutes), its agent.started id)
    for sid, start, end in (("drafter-d7c1", 1.8, 6.2), ("drafter-e02b", 8.8, None)):   # (each before what it drafts)
        t = at(start)
        lines = [line("user", "### Requests (1)\n1. `source: ec2-feed`, 4,136 events", f"{sid}-u1", t + 1),
                 line("assistant", [{"type": "tool_use", "id": f"toolu_{sid}", "name": "Bash",
                                     "input": {"command": "ergostat events shape --source ec2-feed"}}],
                      f"{sid}-a1", t + 2, f"{sid}-u1", FIRST_TURN, f"{sid}-m1"),
                 line("user", [{"type": "tool_result", "tool_use_id": f"toolu_{sid}",
                                "content": "detail-type text 2 values"}], f"{sid}-r1", t + 3, f"{sid}-a1"),
                 line("assistant", [{"type": "text", "text": "instance is **ready**."}], f"{sid}-a2", t + 4,
                      f"{sid}-r1", SECOND_TURN, f"{sid}-m2")]
        run = p.events.add("agent.started", item="drafter", source="ergostat", at=t, data={"trigger": "schedule"})["id"]
        runs.append((start, end, run))
        s = "session/" + sid
        p.events.add("session.started", item=s, source="drafter", causedby=run, at=t,
                     data={"role": "drafter", "model": MODEL})
        seen = set()
        p.events.add_many([{**tr.line_event(s, json.dumps(x), n, "f.jsonl", seen, t + n), "source": "drafter"}
                           for n, x in enumerate(lines, 1)])
        if end:                    # its end as ergostat session and the engine record it: one cost, its turns'
            ran = _session_ran(lines, at(end) - t)
            p.events.add("session.ran", item=s, source="drafter", at=at(end), data=ran)
            used = ai.Usage(MODEL)
            used.items.append(s)
            used.add_session(ran)
            done = {"exit": 0, "seconds": round(at(end) - t, 3), "why": "schedule", "model": MODEL, "taken_up": True,
                    "ai": used.record(), "proposed": 2}    # (the task and instance materializations, drafted at 2 and 5 min)
            p.events.add("agent.ran", item="drafter", source="ergostat", causedby=run, at=at(end), data=done)
            costs_record.write_series(p, "drafter", done, at(end))

    # (each drafted change made in the drafter's run that drafted it: caused by the run, as drafter.py submits it,
    #  so its session links the change it made)
    def drafted_in(m):
        return next((r for s0, e0, r in runs if s0 <= m <= (e0 or 1e9)), None)

    for cid, proj, made, steps in (("3a11c0", "task", 2, [("testing", 4), ("passed", 5), ("accepted", 8)]),
                                   ("7f3a9c", "instance", 5, [("testing", 6), ("passed", 7), ("reviewing", 7.5),
                                                              ("sent-back", 8.6)]),
                                   ("b41e07", "volume", 9, [("testing", 10), ("passed", 11), ("reviewing", 12)])):
        c = "ergostat.model-change/" + cid
        p.events.add("ergostat.model-change.made", item=c, source="drafter", at=at(made), causedby=drafted_in(made),
                     data={"title": f"materialization {proj} drafted", "kind": "structure", "made_by": "drafter",
                           "drafted": {proj: DRAFT.replace("instance", proj)}})
        for s, m in steps:
            data = {}
            if s == "passed":
                data = {"verdict": {"verdict": "passed", "why": "all of its events taken", "by": "judge"},
                        **({"explained": took} if proj == "task" else {})}    # (what events-taken sums, accepted)
            if s == "accepted":            # written by the judge's policy (accept: all), as judge.policy says it
                data = {"status": "accepted", "decided": at(m), "by": "judge",
                        "applied": {"policy": "by policy (accept: all), written by judge",
                                    "why": "the judge passed it: all of its events taken"}}
            if s == "sent-back":
                data = {"review": {"verdict": "revise", "summary": "one finding", "by": "model-reviewer",
                                   "findings": [{"check": "time", "says": "fold by the event's time"}]}}
            p.events.add(f"ergostat.model-change.{s}", item=c,
                         source="judge" if s != "sent-back" else "model-reviewer", at=at(m), data=data)

    _readings(p, now, events)
    _fit(p, now)
    _crossings(p, now)
    _work_on_a_task(p, at, line)
    _decision(p, at(13))
    if held:
        _held(p, at, now)
    if assist:                     # the reviewer asked, as the engine asks a person block: one entry waiting
        p.events.add("person.asked", item="reviewer", source="ergostat", at=at(14), data={
            "command": 1, "ask": "Look at the tasks that stopped with an error since your last review, and say how many "
            "you closed", "how": "ergostat block reviewer --done N"})
    entries(p)                     # the Inbox worked out once: its waiting decision kept as an ergostat.inbox item
    return p


WORKED = "session/dev-t1"          # the owner's own Claude Code session on one task (Story 4's work log)


def worked_task(p: Project) -> str:
    """The task the owner's session worked on: the first running task, by its id."""
    from ergostat.spec import items as its
    return sorted(i.id for i in its.project(p.events, p.model.spec, "task", transcript=False) if i.state == "running")[0]


def _work_on_a_task(p: Project, at, line) -> None:
    """Story 4: the owner's own Claude Code session on one task (its session.started naming the task, as a hook
    writes it), and a run of the fixer that took the task and kept its log, so the task's work log has its own events,
    a session and a run."""
    task = worked_task(p)
    t = at(9)
    p.events.add("session.started", item=WORKED, source="claude", at=t,
                 data={"role": "dev", "model": MODEL, "task": task})
    lines = [line("user", f"Why has `{task}` been running so long?", "dev-u1", t + 1),
             line("assistant", [{"type": "tool_use", "id": "toolu_dev", "name": "Bash",
                                 "input": {"command": "ergostat item --materialization task --state running"}}],
                  "dev-a1", t + 2, "dev-u1", FIRST_TURN, "dev-m1"),
             line("user", [{"type": "tool_result", "tool_use_id": "toolu_dev", "content": "running 1h 12m"}],
                  "dev-r1", t + 3, "dev-a1"),
             line("assistant", [{"type": "text", "text": "It is a **long-running** service task: nothing is stuck."}],
                  "dev-a2", t + 4, "dev-r1", SECOND_TURN, "dev-m2")]
    seen = set()
    p.events.add_many([{**tr.line_event(WORKED, json.dumps(x), n, "dev.jsonl", seen, t + n), "source": "claude"}
                       for n, x in enumerate(lines, 1)])
    p.events.add("session.ran", item=WORKED, source="claude", at=at(10), data=_session_ran(lines, at(10) - t))
    run = p.events.add("agent.started", item="fixer", source="ergostat", at=at(11),
                       data={"trigger": "schedule", "item": task, "rung": "program"})["id"]
    log = p.dir / "logs" / "runs" / "fixer"
    log.mkdir(parents=True, exist_ok=True)
    (log / "1-worked.log").write_text(f"checking {task}\n" + "".join(f"move {k}: on time\n" for k in range(1, 30))
                                      + "7 moves, none late\n")
    p.events.add("agent.ran", item="fixer", source="ergostat", causedby=run, at=at(11) + 3,
                 data={"exit": 0, "seconds": 3.0, "why": "schedule", "item": task, "said": "7 moves, none late",
                       "log": "logs/runs/fixer/1-worked.log"})


def _fit(p: Project, now: float) -> None:
    """model-error's readings, as its sensor (``builtin: ergostat.model.fit``, every minute) would have taken them: the
    replay's scaled error on the record, the Fit page's total, so the goal model-fits is measured beside the fit the
    Fit page shows, never "no reading yet" (measured once, at the end: the record before it is the same backfill).
    A reading each minute of the run, as the sensor took them, never only its last few: a query asked minutes after the
    build steps past readings that end at the build (its lookback), and model-error's pane went missing on a busy run."""
    from ergostat.numbers import measures
    v = measures.measure(p, "ergostat.model.fit")
    sensor = next(iter(p.model.spec.stocks["model-error"].sensors.values()), None)
    if v is None or sensor is None:
        return
    for k in range(RUN // 60 + 1):
        p.measurements.add(sensor.series, float(v), now - 60 * (RUN // 60 - k))
    p.measurements.flush()


MODEL = "claude-haiku-4-5"
FIRST_TURN = {"input_tokens": 4, "cache_creation_input_tokens": 21400, "output_tokens": 180}
SECOND_TURN = {"input_tokens": 8, "cache_read_input_tokens": 21600, "output_tokens": 60}


def _session_ran(lines: list[dict], seconds: float) -> dict:
    """A drafter session's ``session.ran``, as ``ergostat session`` writes it from Claude Code's result: its turns and
    tokens those of its transcript, its cost those tokens' at the model's price (so the session, its run, the day's
    spend and the transcript's turns all say one amount)."""
    turns = [x["message"]["usage"] for x in lines if x["type"] == "assistant"]
    usage = {k: sum(int(u.get(k) or 0) for u in turns) for k in
             ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
    cost = prices.estimate(MODEL, ai.tokens_of(usage))
    used = ai.Usage(MODEL)
    used.add_result({"type": "result", "usage": usage, "num_turns": len(turns), "total_cost_usd": round(cost, 6)})
    rec = used.record()
    return {"cost_usd": rec["cost_usd"], "turns": len(turns), "model": MODEL, "ai": rec, "seconds": round(seconds, 1),
            "error": False, "said": "instance is **ready**.", "owner_messages": [], "resumed": 0}


def _decision(p: Project, t: float) -> None:
    """One decision waiting for the owner: a goal on the chain the fixer suggested (a change of kind control, which no
    policy writes), checked, tested and passed by the judge, so the Inbox asks to accept or dismiss it."""
    rec = cd.record_of(p, p.model.spec, "task")     # its setpoint as chaindraft.goals suggests one, from the record
    lv = rec["levels"]["pending"]
    p90, most, now_in = cd._weighted(lv, 0.9) or 0, max((v for _, v in lv), default=0), rec["now"].get("pending", 0)
    usual = p90 >= 1                                # else it is empty most of the time: at most what it ever held
    hold = ye.number(p90 if usual else most)
    held = "90% of the time" if usual else "at its most (it is empty most of the time)"
    goal = ["  tasks-pending-held:", "    stock: tasks-pending",
            f"    hold: \"<= {hold}\"   # suggested from the record: the owner's to set", "    tolerance: 0",
            "    system: tasks", f"    description: tasks waiting in pending, at most as many as the record held {held}"]
    merged = ye.merge(cd._section_edits(p.model.path, {"goals": [goal]}))
    edit = merged.as_dict()
    raw = {"kind": "control", "title": f"Goal tasks-pending-held: stock.tasks-pending <= {hold} (suggested from the record)",
           "parts": ["stock.tasks-pending"], "edit": {"files": [edit]}, "confidence": 0.6,
           "goal": {"materialization": "task", "name": "tasks-pending-held", "part": "stock.tasks-pending", "hold": f"<= {hold}",
                    "suggested": {"p90": p90, "max": most, "now": now_in, "over_h": round(rec["span"] / 3600.0, 3)},
                    "level": {"state": "pending", "points": cd.level_points(lv, rec["until"])}},
           "reasons": [{"says": f"a goal worth holding on task's chain: tasks waiting in pending, at most as many as the "
                                f"record held {held}; the setpoint is the owner's to set, suggested from the "
                                f"record of its items, by their moves over the last {ye.duration(rec['span'] / 3600.0)} "
                                f"(p90 {ye.number(p90)}, max {ye.number(most)}, now {ye.number(now_in)})",
                        "evidence": "fit:stock.tasks-pending.r2"}]}
    # (recorded as improve.submit records a change it checked, without its check: the check replays and refits the
    #  model, a minute and more on this record, and says what is written here)
    pid = "c9d2e1"
    # (made in a run of the fixer, as the engine records a program block's run: started, then ran, the change caused by
    #  it; the morning's owner found the fixer's page saying "0 runs" beside the change it raised)
    run = p.events.add("agent.started", item="fixer", source="ergostat", at=t, data={"trigger": "schedule"})["id"]
    made = {**raw, "made_by": "fixer", "made_by_rung": "program", "made": t, "created": t, "run": run,
            "version": ver.version(p.model.spec), "structure": ver.structure(p.model.spec)}
    pr.event(p, pid, "made", made, source="fixer", causedby=run)
    p.events.add("agent.ran", item="fixer", source="ergostat", causedby=run, at=t + 2,
                 data={"exit": 0, "seconds": 2.0, "why": "schedule", "taken_up": True})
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


STOPPER = "claude-haiku-4-5"


def _held(p: Project, at, now: float) -> None:
    """Story 3's record: the stopper's runs (one that ran, then three that failed: "no slot free"), each naming the
    task it took, with its run log (``logs/runs/stopper/``) and its AI session's transcript, as the engine records an AI
    block's run; and a decision about the goal they leave stuck: raise the stopper's pool (a model change the fixer
    made, passed by the judge)."""
    from ergostat.spec import items as its
    spec = p.model.spec
    _, _, running = its.in_states(p.events, spec, "task", ["running"], items=True)
    tasks = [i.id for i in sorted(running, key=lambda i: i.entered or now)][:4] or ["task/none"]
    logs = Path(p.dir) / "logs" / "runs" / "stopper"
    logs.mkdir(parents=True, exist_ok=True)
    for n, (m, ok) in enumerate(((2, True), (6, False), (9, False), (12, False)), 1):
        t, task = at(m), tasks[n % len(tasks)]          # (the latest, failing, on the one waiting longest)
        run = p.events.add("agent.started", item="stopper", source="ergostat", at=t,
                           data={"trigger": "schedule", "item": task, "rung": "ai", "model": STOPPER})["id"]
        sid = f"session/stopper-{n:02d}{run[:4]}"
        said = f"stopped {task}" if ok else "no slot free (1 of 1 taken)"
        log = f"logs/runs/stopper/{n}-{run.replace('-', '')[:12].ljust(12, '0')}.log"
        lines = [f"claiming a slot for {task}"] + [f"slot {k}: taken" for k in range(1, 4)] + \
            ([f"stopping {task}", "stopped"] if ok else ["error: no slot free (1 of 1 taken)"])
        (Path(p.dir) / log).write_text("\n".join(f"{time.strftime('%H:%M:%S', time.localtime(t + k))}  {x}"
                                                 for k, x in enumerate(lines)) + "\n")
        p.events.add("session.started", item=sid, source="stopper", causedby=run, at=t + 1,
                     data={"role": "stopper", "model": STOPPER})
        convo = [{"type": "user", "uuid": f"{sid}-u1", "parentUuid": None, "timestamp": _iso(t + 2),
                  "message": {"role": "user", "content": f"Stop {task} on a free slot."}},
                 {"type": "assistant", "uuid": f"{sid}-a1", "parentUuid": f"{sid}-u1", "timestamp": _iso(t + 3),
                  "message": {"role": "assistant", "model": STOPPER, "id": f"{sid}-m1", "usage": FIRST_TURN,
                              "content": [{"type": "tool_use", "id": f"toolu_{n}", "name": "Bash",
                                           "input": {"command": "ergostat pool slots --json"}}]}},
                 {"type": "user", "uuid": f"{sid}-r1", "parentUuid": f"{sid}-a1", "timestamp": _iso(t + 4),
                  "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"toolu_{n}",
                                                           "content": "0 of 1 taken" if ok else "1 of 1 taken"}]}},
                 {"type": "assistant", "uuid": f"{sid}-a2", "parentUuid": f"{sid}-r1", "timestamp": _iso(t + 5),
                  "message": {"role": "assistant", "model": STOPPER, "id": f"{sid}-m2", "usage": SECOND_TURN,
                              "content": [{"type": "text", "text": f"Stopped {task}." if ok
                                           else "No slot is free. I'll stop and say so."}]}}]
        seen = set()
        p.events.add_many([{**tr.line_event(sid, json.dumps(x), k, "f.jsonl", seen, t + 2 + k), "source": "stopper"}
                           for k, x in enumerate(convo, 1)])
        ran = _session_ran(convo, 40.0)
        p.events.add("session.ran", item=sid, source="stopper", at=t + 41, data={**ran, "said": said})
        used = ai.Usage(STOPPER)
        used.items.append(sid)
        used.add_session(ran)
        done = {"exit": 0 if ok else 1, "seconds": 41.0, "why": "schedule", "model": STOPPER, "item": task,
                "log": log, "said": said, "ai": used.record(), **({} if ok else {"note": f"exit 1: {said}"})}
        p.events.add("agent.ran" if ok else "agent.failed", item="stopper", source="ergostat", causedby=run,
                     at=t + 41, data=done)
    # a decision about the goal it leaves stuck: raise the stopper's pool (the fixer's, passed by the judge)
    pid, t = "d4e8a7", at(13.5)
    path = str(Path(p.model.path).parent / "held.yaml")
    edit = ye.Edit(path, [ye.Hunk(18, ["    pool: 1"], ["    pool: 2"])])
    title = "Raise stopper's pool to 2: its runs find no slot free"
    reason = "the stopper failed its last 3 runs, each finding no slot free, while tasks-running stays above 10"
    run = p.events.add("agent.started", item="fixer", source="ergostat", at=t, data={"trigger": "schedule"})["id"]
    pr.event(p, pid, "made", {"kind": "control", "title": title, "parts": ["goal.tasks-running-held", "block.stopper"],
                              "edit": {"files": [edit.as_dict()]}, "confidence": 0.5, "made_by": "fixer",
                              "made_by_rung": "program", "made": t, "created": t, "run": run,
                              "reasons": [{"says": reason}], "version": ver.version(p.model.spec),
                              "structure": ver.structure(p.model.spec)}, source="fixer", causedby=run)
    p.events.add("agent.ran", item="fixer", source="ergostat", causedby=run, at=t + 2,
                 data={"exit": 0, "seconds": 2.0, "why": "schedule", "taken_up": True})
    pr.event(p, pid, "checked", {
        "kind": "control", "said_kind": "control", "made_by": "fixer", "title": title, "confidence": 0.5,
        "parts": ["goal.tasks-running-held", "block.stopper"], "touched": ["block.stopper"],
        "reasons": [{"says": reason, "supported": True}], "refused_reasons": [], "reason": reason,
        "edit": improve.stamped({"files": [edit.as_dict()], "diff": edit.diff()}, pid), "made_by_rung": "program",
        "method": "made by fixer (program); checked by ergostat on a scratch copy"}, source="fixer")
    pr.event(p, pid, "testing", source="judge")
    pr.event(p, pid, "passed", {"verdict": {"verdict": "passed", "why": "the model still checks", "by": "judge"}},
             source="judge")
