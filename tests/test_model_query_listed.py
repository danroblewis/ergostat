"""A table's own words asked of a model query's items (the Design Bible C1, B8: ``q``, ``sort``, ``n``, ``offset``; and
``finished: hide``): each answered by the source, so a search, an order and a page are of all the items, never of the
rows read; the answer says how many there are (``total``) and the finished it left out (``hidden``)."""

from __future__ import annotations

from tests.test_model_query import VALUES, ask, chirp  # noqa: F401 (the fixture)

LIST = "chirp | materialization task | items | show id, state, cost | as table"


def ids(got):
    return [r[0] for r in got["rows"]]


def test_without_the_words_it_answers_as_before(chirp):  # noqa: F811
    got = ask(chirp, LIST)
    assert sorted(ids(got)) == ["task/1", "task/2", "task/3"] and got["total"] == 3 and "hidden" not in got


def test_a_page_is_cut_by_the_source_and_says_the_total(chirp):  # noqa: F811
    first = ask(chirp, LIST, {**VALUES, "n": "2", "offset": "0", "sort": "id"})
    then = ask(chirp, LIST, {**VALUES, "n": "2", "offset": "2", "sort": "id"})
    assert ids(first) == ["task/1", "task/2"] and ids(then) == ["task/3"]
    assert first["total"] == then["total"] == 3


def test_sort_by_a_field_either_way(chirp):  # noqa: F811
    assert ids(ask(chirp, LIST, {**VALUES, "sort": "cost"})) == ["task/1", "task/2", "task/3"]
    assert ids(ask(chirp, LIST, {**VALUES, "sort": "-cost"})) == ["task/3", "task/2", "task/1"]


def test_search_reads_ids_and_fields(chirp):  # noqa: F811
    got = ask(chirp, LIST, {**VALUES, "q": "TASK/2"})
    assert ids(got) == ["task/2"] and got["total"] == 1
    assert ids(ask(chirp, LIST, {**VALUES, "q": "nothing-like-it"})) == []


def test_finished_hidden_says_how_many_and_in_which_states(chirp):  # noqa: F811
    from ergostat.spec.items import finishes, hidden_states
    p, _ = chirp
    assert hidden_states(finishes(p.events, p.model.spec, "task")) == ["stopped"]   # (the state its items have left none of)
    got = ask(chirp, LIST, {**VALUES, "finished": "hide"})
    assert sorted(ids(got)) == ["task/1", "task/2"]
    assert got["hidden"] == {"n": 1, "states": ["stopped"]} and got["total"] == 2
    assert sorted(ids(ask(chirp, LIST, {**VALUES, "finished": "show"}))) == ["task/1", "task/2", "task/3"]
