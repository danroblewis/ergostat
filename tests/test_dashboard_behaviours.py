"""A dashboard's variables and its panels' behaviours (the component sheets' vocabulary, approved 2026-11-29):

- ``variables:`` on a dashboard, ``on:``, ``axis:``, ``repeat:`` and ``live:`` on a panel are checked, each wrong one
  an error that says why, and declared for the editor (GET /api/panel-kinds).
- A variable reaches a query as a value, never as text: SQL binds it (``:session``), the event query makes it a
  constant of its parse (``$session``); PromQL writes it in escaped (tests/test_dashboard_variables.py). No value can
  change what a query means."""

from __future__ import annotations

import base64
import json

import pytest

from ergostat.eventquery import QueryError, compile_query, listed
from ergostat.web import dashboard_api
from ergostat.web.server import Live, api
from tests.test_dashboards import MODEL as BOARD_MODEL, errors
from tests.test_query_params import T, project

HOSTILE = ["x' or 1=1 --", "ticket/0' or '1'='1", "a\") or true or (\"", "$other", "", "ticket/0\n"]


def board(tmp_path, body: str) -> list[str]:
    return [p.message for p in errors(tmp_path, BOARD_MODEL + "  board:\n" + body)]


GOOD = """\
    variables:
      session: {values: none, default: latest}
      owner: {values: {sql: "select distinct owner from ticket"}, default: all, title: Owner}
      kind: {values: {promql: "label_values(ergostat_items, kind)"}, default: ticket}
    panels:
      - {panel: table, query: {sql: "select id from ticket where (:owner is null or owner = :owner)"},
         on: {click: {set: session, from: id}, hover: detail}, live: true,
         draw: {sortable: true, search: true, page: 20}}
      - {panel: log, query: {events: "key == $session"}, live: true}
      - {panel: spans, query: {preset: item-state-timeline, item: $session}, on: {drag: window, click: beside},
         axis: share}
      - {panel: time-chart, query: {promql: "sum(up)"}, on: {drag: window}, axis: share}
      - {panel: stat, query: {sql: "select 1 as n"}, repeat: {by: {sql: "select id from ticket"}}}
      - {panel: table, query: {sql: "select :row as id"}, repeat: $owner}
      - {panel: bars, query: {sql: "select 'a' as k, 1 as n"}, on: {click: link}}
      - {panel: decisions, query: {preset: inbox-decisions}, repeat: row}
"""


def test_variables_and_behaviours_check_and_reach_the_page(tmp_path):
    assert board(tmp_path, GOOD) == []
    from ergostat.spec import read
    spec, _ = read(tmp_path / "ergostat.yaml")
    d = spec.dashboards["board"]
    assert d.variables == {"session": {"values": None, "default": "latest"},
                           "owner": {"values": {"sql": "select distinct owner from ticket"}, "default": "all",
                                     "title": "Owner"},
                           "kind": {"values": {"promql": "label_values(ergostat_items, kind)"}, "default": "ticket"}}
    from ergostat.spec.dashboards import plain
    got = plain(d)
    assert got["variables"] == d.variables
    assert got["panels"][0]["on"] == {"click": {"set": "session", "from": "id"}, "hover": "detail"}
    assert got["panels"][0]["live"] is True and got["panels"][2]["axis"] == "share"
    assert got["panels"][4]["repeat"] == {"by": {"sql": "select id from ticket"}} and got["panels"][5]["repeat"] == "$owner"


@pytest.mark.parametrize("body, says", [
    ("    variables: [a]\n    panels: [{panel: document, draw: {text: x}}]\n", "variables: a map"),
    ("    variables: {Bad-Name: {}}\n    panels: [{panel: document, draw: {text: x}}]\n", "lowercase letters"),
    ("    variables: {window: {}}\n    panels: [{panel: document, draw: {text: x}}]\n", "the page's own"),
    ("    variables: {row: {}}\n    panels: [{panel: document, draw: {text: x}}]\n", "the page's own"),
    ("    variables: {a: {colour: red}}\n    panels: [{panel: document, draw: {text: x}}]\n", "not a key of a variable"),
    ("    variables: {a: {values: {sql: 1}}}\n    panels: [{panel: document, draw: {text: x}}]\n", "values: none"),
    ("    variables: {a: {values: {promql: 'sum(up)'}}}\n    panels: [{panel: document, draw: {text: x}}]\n", "label_values"),
    ("    variables: {a: {values: none, default: all}}\n    panels: [{panel: document, draw: {text: x}}]\n", "default: all"),
    ("    variables: {a: {default: [x]}}\n    panels: [{panel: document, draw: {text: x}}]\n", "all, latest, first, none"),
    ("    variables: {" + ", ".join(f"v{i}: {{}}" for i in range(9)) + "}\n    panels: [{panel: document, draw: {text: x}}]\n",
     "at most 8"),
    ("    panels: [{panel: table, query: {sql: select 1}, on: {click: {set: nope, from: id}}}]\n",
     "not a variable of this dashboard"),
    ("    variables: {s: {}}\n    panels: [{panel: table, query: {sql: select 1}, on: {click: {set: s}}}]\n",
     "{set: VARIABLE, from: COLUMN}"),
    ("    panels: [{panel: table, query: {sql: select 1}, on: {click: window}}]\n", "on.click: one of"),
    ("    panels: [{panel: table, query: {sql: select 1}, on: {press: link}}]\n", "not a use"),
    ("    panels: [{panel: table, query: {sql: select 1}, on: {drag: window}}]\n", "nothing to drag"),
    ("    panels: [{panel: document, draw: {text: x}, on: {click: link}}]\n", "nothing to click"),
    ("    panels: [{panel: table, query: {sql: select 1}, on: link}]\n", "on: a map"),
    ("    panels: [{panel: table, query: {sql: select 1}, axis: share}]\n", "axis: share, on a panel over time"),
    ("    panels: [{panel: spans, query: {sql: select 1}, axis: own}]\n", "axis: share"),
    ("    panels: [{panel: stat, query: {sql: select 1}, live: true}]\n", "live: true or false, on a log or a table"),
    ("    panels: [{panel: diagram, query: {model: \"all | as dynamics\"}, repeat: row}]\n", "repeat: row is once per row"),
    ("    panels: [{panel: table, query: {sql: select 1}, repeat: $nope}]\n", "not a variable"),
    ("    variables: {s: {}}\n    panels: [{panel: table, query: {sql: select 1}, repeat: $s}]\n", "no values"),
    ("    panels: [{panel: table, query: {sql: select 1}, repeat: {by: {preset: nope}}}]\n", "repeat.by"),
    ("    panels: [{panel: table, query: {sql: select 1}, repeat: 3}]\n", "row, $VARIABLE or {by: QUERY}"),
    ("    panels: [{panel: log, query: {events: \"key == $nope\"}}]\n", "$nope has no value"),
    ("    panels: [{panel: table, query: {preset: item-state-timeline, item: $row}}]\n", "taken from no address"),
    ("    panels: [{panel: table, query: {model: \"all | goal $goal | as table\"}}]\n",
     "$goal (at character 12) is taken from no address: this page has no word goal"),
    ("    panels: [{panel: table, query: {model: \"$system | as table\", system: $system}}]\n",
     "query.system: a model query takes no words beside it"),
    ("    panels: [{panel: diagram, query: {model: \"$system | as dynamics\", system: $system}}]\n",
     "query.system: a model query takes no words beside it"),
    ("    panels: [{panel: table, query: {sql: \"select id from ticket\\nwhere owner = $owner\"}}]\n",
     "$owner (line 2 of its SQL): in SQL a word or a variable is a bound parameter, never text written in: write :owner"),
    ("    panels: [{panel: log, query: {events: \"source == $agent\"}}]\n", "$agent has no value here"),
])
def test_a_wrong_variable_or_behaviour_is_an_error_that_says_why(tmp_path, body, says):
    got = board(tmp_path, body)
    assert len(got) == 1 and says in got[0], got


def test_a_query_reads_the_page_s_words_itself_with_nothing_beside_it(tmp_path):
    assert board(tmp_path, """\
    panels:
      - {panel: table, query: {model: "$system | where kind = goal | as table"}}
      - {panel: diagram, query: {model: "$system | as dynamics"}}
      - {panel: log, query: {events: "source == $system"}}
      - {panel: table, query: {sql: "select '$x' as a, :system as s -- $y"}}
""") == []
    assert board(tmp_path, """\
    page: agent
    panels:
      - {panel: log, query: {events: "source == $agent"}}
      - {panel: table, query: {model: "all | where kind = block and name = $agent | as table"}}
      - {panel: transcript, query: {model: "all | sessions | where id = $item | events | as log"}}
""") == []


def test_the_editor_is_offered_each_behaviour_a_kind_takes():
    got = dashboard_api.kinds()
    assert {"on", "repeat", "live"} <= set(got["table"]["shared"]) and "live" in got["log"]["shared"]
    assert "axis" in got["time-chart"]["shared"] and got["time-chart"]["shared"]["axis"]["words"] == ["share"]
    assert "live" not in got["diagram"]["shared"] and "live" not in got["stat"]["shared"]
    assert {"sortable", "search", "page"} <= set(got["table"]["draw"])
    assert "repeat" not in got["decisions"]["draw"]                    # (a panel's own, not its component's)


# ---- binding: a variable is a value, never text

def ask(p, text: str, vars: dict | None = None, source: str = "sql") -> dict:
    q = {"id": "a", "source": source, "text": text, **({"vars": vars} if vars is not None else {})}
    body = {"since": 3600.0, "until": T + 3600, "points": 60, "queries": [q]}
    enc = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    [r] = api(Live(p), "query", {"q": [enc]})["results"]
    return r


@pytest.fixture
def p(tmp_path):
    return project(tmp_path)


def test_sql_binds_a_variable_as_a_parameter(p):
    assert ask(p, "select id from ticket where id = :session", {"session": ["ticket/1"]})["rows"] == [["ticket/1"]]
    for v in HOSTILE:                                     # a value is only ever a value
        r = ask(p, "select :session as s, (select count(*) from ticket where id = :session) as n", {"session": [v]})
        assert r["rows"] == [[v, 0]], (v, r)
    r = ask(p, "select count(*) as n from ticket where (:owner is null or owner = :owner)", {"owner": []})
    assert r["rows"] == [["1", 3]] or r["rows"] == [[3]], r          # none chosen (all): null
    r = ask(p, "select count(*) as n from ticket where owner = :owner", {"owner": ["o'brien"]})
    assert r["rows"] in ([["1", 1]], [[1]]), r
    r = ask(p, "select 1 as n where :owner = 'a'", {"owner": ["a", "b"]})
    assert r["error_kind"] == "refused" and "one value" in r["error"], r
    r = ask(p, "select '$owner' as n", {"owner": ["a"]})
    assert r["error_kind"] == "refused" and "write :owner" in r["error"], r       # (never written in)
    r = ask(p, "select :item as i", {"item": ["ticket/2"]})               # (a variable over the page's word)
    assert r["rows"] == [["ticket/2"]], r


def test_the_event_query_makes_a_variable_a_constant_of_its_parse(p):
    for v in [*HOSTILE, "ticket/1"]:
        got = listed(p.events, "key == $session", given={"session": [v]})
        assert [e["item"] for e in got["events"]] == (["ticket/1", "ticket/1"] if v == "ticket/1" else []), (v, got)
    got = listed(p.events, "key in $s and type == 'ticket.started'", given={"s": ["ticket/0", "ticket/2"]})
    assert sorted(e["item"] for e in got["events"]) == ["ticket/0", "ticket/2"]
    assert listed(p.events, "key == $s", given={"s": []})["events"] == []        # none chosen: null
    assert [e["item"] for e in listed(p.events, "key == '$s'", given={"s": ["ticket/1"]})["events"]] == []   # (a string's own)
    with pytest.raises(QueryError, match=r"\$s has no value"):
        compile_query("key == $s")
    with pytest.raises(QueryError, match="only fold functions"):
        compile_query("$s(1)", {"s": ["x"]})              # (a value is never a name or a call)


def test_the_event_query_binds_the_page_s_words_as_constants_of_its_parse(p):
    q = {"id": "a", "source": "events", "text": "key == $item", "params": {"item": "ticket/2"}}
    body = {"since": 3600.0, "until": T + 3600, "points": 60, "queries": [q]}
    enc = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    [r] = api(Live(p), "query", {"q": [enc]})["results"]
    assert sorted(e["type"] for e in r["events"]) == ["ticket.opened", "ticket.started"], r
    [r] = api(Live(p), "query", {"q": [base64.urlsafe_b64encode(json.dumps(
        {**body, "queries": [{**q, "params": {}}]}).encode()).decode().rstrip("=")]})["results"]
    assert r["error_kind"] == "refused" and "$item has no value here: the page has no word item" in r["error"], r
    got = api(Live(p), "events", {"query": ["key == $agent"], "vars": [json.dumps({"agent": ["ticket/2"]})]})   # (the page sends it so)
    assert [e["type"] for e in got["events"]] == ["ticket.opened", "ticket.started"]


def test_the_events_endpoint_takes_a_dashboard_s_variables(p):
    got = api(Live(p), "events", {"query": ["key == $session"], "vars": [json.dumps({"session": ["ticket/2"]})]})
    assert [e["type"] for e in got["events"]] == ["ticket.opened", "ticket.started"]
    got = api(Live(p), "events", {"query": ["key == $session"], "vars": [json.dumps({"session": ["x' or true"]})]})
    assert got["events"] == []
