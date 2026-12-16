"""The last two old panel kinds' gaps as the model query's (round 7 of deleting old panel kinds): an item's AI sessions
(``item I | sessions``: a session itself, a run's, an agent's latest run's, as sessionlog.sessions_of finds them; the
`events` kind's ``sessions: $item`` replaced by a transcript of ``item $item | sessions | events``), and what the
process map makes of each materialization (``drawn``, ``read since``, ``capped``: the map of the system the query starts
from, the diagram's own answer, never a second read; the `diagram-materializations` kind replaced by a table of them)."""

from __future__ import annotations

import shutil
import time

import pytest

from ergostat import model as mdl
from ergostat.store import Project
from tests.test_model_query_refused_prompt_log import NOW, ROOT, ask, rows


@pytest.fixture
def chirp(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    run = p.events.add("agent.started", item="drafter", source="ergostat", data={"trigger": "schedule"})["id"]
    p.events.add("session.started", item="session/drafter-e02b", source="drafter", causedby=run,
                 data={"role": "drafter", "model": "haiku"})
    p.events.add("claude.assistant", item="session/drafter-e02b", source="drafter", data={"text": "hello"})
    p.events.add("session.started", item="session/judge-a1", source="judge", data={"role": "judge"})
    p.events.add("task.arrived", item="task/9", data={"cost": 1}, at=NOW - 300)
    p.events.add("task.started", item="task/9", data={"cost": 2}, at=NOW - 200)
    return p


def test_an_items_sessions_are_an_agents_latest_runs_a_sessions_own_and_none_of_a_plain_item(chirp):
    q = "all | item $item | sessions | as table"
    assert [r["id"] for r in rows(ask(chirp, q, {"item": "ergostat.agent/drafter"}))] == ["session/drafter-e02b"]
    assert [r["id"] for r in rows(ask(chirp, q, {"item": "session/judge-a1"}))] == ["session/judge-a1"]
    assert rows(ask(chirp, q, {"item": "task/9"})) == []                        # none: no rows, never an error
    log = ask(chirp, "all | item $item | sessions | events | as log", {"item": "ergostat.agent/drafter"})
    assert [e["type"] for e in log["events"]] == ["session.started", "claude.assistant"]
    assert log["profile"] == "transcript"                                     # (a conversation, as C18 draws it)
    none = ask(chirp, "all | item $item | sessions | events | as log", {"item": "task/9"})
    assert none["events"] == [] and "error" not in none


def test_a_materializations_place_on_the_process_map_is_read_from_the_map(chirp):
    got = ask(chirp, "$system | where kind = materialization and drawn | show name, objects, drawn, read since, capped "
                     "| as table", {"system": ""})
    assert not got.get("error"), got
    rs = {r["name"]: r for r in rows(got)}
    assert set(rs) == {"task"}             # the top level's view: ergostat's own (the built-in session too) are not on its map
    assert rs["task"]["drawn"] == "states" and rs["task"]["objects"] == 1
    assert time.time() - 3600 - 600 < rs["task"]["read since"] < time.time() - 3000   # (the window's start, an hour)
    assert rs["task"]["capped"] is None
    assert got["readings"]["drawn"] == "computed"
    own = ask(chirp, "(all; ergostat) | where kind = materialization and name = ergostat.inbox | show drawn, read since | as table")
    assert rows(own) == [{"id": "materialization.ergostat.inbox", "drawn": None, "read since": None}]
