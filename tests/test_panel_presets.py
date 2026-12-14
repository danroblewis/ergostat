"""Each preset against the answer of the endpoint it replaces (docs/roadmap/panels-consolidation.md, phase 4; the Design
Bible appendix B): on one record, the preset's SQL through /api/query says what the old endpoint said (the same rows;
percentiles within D6's tolerance: the old took the nearest rank, a preset interpolates). And the presets file is
well formed: every preset a component that takes it, the words it names the page's, its queries asked as written."""

from __future__ import annotations

import base64
import json
import textwrap

import pytest

from ergostat import model as mdl
from ergostat.inbox import entries
from ergostat.query.parse import PARAMS, parse
from ergostat.query.presets import BadPreset, charted, expand, presets
from ergostat.spec import dashboards as sd
from ergostat.spec import itemstats
from ergostat.store import Project
from ergostat.web.server import Live, api

T = 1_795_400_400.0
MODEL = """
name: pp
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, doing, done]
      owner: {type: text, description: who has it}
      size: number
    relations:
      parent: ticket
    events:
      opened:
        when: type == 'ticket.opened'
        '...': data
        state: set('open')
      started:
        when: type == 'ticket.started'
        state: set('doing')
      done:
        when: type == 'ticket.done'
        state: set('done')
"""
# (ticket, opened at, started after, done after: seconds from T; None: not yet)
TICKETS = [(0, 0, 60, 300), (1, 30, 90, 600), (2, 60, 400, None), (3, 120, 500, 1000), (4, 200, None, None),
           (5, 260, 700, 1500), (6, 300, 320, None), (7, 400, 1000, 1200)]


@pytest.fixture
def p(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    p = Project(mdl.load(tmp_path))
    for i, o, s, d in TICKETS:
        p.events.add("ticket.opened", item=f"ticket/{i}", at=T + o,
                     data={"owner": ["ana", "bo", "cy"][i % 3], "size": i * 1.5,
                           **({"parent": "ticket/0"} if i in (1, 2) else {})})
        if s is not None:
            p.events.add("ticket.started", item=f"ticket/{i}", at=T + o + s, data={})
        if d is not None:
            p.events.add("ticket.done", item=f"ticket/{i}", at=T + o + d, data={})
    return p


def asked(p, name: str, **words) -> dict:
    """A preset's answers by query id, over the hour after T."""
    body = {"since": 3600.0, "until": T + 3600, "points": 60, "queries": expand({"preset": name, **words})}
    q = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    out = {}
    for r in api(Live(p), "query", {"q": [q]})["results"]:
        assert "error" not in r, r
        cols = [c["name"] for c in r["columns"]] if "columns" in r else None
        out[r["id"]] = [dict(zip(cols, row, strict=True)) for row in r["rows"]] if cols else r
    return out


def old(p, path: str, **q) -> dict:
    return api(Live(p), path, {k: [str(v)] for k, v in {"since": 3600, "at": T + 3600, **q}.items()})


def test_the_schema_says_what_materialization_fields_said(p):
    got = asked(p, "materialization-schema", materialization="ticket")
    rows = {r["field"]: r for r in got["rows"]}
    was = {f["field"]: f for f in itemstats.fields(p, p.model.spec, "ticket")["fields"]}   # (its endpoint is gone)
    assert set(rows) == set(was)                                              # every field, declared or held
    n = len(TICKETS)
    for f, x in was.items():
        assert round(rows[f]["filled"] * n) == x["have"], f                     # how many objects hold it
        if x.get("distinct") is not None:
            assert rows[f]["arity"] == x["distinct"], f
    assert rows["state"]["declared"] == '["open", "doing", "done"]' and rows["owner"]["type"] == "text"
    assert rows["parent"]["nulls"] == pytest.approx(1 - 2 / n, abs=1e-3)
    [head] = got["head"]
    assert head["objects"] == n and head["id pattern"] == "ticket/*"
    spread = json.loads(rows["owner"]["spread"])
    assert spread["kind"] == "categories" and sorted(r[1] for r in spread["rows"]) == [2, 3, 3]


def test_time_in_each_state_says_what_the_record_says(p):
    """(Its endpoint, /api/materialization-stays, is gone: checked against the stays the record holds.)"""
    got = {r["state"]: r for r in asked(p, "materialization-stays", materialization="ticket")["0"]}
    assert list(got) == ["open", "doing"]                                     # in the materialization's order; done never left
    for s, y in got.items():
        xs = sorted(b - a for a, b in _stays(s))
        assert y["stays"] == len(xs) and y["longest"] == pytest.approx(max(xs))
        assert min(xs) <= y["p50"] <= max(xs) and y["p50"] <= y["p90"] <= max(xs)


def _stays(state: str) -> list[tuple[float, float]]:
    """The closed stays in a state, from TICKETS."""
    out = []
    for _, o, s, d in TICKETS:
        if state == "open" and s is not None:
            out.append((o, o + s))
        if state == "doing" and s is not None and d is not None:
            out.append((o + s, o + d))
    return out


def test_events_by_type_say_what_the_record_says(p):
    """(Its endpoint, /api/materialization-events, is gone: checked against the events written.)"""
    [r] = asked(p, "materialization-events", materialization="ticket").values()
    per = {s["name"]: sum(v or 0 for v in s["values"]) * r["step"] / 60 for s in r["series"]}
    counts = {"opened": len(TICKETS), "started": sum(s is not None for _, _, s, _ in TICKETS),
              "done": sum(d is not None for _, _, _, d in TICKETS)}
    assert {k: round(v) for k, v in per.items()} == counts                     # per minute, times the minutes


def test_arrivals_and_finishes_say_what_items_flow_said(p):
    [r] = asked(p, "materialization-arrivals", materialization="ticket").values()
    got = {s["name"]: sum(v or 0 for v in s["values"]) for s in r["series"]}
    was = old(p, "items-flow", materialization="ticket", points=60)
    assert got == {"arrived": sum(was["arrived"]), "finished": sum(was["done"])}


def test_an_item_s_relations_and_states_say_what_its_page_said(p):
    got = asked(p, "item-relations", item="ticket/1")["0"]
    assert [(r["relation"], r["way"], r["other"], r["state"], r["done"]) for r in got] == \
        [("parent", "it names", "ticket/0", "done", True)]
    was = old(p, "items/ticket%2F0")["relations"]                                # both ways, as its page said
    named = asked(p, "item-relations", item="ticket/0")["0"]
    assert sorted(r["other"] for r in named if r["way"] == "names it") == sorted(x for v in was["in"].values() for x in v) \
        == ["ticket/1", "ticket/2"]
    spans = asked(p, "item-state-timeline", item="ticket/0")["0"]
    item = old(p, "items/ticket%2F0")
    assert [s["state"] for s in spans] == [m["to"] for m in item["moves"]]
    assert [s["start"] for s in spans] == [m["time"] for m in item["moves"]]
    assert spans[0]["end"] == spans[1]["start"]
    assert spans[-1]["end"] == max(spans[-1]["start"], item["last"])       # (done: to its last event, as its band was)


def test_the_inbox_s_decisions_are_what_ergostat_inbox_lists(tmp_path):
    from tests.test_inbox import project, seed
    p, snap = project(tmp_path)
    seed(p, snap)
    es = entries.entries(p)
    rows = asked(p, "inbox-decisions")["0"]
    assert [r["id"].split("/", 1)[1] for r in rows] == [e["id"] for e in es]   # each, in the order the CLI lists them
    by = {r["id"].split("/", 1)[1]: json.loads(r["fields"]) for r in rows}
    change = next(e for e in es if e["kind"] == "change")
    f = by[change["id"]]
    assert f["type"] == "change" and f["subject"] == change["subject"] and f["from"]["name"] == "owner"
    assert f["change"]["diff"].count("\n+") >= 1 and f["change"]["hash"]   # the diff, and what Approve checks
    assert f["evidence"]["fit"]["before"] is not None
    action = next(e for e in es if e["kind"] == "action")
    assert by[action["id"]]["buttons"][0]["label"] == "Approve the push"


def test_every_preset_is_well_formed():
    for name, x in presets().items():
        assert x["about"].endswith(".") and x["panel"] in (*sd.COMPONENTS, "query"), name
        assert set(x["params"]) <= set(PARAMS), name
        assert set(x["draw"]) <= set(sd.DRAW.get(x["panel"], {})), name
        if x["panel"] == "query":
            assert x.get("form") in sd.FORMS, name
        got = parse({"queries": expand({"preset": name, **dict.fromkeys(x["params"], "x")})}).queries
        assert all(not hasattr(q, "error") for q in got), (name, got)
    with pytest.raises(BadPreset, match="is not a preset"):
        expand({"preset": "nope"})
    with pytest.raises(BadPreset, match="asked with materialization"):
        expand({"preset": "materialization-stays", "item": "x"})
    [q] = charted([{"id": "a", "preset": "materialization-stays", "materialization": "$materialization"}])
    assert q["id"] == "a" and q["params"] == {} and q["source"] == "sql"     # (a word no address gave: null)


@pytest.mark.parametrize("panel, says", [
    ("{panel: log, query: {events: \"type == 'x'\", n: 20}, draw: {fold: true}}", None),
    ("{panel: log, query: {events: \"type ==\"}}", "query.events"),
    ("{panel: log, query: {events: x, table: y}}", "not a key of a log's query"),
    ("{panel: log, query: {sql: select 1}}", "{events: QUERY}"),
    ("{panel: log, query: {events: x, n: 0}}", "query.n"),
    ("{panel: log, query: {events: x}, draw: {columns: [a]}}", "not an option of a log"),
    ("{panel: table, query: {sql: select 1 as n}, draw: {columns: [n], emphasis: n}}", None),
    ("{panel: decisions, query: {preset: inbox-decisions}, draw: {answer: email}}", "draw.answer"),
])
def test_a_component_s_query_and_options_are_checked(tmp_path, panel, says):
    from tests.test_dashboards import MODEL as BOARD_MODEL, errors
    got = [p.message for p in errors(tmp_path, BOARD_MODEL + f"  board:\n    panels:\n      - {panel}\n")]
    assert (got == []) if says is None else (len(got) == 1 and says in got[0]), got
