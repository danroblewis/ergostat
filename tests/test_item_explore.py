"""One item explored (docs/stories/20-exploring-one-item.md): the model query's ``changes`` (each field an event
changed, from what to what, and the part of the model that made it) and ``through`` (each part it passed through:
its presence in each stock as a span, the flows that moved it, the blocks and roles that acted on it, the sensors that
read it, the goals it counted toward), both narrowed by a time step, and ``item X`` with a time step drawing only what
it touched then."""

from __future__ import annotations

import textwrap
import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.modelquery.parse import QueryError, parse
from ergostat.store import Project
from ergostat.web.server import Live

NOW = time.time()

MODEL = """
name: desk
daemons:
  feed: {run: "true", description: the helpdesk's webhooks}
blocks:
  feed: {type: program, daemon: feed, description: "helpdesk tickets"}
  router:
    type: program
    run: "true"
    description: routes each new ticket to a team's queue
    on: {event: ticket.opened, emits: [ticket.routed]}
  solver:
    type: program
    run: "true"
    description: solves the open tickets
    takes: {materialization: ticket, at: open, to: [solved]}
    out: flow.solving
stocks:
  waiting:
    unit: tickets
    sensor: {materialization: ticket, state: [new, open], every: 1m}
  done-tickets:
    unit: tickets
    sensor: {materialization: ticket, state: [solved], every: 1m}
flows:
  solving:
    from: waiting
    to: done-tickets
    sensor: {materialization: ticket, entering: solved, over: 10m}
goals:
  waiting-held:
    stock: waiting
    hold: "<= 5"
materializations:
  ticket:
    query: key.startswith('ticket/')
    name: subject
    fields:
      state: {values: [new, open, solved]}
      subject: text
      queue: text
    events:
      opened: {when: "type == 'ticket.opened'", subject: data.subject, state: set('new')}
      taken: {when: "type == 'ticket.taken'", state: set('open')}
      solved: {when: "type == 'ticket.solved'", state: set('solved')}
      routed: {when: "type == 'ticket.routed'", queue: data.queue}
"""

T0 = NOW - 1000


def ask(p, text, values=None):
    return answer(Live(p), p, text, values or {}, NOW - 3600, NOW + 5, 60, time.monotonic() + 10, False)


def rows(got):
    assert not got.get("error"), got
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=False)) for r in got["rows"]]


@pytest.fixture
def desk(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    p = Project(mdl.load(tmp_path))
    ev = p.events
    opened = ev.add("ticket.opened", item="ticket/1", source="feed", at=T0, data={"subject": "help"})
    run = ev.add("agent.started", item="router", source="ergostat", causedby=opened["id"], at=T0 + 1)
    ev.add("ticket.routed", item="ticket/1", source="router", causedby=run["id"], at=T0 + 2, data={"queue": "billing"})
    ev.add("ticket.taken", item="ticket/1", source="owner", at=T0 + 100)
    ev.add("ticket.routed", item="ticket/1", source="router", at=T0 + 300, data={"queue": "support"})
    ev.add("ticket.solved", item="ticket/1", source="solver", at=T0 + 600)
    return p


def at(t: float) -> str:
    return repr(T0 + t)


def test_the_steps_are_in_the_language():
    for s in ("changes", "through"):
        assert parse(f"all | item $item | {s}").steps[-1].name == s
        assert parse(f"all | item $item | items | {s}").steps[-1].name == s


def test_changes_say_each_field_from_what_to_what_and_where_it_was_made(desk):
    got = rows(ask(desk, "all | item ticket/1 | changes | as table"))
    said = [(r["field"], r["from"], r["to"], r["by"]) for r in got]
    assert said == [("state", None, "new", "feed"), ("subject", None, "help", "feed"),
                    ("queue", None, "billing", "router"), ("state", "new", "open", "owner"),
                    ("queue", "billing", "support", "router"), ("state", "open", "solved", "solver")]
    solved = got[-1]
    assert solved["part"] == "valve.solver" and solved["flow"] == "flow.solving"     # (the where: its valve, its flow)
    assert solved["into"] == "stock.done-tickets" and solved["rung"] == "program" and solved["kind"] == "solved"
    assert got[2]["run"] and got[2]["run"].startswith("ergostat.run/router/") and got[2]["part"] == "block.router"
    assert got[3]["part"] is None and got[3]["rung"] == "person"                    # (a person: no part of the model)
    assert got[0]["lane"] == "state" and got[0]["start"] == got[0]["end"] == got[0]["time"]
    # the same after its row; and a field chosen
    assert rows(ask(desk, "all | item ticket/1 | items | changes | as table")) == got
    q = rows(ask(desk, "all | item ticket/1 | changes | where field = queue | show to | as table"))
    assert [r["to"] for r in q] == ["billing", "support"]


def test_through_draws_presence_as_spans_never_a_removal(desk):
    got = rows(ask(desk, "all | item ticket/1 | through | as table"))
    ways = {(r["id"], r["way"]) for r in got}
    assert ("stock.waiting", "present in") in ways and ("stock.done-tickets", "present in") in ways
    assert ("flow.solving", "moved by") in ways and ("valve.solver", "acted on it") in ways
    assert ("sensor.waiting.main", "read it") in ways and ("goal.waiting-held", "counted toward") in ways
    assert ("block.router", "acted on it") in ways
    waiting = [r for r in got if r["id"] == "stock.waiting"]
    assert len(waiting) == 1                                   # (new, then open: one presence, unbroken)
    w = waiting[0]
    assert (w["start"], w["end"], w["state"], w["now"]) == (T0, T0 + 600, "new, open", False)
    done = next(r for r in got if r["id"] == "stock.done-tickets")
    assert done["end"] is None and done["now"] is True and done["lane"] == "stock done-tickets"
    assert not any(r["way"] not in ("present in", "moved by", "acted on it", "read it", "counted toward") for r in got)
    # its contributions: what it counted in
    c = rows(ask(desk, "all | item ticket/1 | through | where way in ('read it', 'counted toward') | show id | as table"))
    assert {r["id"] for r in c} == {"sensor.waiting.main", "sensor.done-tickets.main", "sensor.solving.main",
                                    "goal.waiting-held"}


def test_through_as_graph_draws_the_parts_it_touched(desk):
    got = ask(desk, "all | item ticket/1 | through | as graph")
    assert not got.get("error"), got
    ids = set(got["nodes"]["id"]) if isinstance(got.get("nodes"), dict) else {n["id"] for n in got["nodes"]}
    assert {"stock.waiting", "stock.done-tickets", "flow.solving", "valve.solver"} <= ids
    assert not any(i.startswith("stock.") and i not in ("stock.waiting", "stock.done-tickets") for i in ids)


def test_a_time_step_narrows_the_item_to_what_it_touched_then(desk):
    whole = {r["id"] for r in rows(ask(desk, "all | item ticket/1 | as table"))}
    assert whole == {"stock.waiting", "stock.done-tickets", "flow.solving"}
    q = f"all | item ticket/1 | between {at(200)} and {at(400)} | as table"
    then = {r["id"] for r in rows(ask(desk, q))}
    assert then == {"stock.waiting"}                               # (its path, narrowed to what it touched then)
    assert then < whole
    # either order: the time step first
    q2 = f"all | between {at(200)} and {at(400)} | item ticket/1 | as table"
    assert {r["id"] for r in rows(ask(desk, q2))} == then
    # changes and through after a time step: those in its window
    ch = rows(ask(desk, f"all | item ticket/1 | between {at(200)} and {at(400)} | changes | as table"))
    assert [(r["field"], r["to"]) for r in ch] == [("queue", "support")]
    th = rows(ask(desk, f"all | item ticket/1 | between {at(200)} and {at(400)} | through | as table"))
    assert "stock.done-tickets" not in {r["id"] for r in th} and "stock.waiting" in {r["id"] for r in th}
    # drawn: the control view of what it touched then
    late = {r["id"] for r in rows(ask(desk, f"all | item ticket/1 | between {at(550)} and {at(700)} | as table"))}
    assert late == whole
    got = ask(desk, f"all | item ticket/1 | between {at(550)} and {at(700)} | as control")
    assert not got.get("error"), got


def test_between_variables_with_none_chosen_narrow_nothing(desk):
    from ergostat.modelquery.select import ALL
    q = "all | item ticket/1 | between $from and $to | changes | as table"
    assert len(rows(ask(desk, q, {"from": ALL, "to": ALL}))) == 6
    assert len(rows(ask(desk, q, {"from": str(T0 + 200), "to": ALL}))) == 2           # (from then to the window's end)
    assert len(rows(ask(desk, q, {"from": str(T0 + 200), "to": str(T0 + 400)}))) == 1
    desk.events.add("ticket.opened", item="ticket/2", source="feed", at=T0 + 50, data={"subject": "more"})
    with pytest.raises(QueryError, match="one item"):
        ask(desk, "all | materialization ticket | items | changes")                        # (one item: not many)
