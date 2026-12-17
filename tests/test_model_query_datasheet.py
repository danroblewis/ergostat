"""C19, the datasheet (docs/bible/proposals/record-shape.md, decided 2026-12-16): ``as datasheet`` (its grain explicit:
the slice's focus, or ``per item``), ``of fields`` / ``of readings``, the component's declared options in words
after the shape (``as graph nodes as schema``: the ERD; the old bracket an error naming them), ``as schema`` in words a field, the ERD's fan-out and
layers, ``items | as table`` with every own field, and the check refusing an option said twice."""

from __future__ import annotations

import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.modelquery.parse import parse
from ergostat.store import Project
from ergostat.web.server import Live
from tests import iris_model as iris

NOW = time.time()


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


# ---- the syntax

def last(text):
    return parse(text).steps[-1]


def test_as_datasheet_of_and_per_are_read_after_its_shape():
    a = last("all | materialization run | as datasheet of fields").args
    assert (a.get("panel") or a.get("shape"), a.get("of")) in (("datasheet", "fields"), ("table", "fields"))
    a = last("all | materialization run | items | as datasheet per item").args
    assert a.get("per") == "item"


def test_words_after_the_shape_set_the_components_options():
    a = last("all | where kind = materialization | as graph nodes as schema").args
    assert a["draw"] == {"node": {"datasheet": {"of": "fields"}}}
    assert a["options"] == ["nodes as schema"]
    a = last("all | materialization run | items | as datasheet per item fields 8").args
    assert a["draw"] == {"fields": 8} and a["per"] == "item"
    a = last("all | materialization run | as datasheet fields 8 of fields").args     # (in any order)
    assert a["draw"] == {"fields": 8} and a["of"] == "fields"
    a = last("all | as graph nodes as datasheet of fields").args
    assert a["options"] == ["nodes as datasheet"]


@pytest.mark.parametrize("text, said", [
    ("all | as table of fields", "of fields or of readings follows as datasheet"),
    ("all | as table per item", "as datasheet"),
    ("all | as table nodes as schema", "nodes follows as graph, not as table"),
    ("all | as graph nodes as boxes", "a node is drawn as schema or as datasheet"),
    ("all | as datasheet fields 8 fields 3", "fields is said once"),
    ("all | as graph ()", "takes no bracket"),
])
def test_what_cannot_follow_a_shape_is_said_where_it_is(text, said):
    with pytest.raises(QueryError) as e:
        parse(text)
    assert said in e.value.reason


@pytest.mark.parametrize("text, said", [
    ("all | as graph (nodes as schema)", "write `as graph nodes as schema`"),
    ("all | as datasheet (first 5)", "write `first 5 | as datasheet`"),
    ("all | items | as datasheet per item (first 5, fields 8)", "write `first 5 | as datasheet per item fields 8`"),
    ("all | as (datasheet (first 5); table)", "write `first 5 | datasheet`"),
])
def test_the_old_bracket_after_as_is_an_error_naming_the_words(text, said):
    with pytest.raises(QueryError) as e:
        parse(text)
    assert said in e.value.reason


@pytest.mark.parametrize("old, new", [
    ("all | materializations | as graph (nodes as schema)", "all | materializations | as graph nodes as schema"),
    ("all | materialization run | as datasheet (first 5, fields 8)",
     "all | materialization run | first 5 | as datasheet fields 8"),
    ("all | items | as datasheet per item (fields 8)", "all | items | as datasheet per item fields 8"),
])
def test_the_migration_rewrites_the_bracket_as_words(old, new):
    from ergostat.modelquery.migrate import rewrite
    got, rules = rewrite(old)
    assert got == new and rules
    parse(got)


def test_each_member_of_a_fork_keeps_its_own_tail():
    q = parse("all | materialization run | as (datasheet per item fields 8; graph nodes as schema)")
    a, b = q.steps[-1].args["fork"]
    assert a["per"] == "item" and a["draw"] == {"fields": 8} and b["options"] == ["nodes as schema"]


# ---- the engine

def test_one_item_is_one_datasheet_headed_by_its_kind_and_name(lab):
    got = ask(lab, "all | item r-00 | as datasheet")
    assert got["profile"] == "datasheet" and got["panel"] == "datasheet"
    assert len(got["rows"]) == 1
    head = got["heads"][0]
    assert head["kind"] == "run" and head["name"] == "r-00" and head["link"]
    assert {"model", "accuracy"} <= {c["name"] for c in got["columns"]}


def test_more_than_one_thing_asks_for_its_grain(lab):
    with pytest.raises(QueryError) as e:
        ask(lab, "all | materialization run | items | as datasheet")
    assert "per item" in e.value.reason


def test_per_item_a_datasheet_each_with_every_own_field(lab):
    got = ask(lab, "all | materialization flower | items | as datasheet per item")
    assert got["profile"] == "datasheet" and len(got["heads"]) == len(got["rows"]) == 6
    assert {"species", "sepal_length"} <= {c["name"] for c in got["columns"]}
    assert all(h["kind"] == "flower" and h["link"] for h in got["heads"])


def test_first_before_as_cuts_the_items_and_fields_after_it_is_the_drawings(lab):
    got = ask(lab, "all | materialization flower | items | first 2 | as datasheet per item fields 3")
    assert len(got["heads"]) == len(got["rows"]) == 2
    assert got["draw"]["fields"] == 3


def test_readings_of_one_field_carry_the_field_and_its_statistic(lab):
    got = ask(lab, "all | materialization flower | items | count, mean sepal_length, max sepal_length | as datasheet")
    assert got["of"] == "readings"
    by = {c["name"]: c for c in got["columns"]}
    assert (by["mean sepal_length"]["field"], by["mean sepal_length"]["stat"]) == ("sepal_length", "mean")
    assert by["max sepal_length"]["stat"] == "max" and "field" not in by["count"]


def test_a_grouped_reading_is_a_map(lab):
    got = ask(lab, "all | materialization flower | items | count by species | as datasheet")
    (row,) = rows(got)
    assert row["count"] == {"setosa": 2, "versicolor": 2, "virginica": 2}


def test_the_schema_says_each_field_in_words_and_heads_with_its_key(lab):
    got = ask(lab, "all | materialization flower | as schema")
    fields = {r["field"]: r for r in rows(got)}
    assert fields["species"]["type word"] in ("text", "3 values") and fields["species"]["held"]
    assert fields["sepal_length"]["held"] == "4.5 – 5"
    assert fields["flower"]["type word"] == "key" and fields["flower"]["held"] == "each once"
    assert all(r["inferred"] is False for r in fields.values() if r["declared"])
    head = got["heads"][0]
    assert head["kind"] == "materialization" and head["name"] == "flower"
    assert "key flower" in head["facts"]


def test_items_as_a_table_with_no_show_has_every_own_field(lab):
    names = [c["name"] for c in ask(lab, "all | materialization run | items | as table")["columns"]]
    assert {"model", "accuracy", "experiment"} <= set(names)
    assert names[:2] == ["id", "state"]


def test_the_erd_boxes_each_kind_as_its_datasheet_and_counts_each_edges_fan_out(lab):
    got = ask(lab, "all | where kind = materialization | drop where internal | as graph nodes as schema")
    assert got["shape"] == "graph"
    assert got["draw"]["node"]["datasheet"] == {"of": "fields"}
    nodes = dict(zip(got["nodes"]["id"], got["nodes"]["sheets"], strict=True))
    run = next(v for k, v in nodes.items() if k.endswith("run"))
    names = [f["name"] for f in run["fields"]]
    assert names[0] == "run" and "flowers" not in names        # (its relations are its edges, not its fields)
    edges = got["edges"]
    fields = {f["name"]: f["values"] for f in edges["fields"]}
    assert len(edges["fields"]) <= 20
    exp = next(i for i, r in enumerate(fields["relation"]) if r == "experiment")
    # (N:1: the experiment it names comes first, its runs after it; one parent linked of two, three runs)
    assert edges["source"][exp].endswith("experiment") and edges["target"][exp].endswith("run")
    assert fields["fan"][exp] == "1 of 2 → 3" and fields["each"][exp] == "3 each"
    assert fields["orders"][exp] == "yes"


def test_an_option_said_in_the_query_and_in_draw_is_refused(tmp_path):
    from ergostat.spec import read
    iris.write(tmp_path)
    f = tmp_path / "ergostat.yaml"
    board = ("dashboards:\n"
             "  kinds:\n"
             "    panels:\n"
             "      - name: Kinds\n"
             "        query: {model: \"all | where kind = materialization | as graph nodes as schema\"}\n"
             "        draw: {node: {datasheet: {of: fields}}}\n")
    f.write_text(f.read_text() + board)
    said = [str(x) for x in read(f)[1] if x.level == "error"]
    assert any("say it once" in x for x in said), said
    f.write_text(f.read_text().replace("draw: {node: {datasheet: {of: fields}}}", "draw: {layout: down}"))
    assert not [str(x) for x in read(f)[1] if x.level == "error"]
