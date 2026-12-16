"""The model query's three extensions the owner approved (2026-11-29; docs/bible/proposals/model-query.md section 12):
``follow FIELD`` (a relation the materialization declares, to the items it names) and ``field PATH`` (a list or map field
as rows); step names in the model (``steps:``, a ``processes:`` entry: a ``step`` column, the value stream's steps);
and a materialization part's readings (objects, open, events taken, kinds of event, fields, arrivals, arrivals as series).
On the model query's fixture (chirp beside modelling, its AI on) and on Story 1's."""

from __future__ import annotations

import importlib.util
import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.spec import read
from ergostat.store import Project
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent
NOW = time.time()
UX, MC = "ergostat.unexplained", "ergostat.model-change"
ITEM = f"{UX}/g1"
VALUES = {"system": "chirp", "item": ITEM, "goal": "events-explained", "materialization": UX}


@pytest.fixture(scope="module")
def chirp(tmp_path_factory):
    d = tmp_path_factory.mktemp("mqx") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for j, s in enumerate(states):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=NOW - 600 + 60 * n + 10 * j)
    p.events.add(f"{MC}.made", item=f"{MC}/c1", source="drafter", at=NOW - 300,
                 data={"title": "take feed.saw", "kind": "structure", "made_by": "drafter",
                       "verdict": {"verdict": "passed", "why": "all taken", "by": "judge"},
                       "review": {"round": 1, "summary": "two", "findings": [{"check": "names", "says": "a name"},
                                                                             {"check": "keys", "says": "a key"}]},
                       "edit": {"diff": "+ materializations:\n+   feed: {}"}})
    p.events.add(f"{UX}.sent-back", item=ITEM, source="ergostat", at=NOW - 200,
                 data={"source": "ec2-feed", "type": "feed.saw", "count": 4, "round": 1, "change": f"{MC}/c1"})
    p.events.add(f"{UX}.unexplained", item=f"{UX}/g2", source="ergostat", at=NOW - 100,
                 data={"source": "rds-feed", "type": "rds.x", "count": 2})
    return p, Live(p)


def ask(pl, text, values=None):
    p, live = pl
    return answer(live, p, text, VALUES if values is None else values, NOW - 3600, NOW, 60, time.monotonic() + 10, False)


def table(got) -> list[dict]:
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=True)) for r in got["rows"]]


U = f"(all; ergostat) | materialization {UX} | items | where id = $item"


# ---- 1. follow and field
def test_follow_a_relation_to_the_item_it_names(chirp):
    got = ask(chirp, U + " | follow change | show title, kind, made_by, state | as document")
    assert got["value"] == {"title": "take feed.saw", "kind": "structure", "made_by": "drafter", "state": "made"}
    sql = [c for c in got["compiled"] if c["source"] == "sql" and "item_links" in c["text"]]
    assert sql and sql[0]["params"]["rel_name"] == "change" and "'change'" not in sql[0]["text"]   # bound, never written
    assert [r["id"] for r in table(ask(chirp, U + " | follow change | as table"))] == [f"{MC}/c1"]


def test_follow_only_what_the_materialization_declares_a_relation(chirp):
    with pytest.raises(QueryError, match="source is not a relation of .* either way .its relations: change"):
        ask(chirp, U + " | follow source")
    with pytest.raises(QueryError, match="follow follows items"):
        ask(chirp, f"(all; ergostat) | materialization {UX} | states | follow change")


def test_follow_from_items_naming_none_has_no_rows(chirp):
    got = ask(chirp, f"(all; ergostat) | materialization {UX} | items | where id = {UX}/g2 | follow change | show title | as table")
    assert got["rows"] == []


def test_a_list_field_as_rows_and_a_map_field_as_one(chirp):
    got = ask(chirp, U + " | follow change | field review.findings | show check, says | as table")
    assert table(got) == [{"check": "names", "says": "a name"}, {"check": "keys", "says": "a key"}]
    sql = next(c for c in got["compiled"] if "json_extract" in c["text"])
    assert sql["params"]["field"] == "review" and sql["params"]["path"] == '$."findings"'
    doc = ask(chirp, U + " | follow change | field edit | show diff | as document")
    assert doc["value"] == {"diff": "+ materializations:\n+   feed: {}"}
    one = table(ask(chirp, f"(all; ergostat) | materialization {MC} | items | where id = {MC}/c1 | field verdict | as table"))
    assert one == [{"verdict": "passed", "why": "all taken", "by": "judge"}]
    assert table(ask(chirp, U + " | follow change | field review.findings[1] | as table")) == [{"check": "keys", "says": "a key"}]


def test_a_field_no_item_holds_is_no_rows_never_an_error(chirp):
    got = ask(chirp, f"(all; ergostat) | materialization {UX} | items | where id = {UX}/g2 | follow change | field review.findings "
                     "| where check = names | show check, says | as table")
    assert got["rows"] == [] and [c["name"] for c in got["columns"]] == ["check", "says"]


@pytest.mark.parametrize("text, words", [
    ("all | materialization task | items | field cost", "cost is a number field of task's items"),
    ("all | materialization task | items | field colour", "colour is not a field of task's items"),
    (U + " | follow change | field review..x", "is not a part of a field"),
    (f"(all; ergostat) | materialization {UX} | field review", "field turns items' list or map field into rows"),
])
def test_field_errors_say_why(chirp, text, words):
    with pytest.raises(QueryError, match=words):
        ask(chirp, text)


def test_the_unexplained_materialization_declares_its_change_a_relation(chirp):
    k = chirp[0].model.spec.items[UX]
    assert k.relations["change"].kinds == [MC]


# ---- 2. step names in the model
def test_states_and_items_carry_the_step_the_model_names(chirp):
    rows = {r["state"]: r["step"] for r in table(ask(chirp, f"(all; ergostat) | materialization {UX} | states | as table"))}
    assert rows["unexplained"] == "before Draft" and rows["sent-back"] == "Draft" and rows["judging"] == "Judge"
    assert rows["waiting"] == "you" and rows["held"] is None
    items = table(ask(chirp, f"(all; ergostat) | materialization {UX} | items | show step, state | as table"))
    assert {r["id"]: r["step"] for r in items} == {ITEM: "Draft", f"{UX}/g2": "before Draft"}
    got = ask(chirp, f"(all; ergostat) | materialization {UX} | items | where step = Draft | show source | as table")
    assert [r["id"] for r in table(got)] == [ITEM]
    sql = next(c for c in got["compiled"] if c["source"] == "sql" and "case l.state" in c["text"])
    assert "'Draft'" not in sql["text"] and "Draft" in sql["params"].values()      # (the step's words bound)


def test_a_materialization_naming_no_steps_has_a_step_column_of_none(chirp):
    rows = table(ask(chirp, "all | materialization task | states | as table"))
    assert rows and all(r["step"] is None for r in rows)
    assert table(ask(chirp, "all | goal pending-short | states | where step | as table")) == []


def test_a_goal_s_loop_reads_the_materialization_its_stock_counts(chirp):
    rows = table(ask(chirp, "(all; ergostat) | goal $goal | states | where step and not finished | show step, items now | as table"))
    assert [r["step"] for r in rows] == ["before Draft", "Judge", "Review", "Draft", "you"]
    assert table(ask(chirp, "(all; ergostat) | goal model-fits | states | where step | as table")) == []    # (no steps: none)


def test_the_process_answer_carries_the_model_s_steps(chirp):
    got = ask(chirp, f"(all; ergostat) | keep materialization.{UX} | as process")
    steps = got["steps"][UX]
    assert [s["name"] for s in steps] == ["Draft", "Judge", "Review", "you", "Write"]
    assert steps[0] == {"name": "Draft", "states": ["sent-back"], "queue": ["unexplained"], "who": "drafter",
                        "materialization": UX}
    assert "task" not in ask(chirp, "all | keep materialization.task | as process")["steps"]


BASE = """\
name: steps
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state: {values: [new, building, done]}
    events:
      opened: {when: type == 'ticket.opened', state: set('new')}
      built: {when: type == 'ticket.built', state: set('building')}
      done: {when: type == 'ticket.done', state: set('done')}
    finished: [done]
    STEPS
blocks:
  builder: {type: program, run: echo 1}
"""


def compiled(tmp_path, steps: str, more: str = ""):
    d = tmp_path / "m"
    d.mkdir(parents=True)
    (d / "ergostat.yaml").write_text(BASE.replace("STEPS", steps) + more)
    return [x.message for x in read(d / "ergostat.yaml")[1] if x.level == "error"], d


def test_a_materialization_s_own_steps(tmp_path):
    errs, d = compiled(tmp_path, "steps: {Triage: {states: [new]}, Build: {queue: [], states: [building], by: builder}}")
    assert errs == []
    k = mdl.load(d).spec.items["ticket"]
    assert [(s.name, s.states, s.by) for s in k.steps] == [("Triage", ["new"], None), ("Build", ["building"], "builder")]


@pytest.mark.parametrize("steps, words", [
    ("steps: {Build: {states: [made]}}", "'made' is not one of its states"),
    ("steps: {A: {states: [new]}, B: {states: [new]}}", "'new' is in step A already"),
    ("steps: {A: {states: [new], by: nobody}}", "'nobody' is neither a block nor owner"),
    ("steps: {A: {states: []}}", "names none of its states"),
    ("steps: [new]", "a map of each step's name"),
])
def test_steps_are_checked(tmp_path, steps, words):
    errs, _ = compiled(tmp_path, steps)
    assert any(words in e for e in errs), errs


def test_a_process_names_the_materialization_its_steps_are_of(tmp_path):
    errs, d = compiled(tmp_path, "", "processes:\n  flow-of-tickets:\n    materialization: ticket\n"
                                     "    steps: {Build: {queue: [new], states: [building], by: builder}}\n")
    assert errs == []
    assert [s.queue for s in mdl.load(d).spec.items["ticket"].steps] == [["new"]]
    errs, _ = compiled(tmp_path / "x", "", "processes:\n  p: {materialization: tickets, steps: {A: {states: [new]}}}\n")
    assert any("'tickets' is not a materialization" in e for e in errs), errs
    errs, _ = compiled(tmp_path / "y", "steps: {A: {states: [new]}}",
                       "processes:\n  p: {materialization: ticket, steps: {B: {states: [building]}}}\n")
    assert any("has steps already" in e for e in errs), errs


# ---- 3. a materialization's readings
def test_a_materialization_s_readings(chirp):
    [r] = table(ask(chirp, "all | materialization task | where kind = materialization | show objects, open, events taken, "
                           "kinds of event, fields, arrivals | as table"))
    assert r["objects"] == 3 and r["open"] == 3 - 1 and r["kinds of event"] == 3 and r["fields"] == 2   # (stopped:
    #   finished, as nothing leaves it: the materialization's cards count unfinished alike, finished.finish_of)
    assert r["events taken"] == 6 and r["arrivals"] == pytest.approx(3.0)       # 3 arrived in the hour
    got = ask(chirp, "all | materialization task | where kind = materialization | show arrivals | as table")
    assert got["readings"]["arrivals"] == "compiled"
    [u] = table(ask(chirp, f"(all; ergostat) | materialization {UX} | where kind = materialization | show objects, kinds of event | as table"))
    assert u == {"id": f"materialization.{UX}", "objects": 2, "kinds of event": 8}


def test_arrivals_as_series(chirp):
    got = ask(chirp, "all | materialization task | where kind = materialization | show arrivals | as series")
    [s] = got["series"]
    assert s["reading"] == "arrivals" and s["role"] == "count" and s["unit"] == "objects"
    assert sum(v or 0 for v in s["values"]) == 3 and len(s["values"]) == len(got["times"])
    assert any("group by b" in c["text"] for c in got["compiled"] if c["source"] == "sql")


# ---- on Story 1's record
_SPEC = importlib.util.spec_from_file_location("story1_build", ROOT / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    now = time.time()
    p = story1.build(tmp_path_factory.mktemp("story1x") / "chirp", now)
    return p, Live(p), now


def story(s, text, values=None):
    p, live, now = s
    return answer(live, p, text, values or {}, now - 900, time.time(), 60, time.monotonic() + 30, False)


def test_story1_an_item_follows_its_change_to_the_reviewer_s_findings(seeded):
    [sent] = [r["id"] for r in table(story(seeded, f"(all; ergostat) | materialization {UX} | items | where source = ec2-feed | as table"))]
    got = story(seeded, U + " | follow change | field review.findings | show check, says | as table", {"item": sent})
    assert table(got) == [{"check": "time", "says": "fold by the event's time"}]
    v = story(seeded, U + " | follow change | show state | as document", {"item": sent})["value"]
    assert v == {"state": "sent-back"}


def test_story1_its_steps_and_readings(seeded):
    rows = table(story(seeded, f"(all; ergostat) | materialization {UX} | states | where step | show step, items now | as table"))
    assert {r["step"] for r in rows} >= {"before Draft", "Draft", "Review"}
    [r] = table(story(seeded, f"(all; ergostat) | materialization {UX} | where kind = materialization | show objects, open, arrivals "
                               "| as table"))
    assert r["objects"] >= 3 and r["open"] >= 1 and r["arrivals"] > 0


def test_an_item_s_steps_a_checklist_of_the_model_s(chirp):
    rows = table(ask(chirp, U + " | steps | as table"))
    assert [r["step"] for r in rows] == ["Draft", "Judge", "Review", "you", "Write"]
    assert [r["n"] for r in rows] == [1, 2, 3, 4, 5]
    draft = rows[0]
    assert draft["status"] == "now" and draft["state"] == "sent-back" and draft["by"] == "drafter"
    assert draft["first"] is not None and draft["last"] is None
    assert {r["status"] for r in rows[1:]} == {"not yet"}
    waiting = table(ask(chirp, U + " | steps | as table", {**VALUES, "item": f"{UX}/g2"}))
    assert waiting[0]["status"] == "waiting" and waiting[0]["state"] == "unexplained"


def test_a_materialization_naming_no_steps_has_no_item_steps(chirp):
    assert table(ask(chirp, "all | materialization task | items | where id = task/1 | steps | as table")) == []


def test_story1_the_explained_item_s_steps_are_done(seeded):
    rows = table(story(seeded, U + " | steps | as table", {"item": f"{UX}/ecs0000001"}))
    by = {r["step"]: r["status"] for r in rows}
    assert by["Draft"] == "done" and by["Judge"] == "done" and by["Review"] == "done" and by["Write"] == "done"
    assert by["you"] == "not taken"


def test_story1_a_run_s_session_and_cost_through_its_session(seeded):
    rows = table(story(seeded, "(all; ergostat) | where kind = block and name = drafter | runs | as table"))
    assert [r["session"] for r in rows] == ["session/drafter-e02b", "session/drafter-d7c1"]
    [ran] = seeded[0].events.query(n=1, item="session/drafter-d7c1", type="session.ran")
    assert ran["data"]["cost_usd"] > 0 and rows[0]["outcome"] == "running"
    assert rows[1]["cost"] == pytest.approx(ran["data"]["cost_usd"])         # one cost: its session's, its run's
