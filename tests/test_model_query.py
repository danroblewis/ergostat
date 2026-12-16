"""The model query (docs/bible/proposals/model-query.md, revisions 3 and 4; ergostat/modelquery): its graph, its
grammar and the errors it says where, its steps on a small model, its expand steps' compiled queries (and that each
runs), one handler a data shape, variables bound never spliced, the proposal's own examples, and the drawings it makes
the same as the addresses it replaces."""

from __future__ import annotations

import base64
import json
import math
import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery import QueryError, check, from_address, parse
from ergostat.modelquery import rows as R
from ergostat.modelquery.answer import answer
from ergostat.modelquery.graph import EDGE_KINDS, graph_of
from ergostat.store import Project
from ergostat.web.server import Live, _answer

ROOT = Path(__file__).resolve().parent
NOW = time.time()
VALUES = {"system": "chirp", "item": "task/1", "stock": "stock.tasks-pending", "session": "session/none",
          "agent": "block.starter", "row": "pending-short"}

LOOP = """\
name: one-loop
stocks:
  queue:
    unit: things
    sensor: {run: echo 1, every: 1m}
  done:
    unit: things
flows:
  fill:
    to: queue
  drain:
    from: queue
    to: done
  out-a:
    from: done
  out-b:
    from: done
goals:
  keep-full:
    stock: queue
    hold: ">= 5"
blocks:
  filler:
    type: program
    goal: keep-full
    until: ">= 8"
    run: echo 1
    out: flow.fill
"""


@pytest.fixture(scope="module")
def chirp(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for j, s in enumerate(states):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=NOW - 600 + 60 * n + 10 * j)
    p.events.add("feed.saw", item="x/1", source="ec2-feed", data={"a": 1}, at=NOW - 100)
    return p, Live(p)


@pytest.fixture(scope="module")
def loop(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "loop"
    d.mkdir()
    (d / "ergostat.yaml").write_text(LOOP)
    p = Project(mdl.load(d))
    return p, Live(p)


def ask(pl, text, values=None, past=False):
    p, live = pl
    return answer(live, p, text, VALUES if values is None else values, NOW - 3600, NOW, 60, time.monotonic() + 10, past)


def parts(pl, text, values=None):
    """The parts a query selects, as a table's ids."""
    got = ask(pl, text.rstrip() + " | as table", values)
    return {r[0] for r in got["rows"]}


# ---- the graph (5.1)
def test_the_graph_has_the_model_parts_only_and_its_five_kinds_of_edge(chirp):
    g = graph_of(chirp[0].model)
    kinds = {n.kind for n in g.nodes.values()}
    assert {"stock", "flow", "sensor", "controller", "valve", "block", "goal", "materialization", "budget"} <= kinds
    assert {e.kind for e in g.edges} == set(EDGE_KINDS)
    assert graph_of(chirp[0].model) is g                                  # built once a model load
    e = {(x.source, x.target, x.kind) for x in g.edges}
    assert ("stock.tasks-pending", "flow.task-starts", "flow") in e and ("flow.task-starts", "stock.tasks-running", "flow") in e
    assert ("goal.pending-short", "controller.pending-short", "signal") in e
    assert ("block.starter", "valve.starter", "fills") in e
    assert ("materialization.task", "stock.tasks-pending", "counts") in e
    assert g.nodes["block.drafter"].props["rung"] == "ai" and g.nodes["budget.ai-daily"].props["cap"] == 10.0


# ---- the grammar: errors with where they are
@pytest.mark.parametrize("text, at, words", [
    ("chirp | sideways", (8, 16), "a step goes here"),
    ("chirp | keep where kind = goal", (13, 18), "where (revision 4)"),
    ("chirp | as blocks", (11, 17), "as control"),
    ("chirp | as parts", (11, 16), "as table"),
    ("chirp | connecting tasks-pending", (19, 32), "a part goes here"),
    ("chirp | where (kind = goal", (26, 27), "a ) closes"),
    ("chirp | as table | where kind = goal", (8, 16), "as comes last"),
    ("chirp | around stock.x within 99", (30, 32), "at most 20"),
    ("chirp ; drop", (6, 7), "a | goes before the next step"),   # (; separates a group's members: 9.2)
    ("", (0, 0), "empty"),
])
def test_a_query_that_cannot_be_read_says_where_and_why(text, at, words):
    with pytest.raises(QueryError) as e:
        parse(text)
    assert e.value.at == at and words in e.value.reason


def test_comments_and_line_breaks_are_spaces():
    q = parse("chirp   # the system\n| drop where internal\n| drop edges information, signal\n| as dynamics")
    assert [s.name for s in q.steps] == ["drop", "drop", "as"] and q.steps[1].args["edges"] == ["information", "signal"]


def test_an_unknown_part_is_said_at_its_place(chirp):
    with pytest.raises(QueryError) as e:
        ask(chirp, "chirp | keep stock.nowhere")
    assert e.value.at == (13, 26) and "not a part" in e.value.reason
    assert check(chirp[0].model, "chirp | keep stock.nowhere") .startswith("stock.nowhere is not a part")
    assert check(chirp[0].model, "chirp | keep $stock") is None


def test_variables_are_values_bound_never_spliced(chirp):
    evil = {**VALUES, "stock": "stock.tasks-pending | drop where kind = stock"}
    with pytest.raises(QueryError) as e:                    # the whole value is one part's name: no steps in it
        ask(chirp, "chirp | around $stock within 1", evil)
    assert "is not a part" in e.value.reason
    odd = {**VALUES, "item": "task/1' or 1=1 --"}
    got = ask(chirp, "chirp | materialization task | items | where id = $item | as table", odd)
    # (the SQL that reads its items, not the one that lists its fields: items | as table shows every field, 2026-12-16)
    sql = next(c for c in got["compiled"] if c["source"] == "sql" and "w0" in (c.get("params") or {}))
    assert ":w0" in sql["text"] and "1=1" not in sql["text"] and sql["params"]["w0"] == odd["item"]
    assert got["rows"] == []
    with pytest.raises(QueryError, match=r"\$nothing has no value"):
        ask(chirp, "chirp | keep $nothing")


def test_every_word_the_page_has_not_is_an_error_naming_it_never_the_whole_model(chirp):
    for text in ("$system | as table", "all | goal $goal | as table", "all | keep $agent | as table"):
        word = text.split("$")[1].split()[0]
        with pytest.raises(QueryError) as e:
            ask(chirp, text, {})
        assert e.value.reason.startswith(f"${word} has no value here: the page has no word {word}"), e.value.reason
        assert text[e.value.at[0]:e.value.at[1]] == f"${word}"
    # (the top level: its own view, what it contains and a box per system, not all of it: hierarchical views phase 2;
    #  it defines nothing of its own, so it is seen through to chirp, its one system; modelling, ergostat's own, not
    #  there: the system ergostat, 2026-12-16)
    top = parts(chirp, "$system", {"system": ""})
    assert top <= parts(chirp, "all", {}) and "system.modelling" not in top and "stock.tasks-pending" in top
    assert "block.judge" not in top
    assert parts(chirp, "$system", {"system": "chirp"}) == parts(chirp, "chirp", {})


def test_where_a_variable_is_all_or_none_chosen_filters_nothing(chirp):
    from ergostat.modelquery.select import ALL
    goals = parts(chirp, "all | where kind = goal", {})
    assert parts(chirp, "all | where kind = $k", {"k": "goal"}) == goals
    assert parts(chirp, "all | where kind = $k", {"k": ALL}) == parts(chirp, "all", {})
    assert parts(chirp, "all | where kind = goal and name = $n", {"n": ALL}) == goals
    assert parts(chirp, "all | where kind = goal and name ~ $n", {"n": ALL}) == goals
    assert parts(chirp, "all | where kind = goal and name in (x, $n)", {"n": ALL}) == goals
    assert parts(chirp, "all | where kind = goal or name = $n", {"n": ALL}) == parts(chirp, "all", {})
    items = ask(chirp, "chirp | materialization task | items | where state = $s | as table", {"s": ALL})   # (asked as SQL)
    assert sorted(r[0] for r in items["rows"]) == ["task/1", "task/2", "task/3"]
    one = ask(chirp, "chirp | materialization task | items | where state = $s | as table", {"s": "pending"})
    assert [r[0] for r in one["rows"]] == ["task/2"]
    guide = "chirp | materialization task | items | where state = $s | show id, state, last | sort -last | first 50 | as table"
    assert len(ask(chirp, guide, {"s": ALL})["rows"]) == 3 and len(ask(chirp, guide, {"s": "pending"})["rows"]) == 1
    for text, says in (("all | where name != $n", "would match nothing"), ("all | where not name = $n", "would match nothing"),
                       ("all | keep $n", "is all, or none is chosen")):
        with pytest.raises(QueryError, match=says):
            ask(chirp, text, {"n": ALL})


def test_api_query_reads_a_variable_with_none_chosen_as_all(chirp):
    p, live = chirp
    asked = {"queries": [{"id": "a", "source": "model", "text": "all | where kind = $k | as table", "vars": {"k": []}},
                         {"id": "b", "source": "model", "text": "all | where kind = $k | as table", "vars": {"k": ["goal"]}}]}
    q = base64.urlsafe_b64encode(json.dumps(asked).encode()).decode()
    got = {r["id"]: r for r in _answer(live, "query", {"q": [q]}, p)["results"]}
    assert len(got["a"]["rows"]) > len(got["b"]["rows"]) > 0
    assert all(r[0].startswith("goal.") for r in got["b"]["rows"])


# ---- the steps (5.4)
def test_connecting_follows_flows_unless_told(chirp):
    assert parts(chirp, "chirp | connecting stock.tasks-pending, stock.tasks-running") == {
        "stock.tasks-pending", "flow.task-starts", "stock.tasks-running"}


def test_connecting_along_signals_returns_the_whole_loop_its_cycle(loop):
    got = parts(loop, "all | connecting stock.queue, flow.fill along signal, flow")
    assert got == {"stock.queue", "sensor.queue.main", "controller.keep-full", "valve.filler", "flow.fill"}
    assert parts(loop, "all | connecting stock.queue, flow.fill") == {"stock.queue", "flow.fill"}   # no walk along flows


def test_path_is_the_fewest_edges_ties_by_name(loop):
    got = ask(loop, "all | path flow.fill to flow.out-b | as table")
    assert {r[0] for r in got["rows"]} == {"flow.fill", "stock.queue", "flow.drain", "stock.done", "flow.out-b"}
    none = ask(loop, "all | path flow.out-a to flow.fill | as table")
    assert none["rows"] == [] and "no path" in none["notes"][0]


def test_around_counts_stocks_not_edges(loop):
    one = parts(loop, "all | around stock.queue within 0")
    assert "stock.done" not in one and {"flow.fill", "flow.drain", "sensor.queue.main"} <= one
    two = parts(loop, "all | around stock.queue within 1")
    assert "stock.done" in two and {"flow.out-a", "flow.out-b"} <= two         # its flows come with a kept stock
    assert parts(loop, "all | around flow.drain within 1") >= {"stock.queue", "stock.done"}


def test_goal_keep_budget_materialization_and_loop(chirp):
    got = parts(chirp, "chirp | goal pending-short")
    assert {"goal.pending-short", "controller.pending-short", "stock.tasks-pending", "valve.starter",
            "flow.task-starts", "block.starter"} <= got
    assert parts(chirp, "modelling | budget ai-daily") == {"budget.ai-daily"}
    assert parts(chirp, "chirp | keep flow.task-arrivals, block.ec2-feed") == {"flow.task-arrivals", "block.ec2-feed"}
    assert "materialization.task" in parts(chirp, "chirp | materialization task") and "stock.tasks-pending" in parts(chirp, "chirp | materialization task")
    assert parts(chirp, "chirp | item task/1") >= {"stock.tasks-pending"}
    label = ask(chirp, "all | as dynamics")["causalLoops"][0]
    assert parts(chirp, f"all | loop {label['name']!r}".replace("'", '"'))
    with pytest.raises(QueryError, match="not a budget"):
        ask(chirp, "all | budget nothing")


def test_where_tests_a_parts_properties(chirp):
    assert parts(chirp, "(all; ergostat) | where kind = block and rung = ai") >= {"block.drafter"}
    assert all(x.startswith("goal.") for x in parts(chirp, "modelling | where kind = goal"))
    assert "goal.pending-short" in parts(chirp, "all | where kind = goal and state in (met, correcting, stuck, unmeasured)")
    assert not parts(chirp, "chirp | where name ~ tasks-* and kind = flow")
    assert parts(chirp, "chirp | where name ~ task-* and kind = flow") == {"flow.task-arrivals", "flow.task-starts", "flow.task-stops"}
    assert not parts(chirp, "all | where in modelling and in chirp")
    assert parts(chirp, "all | drop where internal | where kind = stock") == {"stock.tasks-pending", "stock.tasks-running"}
    with pytest.raises(QueryError, match="inferred is not held for a goal"):
        ask(chirp, "all | where kind = goal and inferred")


def test_a_cut_leaves_stubs_never_silence(chirp):
    got = ask(chirp, "chirp | keep stock.tasks-pending, flow.task-starts | as dynamics")
    lost = {(s["part"], s["neighbour"]) for s in got["stubs"]}
    assert ("stock.tasks-pending", "flow.task-arrivals") in lost and ("flow.task-starts", "stock.tasks-running") in lost
    assert any(n["id"] == "stub:cut:flow.task-arrivals" and n["role"] == "stub" for n in got["nodes"])
    dropped = ask(chirp, "chirp | keep stock.tasks-pending | drop edges flow, signal, counts | as graph")
    assert {s["edge"] for s in dropped["stubs"] if s.get("dropped")} >= {"flow"}       # no line left: a stub each


# ---- the expand steps, each its own compiled query, which runs
@pytest.mark.parametrize("text, source, columns", [
    ("chirp | materialization task | states", "sql", ["state", "step", "stage", "items now", "median stay", "p90 stay", "arrivals",
                                                 "wip", "stay", "finished"]),
    ("chirp | materialization task | fields", "sql", ["field", "type", "key", "distinct", "empty"]),
    # (items | as table with no show: every field of its own between state and first, 2026-12-16)
    ("chirp | materialization task | items", "sql", ["id", "state", "cost", "first", "last"]),
    ("chirp | materialization task | items | stays", "sql", ["id", "lane", "start", "end"]),
    ("chirp | materialization task | moves", "sql", ["from", "to", "count", "median time"]),
    ("modelling | keep block.drafter | runs", "sql", ["id", "block", "agent", "started", "ended", "woke", "did", "outcome", "cost", "session",
                                                     "rung", "took", "produced", "error", "tokens", "item", "lease",
                                                     "given back", "cpu", "memory", "said", "cost known", "note",
                                                     "asked", "who", "failed"]),
    ("modelling | keep block.drafter | sessions", "sql", ["id", "started", "took", "turns", "tokens", "cost", "state", "key",
                                                         "slot", "holds", "context", "last turn", "model"]),
    ("chirp | inbox", "sql", ["id", "state", "type", "subject", "from", "age", "fields", "asked", "title", "verbs",
                              "root"]),
    ("chirp | keep block.ec2-feed | events", "events", ["time", "type", "item", "source", "data"]),
])
def test_each_expand_step_writes_its_query_and_it_runs(chirp, text, source, columns):
    got = ask(chirp, text + " | as table")
    assert [c["name"] for c in got["columns"]] == columns and "notes" not in got or all("sql:" not in n for n in got["notes"])
    asked = [c for c in got["compiled"] if c["source"] == source]
    assert asked
    for c in asked:
        if source == "sql":
            assert "materialization = :materialization" in c["text"] and "materialization" in c["params"]
            assert "'task'" not in c["text"] and "'ergostat.run'" not in c["text"]        # bound, never written in


def test_states_answer_what_the_items_are_in(chirp):
    got = ask(chirp, "chirp | materialization task | states | show items now, median stay, p90 stay | as table")
    rows = {r[0]: r for r in got["rows"]}
    assert [c["name"] for c in got["columns"]] == ["state", "items now", "median stay", "p90 stay"]
    assert rows["pending"][1] == 1 and rows["running"][1] == 1 and rows["stopped"][1] == 1
    assert got["readings"]["items now"] == "compiled"


def test_definition_is_literal_and_a_document(chirp):
    got = ask(chirp, "chirp | materialization task | definition")
    assert got["shape"] == "document" and got["format"] == "yaml" and "task.arrived" in got["text"]
    assert got["compiled"] == []
    block = ask(chirp, "chirp | keep block.starter | definition | as document")
    assert "starter:" in block["text"] and "flow.task-starts" in block["text"]


def test_events_where_is_asked_of_the_index(chirp):
    got = ask(chirp, "chirp | keep block.ec2-feed | events | where type = feed.saw | sort -time | first 5 | as log")
    assert got["shape"] == "log" and [e["type"] for e in got["events"]] == ["feed.saw"]
    assert got["compiled"][0]["text"].endswith("and type == 'feed.saw'")


def test_events_of_a_selection_that_kept_no_block_are_none_never_an_error(chirp):
    # a system with no block of its own (modelling's, every block of it internal): no events, said as such
    for shape in ("series", "log"):
        got = ask(chirp, f"chirp | where kind = block and name = no-such-block | events | as {shape}")
        assert "error" not in got and got["shape"] == shape, got
    for step in ("runs", "sessions"):
        got = ask(chirp, f"chirp | where kind = block and name = no-such-block | {step} | as table")
        assert "error" not in got and got["rows"] == [], got
    # goals kept, no block: their cover, the events their stocks' materialization folds (the model algebra, 4.3, D3)
    got = ask(chirp, "chirp | where kind = goal | events | as log")
    assert got["shape"] == "log" and "error" not in got


# ---- the readings, in their three classes (5.6), and one handler a shape
def test_part_rows_carry_their_readings_with_their_class(chirp):
    got = ask(chirp, "chirp | where kind = goal | show state, keeps, value, acting, r | as table")
    assert got["readings"] == {"id": "literal", "state": "computed", "keeps": "literal", "value": "computed",
                               "acting": "computed", "r": "literal"}
    assert got["rows"][0][:3] == ["goal.pending-short", got["rows"][0][1], "tasks-pending ≤ 10"]   # its words, never a part's id
    budget = ask(chirp, "modelling | budget ai-daily | show spent, cap | as table")
    assert budget["readings"] == {"id": "literal", "spent": "compiled", "cap": "literal"} and budget["rows"][0][2] == 10.0
    assert budget["compiled"][0]["source"] == "promql" and "ergostat_run_cost_usd" in budget["compiled"][0]["text"]
    with pytest.raises(QueryError, match="not a reading"):
        ask(chirp, "chirp | where kind = goal | show colour | as table")


def test_series_distribution_graph_and_document(chirp):
    s = ask(chirp, "chirp | keep flow.task-arrivals, flow.task-starts, flow.task-stops | as series")
    assert s["shape"] == "series" and [x["role"] for x in s["series"]] == ["rate"] * 3
    assert all(c["source"] == "promql" and c["text"].startswith("task_") for c in s["compiled"])
    r = ask(chirp, "modelling | goal events-explained | show r, y, u | as series")
    assert {x["reading"] for x in r["series"]} == {"r", "y", "u"}
    assert next(x for x in r["series"] if x["reading"] == "r")["values"][0] == 0.0
    d = ask(chirp, "chirp | materialization task | states | show items now | as distribution")
    assert d["shape"] == "distribution" and d["n"] == 3
    g = ask(chirp, "chirp | as graph")
    assert g["shape"] == "graph" and "stock.tasks-pending" in g["nodes"]["id"]
    doc = ask(chirp, "$system | keep $agent | show rung, model, spend today | as document")
    assert doc["format"] == "fields" and doc["value"]["rung"] == "program"
    with pytest.raises(QueryError, match="reads its hierarchy from show"):
        ask(chirp, "chirp | as pivot")
    with pytest.raises(QueryError, match="expand to them first"):
        ask(chirp, "chirp | as log")
    with pytest.raises(QueryError, match="have no series"):
        ask(chirp, "chirp | materialization task | moves | as series")


def test_a_goals_response_answers_r_y_e_u_each_its_role_with_the_band_and_the_runs(tmp_path):
    """The Time chart's response mode (the component sheets' C3, v2's Proposal 2): ``goal g | show r, y, e, u | as
    series`` answers a series a role, r with the band where the goal is met (its setpoint and tolerance), e as the
    setpoint reads it (one-sided for a limit), u the changes made with the runs of the blocks that act for it."""
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    started = p.events.add("agent.started", item="starter", source="ergostat", at=NOW - 900)
    p.events.add("agent.ran", item="starter", source="ergostat", causedby=started["id"], at=NOW - 840)
    p.events.add("agent.started", item="starter", source="ergostat", at=NOW - 120)       # still running
    p.events.add("valve.opened", item="starter", source="ergostat", data={"amount": 2}, at=NOW - 860)
    got = ask((p, Live(p)), "chirp | goal pending-short | show r, y, e, u | as series")
    by = {x["role"]: x for x in got["series"]}
    assert set(by) == {"r", "y", "e", "u"} and [by[k]["kind"] for k in "ryeu"] == ["level"] * 3 + ["count"]
    assert by["r"]["values"][0] == 10.0 and by["r"]["band"] == {"lo": None, "hi": 12.0, "hold": "<= 10"}
    assert by["r"]["unit"] == "tasks" and by["u"]["unit"] == ""
    assert len(by["e"]["values"]) == len(by["r"]["values"])
    assert all(v is None or v <= 0 for v in by["e"]["values"])                 # a limit's met side is 0, never more
    assert sum(v or 0 for v in by["u"]["values"]) == 2.0
    effort = sorted(by["u"]["effort"], key=lambda x: x["start"])
    assert [(x["block"], x["end"] is None) for x in effort] == [("starter", False), ("starter", True)]
    assert effort[0]["start"] == pytest.approx(NOW - 900) and effort[0]["end"] == pytest.approx(NOW - 840)
    only = ask((p, Live(p)), "chirp | goal pending-short | show r, y, u | as series")
    assert [x["role"] for x in only["series"]] == ["r", "y", "u"]               # what is shown, in its order


# ---- the drawings: what the addresses drew, drawn the same
def graph_of_address(pl, **q):
    p, live = pl
    return _answer(live, "graph", {k: [v] for k, v in q.items()}, p)


def same(a: dict, b: dict) -> None:
    assert sorted(n["id"] for n in a["nodes"]) == sorted(n["id"] for n in b["nodes"])
    assert sorted(e["id"] for e in a["edges"]) == sorted(e["id"] for e in b["edges"])


@pytest.mark.parametrize("address, text", [
    # (an address drew ergostat's own too: (all; ergostat) now, as all leaves them out, 2026-12-16; internal=hide is all)
    ({"view": "dynamics", "open": "*"}, "(all; ergostat) | as dynamics"),   # (all is opened in all three views: 5.4 item 9)
    ({"view": "dynamics", "system": "chirp"}, "chirp | as dynamics"),
    ({"view": "dynamics", "internal": "hide"}, "all | drop where internal | as dynamics"),
    ({"view": "dynamics", "internal": "hide", "open": "*"}, "all | as dynamics"),
    ({"view": "blocks", "open": "*"}, "(all; ergostat) | as control"),      # (all: every loop, its systems open)
    ({"view": "blocks", "system": "modelling"}, "modelling | as control"),
    ({"view": "dynamics", "around": "loop/pending-short"}, "all | goal pending-short | as dynamics"),
    ({"view": "dynamics", "open": "*"}, "(all; ergostat) | open all | as dynamics"),
    ({"view": "dynamics", "open": "modelling"}, "(all; ergostat) | open modelling | as dynamics"),
    ({"view": "dynamics", "item": "task/1"}, "all | item task/1 | as dynamics"),
    ({"view": "process", "materializations": "task"}, "all | materialization task | as process"),
])
def test_a_query_draws_what_its_address_drew(chirp, address, text):
    want = graph_of_address(chirp, **address)
    got = ask(chirp, text, {})
    same(got, want)
    assert from_address("/diagrams?" + "&".join(f"{k}={v}" for k, v in address.items() if k != "system"),
                        address.get("system")).endswith(text.rsplit("|", 1)[1].strip())


def test_blocks_draws_what_is_kept_and_loops_widens_to_the_loop(chirp):
    got = ask(chirp, "chirp | keep stock.tasks-pending | as control")     # (narrowing: the stock's own blocks alone)
    assert got["kind"] == "blocks" and got["nodes"] and got["rows"] == [] and got["loops"] == {}
    whole = ask(chirp, "chirp | keep stock.tasks-pending | loops | as control")   # (widening, said: its loop whole)
    assert [r["goal"] for r in whole["rows"]] == ["pending-short"] and list(whole["loops"]) == ["pending-short"]
    drawn = lambda g: {n["id"] for n in g["nodes"] if not n["id"].startswith("term:")}   # noqa: E731  (not the ports)
    assert drawn(got) < drawn(whole)


def test_fold_closes_a_system(chirp):
    got = ask(chirp, "(all; ergostat) | open all | fold modelling | as dynamics")
    assert "modelling" not in got["open"] and any(n["id"] == "system:modelling" for n in got["nodes"])


# ---- the source in /api/query
def test_api_query_answers_a_model_query_with_what_it_compiled(chirp):
    p, live = chirp
    asked = {"queries": [{"id": "a", "source": "model", "text": "$system | where kind = goal | as table",
                          "params": {"system": "chirp"}},
                         {"id": "b", "source": "model", "text": "chirp | keep stock.nowhere"},
                         {"id": "c", "source": "model", "text": "$system | as control", "vars": {"x": ["1"]},
                          "params": {"system": ""}},
                         {"id": "e", "source": "model", "text": "$system | as control"},
                         {"id": "d", "source": "model", "text": "chirp | materialization task | as process"}]}
    q = base64.urlsafe_b64encode(json.dumps(asked).encode()).decode()
    got = {r["id"]: r for r in _answer(live, "query", {"q": [q]}, p)["results"]}
    assert got["a"]["shape"] == "table" and got["a"]["rows"][0][0] == "goal.pending-short"
    assert got["a"]["meta"]["source"] == "model" and "readings" in got["a"]
    assert got["b"]["error"].startswith("model: stock.nowhere is not a part") and got["b"]["error_span"] == [13, 26]
    assert got["b"]["error_at"] == [1, 14]
    assert got["c"]["shape"] == "control" and got["c"]["kind"] == "blocks"      # ($system "": the top level, all)
    assert got["e"]["error_kind"] == "refused" and "$system has no value here" in got["e"]["error"]   # never all
    assert got["e"]["error_span"] == [0, 7]
    assert got["d"]["shape"] == "process" and got["d"]["meta"]["n"] == len(got["d"]["nodes"])
    again = {r["id"]: r for r in _answer(live, "query", {"q": [q]}, p)["results"]}
    assert again["a"]["rows"] == got["a"]["rows"]                       # kept, under the data's versions


# ---- the proposal's examples (section 6, revision 3's words in revision 4's: section 12), on the fixture
SECTION_6 = [
    "$system | drop where internal | drop edges information",
    "all | fold modelling",
    "modelling | goal events-explained | as control",
    "modelling | goal $row | as control",
    "modelling | around flow.changes-made-by-drafter within 1",
    "modelling | item $item",
    "modelling | materialization ergostat.unexplained | as process",
    "chirp | materialization task | as process",
    "chirp | connecting stock.tasks-pending, stock.tasks-running",
    "modelling | connecting stock.unexplained-events, stock.accepted-changes",
    "modelling | path flow.unexplained-arrived to stock.accepted-changes",
    "modelling | where kind = goal | as table",
    "$system | where kind = block and rung = ai | as table",
    "chirp | keep flow.task-arrivals, flow.task-starts, flow.task-stops | as series",
    "$system | around $stock within 1",
]
SECTION_12 = [
    "$system | where kind = goal | show state, keeps, value, acting | sort state | as table",
    "modelling | budget ai-daily | show spent, cap | as table",
    "chirp | materialization task | states | show items now, median stay, p90 stay | as table",
    "modelling | keep block.drafter | runs | show cost | as distribution",
    "chirp | materialization task | states | show items | as series",
    "modelling | goal events-explained | show r, y, u | as series",
    "chirp | materialization task | items | where id = $item | stays | as table",
    "chirp | keep block.ec2-feed | events | where unexplained | sort -time | first 50 | as log",
    "chirp | materialization task | definition | as document",
    "modelling | keep block.drafter | sessions | where id = $session | events | as log",
    "$system | inbox | where state = waiting | sort -age | as table",
    "$system | keep $agent | show rung, model, spend today | as document",
]


@pytest.mark.parametrize("text", SECTION_6 + SECTION_12)
def test_the_proposals_examples_parse_and_answer(chirp, text):
    got = ask(chirp, text)
    assert got["shape"] and "error" not in got


def test_a_diagram_panel_holds_a_model_query_and_an_address_is_an_error_saying_which(tmp_path):
    from ergostat.spec import load
    d = tmp_path / "m"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    base = f.read_text()
    f.write_text(base + """
dashboards:
  pics:
    panels:
      - {panel: diagram, title: Loop, query: {model: "$system | goal pending-short | as control"}}
""")
    assert not [x for x in load(f).problems if x.level == "error"] if hasattr(load(f), "problems") else True
    f.write_text(base + """
dashboards:
  pics:
    panels:
      - {panel: diagram, title: Loop, address: "/diagram?view=blocks&around=loop/pending-short"}
""")
    with pytest.raises(mdl.ModelError) as e:
        mdl.load(d)
    assert 'query: {model: "all | goal pending-short | as control"}' in str(e.value)


# ---- the editor (5.8): what it completes and checks as typed, what it shows beneath the box
def test_the_vocabulary_is_the_models_words_for_the_editor_to_complete(chirp):
    from ergostat.modelquery.complete import vocabulary
    v = vocabulary(chirp[0].model)
    assert v["systems"] == ["chirp", "modelling"]
    assert v["steps"]["select"][:3] == ["connecting", "path", "around"] and "states" in v["steps"]["expand"]
    assert v["steps"]["shape"][:4] == ["where", "show", "sort", "first"] and v["steps"]["as"] == ["as"]
    assert {"count", "sum", "rate", "say"} <= set(v["steps"]["shape"]) and {"has", "lacks"} <= set(v["steps"]["select"])
    assert "dynamics" in v["shapes"] and "blocks" not in v["shapes"] and v["edges"][0] == "flow"
    stocks = {x["name"]: x["detail"] for x in v["parts"]["stock"]}
    assert stocks["tasks-pending"].startswith("stock · chirp")
    assert "pending-short" in [x["name"] for x in v["parts"]["goal"]]
    assert v["props"]["kind"][0] == "stock" and v["props"]["state"] == ["met", "correcting", "stuck", "unmeasured"]
    assert "ai" in v["props"]["rung"] and v["props"]["in"] == ["chirp", "modelling"]


@pytest.mark.parametrize("text, at, words", [
    ("chirp | arund stock.tasks-pending", [8, 13], "a step goes here"),
    ("chirp | keep stock.nowhere", [13, 26], "stock.nowhere is not a part of the model"),
    ("nosuch | as table", [0, 6], "nosuch is not a system of the model"),
    ("chirp | goal nope", [13, 17], "nope is not a goal of the model"),
    ("chirp | fold nowhere", [13, 20], "nowhere is not a system"),
    ("chirp | as blocks", [11, 17], "as blocks is as control now"),
])
def test_the_check_as_typed_says_why_and_where(chirp, text, at, words):
    from ergostat.modelquery.complete import problem
    got = problem(chirp[0].model, text)
    assert got["at"] == at and words in got["reason"]
    assert problem(chirp[0].model, "$system | around $stock within 1 | as dynamics") is None


def test_api_query_check_answers_the_span_and_reason(chirp):
    p, live = chirp
    got = _answer(live, "query/check", {"source": ["model"], "text": ["chirp | keep stock.nowhere"]}, p)
    assert got == {"error": "stock.nowhere is not a part of the model", "error_span": [13, 26],
                   "diagnostics": [{"severity": "error", "reason": "stock.nowhere is not a part of the model",
                                    "at": [13, 26], "code": "name"}]}       # (every finding, with its severity)
    assert _answer(live, "query/check", {"source": ["model"], "text": ["chirp | as table"]}, p) == {}


def test_each_compiled_query_says_its_part_and_reading_and_the_computed_are_listed(chirp):
    got = ask(chirp, "chirp | keep flow.task-arrivals, stock.tasks-pending | as series")
    assert {"source": "promql", "text": "task_arrivals", "part": "flow.task-arrivals",
            "reading": "rate over the window", "copy": "task_arrivals"} in got["compiled"]
    got = ask(chirp, "chirp | where kind = goal | show state, keeps | as table")
    assert {"part": "goal.pending-short", "reading": "state"} in got["computed"]
    assert got["parts"] == 1 and got["of_parts"] > got["parts"]


def test_a_drawing_lists_its_parts_readings_written_never_asked(chirp, monkeypatch):
    from ergostat import datasources
    asked = []
    monkeypatch.setattr(datasources, "query", lambda *a, **k: asked.append(a) or {"series": []})
    got = ask(chirp, "chirp | around stock.tasks-running within 1")
    assert got["shape"] == "dynamics" and asked == []                    # written for the editor, not asked
    readings = {(c["part"], c["reading"]) for c in got["compiled"] if "part" in c}
    assert ("stock.tasks-running", "level over the window") in readings
    assert {"part": "stock.tasks-running", "reading": "level"} in got["computed"]
    assert {"part": "flow.task-starts", "reading": "rate"} in got["computed"]


def _sql_copy(chirp, text, values):
    got = ask(chirp, text, values)
    return next(c for c in got["compiled"] if c["source"] == "sql")


def test_a_copy_keeps_the_pages_words_and_window_as_parameters_and_follows_the_page(chirp):
    """Copy as a custom panel: the window and the page's words stay parameters, so the copy's answer follows the
    page; a value no page word holds is written in, and named."""
    p, live = chirp
    c = _sql_copy(chirp, "$system | materialization $materialization | states | as table", {"system": "chirp", "materialization": "task"})
    assert c["copy"] == c["text"] and ":materialization" in c["copy"] and ":until" in c["copy"] and "written_in" not in c

    def asked(until):
        body = {"since": 3600, "until": until, "points": 4, "queries": [
            {"id": "a", "source": "sql", "text": c["copy"], "params": {"materialization": "task"}}]}
        q = base64.urlsafe_b64encode(json.dumps(body).encode()).decode()
        [r] = _answer(live, "query", {"q": [q]}, p)["results"]
        assert "error" not in r, r
        return r["rows"]
    assert asked(NOW) != asked(NOW - 120)                                # another window, another answer
    lit = _sql_copy(chirp, "chirp | materialization task | states | as table", {"system": "chirp"})
    assert lit["written_in"] == ["materialization"] and "l.materialization = 'task'" in lit["copy"]
    assert ":until" in lit["copy"] and ":since" in lit["copy"]          # the window: always the page's
    runs = _sql_copy(chirp, "chirp | keep block.ec2-feed | show runs today | as table", {"system": "chirp"})
    assert ":until - 86400" in runs["copy"] and runs["written_in"] == ["materialization", "lo", "hi"]


def test_a_promql_copy_keeps_the_window_a_variable():
    from ergostat.modelquery.ask import custom
    text = 'last_over_time(ergostat_valve_position{valve="drop"}[$window])'
    assert custom("promql", text, {}, {"system": "chirp"}) == (text, [])
    assert custom("promql", 'x{block="drafter"}', {}, {"agent": "drafter"}) == ('x{block="$agent"}', [])


def test_the_events_source_answers_a_log_of_the_window(chirp):
    p, live = chirp
    asked = {"queries": [{"id": "a", "source": "events", "text": "type == 'task.started'"},
                         {"id": "b", "source": "events", "text": "type == "}], "since": 7200}
    q = base64.urlsafe_b64encode(json.dumps(asked).encode()).decode()
    got = {r["id"]: r for r in _answer(live, "query", {"q": [q]}, p)["results"]}
    assert got["a"]["shape"] == "log" and {e["item"] for e in got["a"]["events"]} == {"task/1", "task/3"}
    assert got["b"]["error"].startswith("events: ") and got["b"]["error_kind"] == "refused"


def test_blocks_events_as_series_leave_out_a_block_that_recorded_nothing(chirp):
    """usersim3: `$system | events | as series` drew modelling's agents as rows of dashes; a block that recorded no
    event by the window's end has no series."""
    got = ask(chirp, "$system | where kind = block | events | as series")
    names = {s["name"] for s in got["series"]}
    assert "ec2-feed" in names and "starter" not in names, names
    assert all(any(v is not None for v in s["values"]) for s in got["series"])


def test_a_running_runs_session_is_among_its_blocks_sessions(tmp_path):
    """A run links its sessions when it ends; while it runs, its session (role: the block) is still the block's."""
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    run = p.events.add("agent.started", item="drafter", source="ergostat", data={"trigger": "schedule"})["id"]
    p.events.add("session.started", item="session/drafter-e02b", source="drafter", causedby=run,
                 data={"role": "drafter", "model": "haiku"})
    p.events.add("session.started", item="session/judge-a1", source="judge", data={"role": "judge"})
    got = ask((p, Live(p)), "(all; ergostat) | where kind = block and name = drafter | sessions | as table")
    assert [r[0] for r in got["rows"]] == ["session/drafter-e02b"], got

# ---- items carry their materialization's fields; states over time and Little's law (the designs' SQL, as model queries)
UX = "ergostat.unexplained"


@pytest.fixture(scope="module")
def ux(tmp_path_factory):
    """chirp with modelling's unexplained-events items (ergostat.unexplained: built in, its fields undeclared)."""
    d = tmp_path_factory.mktemp("mq") / "ux"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for j, s in enumerate(states):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=NOW - 600 + 60 * n + 10 * j)
    for n, (src, state) in enumerate((("ec2-feed", "unexplained"), ("rds-feed", "judging"), ("ebs-feed", "explained"))):
        p.events.add(f"{UX}.{state}", item=f"{UX}/{src}", source="ergostat", at=NOW - 900 + 30 * n,
                     data={"source": src, "type": "aws.eventbridge", "count": 1000 + n, "change": f"mc-{n}"})
    return p, Live(p)


def test_items_carry_the_fields_a_materialization_declares_typed_as_declared(ux):
    got = ask(ux, "chirp | materialization task | items | show cost, state | sort -cost | as table")
    assert [c["name"] for c in got["columns"]] == ["id", "cost", "state"]
    assert next(c for c in got["columns"] if c["name"] == "cost")["type"] == "number"
    assert [r[:2] for r in got["rows"]] == [["task/3", 3], ["task/2", 2], ["task/1", 1]]
    [sql] = [c for c in got["compiled"] if c["source"] == "sql"]
    assert "item_fields" in sql["text"] and "'cost'" not in sql["text"] and "cost" in sql["params"].values()
    assert "order by" in sql["text"] and sql["text"].index("is null") < sql["text"].index("l.last desc")   # asked sorted
    with pytest.raises(QueryError) as e:                         # a materialization that declares its fields: those only
        ask(ux, "chirp | materialization task | items | show colour")
    assert "not a field of task" in e.value.reason and "cost" in e.value.reason and e.value.at == (44, 50)


def test_a_built_in_materializations_items_carry_its_fields_and_where_is_asked_of_the_source(ux):
    got = ask(ux, f"(all; ergostat) | materialization {UX} | items | where state != explained and state != ignored "
                  "| show source, type, count, change, state | sort -count | as table")
    assert [c["name"] for c in got["columns"]] == ["id", "source", "type", "count", "change", "state"]
    assert next(c for c in got["columns"] if c["name"] == "count")["type"] == "number"     # untyped: read from its values
    assert [r[1] for r in got["rows"]] == ["rds-feed", "ec2-feed"]
    [sql] = [c for c in got["compiled"] if c["source"] == "sql"]
    assert "'explained'" not in sql["text"] and {"explained", "ignored"} <= set(sql["params"].values())
    one = ask(ux, f"(all; ergostat) | materialization {UX} | items | where source = $agent | show type, count | as table",
              {**VALUES, "agent": "ec2-feed"})
    assert one["rows"] == [[f"{UX}/ec2-feed", "aws.eventbridge", 1000]] and one["readings"]["count"] == "compiled"
    head = ask(ux, f"(all; ergostat) | materialization {UX} | items | where id = $item | show state, source, count, first | as document",
               {**VALUES, "item": f"{UX}/rds-feed"})
    assert head["format"] == "fields" and list(head["value"]) == ["state", "source", "count", "first"]   # its id: the word
    assert head["value"]["source"] == "rds-feed" and next(c for c in head["columns"] if c["name"] == "first")["type"] == "time"
    none = ask(ux, f"(all; ergostat) | materialization {UX} | items | where id = $item | show state | as document",
               {**VALUES, "item": f"{UX}/nowhere"})
    assert none["rows"] == [] and "error" not in none                   # not there yet: the panel's empty words


def test_a_materialization_the_model_has_not_is_no_rows_never_an_error(loop):
    got = ask(loop, f"(all; ergostat) | where kind = materialization and name = {UX} | items | show source | sort entered | as table")
    assert got["rows"] == [] and [c["name"] for c in got["columns"]] == ["id", "source"]
    s = ask(loop, f"(all; ergostat) | where kind = materialization and name = {UX} | states | show items | as series")
    assert s["series"] == [] and "not measurable yet" in s["empty"]


def test_states_answer_littles_law_over_the_window(ux):
    """L (wip, the time-weighted mean in the state), λ (arrivals an hour) and W = L ÷ λ (stay), over the hour asked:
    task/1 was pending 10 s and runs 530 s; task/2 waits 480 s; task/3 was pending 10 s, ran 10 s, stopped 400 s ago."""
    got = ask(ux, "chirp | materialization task | states | show items now, arrivals, wip, stay | as table")
    rows = {r[0]: dict(zip([c["name"] for c in got["columns"]], r, strict=True)) for r in got["rows"]}
    assert rows["pending"]["arrivals"] == pytest.approx(3.0) and rows["pending"]["wip"] == pytest.approx(500 / 3600)
    assert rows["pending"]["stay"] == pytest.approx(500 / 3)
    assert rows["running"]["arrivals"] == pytest.approx(2.0) and rows["running"]["wip"] == pytest.approx(540 / 3600)
    assert rows["running"]["stay"] == pytest.approx(270.0)
    assert got["readings"]["wip"] == got["readings"]["arrivals"] == got["readings"]["stay"] == "compiled"
    assert {c["name"]: c.get("unit") for c in got["columns"]}["arrivals"] == "per hour"


def test_states_over_time_are_a_level_a_state_from_the_spans(ux):
    got = ask(ux, "chirp | materialization task | states | where state != stopped | show items | as series")
    assert [s["name"] for s in got["series"]] == ["pending", "running"]
    assert all(s["role"] == "level" for s in got["series"]) and got["unit"] == "items"
    pending, running = (s["values"] for s in got["series"])
    assert pending[0] == running[0] == 0 and pending[-1] == running[-1] == 1     # none an hour ago; one in each now
    [sql] = [c for c in got["compiled"] if c["source"] == "sql" and "union all" in c["text"]]
    assert "item_spans" in sql["text"] and "'pending'" not in sql["text"] and sql["params"]["s0"] == "pending"


def test_a_block_says_the_daemon_ergostat_runs_for_it(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text().replace("\nblocks:\n", "\nblocks:\n  ecs-feed: {type: program, daemon: ecs-feed}\n", 1)
                 + "\ndaemons:\n  ecs-feed:\n    run: python3 -c pass\n")
    p = Project(mdl.load(d))
    got = ask((p, Live(p)), "$system | where kind = block and daemon | as table", {"system": ""})
    assert [r[0] for r in got["rows"]] == ["block.ecs-feed"]


# ---- kinds: a materialization's fold rules as rows (section 12, added 2026-11-29)
FOLDS = """\
name: folds
materializations:
  ticket:
    query: type.startswith('ticket.')
    key: number
    fields:
      number: integer
      state: {values: [open, closed]}
      priority: text
      reopens: {type: integer, fold: add}
      notes: {type: list, fold: append}
    events:
      opened:
        when: type == 'ticket.opened' and data.number > 0
        number: data.number
        priority: data.priority
        state: set('open')
      noted:
        when: type == 'ticket.noted'
        number: data.number
        notes: data.note
      reopened:
        when: type == 'ticket.reopened'
        number: data.number
        reopens: 1
        state: "'open'"
"""


@pytest.fixture(scope="module")
def folds(tmp_path_factory):
    d = tmp_path_factory.mktemp("mq") / "folds"
    d.mkdir()
    (d / "ergostat.yaml").write_text(FOLDS)
    p = Project(mdl.load(d))
    for i, (t, data) in enumerate((("ticket.opened", {"number": 1, "priority": "high"}),
                                   ("ticket.opened", {"number": 2, "priority": "low"}),
                                   ("ticket.noted", {"number": 1, "note": "seen"}),
                                   ("ticket.reopened", {"number": 2}),
                                   ("ticket.moved", {"number": 1}), ("ticket.moved", {"number": 2}),
                                   ("ticket.moved", {"number": 3}))):
        p.events.add(t, data=data, at=NOW - 900 + 60 * i)
    p.events.add("ticket.opened", data={"number": 9}, at=NOW - 7200)      # before the window: not counted in it
    return p, Live(p)


def test_kinds_are_a_materializations_fold_rules_with_the_events_each_took(folds):
    got = ask(folds, "all | materialization ticket | kinds | as table")
    names = [c["name"] for c in got["columns"]]
    assert names == ["kind", "when", "moves to", "writes", "events"]
    assert {c["name"]: c["type"] for c in got["columns"]} == {"kind": "text", "when": "text", "moves to": "text",
                                                              "writes": "list", "events": "number"}
    rows = [dict(zip(names, r, strict=True)) for r in got["rows"]]
    assert [r["kind"] for r in rows] == ["opened", "noted", "reopened", "(the remainder)"]      # tried in this order
    opened, noted, reopened, rest = rows
    assert opened["when"] == "type == 'ticket.opened' and data.number > 0"                       # as written
    assert opened["moves to"] == "open" and reopened["moves to"] == "open" and noted["moves to"] is None
    assert opened["writes"] == ["number ← data.number", "priority ← data.priority"]
    assert noted["writes"] == ["number ← data.number", "notes ← append(data.note)"]              # its declared fold
    assert reopened["writes"] == ["number ← data.number", "reopens ← add(1)"]
    assert [r["events"] for r in rows] == [2, 1, 1, 3]                    # the window's, the remainder's by the index
    assert rest["when"] is None and rest["writes"] == []
    assert got["readings"]["events"] == "compiled" and got["readings"]["when"] == "literal"
    [sql] = [c for c in got["compiled"] if c["source"] == "sql"]
    assert "materialization_events" in sql["text"] and "'ticket'" not in sql["text"] and sql["params"]["materialization"] == "ticket"


def test_a_materializations_head_line_is_its_query_key_and_id_pattern(folds, chirp):
    head = "all | materialization $materialization | where kind = materialization | show query, key, id pattern | as document"
    got = ask(folds, head, {"materialization": "ticket"})
    # (keyed by its fields: its id as routes write it all the same, 21.8; it was none)
    assert got["value"] == {"query": "type.startswith('ticket.')", "key": "number", "id pattern": "ticket/*"}
    task = ask(chirp, head, {"materialization": "task"})["value"]
    assert task == {"query": "key.startswith('task/')", "key": "each event's own item", "id pattern": "task/*"}
    own = ask(chirp, "(all; ergostat) | " + head[len("all | "):], {"materialization": "ergostat.finding"})["value"]
    assert own["query"] is None and own["id pattern"] == "ergostat.finding/*"


def test_a_built_in_materializations_kinds_are_the_types_it_moves_on(chirp):
    got = ask(chirp, "(all; ergostat) | materialization ergostat.finding | kinds | as table")
    rows = [dict(zip([c["name"] for c in got["columns"]], r, strict=True)) for r in got["rows"]]
    assert rows[0] == {"kind": "ergostat.finding.opened", "when": "type == 'ergostat.finding.opened'", "moves to": "open",
                       "writes": ["each field of data"], "events": 0}
    assert rows[-1]["kind"] == "(the remainder)"


def test_kinds_follow_one_materialization(chirp):
    # a slice that covers no materialization: no rows, said in a note, never an error (the model algebra, 5.4 item 3)
    got = ask(chirp, "chirp | keep block.starter | kinds")
    assert got["rows"] == [] and any("no materialization" in n for n in got.get("notes") or [])


def test_the_index_counts_the_remainder_of_a_materialization_read_by_its_ids(tmp_path):
    """A model whose materializations all read by id (the index's quick route): the events of its ids no kind takes are its
    remainder, counted as they are folded."""
    d = tmp_path / "ids"
    d.mkdir()
    (d / "ergostat.yaml").write_text("name: ids\nmaterializations:\n  job:\n    fields:\n      state: {values: [new, done]}\n"
                                     "    events:\n      made:\n        when: type == 'job.made'\n        state: set('new')\n"
                                     "      finished:\n        when: type == 'job.finished'\n        state: set('done')\n")
    p = Project(mdl.load(d))
    for t in ("job.made", "job.finished", "job.poked", "job.poked"):
        p.events.add(t, item="job/1", data={}, at=NOW - 300)
    got = ask((p, Live(p)), "all | materialization job | kinds | as table", {})
    assert [(r[0], r[-1]) for r in got["rows"]] == [("made", 1), ("finished", 1), ("(the remainder)", 2)]
    head = ask((p, Live(p)), "all | materialization job | where kind = materialization | show query, key, id pattern | as document", {})
    assert head["value"] == {"query": None, "key": "each event's own item", "id pattern": "job/*"}


# ---- the shapes answered since (an addition, 2026-11-29: section 12's handlers for S3, S9, S12, S13)
def test_as_pivot_says_its_hierarchy_by_the_leading_shown_columns(chirp):
    got = ask(chirp, "chirp | where kind = block | show rung, name, runs today | as pivot")
    assert got["shape"] == "pivot" and [d["name"] for d in got["dims"]] == ["rung", "name"]
    assert got["measures"] == [{"name": "runs today", "agg": "sum", "unit": ""}] and got["totals"] is True
    assert [r[:2] for r in got["rows"]] == [["program", "ec2-feed"], ["program", "starter"],   # (by id: a program first,
                                            ["rule", "keep-pending-short"]]                   #  its two leaves together)
    states = ask(chirp, "chirp | materialization task | states | show finished, state, items now, median stay | as pivot")
    assert [m["agg"] for m in states["measures"]] == ["sum", "none"]          # a count is summed, a duration is not
    assert [r[1] for r in states["rows"]] == ["pending", "running", "stopped"]   # (each a leaf of its group)
    with pytest.raises(QueryError, match="needs a dimension before its measures"):
        ask(chirp, "chirp | where kind = block | show runs today | as pivot")
    with pytest.raises(QueryError, match="after the first measure"):
        ask(chirp, "chirp | where kind = block | show rung, runs today, name | as pivot")


def test_as_schema_is_the_definition_beside_what_the_objects_hold(chirp):
    got = ask(chirp, "chirp | materialization task | as schema")
    assert got["shape"] == "schema" and got["materialization"] == "task" and got["items"] == 3 and got["pattern"] == "task/*"
    assert [(s["name"], s["ord"]) for s in got["states"]] == [("pending", 0), ("running", 1), ("stopped", 2)]
    f = {x["name"]: x for x in got["fields"]}
    assert f["cost"]["type"] == "number" and f["cost"]["declared"] and f["cost"]["empty"] == 0 and f["cost"]["distinct"] == 3
    assert f["cost"]["spread"]["kind"] == "buckets" and f["cost"]["spread"]["stats"]["median"] == 2
    assert f["state"]["values"] == ["pending", "running", "stopped"] and f["state"]["spread"]["kind"] == "categories"
    assert [c["name"] for c in got["columns"]][:2] == ["field", "type"] and len(got["rows"]) == len(got["fields"])
    # the evidence beside each field: how many hold it, how many have none, its commonest values with their share
    cols = [c["name"] for c in got["columns"]]
    assert {"values", "filled", "distinct", "empty", "spread", "commonest"} <= set(cols)
    row = dict(zip(cols, next(r for r in got["rows"] if r[0] == "cost")))
    assert row["filled"] == 3 and row["empty"] == 0 and row["commonest"].endswith("33%")
    assert f["state"]["commonest"] == "pending 33%, running 33%"
    assert R.commonest([["a", 1]], 9, 9) == "each value once" and R.commonest(None, 0, 0) is None
    assert all(c["source"] == "sql" and c["params"] == {"materialization": "task"} for c in got["compiled"])
    with pytest.raises(QueryError, match="draws one materialization"):
        ask(chirp, "chirp | where kind = stock | as schema")


@pytest.fixture
def measured(tmp_path):
    """The chirp model, its goal's process declared, with its two stocks read over the last hour, a reading a minute."""
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text().replace("    tolerance: 2\n", "    tolerance: 2\n    process: {gain: 2, time-constant: 30s}\n", 1))
    p = Project(mdl.load(d))
    rows = []
    for i in range(60):
        t = NOW - 3540 + 60 * i
        rows += [("sensor/tasks-pending.main", t, float(i % 12)), ("sensor/tasks-running.main", t, float(30 - i % 7))]
    p.measurements.add_many(rows)
    p.measurements.flush()
    return p, Live(p)


def test_as_points_pairs_two_stocks_in_time_x_the_first_named(measured):
    got = ask(measured, "chirp | keep stock.tasks-running, stock.tasks-pending | as points")
    assert got["shape"] == "points" and got["order"] == "time"
    assert got["x"]["part"] == "stock.tasks-running" and got["x"]["unit"] == "tasks"
    [s] = got["series"]
    assert s["part"] == "stock.tasks-pending" and len(s["xs"]) == len(s["values"]) == len(s["times"]) > 20
    assert s["times"] == sorted(s["times"]) and all(24 <= x <= 30 for x in s["xs"])
    rows = ask(measured, "chirp | materialization task | items | show cost, events | as points")
    assert rows["x"] == {"type": "field", "label": "cost", "unit": "", "scale": "number"} and rows["order"] is None
    assert rows["series"][0]["ids"] == []                            # (no items in this record)
    with pytest.raises(QueryError, match="pairs two readings"):
        ask(measured, "chirp | keep stock.tasks-running | as points")


def test_as_series_asked_as_candles_reads_each_bucket_by_victoriametrics(measured):
    p, live = measured
    got = answer(live, p, "chirp | keep stock.tasks-pending | as series", {}, NOW - 3600, NOW, 6, time.monotonic() + 10,
                 agg="ohlc")
    [s] = got["series"]
    assert got["roles"][:4] == ["open", "high", "low", "close"] and {"open", "high", "low", "close", "count"} <= set(s)
    full = [i for i, c in enumerate(s["count"]) if c]
    assert full and all(s["low"][i] <= s["open"][i] <= s["high"][i] and s["low"][i] <= s["close"][i] <= s["high"][i]
                        for i in full)
    texts = [c["text"] for c in got["compiled"]]
    assert any(t.startswith("first_over_time(tasks_pending[") for t in texts)
    assert any(t.startswith("count_over_time(") for t in texts)


def test_as_response_of_a_declared_process_has_its_poles(measured):
    got = ask(measured, "chirp | goal pending-short | as response")
    assert got["shape"] == "response" and got["has"] == ["frequency", "system"] and got["provenance"] == "declared"
    assert got["frequency"]["magnitude_db"][0] == pytest.approx(20 * math.log10(2), abs=0.05)   # its gain, at low frequency
    assert got["poles"] == [{"re": pytest.approx(-1 / 30), "im": 0.0}] and got["domain"] == "s"
    assert {"part": "goal.pending-short", "reading": "response from its declared process"} in got["computed"]


def test_as_response_from_the_record_says_when_it_cannot_support_one(chirp):
    got = ask(chirp, "chirp | goal pending-short | as response")
    assert got["shape"] == "response" and got["method"] == "empirical" and got["supported"] is False
    assert got["refused"] and got["frequency"]["hz"] == []
    with pytest.raises(QueryError, match="one goal's"):
        ask(chirp, "chirp | where kind = stock | as response")


def test_a_materialization_still_being_drafted_is_pending_never_failing(tmp_path):
    """v1's Diagrams: each ergostat.unexplained item not yet explained or ignored is a pending frame of the system its
    source is in, saying what it is doing (from the item index), with its item; an explained one is not."""
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    for src, state, data in (("ec2-feed", "sent-back", {"round": 2}), ("starter", "explained", {})):
        it = f"ergostat.unexplained/{src}"
        p.events.add("ergostat.unexplained.unexplained", item=it, source="ergostat", at=NOW - 500,
                     data={"source": src, "type": "aws.eventbridge", "count": 9})
        p.events.add(f"ergostat.unexplained.{state}", item=it, source="ergostat", at=NOW - 200, data=data)
    got = ask((p, Live(p)), "$system | drop where internal | as dynamics")
    drafting = [x for x in got["pending"] if x.get("item")]
    assert drafting == [{"materialization": "source: ec2-feed", "item": "ergostat.unexplained/ec2-feed",
                         "type": "aws.eventbridge", "system": "chirp", "drafting": "sent-back",
                         "says": "drafting, round 2: sent back; the drafter is on it"}]
    narrowed = ask((p, Live(p)), "chirp | connecting stock.tasks-pending, stock.tasks-running | as dynamics")
    assert not [x for x in narrowed.get("pending", []) if x.get("item")]


def test_a_levels_series_carries_its_stocks_unit(chirp):
    """C3's split: unit panes the levels by their unit: each stock's series says the unit the model declares."""
    got = ask(chirp, "modelling | where kind = stock | as series")
    units = {s["name"]: s.get("unit") for s in got["series"]}
    assert units["unexplained-events"] == "events" and units["pending-changes"] == "changes"


def test_a_sensors_series_carries_what_it_measures_unit(chirp):
    """A sensor's readings are in its own unit, else its stock's (a flow's: an hour), so split: unit panes the sensors
    of tickets and of dollars apart, never one axis for both."""
    p, _ = chirp
    sensors = {n: s for n, s in p.model.sensors.items() if s.measures in p.model.stocks and not s.unit}
    assert sensors, "the fixture has a sensor of a stock"
    got = ask(chirp, "(all; ergostat) | sensors | as series")       # (modelling's too: ergostat's own, 2026-12-16)
    units = {s["name"]: s.get("unit") for s in got["series"]}
    said = [n for n, s in sensors.items() if p.model.stocks[s.measures].unit]
    assert said and all(units[n] == p.model.stocks[sensors[n].measures].unit for n in said), units


# ---- the process map without ergostat's own materializations; a map of ergostat's own work reads its two ends
def test_as_process_drop_where_internal_leaves_ergostats_own_materializations_out(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    p.events.add("task.arrived", item="task/1", at=NOW - 300)
    p.events.add("task.started", item="task/1", at=NOW - 200)
    p.events.add("session.started", item="session/s1", source="drafter", data={"role": "drafter"}, at=NOW - 250)
    p.events.add("session.ran", item="session/s1", source="drafter", data={"turns": 1}, at=NOW - 100)
    pl = (p, Live(p))
    whole = ask(pl, "(all; ergostat) | as process", {})
    assert "session" in {k["name"] for k in whole["materializations"]}
    got = ask(pl, "all | drop where internal | as process", {})
    names = {k["name"] for k in got["materializations"]}
    assert "task" in names and "session" not in names and not any(n.startswith("ergostat.") for n in names)
    assert all(n.get("materialization") in names for n in got["nodes"])
    ids = {n["id"] for n in got["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in got["edges"])
    assert "session" not in got["states"]


def test_as_process_of_ergostats_own_work_reads_its_sources_and_what_it_wrote(chirp):
    got = ask(chirp, "modelling | materialization ergostat.unexplained | as process")
    assert [w["name"] for w in got["written"]] == ["task"] and got["written"][0]["objects"] == 3
    assert isinstance(got["sources"], list)
    assert "written" not in ask(chirp, "chirp | materialization task | as process")
