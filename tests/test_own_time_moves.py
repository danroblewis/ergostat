"""A materialization that names its events' own time (``time:``) times its moves and stays by it, not by when the events
were recorded: a six-hour backfill recorded in a second has stays of hours, not of a second; a state delivered after a
later one is placed among the moves at its time (no impossible move from provisioning straight to running); and the
item index, folding a few events at a time, keeps what a fold of the whole record keeps."""

from __future__ import annotations

import random
import textwrap
import time

from ergostat import model as mdl
from ergostat.spec import itemindex
from ergostat.spec.items import fold, measure, moved
from ergostat.store import Project

STATES = ["provisioning", "pending", "running", "stopped"]
YAML = """\
name: own-time
materializations:
  task:
    query: type == 'ecs'
    key: arn
    time: data.time
    fields:
      arn: text
      state: {values: [provisioning, pending, running, stopped]}
    events:
      changed:
        when: type == 'ecs'
        arn: data.arn
        state: lower(data.status)
stocks:
  running:
    unit: tasks
    sensor: {materialization: task, state: running}
flows:
  started:
    to: running
    sensor: {materialization: task, entering: running, from: pending}
"""


def project(tmp_path) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(YAML))
    m = mdl.load(tmp_path)
    assert m.spec is not None, [x.message for x in m.problems]
    return Project(m)


def ev(arn: str, status: str, t: float, at: float) -> dict:
    return {"type": "ecs", "at": at, "data": {"arn": arn, "status": status.upper(), "time": t}}


def moves_of(it) -> list[tuple]:
    return [(m["from"], m["to"], round(m["time"], 3)) for m in it.moves]


def test_moves_and_stays_are_by_the_events_own_time(tmp_path):
    p = project(tmp_path)
    now = time.time()
    t = now - 6 * 3600                                   # six hours of history, recorded within one second
    p.events.add_many([ev("a", s, t + 3600 * i, now - 1 + i / 10) for i, s in enumerate(STATES)])
    k = p.model.spec.items["task"]
    it = fold("a", p.events.query(n=None, type="ecs"), k)
    assert moves_of(it) == [(None, "provisioning", round(t, 3)), ("provisioning", "pending", round(t + 3600, 3)),
                            ("pending", "running", round(t + 7200, 3)), ("running", "stopped", round(t + 10800, 3))]
    assert it.entered == t + 10800
    s = p.model.spec.flows["started"].sensors["main"]
    assert measure(p.events, p.model.spec, s, now=t + 7200 + 60)[0] == 1.0   # the move an hour after it happened's hour
    assert measure(p.events, p.model.spec, s, now=now)[0] == 0.0             # not when it was recorded


def test_a_state_delivered_late_is_placed_at_its_time(tmp_path):
    p = project(tmp_path)
    now = time.time()
    t = now - 600
    # running arrives before pending, provisioning last of all (EventBridge's order, not AWS's)
    p.events.add_many([ev("a", "running", t + 30, now - 5), ev("a", "pending", t + 10, now - 4),
                       ev("a", "provisioning", t, now - 3)])
    k = p.model.spec.items["task"]
    it = fold("a", p.events.query(n=None, type="ecs"), k)
    assert it.state == "running" and it.entered == t + 30
    assert moves_of(it) == [(None, "provisioning", round(t, 3)), ("provisioning", "pending", round(t + 10, 3)),
                            ("pending", "running", round(t + 30, 3))]
    got = moved(p.events, p.model.spec, "task", "to", "running", now - 3600, now, came="pending")
    assert [round(x, 3) for x in got] == [round(t + 30, 3)]                  # from pending, as it happened


def test_the_index_folding_a_few_at_a_time_keeps_what_a_whole_fold_keeps(tmp_path):
    """Events of many objects, each object's states shuffled in delivery, recorded in small batches the index catches
    up on one at a time: its moves equal a fold of the whole record, and every object's moves are in its states'
    order (no state skipped)."""
    p = project(tmp_path)
    r = random.Random(7)
    now = time.time()
    t0 = now - 3000
    evs = []
    for n in range(40):
        arn = f"t{n}"
        born = t0 + n * 20
        for i, s in enumerate(STATES):
            evs.append(ev(arn, s, born + 15 * i, 0))
    r.shuffle(evs)
    spec = p.model.spec
    for i in range(0, len(evs), 7):                     # recorded a few at a time, the index caught up after each
        batch = [{**e, "at": t0 + 2500 + i + j / 10} for j, e in enumerate(evs[i:i + 7])]
        p.events.add_many(batch)
        itemindex.index_for(p.events, spec, False).catch_up(p.events)
    ix = itemindex.index_for(p.events, spec, False)
    rows = {i.id: i for i in ix.items("task", moves=True)}
    k = spec.items["task"]
    every = p.events.query(n=None, type="ecs")
    for n in range(40):
        arn = f"t{n}"
        whole = fold(arn, [e for e in every if e["data"]["arn"] == arn], k)
        born = t0 + n * 20
        want = [(None, "provisioning", round(born, 3))] + [
            (a, b, round(born + 15 * (i + 1), 3)) for i, (a, b) in enumerate(zip(STATES, STATES[1:]))]
        assert moves_of(whole) == want, arn
        assert moves_of(rows[arn]) == want, arn
        assert rows[arn].entered == whole.entered == born + 45
    steps = ix.transitions("task")
    assert set(steps) == {(None, "provisioning"), *zip(STATES, STATES[1:])} and steps[("running", "stopped")] == 40
