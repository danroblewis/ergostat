"""A SQL query's page words (``:system``, ``:materialization``, ``:item``, ``:agent``, ``:goal``, ``:session``) read the
page's word itself, nothing written beside the text, as a model query's ``$WORD`` does: a word the page has not is an
error that names it (the source when asked, ``check`` at its line), never a silent null; except the all-or-one form,
a query that tests ``:WORD is null``. A preset reads the page's words it takes the same way."""

from __future__ import annotations

from ergostat.datasources._interpolate import sql_code, sql_unbound, sql_words
from ergostat.spec.dashboards import bound, page_words
from ergostat.spec.ir import Panel
from tests.test_dashboards import MODEL as BOARD_MODEL, errors
from tests.test_query_params import ask, p  # noqa: F401

WORDS = ("system", "materialization", "item", "agent", "goal", "session")


def test_a_page_word_is_found_in_the_code_alone():
    text = "select ':item' as a, \":goal\" as b -- :agent\n, x /* :session */ from t where id = :materialization"
    assert sql_words(text) == {"materialization"}
    assert len(sql_code(text)) == len(text) and sql_code(text).count("\n") == 1
    assert sql_unbound(text, WORDS, set()) == ("materialization", 2)
    assert sql_unbound(text, WORDS, {"materialization"}) is None
    assert sql_unbound("select :n, :since, :field", WORDS, set()) is None           # (not the page's words)
    assert sql_unbound("select 1 where (:item IS NULL or id = :item)", WORDS, set()) is None   # (all or one)
    assert sql_unbound("select 1 where :item is not null and id = :item", WORDS, set()) is None


def test_the_source_refuses_a_page_word_not_given_and_names_it(p):  # noqa: F811
    r = ask(p, "select count(*) as n from item_list\nwhere materialization = :materialization")
    assert r.get("error_kind") == "refused" and ":materialization (line 2" in r["error"] and "has no materialization" in r["error"], r
    r = ask(p, "select count(*) as n from item_list where materialization = :materialization", {"materialization": "ticket"})
    assert r["rows"] == [[3]] or r["rows"] == [["1", 3]], r
    r = ask(p, "select count(*) as n from item_list where (:materialization is null or materialization = :materialization)")
    assert "error" not in r, r                                     # (all or one: none given reads every materialization)
    r = ask(p, "select :field is null as missing")                 # (a table's own word: null until its control sets it)
    assert "error" not in r, r


def board(tmp_path, body: str) -> list[str]:
    return [x.message for x in errors(tmp_path, BOARD_MODEL + "  board:\n" + body)]


def test_check_says_a_page_word_the_page_cannot_give(tmp_path):
    got = board(tmp_path, "    panels:\n      - {panel: table, query: {sql: \"select 1\\nwhere id = :goal\"}}\n")
    assert any(":goal (line 2 of its SQL) reads the page's word goal, and this page has no goal" in m for m in got), got
    got = board(tmp_path, "    page: goal\n    panels:\n      - {panel: table, query: {sql: \"select :goal as g\"}}\n")
    assert got == [], got
    got = board(tmp_path, "    panels:\n      - {panel: table, query: {sql: \"select :system as s\"}}\n")
    assert got == [], got                                          # (every page has its system)
    got = board(tmp_path, "    panels:\n      - {panel: table, query: {sql: \"select 1 where :item is null or id = :item\"}}\n")
    assert got == [], got
    got = board(tmp_path, "    page: goal\n    panels:\n      - {panel: table, query: {sql: \"select :goal\", goal: $goal}}\n")
    assert any("drop goal:" in m for m in got), got               # (the old key beside it: refused, no shim)
    got = board(tmp_path, "    panels:\n      - {panel: table, query: {preset: materialization-stays}}\n")
    assert any(":materialization" in m and "has no materialization" in m for m in got), got
    got = board(tmp_path, "    page: materialization\n    panels:\n      - {panel: table, query: {preset: materialization-stays}}\n")
    assert got == [], got
    got = board(tmp_path, "    panels:\n      - {panel: bars, query: [{id: a, sql: \"select :agent as a\"}]}\n")
    assert any(":agent (line 1 of its SQL)" in m for m in got), got


def test_the_server_fills_a_dashboards_sql_from_the_address():
    assert page_words({"sql": "select :item, ':goal'"}, {"item": "a/1", "goal": "g", "system": ""}) == {"item": "a/1"}
    assert page_words({"preset": "item-relations"}, {"item": "a/1", "materialization": "p"}) == {"item": "a/1"}
    assert page_words({"sql": "select :item", "item": "b/2"}, {"item": "a/1"}) == {}           # (one written wins)
    assert page_words({"model": "$item | as table"}, {"item": "a/1"}) == {}
    x = bound(Panel("table", "", "m", "", {"query": {"sql": "select :system, :item"}}), {"system": "", "item": "a/1"})
    assert x.params["query"] == {"sql": "select :system, :item", "system": "", "item": "a/1"}
