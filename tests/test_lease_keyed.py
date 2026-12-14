"""A lease on an item of a materialization keyed by its events' data (``key:``, SPEC §5a, §9.5): the lease's events fold
into that materialization's item (they name it), a run's events about its leased item are fenced by the lease's own
materialization (ERGOSTAT_MATERIALIZATION), and the dispatcher sees an item that became takeable through an event about another
item (its key read from the event's data)."""

import json
import textwrap
import time

from ergostat import model as mdl
from ergostat.leases import ENDED, TAKEN
from ergostat.spec import items as its
from ergostat.spec.engine import Engine
from ergostat.store import Project

MODEL = """
name: k
materializations:
  model:
    query: type.startswith('m.')
    key: model
    fields:
      model: text
      changes: {type: integer, fold: add}
      state:
        values: [updated, evaluated]
    events:
      changed: {when: "type == 'm.changed'", model: data.model, changes: 1, state: "set('updated')"}
      evaluated: {when: "type == 'm.evaluated'", model: data.model, state: "set('evaluated')"}
blocks:
  evaluate:
    type: program
    takes: {materialization: model, at: updated}
    pool: 1
    run: RUN
"""

RUN = ('echo "$ERGOSTAT_ITEM $ERGOSTAT_MATERIALIZATION" >> runs.log; '
       'echo "{\\"event\\": \\"m.evaluated\\", \\"data\\": {\\"model\\": \\"$ERGOSTAT_ITEM\\"}}"')


def project(tmp_path) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL).replace("RUN", json.dumps(RUN)))
    return Project(mdl.load(tmp_path))


def item(p, id):
    return its.one(p.events, p.model.spec, id, "model")


def wait_for(cond, seconds=10.0):
    end = time.time() + seconds
    while time.time() < end:
        got = cond()
        if got:
            return got
        time.sleep(0.05)
    return cond()


def start(p) -> Engine:
    e = Engine(p, say=lambda s: None)
    e.start_all()
    return e


def test_a_lease_folds_into_a_keyed_materializations_item(tmp_path):
    p = project(tmp_path)
    p.events.add("m.changed", item="pair/1", source="t", data={"model": "iris"})
    assert item(p, "iris").state == "updated"
    p.events.add(TAKEN, item="iris", source="ergostat",
                 data={"materialization": "model", "run": "r1", "block": "evaluate", "fence": 1, "ttl": 60, "max": 3,
                       "back": "updated"})
    it = item(p, "iris")
    assert it.state == "leased" and it.fields["lease"]["holder"] == "r1", "the lease names the materialization: it is folded"


def test_a_block_leases_a_keyed_item_and_its_run_moves_it_on(tmp_path):
    p = project(tmp_path)
    p.events.add("m.changed", item="pair/1", source="t", data={"model": "iris"})
    e = start(p)
    try:
        assert wait_for(lambda: (item(p, "iris") or its.Item("", None)).state == "evaluated", 10)
    finally:
        e.close()
    it = item(p, "iris")
    assert not [r for r in it.refused if "fencing" in r["why"]], "its run's events are not fenced out"
    assert it.fields["lease"]["holder"] is None and it.fields["lease"]["history"][-1]["how"] == "ack"
    assert not p.events.query(n=None, type="agent.refused", item="evaluate")
    ends = p.events.query(n=None, type=ENDED, item="iris")
    assert ends and ends[-1]["data"]["materialization"] == "model"
    assert (tmp_path / "runs.log").read_text().split() == ["iris", "model"]


def test_an_event_about_another_item_makes_a_keyed_item_takeable(tmp_path):
    p = project(tmp_path)
    e = start(p)
    try:
        time.sleep(1.0)                                   # the dispatcher has looked, and keeps its items followed
        p.events.add("m.changed", item="pair/1", source="t", data={"model": "iris"})
        assert wait_for(lambda: p.events.query(n=None, type=TAKEN, item="iris"), 5), "taken without a restart"
        assert wait_for(lambda: (item(p, "iris") or its.Item("", None)).state == "evaluated", 10)
        p.events.add("m.changed", item="pair/2", source="t", data={"model": "iris"})   # and again, once evaluated
        assert wait_for(lambda: len(p.events.query(n=None, type=TAKEN, item="iris")) == 2, 5)
        assert wait_for(lambda: (it := item(p, "iris")) and it.state == "evaluated" and it.fields["changes"] == 2, 10)
    finally:
        e.close()


def test_a_keyed_dead_letter_is_redriven(tmp_path):
    from ergostat.leases import EXPIRED, acts
    p = project(tmp_path)
    p.events.add("m.changed", item="pair/1", source="t", data={"model": "iris"})
    p.events.add(TAKEN, item="iris", source="ergostat",
                 data={"materialization": "model", "run": "r1", "block": "evaluate", "fence": 1, "ttl": 60, "max": 1,
                       "back": "updated"})
    p.events.add(EXPIRED, item="iris", source="ergostat", data={"materialization": "model", "run": "r1", "fence": 1})
    assert item(p, "iris").state == "dead"
    acts.redrive(p, p.model.spec, "iris", why="try again")
    it = item(p, "iris")
    assert it.state == "updated" and it.fields["lease"]["attempts"] == 0
