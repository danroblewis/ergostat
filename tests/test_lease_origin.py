"""A move out of a lease's hold keeps where the item was taken from (SPEC §9.5): the run's move is recorded from
``leased`` with ``back`` the state it was taken at, so a flow ``entering: S, from: P`` counts an item a block took at P
and moved on to S, a ``moves-from:`` guard reads it as from P, and a stock with ``leased: true`` counts the items held
under a lease taken from its states without naming ``leased``."""

import textwrap

from ergostat import model as mdl
from ergostat.leases import ENDED, TAKEN
from ergostat.spec import items as its
from ergostat.spec.engine import Engine
from ergostat.store import Project

MODEL = """
name: origin
materializations:
  task:
    query: type.startswith('t.')
    fields:
      state:
        values: [queued, scored, done]
    events:
      queued: {when: "type == 't.queued'", state: "set('queued')"}
      scored: {when: "type == 't.scored'", state: "set('scored')"}
      done: {when: "type == 't.done'", state: "set('done')"}
    moves-from: {done: [scored]}
blocks:
  score:
    type: program
    takes: {materialization: task, at: queued}
    pool: 1
    run: "true"
stocks:
  waiting:
    sensor: {materialization: task, state: queued, leased: true}
  waiting-bare:
    sensor: {materialization: task, state: queued}
flows:
  scoring:
    from: waiting
    sensor: {materialization: task, entering: scored, from: queued, over: 1h}
"""


def project(tmp_path) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    return Project(mdl.load(tmp_path))


def take(p, id, back, fence=1):
    p.events.add(TAKEN, item=id, source="ergostat",
                 data={"materialization": "task", "run": f"r-{id}-{fence}", "block": "score", "fence": fence, "ttl": 600,
                       "max": 3, "back": back})


def end(p, id, fence=1):
    p.events.add(ENDED, item=id, source="ergostat",
                 data={"materialization": "task", "run": f"r-{id}-{fence}", "fence": fence, "how": "ack"})


def sensor(p, name, kind="stocks"):
    return next(iter(getattr(p.model.spec, kind)[name].sensors.values()))


def test_a_runs_move_is_from_where_the_item_was_taken(tmp_path):
    p = project(tmp_path)
    spec = p.model.spec
    for i in ("a", "b"):
        p.events.add("t.queued", item=f"task/{i}", source="t")
    take(p, "task/a", "queued")
    take(p, "task/b", "queued")
    assert its.measure(p.events, spec, sensor(p, "waiting"))[0] == 2.0, "leased from queued: still counted"
    assert its.measure(p.events, spec, sensor(p, "waiting-bare"))[0] == 0.0
    p.events.add("t.scored", item="task/a", source="run:r-task/a-1")
    end(p, "task/a")
    it = its.one(p.events, spec, "task/a", "task")
    last = it.moves[-1]
    assert (last["from"], last["to"], last.get("back")) == ("leased", "scored", "queued")
    assert its.measure(p.events, spec, sensor(p, "scoring", "flows"))[0] == 1.0, "queued → scored, through the lease"
    assert its.measure(p.events, spec, sensor(p, "waiting"))[0] == 1.0


def test_moves_from_reads_the_state_taken_from(tmp_path):
    p = project(tmp_path)
    spec = p.model.spec
    p.events.add("t.queued", item="task/a", source="t")
    p.events.add("t.scored", item="task/a", source="t")
    take(p, "task/a", "scored")
    p.events.add("t.done", item="task/a", source="run:r")
    it = its.one(p.events, spec, "task/a", "task")
    assert it.state == "done" and not [r for r in it.refused if r["form"] == "from"]
    p.events.add("t.queued", item="task/c", source="t")
    take(p, "task/c", "queued")
    p.events.add("t.done", item="task/c", source="run:r")
    it = its.one(p.events, spec, "task/c", "task")
    assert it.state == "leased" and [r for r in it.refused if r["form"] == "from"], "taken at queued: not from scored"


def test_a_block_run_counts_on_the_flow(tmp_path):
    p = project(tmp_path)
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL).replace(
        'run: "true"', 'run: "echo \'{\\"event\\": \\"t.scored\\"}\'"'))
    p = Project(mdl.load(tmp_path))
    p.events.add("t.queued", item="task/a", source="t")
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        import time
        end_at = time.time() + 10
        while time.time() < end_at and its.one(p.events, p.model.spec, "task/a", "task").state != "scored":
            time.sleep(0.05)
    finally:
        e.close()
    assert its.measure(p.events, p.model.spec, sensor(p, "scoring", "flows"))[0] == 1.0
