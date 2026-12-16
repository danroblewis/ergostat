"""An item as a node in four graphs (docs/stories/07-an-item-as-a-node.md): the model query's ``next`` (its lifecycle),
``writers`` and ``lineage`` (its makers), ``readers`` (its dependents) and ``causes``, ``caused`` and ``neighbours``
(its neighbours), each read from the item's own fold, the item index and the record's id and causedby indexes, never
the record whole."""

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
  feed: {type: program, daemon: feed, description: "helpdesk tickets and customers"}
  router:
    type: program
    run: "true"
    description: routes each new ticket to a team's queue
    on: {event: ticket.opened, emits: [ticket.routed]}
stocks:
  open-tickets:
    unit: tickets
    description: the tickets not solved yet
    sensor: {materialization: ticket, state: [new, open], every: 1m}
goals:
  open-held:
    description: at most five tickets wait
    stock: open-tickets
    hold: "<= 5"
materializations:
  ticket:
    description: a ticket a customer opened
    query: key.startswith('ticket/')
    name: subject
    show: [subject, queue]
    fields:
      state: {values: [new, open, solved]}
      subject: text
      queue: text
    relations:
      requester: {materialization: user, inverse: tickets}
    events:
      opened: {when: "type == 'ticket.opened'", subject: data.subject, requester: data.requester, state: set('new')}
      taken: {when: "type == 'ticket.taken'", state: set('open')}
      solved: {when: "type == 'ticket.solved'", state: set('solved')}
      routed: {when: "type == 'ticket.routed'", queue: data.queue}
  user:
    query: key.startswith('user/')
    name: name
    fields:
      name: text
    events:
      seen: {when: "type == 'user.seen'", name: data.name}
"""


def ask(p, text, values=None):
    return answer(Live(p), p, text, values or {}, NOW - 3600, NOW + 5, 60, time.monotonic() + 10, False)


def rows(got):
    assert not got.get("error"), got
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=False)) for r in got["rows"]]


def routed(ev, n: int, at: float, solved: bool = False) -> dict:
    """A ticket opened by the feed, routed by a run of the router its opening started, taken, and perhaps solved."""
    item = f"ticket/{n}"
    opened = ev.add("ticket.opened", item=item, source="feed", at=at,
                    data={"subject": f"help {n}", "requester": "user/7"})
    run = ev.add("agent.started", item="router", source="ergostat", causedby=opened["id"], at=at + 1)
    ev.add("ticket.routed", item=item, source="router", causedby=run["id"], at=at + 2, data={"queue": "billing"})
    ev.add("agent.ran", item="router", source="ergostat", causedby=run["id"], at=at + 3, data={"exit": 0})
    ev.add("ticket.taken", item=item, source="owner", at=at + 10)
    if solved:
        ev.add("ticket.solved", item=item, source="owner", at=at + 20)
    return {"opened": opened, "run": run}


@pytest.fixture
def desk(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    p = Project(mdl.load(tmp_path))
    ev = p.events
    ev.add("user.seen", item="user/7", source="feed", data={"name": "Ada"}, at=NOW - 900)
    for n in range(4):
        routed(ev, n, NOW - 800 + n * 50, solved=n < 3)
    got = routed(ev, 9, NOW - 300)
    p.ticket = got
    return p


def test_the_steps_are_in_the_language():
    for s in ("next", "lineage", "writers", "readers", "causes", "caused", "neighbours"):
        assert parse(f"all | item $item | items | {s}").steps[-1].name == s


def test_lineage_says_per_field_who_set_it_from_which_event_and_run_and_why(desk):
    by = {r["field"]: r for r in rows(ask(desk, "all | item $item | items | lineage | as table", {"item": "ticket/9"}))}
    assert by["subject"]["value"] == "help 9" and by["subject"]["set by"] == "feed"
    assert by["subject"]["kind"] == "collector" and by["subject"]["event"] == "ticket.opened"
    assert by["subject"]["as"] == "opened" and by["subject"]["run"] is None
    assert by["queue"]["set by"] == "router" and by["queue"]["rung"] == "program"
    assert by["queue"]["run"] == f"ergostat.run/router/{desk.ticket['run']['id']}"      # (its run: the start it names)
    assert by["queue"]["why"] == "routes each new ticket to a team's queue"
    assert by["queue"]["declared"] == ["routed: queue ← data.queue"] and by["queue"]["seen"] == "observed"
    assert by["state"]["value"] == "open" and by["state"]["set by"] == "owner" and by["state"]["kind"] == "person"
    assert by["state"]["changes"] == 2 and by["state"]["event"] == "ticket.taken"
    assert list(by)[0] == "state"                                  # (its state first)


def test_writers_of_an_item_and_of_a_materialization(desk):
    w = {r["writer"]: r for r in rows(ask(desk, "all | item $item | items | writers | as table", {"item": "ticket/9"}))}
    assert set(w) == {"feed", "router", "owner"}
    assert w["feed"]["kind"] == "collector" and w["feed"]["types"] == ["ticket.opened"] and w["feed"]["events"] == 1
    assert w["feed"]["fields"] == ["requester", "subject"] and w["feed"]["moves"] == 1
    assert w["router"]["runs"] == 1 and w["router"]["fields"] == ["queue"] and w["router"]["declared"] == \
        "emits ticket.routed"
    assert w["owner"]["kind"] == "person" and w["owner"]["moves"] == 1
    # a materialization's: its moves in the window by source, and its newest items' events
    pw = {r["writer"]: r for r in rows(ask(desk, "all | materialization ticket | writers | as table"))}
    assert pw["owner"]["moves"] == 5 + 3 and pw["feed"]["moves"] == 5 and pw["router"]["events"] == 5
    with pytest.raises(QueryError, match="follows its row"):
        ask(desk, "all | item $item | writers", {"item": "ticket/9"})


def test_readers_narrow_what_counts_the_materialization_to_what_counts_this_item_now(desk):
    open_ = rows(ask(desk, "all | item $item | items | readers | as table", {"item": "ticket/9"}))
    kinds = {(r["kind"], r["name"]): r for r in open_}
    assert kinds[("stock", "open-tickets")]["now"] is True and "counts it now (open)" in \
        kinds[("stock", "open-tickets")]["why"]
    goal = kinds[("goal", "open-held")]
    assert goal["state"] in ("met", "stuck", "correcting", "unmeasured") and goal["link"] == "/goals/open-held"
    if goal["state"] == "stuck":
        assert goal["stuck at"]                                   # (an open loop says where: nothing acts for it)
    done = rows(ask(desk, "all | item $item | items | readers | as table", {"item": "ticket/0"}))
    assert done == []                                             # (solved: nothing counts it now)
    proj = rows(ask(desk, "all | materialization ticket | readers | as table"))
    assert {r["name"] for r in proj} >= {"open-tickets", "open-held"}      # (a materialization's: what counts its items)


def test_next_from_its_materialization_s_known_moves(desk):
    got = rows(ask(desk, "all | item $item | items | next | as table", {"item": "ticket/9"}))
    assert [(r["state"], r["share"], r["moves"]) for r in got] == [("solved", 1.0, 3)]
    assert got[0]["from"] == "open"
    assert rows(ask(desk, "all | item $item | items | next | as table", {"item": "ticket/0"})) == []   # (finished)


def test_causes_and_caused_follow_causedby_through_runs(desk):
    up = rows(ask(desk, "all | item $item | items | causes | as table", {"item": "ticket/9"}))
    assert [(r["item"], r["source"], r["caused"]) for r in up] == \
        [(f"ergostat.run/router/{desk.ticket['run']['id']}", "router", "ticket.routed")]
    down = rows(ask(desk, "all | item $item | items | caused | as table", {"item": "ticket/9"}))
    assert [r["item"] for r in down] == [f"ergostat.run/router/{desk.ticket['run']['id']}"]
    # an event about another item that one of its events caused: downstream, and upstream from the other side
    note = desk.events.add("note.added", item="note/1", source="router", causedby=desk.ticket["opened"]["id"], at=NOW - 5)
    assert note
    down = {r["item"] for r in rows(ask(desk, "all | item $item | items | caused | as table", {"item": "ticket/9"}))}
    assert "note/1" in down
    up = rows(ask(desk, "all | item $item | items | causes | as table", {"item": "note/1"}))
    assert [r["item"] for r in up] == ["ticket/9"] and up[0]["materialization"] == "ticket" and up[0]["name"] == "help 9"


def test_neighbours_as_a_table_and_a_graph(desk):
    got = rows(ask(desk, "all | item $item | items | neighbours | as table", {"item": "ticket/9"}))
    by = {r["item"]: r for r in got}
    assert by["user/7"]["way"] == "related" and by["user/7"]["name"] == "Ada" and by["user/7"]["how"] == "requester"
    run = by[f"ergostat.run/router/{desk.ticket['run']['id']}"]
    assert run["way"] == "both"                      # (its opening started the run, which wrote back to it)
    g = ask(desk, "all | item $item | items | neighbours | as graph", {"item": "ticket/9"})
    assert g["shape"] == "graph" and g["nodes"]["id"][0] == "ticket/9" and g["nodes"]["label"][0] == "help 9"
    assert "user/7" in g["nodes"]["id"] and len(g["edges"]["id"]) == len(got)
    assert "requester" in g["edges"]["relation"]                 # (each edge its relation, or which way it caused)


def test_many_neighbours_drawn_grouped_by_materialization(desk, monkeypatch):
    from ergostat.modelquery import node
    monkeypatch.setattr(node, "NEIGHBOURS_ALONE", 1)
    got = rows(ask(desk, "all | item $item | items | neighbours | as table", {"item": "ticket/9"}))
    g = ask(desk, "all | item $item | items | neighbours | as graph", {"item": "ticket/9"})
    assert g["nodes"]["id"][0] == "ticket/9" and all(i.startswith("group:") for i in g["nodes"]["id"][1:])
    assert any(x.startswith("user (1)") for x in g["nodes"]["label"])
    assert sum(g["edges"]["n"]) == len(got) and any("grouped by materialization" in x for x in g.get("said") or [])


def test_each_step_follows_one_item_s_row(desk):
    for s in ("next", "causes", "caused", "neighbours"):
        with pytest.raises(QueryError, match="follows one item"):
            ask(desk, f"all | materialization ticket | {s}")
        with pytest.raises(QueryError, match="follows one item"):
            ask(desk, f"all | materialization ticket | items | {s}")


# ---- writers and lineage of a wider slice: summed, never refused (the owner, 2026-12-16: filtering narrows, the
# rendering comes last)

def test_writers_of_several_materializations_is_the_production_chain(desk):
    got = rows(ask(desk, "all | materializations | writers | as table"))
    assert {"way", "materialization"} <= set(got[0])
    w = {(r["writer"], r["way"], r["materialization"]): r for r in got}
    assert w[("feed", "writes", "ticket")]["events"] == 5 and w[("feed", "writes", "user")]["types"] == ["user.seen"]
    assert w[("router", "reads", "ticket")]["declared"] == "started by ticket.opened"   # (the model's on:)
    g = ask(desk, "all | materializations | writers | as graph")
    assert g["shape"] == "graph" and {"block.feed", "block.router", "materialization.ticket"} <= set(g["nodes"]["id"])
    pairs = set(zip(g["edges"]["source"], g["edges"]["target"], g["edges"]["relation"], strict=True))
    assert ("block.router", "materialization.ticket", "writes") in pairs
    assert ("materialization.ticket", "block.router", "reads") in pairs
    one = ask(desk, "all | materialization ticket | writers | as graph")      # (one: its rows as before, drawn too)
    assert ("materialization.ticket", "block.router", "reads") in set(zip(one["edges"]["source"], one["edges"]["target"],
                                                                         one["edges"]["relation"], strict=True))
    items = {(r["writer"], r["way"]): r for r in rows(ask(desk, "all | materialization ticket | items | writers | as table"))}
    assert items[("router", "writes")]["events"] == 5 and items[("owner", "writes")]["moves"] == 8


def test_lineage_of_several_items_and_of_kinds_is_summed_per_kind(desk):
    got = rows(ask(desk, "all | materialization ticket | items | lineage | as table"))
    by = {(r["field"], r["set by"]): r for r in got}
    assert by[("queue", "router")]["items"] == 5 and by[("queue", "router")]["of"] == 5
    assert by[("queue", "router")]["runs"] == 5 and by[("queue", "router")]["event"] == "ticket.routed"
    assert by[("state", "owner")]["changes"] == 8 and got[0]["field"] == "state"
    kinds = rows(ask(desk, "all | materializations | drop internal | lineage | as table"))
    assert {r["materialization"] for r in kinds} == {"ticket", "user"}
    assert any(r["field"] == "name" and r["set by"] == "feed" for r in kinds)
    g = ask(desk, "all | materialization ticket | items | lineage | as graph")
    assert ("block.router", "field:ticket.queue") in set(zip(g["edges"]["source"], g["edges"]["target"], strict=True))
    one = ask(desk, "all | item $item | items | lineage | as graph", {"item": "ticket/9"})
    run = f"ergostat.run/router/{desk.ticket['run']['id']}"
    pairs = set(zip(one["edges"]["source"], one["edges"]["target"], one["edges"]["relation"], strict=True))
    assert (run, "field:queue", "ticket.routed") in pairs and ("field:queue", "ticket:ticket/9", "of") in pairs
    with pytest.raises(QueryError, match="lineage follows items"):
        ask(desk, "all | materialization ticket | states | lineage")


# ---- story 6, built with it: representative fields (declared or inferred), link pairs, the list's order, the fault

def test_a_list_says_its_representative_fields_and_puts_the_oldest_open_first(desk):
    got = rows(ask(desk, "all | materialization ticket | items | where state = $state | show id, name, state, its fields "
                         "| as table", {"state": "open"}))
    assert [r["id"] for r in got] == ["ticket/3", "ticket/9"]      # (open: the oldest still open first)
    assert "subject" not in got[0] and "queue" in got[0]          # (its name is its subject: not again)
    assert got[0]["name"] == "help 3"
    newest = rows(ask(desk, "all | materialization ticket | items | show id | as table"))
    assert newest[0]["id"] == "ticket/9"                           # (no state chosen: the newest first)


def test_representative_fields_are_inferred_when_none_is_declared_and_said_so(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent("""
        materializations:
          job:
            query: key.startswith('job/')
        """))
    p = Project(mdl.load(tmp_path))
    for n in range(10):
        p.events.add("job.seen", item=f"job/{n}", at=NOW - 100 + n,
                     data={"what": f"backup of disk {n}", "kind": "nightly", "hash": f"{n:040x}"})
    got = ask(p, "all | materialization job | items | show id, its fields | as table")
    names = [c["name"] for c in got["columns"]]
    assert "what" in names and "kind" not in names and "hash" not in names      # (varies, reads as words)
    assert any("inferred" in n for n in got.get("notes") or [])
    assert next(c for c in got["columns"] if c["name"] == "what").get("inferred") is True


def test_an_items_other_fields_leave_out_its_representative_ones(desk):
    one = rows(ask(desk, "all | item $item | items | fields | show its fields | as document", {"item": "ticket/9"}))
    other = rows(ask(desk, "all | item $item | items | fields | show its other fields | as document",
                     {"item": "ticket/9"}))
    assert set(one[0]) == {"subject", "queue"} and "subject" not in other[0] and "requester" in other[0]
    assert other[0]["requester"] == [{"text": "user/7", "to": "/item/user/7?materialization=user"}]   # (an object it names: a link pair)


def test_a_fault_is_named_by_what_failed_and_says_what_to_do():
    from ergostat import faults
    k = faults.kind()
    assert k.display is not None and "do" in k.show
    assert faults.do_of("accept-all/request/1", {"entry": "ergostat.inbox/request/1"}) == \
        {"text": "Answer it in the Inbox", "to": "/item/ergostat.inbox/request/1"}
    assert faults.do_of("block/router/costs", {})["to"] == "/agents/router"
    assert faults.do_of("emit", {"materialization": "deploy"})["to"] == "/deploy"
    assert faults.do_of("schedules", {}) is None                  # (nothing to do but wait: it clears itself)


def test_a_row_folds_while_the_address_chooses_a_variable(tmp_path):
    from ergostat.spec import read
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent("""
        dashboards:
          d:
            variables: {state: {values: [a, b], default: none}}
            panels:
              - row: About
                collapsed: $state
                panels: [{panel: text, text: hi}]
              - row: Bad
                collapsed: $nope
                panels: [{panel: text, text: hi}]
        """))
    _spec, problems = read(tmp_path / "ergostat.yaml")
    errs = [str(x) for x in problems if x.level == "error" and "collapsed" in str(x)]
    assert len(errs) == 1 and "collapsed" in errs[0] and "$VARIABLE" in errs[0]
