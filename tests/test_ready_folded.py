"""The dispatcher's kept items (``leases/ready.py``) follow every item an event folds into, not only the item it is
about (SPEC §9.5): a ``flower.learned`` event about a flower folds into the species item named in its data (``key:``,
one or several by ``each()``), and that species item, now matching a block's ``takes: where:``, is taken at once,
with no other event about it."""

import json
import textwrap
import time

from ergostat import model as mdl
from ergostat.leases import TAKEN
from ergostat.spec.engine import Engine
from ergostat.store import Project

MODEL = """
name: iris
materializations:
  flower:
    query: type.startswith('flower.')
    fields:
      species: text
  species:
    query: type == 'flower.learned' or type == 'species.fitted'
    key: species
    fields:
      species: text
      n: {type: integer, fold: add}
      ready: boolean
      state:
        values: [learning, fitted]
    events:
      learned: {when: "type == 'flower.learned'", species: SPECIES, n: 1, ready: "data.ready or False"}
      fitted: {when: "type == 'species.fitted'", species: data.species, state: "set('fitted')"}
blocks:
  fit:
    type: program
    takes: {materialization: species, at: learning, where: {ready: true}}
    pool: 2
    run: RUN
"""

RUN = 'echo "{\\"event\\": \\"species.fitted\\", \\"data\\": {\\"species\\": \\"$ERGOSTAT_ITEM\\"}}"'


def project(tmp_path, species="data.species") -> Project:
    text = textwrap.dedent(MODEL).replace("RUN", json.dumps(RUN)).replace("SPECIES", json.dumps(species))
    (tmp_path / "ergostat.yaml").write_text(text)
    return Project(mdl.load(tmp_path))


def wait_for(cond, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        if got := cond():
            return got
        time.sleep(0.05)
    return cond()


def taken(p) -> set[str]:
    return {x["item"] for x in p.events.query(n=None, type=TAKEN)}


def test_an_event_about_a_flower_makes_its_species_ready_at_once(tmp_path):
    p = project(tmp_path)
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        p.events.add("flower.learned", item="flower/1", source="t", data={"species": "setosa", "ready": False})
        time.sleep(1.0)                                   # the dispatcher has looked, and keeps setosa (not ready)
        assert not taken(p)
        p.events.add("flower.learned", item="flower/2", source="t", data={"species": "setosa", "ready": True})
        assert wait_for(lambda: "setosa" in taken(p), 3), "taken once it matches where:, with no event about it"
    finally:
        e.close()


def test_each_folds_one_event_into_every_species_it_names(tmp_path):
    p = project(tmp_path, species="each(data.names)")
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        p.events.add("flower.learned", item="flower/1", source="t", data={"names": ["setosa", "virginica"]})
        time.sleep(1.0)
        assert not taken(p)
        p.events.add("flower.learned", item="flower/2", source="t", data={"names": ["setosa", "virginica"], "ready": True})
        assert wait_for(lambda: taken(p) >= {"setosa", "virginica"}, 3)
    finally:
        e.close()
