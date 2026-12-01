"""Modelling turns a projection into the model (SPEC §12e, *The chain from a projection*): the rule tier drafts a
projection's stocks and flows from its record (a stock per state where items wait, a flow per move they made, measured
from the moves, first-order equations whose times are the record's stays), the judge passes it, the reviewer reads it
with its evidence, the owner accepts it, the engine reads it, and the goals it suggests wait in the Inbox with their
setpoints from the record. The record is the EC2 simulator's (tests/fixtures/ec2_stream.py), recorded as delivered."""

from __future__ import annotations

import json
import textwrap
import time
from collections import Counter
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.numbers import chaindraft as cd
from ergostat.numbers import improve as im
from ergostat.numbers import judge as jd
from ergostat.numbers import proposals as pr
from ergostat.numbers import requests as rq
from ergostat.numbers import reviewer as rv
from ergostat.numbers import rules as ru
from ergostat.store import Project
from tests.fixtures.ec2_stream import Fleet, seconds

INSTANCE = """\
name: aws
projections:
  instance:
    description: an EC2 instance, from its state-change notifications
    query: data.source == 'aws.ec2'
    key: [account, region, instance_id]
    time: data.time
    fields:
      state: {values: [pending, running, stopping, stopped, shutting-down, terminated]}
      account: text
      region: text
      instance_id: text
    final: [terminated]
    events:
      state-change:
        when: data['detail-type'] == 'EC2 Instance State-change Notification'
        state: data.detail.state
        account: data.account
        region: data.region
        instance_id: data.detail['instance-id']
"""

MODELLING = """\
uses:
  modelling:
    use: modelling
    with:
      ai: true
"""


def fleet_record(p: Project, days: float = 2.0, size: int = 12, seed: int = 7) -> int:
    """The simulator's fleet over the last ``days``, each event recorded when it was delivered (late, some twice)."""
    now = time.time()
    f = Fleet(seed, size, now - days * 86400)
    got = f.deliver(f.advance(now - 120), now)
    rows, seen = [], Counter()
    for e in got:
        seen[e["id"]] += 1
        rows.append({"type": "aws.eventbridge", "source": "aws", "data": e,
                     "at": min(now - 1, seconds(e["time"]) + 30 * seen[e["id"]])})
    rows.sort(key=lambda r: r["at"])
    p.events.add_many(rows)
    return len(rows)


def project(d: Path, text: str = INSTANCE) -> Project:
    d.mkdir(parents=True, exist_ok=True)
    (d / "ergostat.yaml").write_text(textwrap.dedent(text))
    m = mdl.load(d)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def again(p: Project) -> Project:
    return Project(mdl.load(Path(p.model.path).parent))


def test_a_goal_on_a_time_holds_a_duration_read_in_hours(tmp_path):
    """``hold: "<= 55s"`` on a part in hours is read in hours, as a parameter's duration is, and drawn as a time;
    on a part in anything else it is refused. The chain drafter writes its time goals so."""
    import re

    from ergostat import blockdiagram as bd
    from ergostat.numbers import yamledit as ye
    text = textwrap.dedent("""\
        stocks:
          queue: {unit: items}
        auxiliaries:
          oldest: {unit: hours, driven-by: +stock.queue}
        goals:
          on-time: {auxiliary: oldest, hold: "<= 55s"}
          small: {stock: queue, hold: "<= 3"}
        """)
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "ergostat.yaml").write_text(text)
    m = mdl.load(tmp_path / "a")
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems]
    g = m.spec.goals["on-time"]
    assert g.timed and g.hold.op == "<=" and abs(g.hold.value - 55 / 3600) < 1e-9
    assert bd._hold(g) == "≤ 55s" and bd._hold(m.spec.goals["small"]) == "≤ 3"
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "ergostat.yaml").write_text(text.replace('hold: "<= 3"', 'hold: "<= 3m"'))
    with pytest.raises(mdl.ModelError, match="a duration .3m. is a time, read in hours, and stock queue is in items"):
        mdl.load(tmp_path / "b")
    p = project(tmp_path / "m")
    fleet_record(p)
    for f in cd.draft(p, p.model.spec, "instance")["edit"]["files"]:
        e = ye.Edit.from_dict({k: v for k, v in f.items() if k != "diff"})
        Path(e.file).write_text(ye.apply(e))
    p = again(p)
    timed = [r for r in cd.goals(p, p.model.spec, "instance") if r["goal"]["part"].startswith("auxiliary.oldest-")]
    assert timed and all(re.fullmatch(r"<= [\d.]+[smhd]", r["goal"]["hold"]) for r in timed), [r["goal"]["hold"] for r in timed]


# ---- the derivation: states and moves → stocks, flows, units, names, equations

def test_the_chain_is_drawn_from_the_states_and_the_moves(tmp_path):
    p = project(tmp_path / "m")
    fleet_record(p)
    raw = cd.draft(p, p.model.spec, "instance")
    ch = raw["chain"]
    assert ch["unit"] == "instances" and ch["system"] == "instances" and ch["ends"] == ["terminated"]
    assert ch["stocks"] == {s: f"instances-{s}" for s in ("pending", "running", "stopping", "stopped", "shutting-down")}
    moves = {(a, b) for a, b, _ in ch["moves"]}
    assert {tuple(m) for m in ch["flows"].values()} == moves              # a flow for every move the record shows
    flows = {tuple(m): f for f, m in ch["flows"].items()}
    assert flows[(None, "pending")] == "instances-arrived"                 # the arrivals, from outside
    assert flows[("running", "stopping")] == "instances-running-to-stopping"
    assert flows[("shutting-down", "terminated")] == "instances-shutting-down-to-terminated"   # out: terminated is final
    # each flow counts its own move: pending is entered from outside and from stopped, so the arrivals say from: outside
    assert "from outside only" in ch["sensors"]["instances-arrived"]
    assert "every item leaving stopped goes to pending" in ch["sensors"]["instances-stopped-to-pending"]
    diff = raw["edit"]["files"][0]["diff"]
    assert "sensor: {projection: instance, entering: pending, from: outside}" in diff
    assert "sensor: {projection: instance, entering: shutting-down, from: running}" in diff
    assert "  instances-terminated:" not in diff                           # where items leave: an outflow, not a stock
    # first-order outflows, their times the record's mean stays, the shares of a state left two ways summing to one
    eq = ch["equations"]
    assert eq["instances-stopping-to-stopped"] == "stock.instances-stopping / instances-stopping-time"
    assert eq["instances-running-to-stopping"] == ("instances-running-to-stopping-share * stock.instances-running / "
                                                   "instances-running-time")
    assert eq["instances-running-to-shutting-down"].startswith("(1 - instances-running-to-stopping-share) * ")
    assert "instances-arrived" not in eq                                   # arrivals keep no equation: the world's
    assert 4 < ch["stays"]["running"]["mean_h"] < 20 and ch["stays"]["pending"]["mean_h"] < 0.05
    # it compiles, and check finds nothing but notes in it
    es = im.edits(p.model.spec, raw["edit"])
    from ergostat.numbers import trial as tr
    from ergostat.numbers import yamledit as ye
    after, probs = tr.compiled(p.model.path, ye.apply_together(es), findings=True)
    assert not [x for x in probs if x.level != "note" and x.code != "no-modelling-loop"], [str(x) for x in probs]
    assert after.stocks["instances-running"].unit == "instances"


def test_a_move_counts_only_its_own_items_with_from(tmp_path):
    p = project(tmp_path / "m", INSTANCE + textwrap.dedent("""\
        stocks:
          pend:
            sensor: {projection: instance, state: pending}
        flows:
          arrived:
            to: pend
            sensor: {projection: instance, entering: pending, from: outside, over: 3d}
          restarted:
            to: pend
            sensor: {projection: instance, entering: pending, from: stopped, over: 3d}
          entered:
            to: pend
            sensor: {projection: instance, entering: pending, over: 3d}
        """))
    fleet_record(p)
    from ergostat.spec.engine import read_sensor
    spec = p.model.spec
    got = {n: read_sensor(spec, spec.flows[n].sensors["main"] if "main" in spec.flows[n].sensors
                          else next(iter(spec.flows[n].sensors.values())), p.events)[0] for n in spec.flows}
    rec = cd.record_of(p, spec, "instance")
    per = 3600.0 / (3 * 86400)
    assert abs(got["arrived"] - rec["raw"][(None, "pending")] * per) < 1e-9
    assert abs(got["restarted"] - rec["raw"][("stopped", "pending")] * per) < 1e-9
    assert abs(got["entered"] - got["arrived"] - got["restarted"]) < 1e-9


# ---- end to end: drafted, judged, reviewed, accepted, read; then the goals wait for the owner

def passing(text, model, timeout=None):
    return {"result": json.dumps({"review": {"verdict": "pass", "findings": [],
                                             "summary": "every move is a flow and each counts its own"}}), "usd": 0.001}


def rule_tier(p) -> list[str]:
    mine = [r for r in rq.waiting(p, ("open",)) if r.get("tier") == "rule"]
    made, none = ru.propose(p, mine)
    out = []
    for _, raw in made:
        got = im.submit(p, "fixer", raw)
        assert got["status"] == "proposed", got
        out.append(got["id"])
    return out


@pytest.mark.slow
def test_modelling_drafts_the_chain_and_suggests_its_goals(tmp_path):
    p = project(tmp_path / "m", INSTANCE + MODELLING)
    fleet_record(p)
    rq.sync(p)
    (r,) = [r for r in rq.current(p) if r["code"] == "projection-not-chained"]
    assert r["tier"] == "rule" and r["about"] == "projections.instance"
    (pid,) = rule_tier(p)                                                  # the rule tier: one change, the chain
    x = pr.stored(p)[pid]
    assert x["kind"] == "structure" and x["made_by"] == "fixer" and x["chain"]["projection"] == "instance"
    assert x.get("rewires") and x.get("new_chain")                         # it adds a chain: the owner's, or auto's
    assert rq.sync(p)["proposed"] == 1
    got = jd.run(p, "judge")
    x = pr.stored(p)[pid]
    assert x["verdict"]["verdict"] == "passed" and x["verdict"]["on"] == "chain", got["verdicts"]
    assert all(v is not None for v in x["verdict"]["evidence"]["read"].values())   # its sensors read the record
    assert x["state"] == "reviewing"                                       # the reviewer reads it next
    asked = []
    prompt = rv.prompt(p, p.model.spec, x)
    assert "drafted from its record" in prompt and "- running -> stopping:" in prompt and "mean" in prompt
    assert "Never send it back for lacking a deeper" in prompt
    rv.run(p, call=lambda t, m, timeout=None: asked.append(t) or passing(t, m))
    assert pr.changes(p)[pid][0] == "passed" and len(asked) == 1
    from ergostat.inbox import entries as ie
    assert f"change/{pid}" in {e["id"] for e in ie.entries(p)}             # in the Inbox, for the owner
    pr.accept(p, pid, {"at": time.time(), "window": 600})
    text = p.model.path.read_text()
    assert "  instances-running:" in text and f"inferred: ergostat.model-change/{pid}" in text
    p = again(p)
    spec = p.model.spec
    assert spec.parameters["instances-running-time"].inferred                # estimated, not declared (invariant 11)
    rq.sync(p)
    assert rq.stored(p)[r["id"]]["state"] == "answered"                    # check no longer finds it
    # the engine reads them: every stock and flow of the chain has a value
    from ergostat.spec.engine import Engine
    e = Engine(p, say=lambda s: None)
    sensors = [s for s in spec.sensors() if s.of.name.startswith("instances-")]
    rows = e._read_here(sensors)
    assert rows and all(v is not None and err is None for _, v, _, _, err in rows), rows
    now = {s.of.name: v for s, v, *_ in rows if s.of.kind == "stock"}
    assert sum(now.values()) == sum(x["chain"]["now"].values())
    # the goals: suggested from the record, each waiting for the owner
    (g,) = [r for r in rq.current(p) if r["code"] == "chain-without-goal"]
    ids = rule_tier(p)
    xs = [pr.stored(p)[i] for i in ids]
    assert xs and all(y["kind"] == "control" and y["goal"]["projection"] == "instance" for y in xs)
    held = {y["goal"]["part"]: y for y in xs}
    assert "stock.instances-pending" in held                               # the backlog, where they arrive
    assert held["stock.instances-pending"]["goal"]["suggested"]["p90"] is not None
    jd.run(p, "judge")
    states = {i: pr.changes(p)[i][0] for i in ids}
    assert set(states.values()) == {"passed"}, [(pr.stored(p)[i]["title"], pr.stored(p)[i]["verdict"]["why"]) for i in ids]
    inbox = {e["id"] for e in ie.entries(p)}
    assert all(f"change/{i}" in inbox for i in ids)
    assert "goals:" not in p.model.path.read_text()
    # the owner accepts one: written, the others carried to the model it leaves, still waiting
    pr.accept(p, ids[0], {"at": time.time(), "window": 600})
    assert "goals:" in p.model.path.read_text()
    p = again(p)
    pr.supersede(p, p.model.spec)
    assert all(pr.changes(p)[i][0] == "passed" for i in ids[1:]), [pr.changes(p)[i][0] for i in ids[1:]]
    rq.sync(p)
    assert rq.stored(p)[g["id"]]["state"] == "answered"                    # a goal on the chain: nothing to ask


@pytest.mark.slow
def test_once_read_the_chain_replays_and_its_fit_is_measurable(tmp_path):
    p = project(tmp_path / "m")
    fleet_record(p)
    raw = cd.draft(p, p.model.spec, "instance")
    (f,) = raw["edit"]["files"]
    from ergostat.numbers import yamledit as ye
    e = ye.Edit.from_dict({k: v for k, v in f.items() if k != "diff"})
    p.model.path.write_text(ye.apply(e))
    p = again(p)
    from ergostat.numbers.measures import fit_why
    assert fit_why(p)[0] is None                                          # no stock read yet: nothing to replay against
    readings(p, hours=12)
    v, why = fit_why(p)
    assert v is not None and v < 1.0, why                                  # model-error is measurable, and follows


def readings(p, hours: float, every: float = 900.0) -> None:
    """The readings the engine would have taken every ``every`` seconds over the last ``hours`` of every sensor that
    counts items (each stock's items in its state then, each flow's moves over its window then): ``items.measure``,
    the engine's own count, asked at each past moment."""
    from ergostat.spec import items as its
    spec = p.model.spec
    now = time.time()
    rows = []
    for s in spec.sensors():
        if s.items is None:
            continue
        t = now - hours * 3600
        while t <= now:
            v, _ = its.measure(p.events, spec, s, now=t)
            if v is not None:
                rows.append((s.series, t, float(v)))
            t += every
    p.measurements.add_many(rows)


@pytest.mark.slow
def test_with_accept_auto_the_drafted_chain_and_with_control_auto_its_goals_are_written_by_policy(tmp_path):
    p = project(tmp_path / "m", INSTANCE + MODELLING + "      review: {when: off}\n"
                "      accept: {structure: auto, control: auto}\n")
    fleet_record(p)
    rq.sync(p)
    (pid,) = rule_tier(p)
    got = jd.run(p, "judge")
    x = pr.stored(p)[pid]
    assert got["accepted"] == 1 and x["state"] == "accepted", got["verdicts"]
    assert x["applied"]["policy"] == "by policy (accept: structure: auto), written by judge"
    assert "  instances-running:" in p.model.path.read_text()
    p = again(p)
    rq.sync(p)
    ids = rule_tier(p)
    assert ids and all(pr.stored(p)[i]["kind"] == "control" for i in ids)
    jd.run(p, "judge")                                                      # one written a pass, each measured alone
    (y,) = [pr.stored(p)[i] for i in ids if pr.stored(p)[i]["state"] == "accepted"]
    assert y["applied"]["policy"] == "by policy (accept: control: auto), written by judge"
    assert "goals:" in p.model.path.read_text()


JOB = """\
name: jobs
projections:
  job:
    description: a job, from its start and end
    query: type.startswith('job.')
    key: [job]
    fields:
      state: {values: [running, ran, failed]}
      job: text
    lost: [failed]
    events:
      started: {when: "type == 'job.started'", state: "'running'", job: data.job}
      ran: {when: "type == 'job.ran'", state: "'ran'", job: data.job}
      failed: {when: "type == 'job.failed'", state: "'failed'", job: data.job}
"""


@pytest.mark.slow
def test_a_chain_of_one_waiting_state_is_drafted_once_never_again_under_free_names(tmp_path):
    """The owner (2026-12-01): sessions-running, sessions-running-2, -3 and -4, the same chain four times. A projection
    whose items wait in one state (running; ran is where they leave, never declared final) was still "not chained" with
    its one stock, so the rule tier drafted it again under free names and accept: all wrote each."""
    p = project(tmp_path / "m", JOB + MODELLING)
    now = time.time()
    rows = []
    for n in range(40):
        t0 = now - 7200 + 150 * n
        rows.append({"type": "job.started", "source": "t", "data": {"job": f"j{n}"}, "at": t0})
        if n < 37:
            rows.append({"type": "job.failed" if n % 9 == 0 else "job.ran", "source": "t", "data": {"job": f"j{n}"},
                         "at": t0 + 20 + n % 13})
    p.events.add_many(rows)
    rq.sync(p)
    (r,) = [r for r in rq.current(p) if r["code"] == "projection-not-chained"]
    (pid,) = rule_tier(p)
    jd.run(p, "judge")
    rv.run(p, call=passing)
    pr.accept(p, pid, {"at": time.time(), "window": 600})
    p = again(p)
    assert "jobs-running" in p.model.spec.stocks and "jobs-running-2" not in p.model.spec.stocks
    rq.sync(p)
    assert rq.stored(p)[r["id"]]["state"] == "answered"                    # its one waiting state has its stock
    assert not [x for x in rq.current(p) if x["code"] == "projection-not-chained"]
    from ergostat.numbers import chaindraft as cd
    with pytest.raises(cd.NoChain, match="has its stock already"):         # and asked anyway, it drafts no copy
        cd.draft(p, p.model.spec, "job")
