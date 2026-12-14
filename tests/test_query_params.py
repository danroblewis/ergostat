"""The query layer's parameters and views (the Design Bible 5.2, C.0; docs/roadmap/panels-consolidation.md, phase 2).

- The page's words reach SQL as bound parameters (``:materialization``), never as text spliced in: a value that would
  change what the query means is only a value, and a name outside the fixed list is refused.
- They reach PromQL written in by its rules (``$materialization``), with the words worked out from them
  (``$materialization_metric``, ``$system_stocks``, ``$window``).
- The index views (``item_links``, ``materialization_steps``, ``materialization_events``) and the model views (``model_*``)
  answer as the record and the model say; the model's are made once per version of the model.
- A long-form answer (``time, label, value``) is a series a label; names alone are a table only a table draws.
- A query of one materialization reads that materialization's rows alone: its cost does not grow with another's objects."""

from __future__ import annotations

import base64
import json
import textwrap
import time

import pytest

from ergostat import datasources
from ergostat import model as mdl
from ergostat.datasources import _itemviews
from ergostat.query.parse import BadQuery, PARAMS, source_params
from ergostat.spec.itemindex import index_for
from ergostat.store import Project
from ergostat.web.server import Live, api

T = 1_795_400_400.0
MODEL = """
name: qp
systems:
  desk: {description: the desk}
stocks:
  queue: {unit: tickets, system: desk}
flows:
  served: {from: queue, system: desk}
goals:
  short: {stock: queue, hold: "<= 5", system: desk}
materializations:
  ticket:
    query: key.startswith('ticket/')
    description: a ticket on the desk
    system: desk
    fields:
      state:
        values: [open, doing, done]
      owner: {type: text, description: who has it}
      size: number
    events:
      ticket-opened:
        when: type == 'ticket.opened'
        '...': data
        state: set('open')
      ticket-started:
        when: type == 'ticket.started'
        state: set('doing')
      ticket-done:
        when: type == 'ticket.done'
        state: set('done')
  bulk:
    query: key.startswith('bulk/')
    fields:
      state: {values: [seen]}
    events:
      bulk-seen:
        when: true
        '...': data
        state: set('seen')
"""


def project(tmp_path, bulk: int = 0) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    p = Project(mdl.load(tmp_path))
    for i, owner in enumerate(["ana", "bo", "o'brien"]):
        p.events.add("ticket.opened", item=f"ticket/{i}", data={"owner": owner, "size": i + 1}, at=T + i)
        p.events.add("ticket.started", item=f"ticket/{i}", data={}, at=T + 60 + i)
    p.events.add("ticket.done", item="ticket/0", data={}, at=T + 200)
    for i in range(bulk):
        p.events.add("bulk.seen", item=f"bulk/{i}", data={"n": i}, at=T + i % 300)
    return p


@pytest.fixture
def p(tmp_path):
    return project(tmp_path)


def ask(p, text: str, params: dict | None = None, source: str = "sql") -> dict:
    q = {"id": "a", "source": source, "text": text, **({"params": params} if params is not None else {})}
    body = {"since": 3600.0, "until": T + 3600, "points": 60, "queries": [q]}
    enc = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    [r] = api(Live(p), "query", {"q": [enc]})["results"]
    return r


def test_the_page_s_words_are_bound_never_written_in(p):
    r = ask(p, "select id, owner from ticket where owner = :q order by id", {"q": "o'brien"})
    assert r["rows"] == [["ticket/2", "o'brien"]], r
    r = ask(p, "select count(*) as n from item_list where materialization = :materialization", {"materialization": "x' or 1=1 --"})
    assert r["rows"] == [["1", 0]], r                    # (a value that would change the query is only a value)
    r = ask(p, "select :field is null as missing, count(*) as n from item_list where materialization = :materialization",
            {"materialization": "ticket"})
    assert r["rows"] == [[1, 3]] or r["rows"] == [["1", 1, 3]], r       # (a word not asked with is null)
    r = ask(p, "select count(*) as n from item_list where materialization = :nope")
    assert r.get("error_kind") == "refused", r            # (a name outside the list is no parameter)
    with pytest.raises(BadQuery, match="not one of the words"):
        source_params({"table": "x"}, "query a")
    with pytest.raises(BadQuery, match="a text of at most"):
        source_params({"item": ["a", "b"]}, "query a")
    assert source_params({"n": 25, "materialization": "ticket"}, "q") == (("materialization", "ticket"), ("n", 25))
    r = ask(p, "select :slice as s", {"slice": "tasks | goal x' or 1=1 --"})
    assert r["rows"] == [["tasks | goal x' or 1=1 --"]], r      # (the page's address, $slice: bound, a value only)
    assert set(PARAMS) == {"system", "materialization", "item", "agent", "goal", "session", "field", "state", "n", "offset", "q", "sort", "finished",
                           "slice"}


def test_promql_takes_the_words_by_its_rules_and_those_worked_out_from_them(p):
    spec = p.model.spec
    got = datasources.promql_words(spec, {"materialization": "ticket", "system": "desk", "n": 5}, 3600.0)
    assert got["materialization"] == ["ticket"] and got["n"] == ["5"] and got["window"] == ["3600s"]
    assert got["materialization_metric"] == ["ticket"]
    assert got["system_stocks"] == ["queue"] and got["system_flows"] == ["served"]
    from ergostat.datasources._interpolate import interpolate
    text = 'sum by (state) (${materialization_metric}_items{x=~"$system_stocks"}[$window])'
    assert interpolate("PromQL", text, got) == 'sum by (state) (ticket_items{x=~"queue"}[3600s])'
    bad = datasources.promql_words(spec, {"q": 'a"} or vector(1) #'}, 60.0)
    with pytest.raises(datasources.SourceError):           # (outside a string a value must be a plain name)
        interpolate("PromQL", "up{job=$q}", bad)
    assert interpolate("PromQL", 'up{job="$q"}', bad) == 'up{job="a\\"} or vector(1) #"}'


def test_the_index_views_answer_as_the_record_says(p):
    assert ask(p, "select from_state, to_state, n from materialization_steps where materialization = :materialization "
                  "order by 1, 2", {"materialization": "ticket"})["rows"] == [
        ["", "open", 3], ["doing", "done", 1], ["open", "doing", 3]]      # (a name null in a table of names and numbers: "")
    r = ask(p, "select kind, sum(n) as n from materialization_events where materialization = :materialization and at >= :since "
               "group by 1 order by 1", {"materialization": "ticket"})
    assert r["rows"] == [["ticket-done", 1], ["ticket-opened", 3], ["ticket-started", 3]], r
    assert ask(p, "select count(*) as n from item_links")["rows"] == [["1", 0]]


def test_the_model_views_say_what_the_model_declares(p):
    r = ask(p, "select field, type, \"values\", description, is_key from model_fields where materialization = :materialization "
               "order by field", {"materialization": "ticket"})
    assert r["rows"] == [["owner", "text", "", "who has it", 0], ["size", "number", "", "", 0],
                         ["state", "text", '["open", "doing", "done"]', "", 0]], r
    r = ask(p, "select state, ord, finished from model_states where materialization = :materialization order by ord",
            {"materialization": "ticket"})
    assert r["rows"] == [["open", 0, 0], ["doing", 1, 0], ["done", 2, 1]], r
    r = ask(p, "select materialization, id, system, description from model_materializations where materialization = 'ticket'")
    assert r["rows"] == [["ticket", "ticket/*", "desk", "a ticket on the desk"]], r
    r = ask(p, "select goal, of, op, setpoint, unit from model_goals")
    assert r["rows"] == [["short", "stock.queue", "<=", 5.0, "tickets"]], r
    r = ask(p, "select kind, name from model_contains where system = :system and kind in ('stock', 'goal', 'materialization') "
               "order by 1, 2", {"system": "desk"})
    assert r["rows"] == [["goal", "short"], ["materialization", "ticket"], ["stock", "queue"]], r
    spec = p.model.spec
    assert _itemviews.model_rows(spec) is _itemviews.model_rows(spec)    # (once per version of the model)


def test_a_long_form_answer_is_a_series_a_label_and_names_alone_a_table(p):
    r = ask(p, "select cast(at / :step as int) * :step as time, kind, sum(n) as n from materialization_events "
               "where materialization = :materialization group by 1, 2", {"materialization": "ticket"})
    assert r["shape"] == "series", r
    assert sorted(s["name"] for s in r["series"]) == ["ticket-done", "ticket-opened", "ticket-started"]
    assert sum(v or 0 for s in r["series"] for v in s["values"]) == 7
    r = ask(p, "select id, owner from ticket order by id")
    assert r["shape"] == "table" and r["dims"] == [] and [c["name"] for c in r["columns"]] == ["id", "owner"], r


def reads(p, text: str, params: dict) -> int:
    """How many of SQLite's steps a query takes on the views (a progress handler's count, every 10)."""
    ix = index_for(p.events, p.model.spec, False)
    n = [0]
    with _itemviews.opened(ix, p.model.spec, time.monotonic() + 10, text) as (c, _):
        c.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1) or 0, 10)
        c.execute(text, {**dict.fromkeys(PARAMS), **params}).fetchall()
    return n[0]


def test_a_query_of_one_materialization_reads_its_rows_alone(tmp_path):
    texts = ["select count(*) from item_list where materialization = :materialization",
             "select count(*) from item_fields where materialization = :materialization",
             "select count(*) from item_spans where materialization = :materialization",
             "select count(*) from item_labels where materialization = :materialization",
             "select count(*) from item_numbers where materialization = :materialization",
             "select count(*) from item_links where materialization = :materialization",
             "select count(*) from transitions where materialization = :materialization"]
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    few, many = project(tmp_path / "a", bulk=10), project(tmp_path / "b", bulk=2000)
    for text in texts:
        a, b = reads(few, text, {"materialization": "ticket"}), reads(many, text, {"materialization": "ticket"})
        assert b <= a + 5, (text, a, b)                   # (2,000 more bulk objects: no more read for a ticket)
