"""Associations' links in the item index (docs/proposals/associations.md section 4, step 1): a relation made from events
(``from:``) writes a link for each pair of items one event of that kind folds into, with the facts it keeps; each
association's counts (links, the items at each end with any, the most one item has) are kept as links are added and
taken out, so cardinality is a read; never a scan of the record."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.spec import itemindex
from ergostat.store import Project
from tests import iris_model as iris
from tests.test_relations import problems
from tests.test_sql_source import rows

T0 = time.time() - 3000


@pytest.fixture
def lab(tmp_path):
    iris.write(tmp_path)
    p = Project(mdl.load(tmp_path))
    iris.record(p.events, T0)
    return p


def _ix(p):
    ix = itemindex.index_for(p.events, p.model.spec, False)
    ix.catch_up(p.events)
    return ix


def _counted(ix) -> dict:
    return {(x["materialization"], x["relation"]): x for x in ix.association_counts()}


def _by_hand(ix) -> dict:
    """The counts worked out from the links themselves (what the kept counts must equal)."""
    out: dict = {}
    for a, r, d in ix.links():
        out.setdefault(r, []).append((a, d))
    got = {}
    for r, pairs in out.items():
        froms, tos = {}, {}
        for a, d in pairs:
            froms[a] = froms.get(a, 0) + 1
            tos[d] = tos.get(d, 0) + 1
        got[r] = {"links": len(pairs), "from linked": len(froms), "to linked": len(tos), "from most": max(froms.values()),
                  "to most": max(tos.values())}
    return got


def test_an_event_naming_a_run_and_a_flower_links_them_with_its_facts(lab):
    ix = _ix(lab)
    got = [x for x in ix.links_from(["r-00"]) if x[1] == "flowers"]
    assert sorted(d for _, _, d in got) == ["f-000", "f-001", "f-002", "f-003"]
    assert sorted(a for a, r, _ in ix.links_to(["f-000"]) if r == "flowers") == ["r-00", "r-01", "r-02"]
    facts = rows(lab, "select target, facts from item_links where id = 'r-01' and relation = 'flowers' order by target")
    assert facts[0] == ["f-000", '{"predicted": "versicolor"}']
    field = rows(lab, "select target, facts from item_links where id = 'r-01' and relation = 'experiment'")
    assert field == [["iris-baseline", None]]


def test_each_association_s_counts_are_kept_as_it_folds(lab):
    ix = _ix(lab)
    c = _counted(ix)
    assert c[("run", "flowers")] == {"materialization": "run", "relation": "flowers", "links": 11, "from linked": 3,
                                     "to linked": 4, "from most": 4, "to most": 3}
    assert c[("run", "experiment")]["links"] == 3 and c[("run", "experiment")]["to linked"] == 1
    assert {r: {k: v for k, v in x.items() if k not in ("materialization", "relation")} for (_, r), x in c.items()} == _by_hand(ix)
    got = rows(lab, "select materialization, relation, links, from_linked, to_linked, from_most, to_most "
                    "from association_counts order by relation")
    assert got == [["run", "experiment", 3, 3, 1, 1, 3], ["run", "flowers", 11, 3, 4, 4, 3]]


def test_counts_follow_links_added_moved_and_repeated(lab):
    ix = _ix(lab)
    t = T0 + 2000
    lab.events.add("run.predicted", source="lab", at=t, data={"run": "r-02", "flower": "f-003", "predicted": "setosa"})
    lab.events.add("run.predicted", source="lab", at=t + 1, data={"run": "r-00", "flower": "f-000", "predicted": "virginica"})
    lab.events.add("run.started", source="lab", at=t + 2, data={"run": "r-09", "model": "tree", "experiment": "iris-wide"})
    ix = _ix(lab)
    c = _counted(ix)
    assert c[("run", "flowers")]["links"] == 12 and c[("run", "flowers")]["to most"] == 3   # (a repeat: one link)
    assert c[("run", "experiment")] == {"materialization": "run", "relation": "experiment", "links": 4,
                                             "from linked": 4, "to linked": 2, "from most": 1, "to most": 3}
    assert rows(lab, "select facts from item_links where id = 'r-00' and target = 'f-000'") == [['{"predicted": "virginica"}']]
    assert {r: {k: v for k, v in x.items() if k not in ("materialization", "relation")} for (_, r), x in c.items()} == _by_hand(ix)


def test_counts_survive_items_taken_out_and_a_rebuild(lab):
    ix = _ix(lab)
    before = _counted(ix)
    rid = ix.db.execute('select rid from "items/run" where id = ?', ("r-00",)).fetchone()[0]
    with ix.lock:
        ix.db.execute("begin")
        ix._take_out([(rid,)])
        ix.db.execute("commit")
    c = _counted(ix)
    assert c[("run", "flowers")]["links"] == 7 and c[("run", "flowers")]["from linked"] == 2
    assert c[("run", "flowers")]["to most"] == 2 and c[("run", "experiment")]["links"] == 2
    itemindex.reindex(lab.events, lab.model.spec)                   # built again from the record: as it folded
    assert _counted(_ix(lab)) == before


def test_the_new_relation_keys_are_checked(tmp_path):
    bad = iris.MODEL.replace("cardinality: N:M", "cardinality: many")
    assert any("cardinality" in x for x in problems(tmp_path, bad))
    bad = iris.MODEL.replace("role: evaluates", "role: 42")
    assert any("role" in x for x in problems(tmp_path, bad))
    bad = iris.MODEL.replace("{materialization: experiment, inverse: runs, role: part of}",
                             "{materialization: experiment, inverse: runs, facts: [x]}")
    assert any("facts" in x for x in problems(tmp_path, bad))
    assert problems(tmp_path, iris.MODEL) == []
    iris.write(tmp_path)
    r = mdl.load(tmp_path).spec.items["run"].relations["flowers"]
    assert (r.role, r.cardinality, r.source, r.facts, r.inferred) == ("evaluates", "N:M", "run.predicted", ["predicted"], None)
