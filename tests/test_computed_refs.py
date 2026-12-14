"""Computed fields that read another item (SPEC §5a, *Computed fields*; F4): ``item('ID').FIELD`` by id and
``RELATION.FIELD`` through a declared relation (a field's, or one made from events), worked out when the item is read,
never folded; a block's ``takes: where:`` on one follows the item it reads, with no event about the item taken."""

from __future__ import annotations

import json
import textwrap
import time

from ergostat import model as mdl
from ergostat.leases import TAKEN
from ergostat.spec import items as its
from ergostat.spec.engine import Engine
from ergostat.store import Project
from tests import iris_model as iris
from tests.test_materialization_computed import errors

MODEL = """
name: refs
materializations:
  model:
    query: type == 'model.set'
    key: name
    fields:
      name: text
      w0: number
      best: number
    events:
      set: {when: "type == 'model.set'", name: data.name, w0: data.w0, best: data.best}
  flower:
    query: type.startswith('flower.')
    key: flower
    fields:
      flower: text
      x: number
      guess: {type: number, from: "model.w0 * x"}
      by_id: {type: number, from: "item('iris').w0"}
      better: {type: boolean, from: "guess != None and guess > item('iris').best"}
      state: {values: [waiting, done]}
    events:
      seen: {when: "type == 'flower.seen'", flower: data.flower, x: data.x, model: data.model, state: set('waiting')}
      done: {when: "type == 'flower.done'", flower: data.flower, state: set('done')}
    relations:
      model: {materialization: model, cardinality: N:1}
BLOCKS
"""

BLOCK = """
blocks:
  pick:
    type: program
    takes: {materialization: flower, at: waiting, where: {better: true}}
    pool: 2
    run: RUN
"""

RUN = 'echo "{\\"event\\": \\"flower.done\\", \\"data\\": {\\"flower\\": \\"$ERGOSTAT_ITEM\\"}}"'


def project(tmp_path, blocks: str = "") -> Project:
    text = textwrap.dedent(MODEL).replace("BLOCKS\n", textwrap.dedent(blocks).replace("RUN", json.dumps(RUN)))
    (tmp_path / "ergostat.yaml").write_text(text)
    m = mdl.load(tmp_path)
    assert m.spec is not None, [str(e) for e in m.errors]
    return Project(m)


def flowers(p) -> dict:
    return {i.id: i.fields for i in its.project(p.events, p.model.spec, "flower")}


def test_a_relation_and_an_id_are_read_when_the_item_is_read_and_follow_it(tmp_path):
    p = project(tmp_path)
    k = p.model.spec.items["flower"]
    assert [f for f, _ in k.computed_late] == ["guess", "by_id", "better"] and not k.computed
    p.events.add("model.set", data={"name": "iris", "w0": 2.0, "best": 5.0})
    p.events.add("flower.seen", data={"flower": "f1", "x": 3.0, "model": "iris"})
    got = flowers(p)["f1"]
    assert got["guess"] == 6.0 and got["by_id"] == 2.0 and got["better"] is True
    p.events.add("model.set", data={"name": "iris", "w0": 1.0, "best": 5.0})   # (no event about the flower)
    got = flowers(p)["f1"]
    assert got["guess"] == 3.0 and got["by_id"] == 1.0 and got["better"] is False


def test_an_item_not_there_reads_null(tmp_path):
    p = project(tmp_path)
    p.events.add("flower.seen", data={"flower": "f1", "x": 3.0, "model": "nothing"})
    got = flowers(p)["f1"]
    assert "guess" not in got and "by_id" not in got and got.get("better") is False


def test_item_is_refused_outside_a_computed_field(tmp_path):
    text = textwrap.dedent(MODEL).replace("BLOCKS\n", "").replace(
        "x: data.x,", "x: \"item('iris').w0\",")
    got = errors(tmp_path, text)
    assert any(code == "item-outside-computed" or "only a computed field" in msg for code, msg in got), got


def test_a_block_takes_an_item_once_the_item_it_reads_changes(tmp_path):
    p = project(tmp_path, BLOCK)
    p.events.add("model.set", data={"name": "iris", "w0": 1.0, "best": 5.0})
    p.events.add("flower.seen", data={"flower": "f1", "x": 3.0, "model": "iris"})
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        time.sleep(1.0)
        assert not [x for x in p.events.query(n=None, type=TAKEN)]
        p.events.add("model.set", data={"name": "iris", "w0": 2.0, "best": 5.0})   # 6 > 5: f1 is better now
        end = time.time() + 4
        while time.time() < end and not p.events.query(n=None, type=TAKEN):
            time.sleep(0.05)
        assert [x["item"] for x in p.events.query(n=None, type=TAKEN)] == ["f1"]
    finally:
        e.close()


def test_a_relation_made_from_events_is_followed_through_its_links(tmp_path):
    text = iris.MODEL.replace("      accuracy: number\n", "      accuracy: number\n"
                              "      lengths: {type: list, from: \"flowers.sepal_length\"}\n"
                              "      title: {type: text, from: \"experiment.title\"}\n")
    iris.write(tmp_path, text)
    p = Project(mdl.load(tmp_path))
    assert p.model.spec is not None, [str(e) for e in p.model.errors]
    iris.record(p.events, time.time() - 3000)
    runs = {i.id: i.fields for i in its.project(p.events, p.model.spec, "run")}
    assert runs["r-00"]["lengths"] == [4.5, 4.6, 4.7, 4.8]
    assert runs["r-00"]["title"]
