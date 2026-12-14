"""The ``associations`` step (story 9): the materializations a select step leaves as entities, an association a row, with
its role, cardinality, the multiplicity at each end, its source, declared or inferred, and its links; ``as table`` and
``as graph`` (S5: a node a materialization, an edge an association), read from the model and the item index's kept counts,
never the record."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live
from tests import iris_model as iris

NOW = time.time()
TABLE = "all | where kind = materialization | drop where internal | associations | as table"
GRAPH = "all | where kind = materialization | drop where internal | associations | as graph"


def ask(p, text, values=None):
    return answer(Live(p), p, text, values or {}, NOW - 3600, NOW + 5, 60, time.monotonic() + 10, False)


def rows(got):
    assert not got.get("error"), got
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=False)) for r in got["rows"]]


@pytest.fixture
def lab(tmp_path):
    iris.write(tmp_path)
    p = Project(mdl.load(tmp_path))
    iris.record(p.events, NOW - 2000)
    return p


def test_a_row_an_association_with_its_ends_counted(lab):
    got = {r["relation"]: r for r in rows(ask(lab, TABLE))}
    assert set(got) == {"flowers", "experiment"}
    f = got["flowers"]
    assert (f["from"], f["role"], f["to"], f["inverse"]) == ("run", "evaluates", "flower", "runs")
    assert (f["cardinality"], f["source"], f["declared"], f["links"]) == ("N:M", "event run.predicted", "declared", 11)
    # a run evaluates 1..* flowers (every run evaluated some); a flower is evaluated by 0..* runs (two never were)
    assert (f["from end"], f["to end"], f["from linked"], f["to linked"], f["most"]) == ("0..*", "1..*", 3, 4, "4 · 3")
    assert f["link"] == "/items/run?var-with=flowers"
    e = got["experiment"]
    # counted, not written: many runs to one experiment; an experiment with no run (iris-wide): 0..*
    assert (e["role"], e["cardinality"], e["source"], e["from end"], e["to end"]) == (
        "part of", "N:1", "field run.experiment", "0..*", "1")


def test_one_materialization_keeps_its_associations_either_way_the_far_end_a_stub(lab):
    got = rows(ask(lab, "all | materialization flower | associations | as table"))
    assert [(r["from"], r["to"]) for r in got] == [("run", "flower")]
    got = rows(ask(lab, "all | materialization experiment | associations | as table"))
    assert [r["relation"] for r in got] == ["experiment"]


def test_as_graph_a_node_a_materialization_an_edge_an_association(lab):
    g = ask(lab, GRAPH)
    assert not g.get("error"), g
    assert sorted(g["nodes"]["id"]) == ["materialization.experiment", "materialization.flower", "materialization.run"]
    fields = {f["name"]: f["values"] for f in g["nodes"]["fields"]}
    at = {i: n for n, i in enumerate(g["nodes"]["id"])}
    assert fields["says"][at["materialization.flower"]] == "6 items, no states"
    assert fields["says"][at["materialization.run"]] == "3 items, 1 open"
    assert fields["key"][at["materialization.run"]] == "run"
    e = {f["name"]: f["values"] for f in g["edges"]["fields"]}
    i = e["relation"].index("flowers")
    assert (e["role"][i], e["cardinality"][i], e["from end"][i], e["to end"][i]) == ("evaluates", "N:M", "0..*", "1..*")
    assert g["edges"]["source"][i] == "materialization.run" and g["edges"]["target"][i] == "materialization.flower"
    assert any("3 kinds of thing, 2 associations" in x for x in g.get("said", []))


def test_an_inferred_association_and_a_written_cardinality_before_any_link(tmp_path):
    text = iris.MODEL.replace("{materialization: experiment, inverse: runs, role: part of}",
                              "{materialization: experiment, inverse: runs, role: part of, cardinality: N:1, inferred: true}")
    iris.write(tmp_path, text)
    p = Project(mdl.load(tmp_path))
    got = {r["relation"]: r for r in rows(ask(p, TABLE))}
    assert got["experiment"]["declared"] == "inferred" and got["experiment"]["cardinality"] == "N:1"
    assert got["experiment"]["links"] == 0 and got["experiment"]["to end"] == "0..1"
    assert got["flowers"]["cardinality"] == "N:M" and got["flowers"]["links"] == 0
    g = ask(p, GRAPH)
    assert "inferred" in g["edges"]["evidence"]


def test_a_model_with_no_relations_has_none(tmp_path):
    text = iris.MODEL.split("    relations:")[0] + iris.MODEL.split("facts: [predicted]}")[1]
    iris.write(tmp_path, text.replace("        experiment: data.experiment\n        state: set('started')",
                                      "        state: set('started')"))
    p = Project(mdl.load(tmp_path))
    assert rows(ask(p, TABLE)) == []
    g = ask(p, GRAPH)                                # (the entities drawn all the same, no line between them)
    assert len(g["nodes"]["id"]) == 3 and g["edges"]["id"] == []


def test_subsystems_one_level_in_grouped_deeper_folded():
    from ergostat.modelquery.associations import _scope
    assert _scope("chat", "chat") == ("", None)
    assert _scope("chat", "chat/incidents") == ("chat/incidents", None)
    assert _scope("chat", "chat/incidents/pager") == ("chat/incidents", "chat/incidents/pager")
    assert _scope(None, "") == ("", None)
    assert _scope(None, "chat") == ("chat", None)
    assert _scope("all", "chat/incidents/pager") == ("chat", "chat/incidents")


def test_a_line_s_click_lists_the_from_materialization_with_each_item_s_links_counted(lab):
    q = "all | materialization run | items | show id, state, $with | sort id | as table"
    got = rows(ask(lab, q, {"with": "flowers"}))
    assert [(r["id"], r["flowers"]) for r in got] == [("r-00", 4), ("r-01", 4), ("r-02", 3)]
    assert list(rows(ask(lab, q, {"with": ""}))[0]) == ["id", "state"]      # (none chosen: no column)
    got = rows(ask(lab, q, {"with": "experiment"}))                         # (a field's: the key it holds)
    assert all("iris-baseline" in str(r["experiment"]) for r in got)


ITEM = "all | item $item | items | associations | as table"


def test_one_item_s_links_grouped_by_association(lab):
    got = rows(ask(lab, ITEM, {"item": "r-01"}))
    heads = list(dict.fromkeys(r["association"] for r in got))
    assert heads == ["evaluates · flower · 4 (N:M, event run.predicted)", "part of · experiment · 1 (field run.experiment)"]
    f = [r for r in got if r["role"] == "evaluates"]
    assert [r["item"] for r in f] == ["f-000", "f-001", "f-002", "f-003"]
    assert f[0]["facts"] == "predicted versicolor" and f[0]["said"] == "setosa, sepal length 4.5"
    e = next(r for r in got if r["role"] == "part of")
    assert (e["item"], e["said"], e["state"], e["way"]) == ("iris-baseline", "k-NN against the tree", "running", "it names")


def test_the_items_naming_it_read_by_the_inverse(lab):
    got = rows(ask(lab, ITEM, {"item": "f-000"}))
    assert {r["association"] for r in got} == {"runs · run · 3 (N:M, event run.predicted)"}
    assert [r["item"] for r in got] == ["r-00", "r-01", "r-02"] and {r["way"] for r in got} == {"names it"}
    got = rows(ask(lab, ITEM, {"item": "iris-baseline"}))
    assert {r["association"] for r in got} == {"runs · run · 3 (field run.experiment)"}
    assert rows(ask(lab, ITEM, {"item": "f-005"})) == []


def test_an_association_past_the_most_shown_says_how_many_more(tmp_path):
    iris.write(tmp_path)
    p = Project(mdl.load(tmp_path))
    iris.record(p.events, NOW - 2000, flowers=14, runs=1, evaluated=14)
    got = rows(ask(p, ITEM, {"item": "r-00"}))
    f = [r for r in got if r["role"] == "evaluates"]
    assert len(f) == 11 and f[-1]["item"] is None and f[-1]["said"] == "3 more" and f[-1]["more"] == "all 13 →"
    assert "follow%20flowers" in f[-1]["link"]
    assert f[0]["association"].startswith("evaluates · flower · 13 ")


def test_the_graph_s_new_words_are_checked():
    from ergostat.spec.dashboards import _graph_words
    ok = {"node": {"lines": ["{says}", "key {key}"]}, "group": "group",
          "edge": {"text": ["{role} >"], "ends": {"from": "from end", "to": "to end"}, "dashed": "declared", "link": "link"}}
    assert _graph_words(ok) is None
    assert "lines" in _graph_words({"node": {"lines": "{says}"}})
    assert "ends" in _graph_words({"edge": {"ends": {"left": "x"}}})
    assert "colour" in _graph_words({"edge": {"colour": "x"}})
    assert "group" in _graph_words({"group": ""})
