"""The rough edges docs/QUERYING.md's writer found in the model query, each fixed (2026-11-30), on Story 1's record
(tests/fixtures/story1): where's comparisons of numbers and durations; an item's took; goal X | as document the goal's
own row; sort by any reading; item X | sessions as items | follow sessions; materialization X | definition its own; inbox
narrowed by the selection; and a panel kind's name after as."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.modelquery.parse import parse
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("story1_build_fixes", ROOT / "tests" / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    now = time.time()
    p = story1.build(tmp_path_factory.mktemp("fixes") / "chirp", now, held=True)
    return p, Live(p), now


def ask(s, text: str, **more) -> dict:
    p, live, now = s
    values = {"system": "chirp", "item": story1.worked_task(p), "session": story1.WORKED, "agent": "drafter", **more}
    return answer(live, p, text, values, now - 900, time.time(), 60, time.monotonic() + 30, False)


def col(got: dict, name: str) -> list:
    i = [c["name"] for c in got["columns"]].index(name)
    return [r[i] for r in got["rows"]]


# ---- 1. where < > <= >=
def test_comparisons_parse():
    c = parse("all | where x <= 5m").steps[0].args["where"]
    assert c.op == "cmp" and c.value[0] == "<=" and c.value[1].text == "5m"
    assert parse("all | where x>=2 and y<1.5").steps[0].args["where"].op == "and"


def test_where_compares_numbers_of_items(seeded):
    every = col(ask(seeded, "chirp | materialization task | items | show events | as table"), "events")
    assert every and len(set(every)) > 1
    cut = sorted(every)[len(every) // 2]
    got = col(ask(seeded, f"chirp | materialization task | items | where events > {cut} | show events | as table"), "events")
    assert got and all(x > cut for x in got)        # (asked of the source: of every item, never of the 500 read)
    got = col(ask(seeded, f"chirp | materialization task | items | where events <= {cut} | show events | as table"), "events")
    assert got and all(x <= cut for x in got)
    got = ask(seeded, f"chirp | materialization task | items | where events > {cut} | show events | as table")
    assert "l.events > :w0" in got["compiled"][0]["text"]


def test_where_compares_numbers_of_rows_and_durations(seeded):
    took = col(ask(seeded, "all | where kind = block | runs | show took | as table"), "took")
    assert any(x is not None for x in took)
    got = col(ask(seeded, "all | where kind = block | runs | where took >= 0s | show took | as table"), "took")
    assert len(got) == sum(1 for x in took if x is not None)
    assert not ask(seeded, "all | where kind = block | runs | where took > 1000d | as table")["rows"]


def test_a_comparison_of_text_is_refused(seeded):
    with pytest.raises(QueryError) as e:
        ask(seeded, "chirp | where kind = stock | where name > 3 | as table")
    assert "not a number or a duration" in e.value.reason
    with pytest.raises(QueryError) as e:
        ask(seeded, "chirp | materialization task | items | where events > soon | as table")
    assert "compare a number or a duration" in e.value.reason


# ---- 2. an item's took
def test_items_took_is_arrival_to_finished_or_to_now(seeded):
    p, live, now = seeded
    from ergostat.datasources import sql as source
    got = ask(seeded, "chirp | materialization task | items | show state, took | as table")
    assert next(c for c in got["columns"] if c["name"] == "took")["type"] == "duration"
    took = dict(zip(col(got, "id"), col(got, "took"), strict=True))
    states = dict(zip(col(got, "id"), col(got, "state"), strict=True))
    done = {r[0] for r in source.rows(p, p.model.spec, "select state from model_states where materialization = 'task' "
                                         "and finished = 1", {}, 10)[1]}
    held = {r[0]: r[1:] for r in source.rows(p, p.model.spec, "select id, arrived, entered from item_list where "
                                             "materialization = 'task'", {}, 10)[1]}
    assert done and any(s in done for s in states.values()) and any(s not in done for s in states.values())
    for i, t in took.items():
        arrived, entered = held[i]
        if states[i] in done:
            assert t == pytest.approx(entered - arrived)
        else:
            assert now - arrived - 5 <= t <= time.time() - arrived + 5


def test_took_draws_as_a_histogram_and_is_asked_of_the_index(seeded):
    got = ask(seeded, "chirp | materialization task | items | where state = stopped | show took | as distribution")
    assert got["shape"] == "distribution" and got["of"] == "took" and got["n"] > 0 and got["unit"] == "s"
    got = ask(seeded, "chirp | materialization task | items | where took > 1h | show took | sort -took | as table")
    sql = [c["text"] for c in got["compiled"] if "item_list" in c["text"]][0]
    assert "l.arrived" in sql and "item_spans" not in sql and "transitions" not in sql
    assert all(t > 3600 for t in col(got, "took"))


# ---- 3. goal X | as document: the goal's own row
def test_goal_as_document_is_the_goals_own_row(seeded):
    got = ask(seeded, "chirp | goal tasks-running-held | show keeps, value, how far | as document")
    assert got["parts"] == 1 and set(got["value"]) == {"keeps", "value", "how far"} and got["value"]["keeps"]
    assert ask(seeded, "chirp | goal tasks-running-held | as document")["value"]["name"] == "tasks-running-held"


def test_goal_keeps_its_loop_wherever_a_loop_is_asked(seeded):
    assert ask(seeded, "chirp | goal tasks-running-held | as table")["total"] > 1
    assert ask(seeded, "chirp | goal tasks-running-held | as control")["parts"] > 1
    with pytest.raises(QueryError):                 # (two goals: no one row of its own)
        ask(seeded, "all | where kind = goal | as document")


def test_the_editor_offers_goal_as_document(seeded):
    from ergostat.modelquery.complete import follows
    f = follows(seeded[0].model, "chirp | goal tasks-running-held")
    doc = next(x for x in f["shapes"] if x["name"] == "document")
    assert doc["ok"] is True and "goal's own row" in doc["hint"]
    doc = next(x for x in follows(seeded[0].model, "chirp | where kind = stock")["shapes"] if x["name"] == "document")
    assert doc["ok"] is False


# ---- 4. sort by any reading the rows carry
def test_parts_sort_by_a_reading_not_shown(seeded):
    got = ask(seeded, "chirp | where kind = stock | sort -level | show unit | as table")
    assert [c["name"] for c in got["columns"]] == ["id", "unit"]
    levels = ask(seeded, "chirp | where kind = stock | show level | as table")
    by = dict(zip(col(levels, "id"), col(levels, "level"), strict=True))
    order = [by[i] for i in col(got, "id")]
    assert order == sorted(order, key=lambda x: (x is None, -(x or 0)))
    got = ask(seeded, "chirp | where kind = stock | sort -level | first 2 | show name, level | as table")
    assert [c["name"] for c in got["columns"]] == ["id", "name", "level"] and col(got, "level") == order[:2]


def test_rows_sort_by_a_column_not_shown(seeded):
    got = ask(seeded, "chirp | materialization task | items | show state | sort -events | first 5 | as table")
    assert [c["name"] for c in got["columns"]] == ["id", "state"]
    got = ask(seeded, "all | where kind = block | runs | show block | sort -took | as table")
    assert got["rows"]


def test_sort_by_what_no_part_holds_says_so(seeded):
    with pytest.raises(QueryError) as e:
        ask(seeded, "chirp | where kind = stock | sort -nope | as table")
    assert e.value.reason.startswith("nope is not a reading of these parts")


# ---- 5. item X | sessions and items | follow sessions agree
def test_an_items_sessions_agree_with_follow_sessions(seeded):
    followed = col(ask(seeded, "all | item $item | items | follow sessions | as table"), "id")
    assert followed == [story1.WORKED]
    assert col(ask(seeded, "all | item $item | sessions | as table"), "id") == followed
    assert col(ask(seeded, "all | item $item | items | sessions | as table"), "id") == followed
    log = ask(seeded, "all | item $item | sessions | events | as log")
    assert log["events"] and {e["item"] for e in log["events"]} == {story1.WORKED}


def test_a_session_and_an_agent_still_have_their_own(seeded):
    assert col(ask(seeded, f"all | item {story1.WORKED} | sessions | as table"), "id") == [story1.WORKED]


# ---- 6. materialization X | definition: its own
def test_a_materializations_definition_is_its_own(seeded):
    got = ask(seeded, "chirp | materialization task | definition")
    assert got["shape"] == "document" and len(got["rows"]) == 1
    assert "key:" in got["text"] and "taskArn" in got["text"]
    stopper = ask(seeded, "all | keep block.stopper | definition")["text"]
    assert stopper and stopper not in got["text"]


def test_a_goals_definition_is_its_own_and_kept_parts_still_each_theirs(seeded):
    got = ask(seeded, "chirp | goal tasks-running-held | definition")
    assert len(got["rows"]) == 1 and got["text"].startswith("tasks-running-held:")
    both = ask(seeded, "all | keep block.stopper, goal.tasks-running-held | definition")
    assert "stopper:" in both["text"] and "tasks-running-held:" in both["text"]


# ---- 7. inbox narrowed by the selection
def test_inbox_is_narrowed_by_the_selection(seeded):
    whole = col(ask(seeded, "all | inbox | as table"), "id")
    assert len(whole) >= 2
    got = ask(seeded, "chirp | goal tasks-running-held | inbox | as table")
    assert col(got, "id") == ["ergostat.inbox/change/d4e8a7"] and not got.get("notes")
    assert not ask(seeded, "chirp | goal tasks-provisioning-held | inbox | as table")["rows"]
    assert not ask(seeded, "modelling | inbox | as table")["rows"]
    assert set(col(ask(seeded, "$system | inbox | as table"), "id")) <= set(whole)
    assert col(ask(seeded, "all | keep block.stopper | inbox | where state = waiting | as table"), "id") == \
        ["ergostat.inbox/change/d4e8a7"]


def test_the_whole_model_is_the_whole_inbox(seeded):
    assert col(ask(seeded, "all | inbox | as table"), "id") == col(ask(seeded, "$system | inbox | as table", system=""), "id")


# ---- 9. a panel kind's name after as
@pytest.mark.parametrize("panel, shape", [("stat", "table"), ("bars", "table"), ("time-chart", "series"),
                                          ("xy", "points"), ("frequency", "response"), ("transcript", "log")])
def test_as_takes_a_panel_kind_that_draws_one_shape(panel, shape):
    from ergostat.modelquery.parse import PANELS
    a = parse(f"chirp | as {panel}").steps[-1].args
    assert PANELS[panel] == shape and a == {"shape": shape, "panel": panel}


def test_as_stat_answers_a_table_naming_its_kind(seeded):
    got = ask(seeded, "chirp | where kind = goal | show state | as stat")
    assert got["shape"] == "table" and got["panel"] == "stat" and got["rows"]
    got = ask(seeded, "chirp | where kind = stock | as time-chart")
    assert got["shape"] == "series" and got["panel"] == "time-chart"
    assert "panel" not in ask(seeded, "chirp | where kind = goal | as table")


def test_a_panel_kind_of_several_shapes_names_them(seeded):
    with pytest.raises(QueryError) as e:
        ask(seeded, "chirp | where kind = goal | as heatmap")
    assert "as table, as points or as graph" in e.value.reason and "Heatmap" in e.value.reason
    with pytest.raises(QueryError) as e:
        ask(seeded, "chirp | as diagram")
    assert "as dynamics, as control or as process" in e.value.reason


def test_the_editor_offers_the_panel_kinds_after_as(seeded):
    from ergostat.modelquery.complete import follows, vocabulary
    assert vocabulary(seeded[0].model)["panels"]["stat"] == "table"
    f = {x["name"]: x for x in follows(seeded[0].model, "chirp | where kind = goal")["shapes"]}
    assert f["stat"]["ok"] is True and f["stat"]["panel"] and f["time-chart"]["ok"] is True
    f = {x["name"]: x for x in follows(seeded[0].model, "all | keep block.ecs-feed | events")["shapes"]}
    assert "transcript" in f and "frequency" not in f and "time-chart" in f
