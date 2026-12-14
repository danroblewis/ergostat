"""A broadcast (``every()`` in a key, SPEC §5a): one event folded into every object of a materialization that exists when
it comes (in some states, when it names them); a handler's value reads the object it folds into (``id``, ``item``),
so ``each()``'s fan-out can take a per-object value (``data.grad[id]``); and a block's ``takes: {cycle: true}``
(SPEC §9.5): a run that leaves its item where it took it is done, and the item goes to the back of the queue."""

import json
import textwrap
import time

import pytest

from ergostat import model as mdl
from ergostat.leases import ENDED, TAKEN
from ergostat.spec import items as its
from ergostat.spec.engine import Engine
from ergostat.store import Project

MODEL = """
name: iris
materializations:
  flower:
    query: type.startswith('flower.') or type.startswith('epoch.')
    key: name
    fields:
      name: text
      w: {type: number, fold: add}
      passes: {type: integer, fold: add}
      state:
        values: [due, done]
    events:
      seen: {when: "type == 'flower.seen'", name: data.name}
      scored: {when: "type == 'flower.scored'", name: data.name, state: "set('done')"}
      step: {when: "type == 'flower.step'", name: "each(data.names)", w: "data.grad[id]"}
      bump: {when: "type == 'flower.bump'", name: "each(data.names)", w: "item.passes + 1 if item.passes else 1"}
      epoch: {when: "type == 'epoch.started'", name: "every('done')", state: "set('due')", passes: 1}
      all: {when: "type == 'epoch.all'", name: every(), w: data.dw}
"""


def project(tmp_path, text=MODEL) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    return Project(mdl.load(tmp_path))


def flowers(p) -> dict:
    return {i.id: i for i in its.project(p.events, p.model.spec, "flower")}


@pytest.mark.parametrize("indexed", [True, False])
def test_every_reaches_each_existing_object_in_its_states(tmp_path, indexed, monkeypatch):
    p = project(tmp_path)
    if not indexed:
        monkeypatch.setattr(its, "_index", lambda *a, **k: None)
    for n in ("a", "b", "c"):
        p.events.add("flower.seen", item="flower/" + n, source="t", data={"name": n})
    p.events.add("flower.scored", item="x", source="t", data={"name": "a"})
    p.events.add("flower.scored", item="x", source="t", data={"name": "b"})
    p.events.add("epoch.started", item="run/1", source="t", data={})
    p.events.add("flower.seen", item="flower/d", source="t", data={"name": "d"})      # made after it: not reached
    got = flowers(p)
    assert {i: got[i].state for i in got} == {"a": "due", "b": "due", "c": "due", "d": "due"}
    assert [got[i].fields.get("passes") for i in "abcd"] == [1, 1, None, None]
    assert got["a"].fields["name"] == "a"                     # its key field is its own
    p.events.add("epoch.all", item="run/1", source="t", data={"dw": 0.5})
    got = flowers(p)
    assert [got[i].fields.get("w") for i in "abcd"] == [0.5] * 4
    assert set(got) == set("abcd")                            # nothing new made


def test_each_fan_out_reads_the_object_it_folds_into(tmp_path):
    p = project(tmp_path)
    p.events.add("flower.step", item="x", source="t", data={"names": ["a", "b"], "grad": {"a": 0.25, "b": -1}})
    p.events.add("flower.bump", item="x", source="t", data={"names": ["a"]})
    got = flowers(p)
    assert got["a"].fields["w"] == 1.25 and got["b"].fields["w"] == -1


def test_every_outside_a_key_is_refused(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL).replace("w: data.dw", "w: every()"))
    with pytest.raises(Exception, match="every"):
        mdl.load(tmp_path)


CYCLE = """
name: pass
materializations:
  sample:
    query: type.startswith('sample.')
    key: name
    fields:
      name: text
      visits: {type: integer, fold: add}
      state:
        values: [queued, retired]
    events:
      seen: {when: "type == 'sample.seen'", name: data.name}
      visited: {when: "type == 'sample.visited'", name: data.name, visits: 1}
blocks:
  visit:
    type: program
    takes: {materialization: sample, at: queued, cycle: true}
    run: RUN
"""

RUN = 'echo "{\\"event\\": \\"sample.visited\\", \\"data\\": {\\"name\\": \\"$ERGOSTAT_ITEM\\"}}"'


def test_cycle_takes_each_item_again_in_turn(tmp_path):
    p = project(tmp_path, textwrap.dedent(CYCLE).replace("RUN", json.dumps(RUN)))
    for n in ("a", "b"):
        p.events.add("sample.seen", item="s/" + n, source="t", data={"name": n})
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        end = time.time() + 8
        while time.time() < end and len(p.events.query(n=None, type=ENDED)) < 4:
            time.sleep(0.05)
    finally:
        e.close()
    ended = [x["data"] for x in p.events.query(n=None, type=ENDED)]
    assert len(ended) >= 4 and all(d["how"] == "ack" for d in ended[:4]), ended
    order = [x["item"] for x in p.events.query(n=None, type=TAKEN)][:4]
    assert order == ["a", "b", "a", "b"], order                # to the back of the queue each time
    got = {i.id: i for i in its.project(p.events, p.model.spec, "sample")}
    assert got["a"].fields["visits"] >= 2 and got["a"].fields["lease"]["attempts"] == 0
