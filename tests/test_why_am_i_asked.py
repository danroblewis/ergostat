"""Story 3, why am I asked (docs/stories/03-why-am-i-asked.md): each gap the Inbox entry's page and a goal's page read,
on the Story 1 fixture with its goal stuck on a failing block (tests/fixtures/story1/build.py, held=True): ``about
ENTRY``, a goal's root readings, the ``inbox`` rows' card and why line, where a stuck loop stops (the Blocks row's word
and tone, ``parts``' ``stops``), ``runs``' ``failed``, a run's ``log``, ``items | where counted``, and the variable
default ``first``."""

from __future__ import annotations

import base64
import importlib.util
import json
import time
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)

STUCK = "ergostat.inbox/change/d4e8a7"        # the decision about the stuck goal (raise the stopper's pool)
NO_GOAL = "ergostat.inbox/change/c9d2e1"      # the decision about a goal not yet written (a stock alone)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    from ergostat.web.server import Live
    p = story1.build(tmp_path_factory.mktemp("story3") / "chirp", time.time(), held=True)
    return p, Live(p)


def ask(site, text, params=None, vars=None):
    from ergostat.web.server import api
    q = {"since": "start", "queries": [{"id": "a", "source": "model", "text": text,
                                         **({"params": params} if params else {}), **({"vars": vars} if vars else {})}]}
    got = api(site[1], "query", {"q": [base64.urlsafe_b64encode(json.dumps(q).encode()).decode()]})["results"][0]
    assert "error" not in got, got.get("error")
    return got


def rows(got) -> list[dict]:
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=False)) for r in got["rows"]]


def test_about_an_entry_selects_the_loop_of_the_goal_it_names(site):
    """Gap 1: the parts an entry's subject names, and the whole loop of a goal they are on; a part on no goal's loop
    alone (the suggested goal is not written yet, so only its stock)."""
    got = {r["id"] for r in rows(ask(site, "all | about $item | as table", {"item": STUCK}))}
    assert {"goal.tasks-running-held", "stock.tasks-running", "block.stopper", "sensor.tasks-running.main"} <= got
    assert {r["id"] for r in rows(ask(site, "all | about $item | as table", {"item": NO_GOAL}))} == {"stock.tasks-pending"}
    assert rows(ask(site, "all | about $item | where kind = goal | as table", {"item": NO_GOAL})) == []


def test_a_stuck_goal_says_its_root_who_acts_how_and_what_it_holds(site):
    """Gap 2: held-up's fold of the goal, read as its readings (the item index and the model, kept 30 s)."""
    (r,) = rows(ask(site, "all | goal tasks-running-held | where kind = goal | show root, who acts, how, holds, "
                          "root evidence | as table"))
    assert r["root"].startswith("a block: stopper takes it from running")
    assert r["who acts"].startswith("you: ") and r["how"] == "ergostat run"
    assert r["holds"].startswith("19 items") or "items (" in r["holds"]
    assert r["root evidence"] and all("text" in x for x in r["root evidence"])
    (met,) = rows(ask(site, "all | goal tasks-provisioning-held | where kind = goal | show root | as table"))
    assert met["root"] is None                       # (a goal met has none)


def test_the_inbox_step_draws_one_entry_with_its_card_and_says_why(site):
    """Gap 3 and question 5: one entry by its id, its card's fields for C12, and its goal's root as its why line."""
    (r,) = rows(ask(site, "all | inbox | where id = $item | as table", {"item": STUCK}))
    card = json.loads(r["fields"]) if isinstance(r["fields"], str) else r["fields"]
    assert r["state"] == "waiting" and card["title"].startswith("Raise stopper's pool") and r["asked"]
    assert r["root"].startswith("a block: stopper")
    every = {x["id"]: x["root"] for x in rows(ask(site, "all | inbox | where state = waiting | as table"))}
    assert every[NO_GOAL] is None and every[STUCK]


def test_where_a_stuck_loop_stops_is_said_with_its_word_and_tone(site):
    """Gaps 4 and 5: the Blocks row's step carries the word for what stopped and its tone (red: off), and the loop's
    parts mark that one part (stops), its reading the word."""
    from ergostat.modelquery.control import stop_word
    assert stop_word("the stopper's last run failed (2m ago): exit 1") == ("failed", "off")
    assert stop_word("the improver has never run (every 3m)") == ("never ran", "off")
    assert stop_word("1 change waits for you") == ("waiting for you", "warn")
    (row,) = ask(site, "all | goal tasks-running-held | as control")["rows"]
    assert row["step"]["part"] == "stopper" and row["step"]["word"] == "failed" and row["step"]["tone"] == "off"
    parts = rows(ask(site, "all | goal tasks-running-held | parts | as table"))
    assert [p["name"] for p in parts if p["stops"]] == ["stopper"]
    assert next(p for p in parts if p["stops"])["reading"].startswith("failed: ")


def test_a_table_s_page_of_runs_is_cut_and_says_its_total(site):
    """A table's page (`page: 10`: its words n and offset) of a source that does not cut its own rows (runs): cut at
    the end, of them all, the total said (an agent's Its runs drew all 148 of route-ticket's)."""
    q = "all | where kind = block and name = stopper | runs | as table"
    every = rows(ask(site, q))
    first, then = ask(site, q, {"n": "3", "offset": "0"}), ask(site, q, {"n": "3", "offset": "3"})
    assert rows(first) == every[:3] and rows(then) == every[3:6]
    assert first["total"] == then["total"] == len(every)


def test_runs_say_which_failed_and_a_run_s_log_is_its_file_s_end(site):
    """Gaps 6 and 7: runs' failed column; one run's log, read by the name its object holds, else what it said."""
    rs = rows(ask(site, "all | where kind = block and name = stopper | runs | as table"))
    assert [r["failed"] for r in rs] == [True, True, True, False]
    run = rs[0]["id"]
    (doc,) = rows(ask(site, "all | item $run | items | show log | as document", vars={"run": [run]}))
    assert "error: no slot free" in doc["log"] and "claiming a slot" in doc["log"]
    p = site[0]
    for f in (Path(p.dir) / "logs" / "runs" / "stopper").glob("*.log"):      # (pruned past storage: logs: runs:)
        f.unlink()
    (gone,) = rows(ask(site, "all | item $run | items | show log, state | as document", vars={"run": [run]}))
    assert gone["log"] == "no slot free (1 of 1 taken)"


def test_a_goal_s_items_say_which_its_stock_counts(site):
    """Gap 8: after a goal, its stock's materialization's items, counted those in the states its sensor counts."""
    got = rows(ask(site, "all | about $item | where kind = goal | items | where counted | show id, state, entered "
                         "| sort entered | first 25 | as table", {"item": STUCK}))
    assert got and {r["state"] for r in got} == {"running"}
    assert [r["entered"] for r in got] == sorted(r["entered"] for r in got)      # (the one waiting longest first)
    every = rows(ask(site, "all | goal tasks-running-held | where kind = goal | items | show id, counted | as table"))
    assert any(not r["counted"] for r in every) and sum(1 for r in every if r["counted"]) == len(got)


def test_a_variable_may_default_to_the_first_row(tmp_path):
    """Question 3: default first (the first row the panel that sets it offers), checked as the others are."""
    from ergostat import model as mdl
    (tmp_path / "ergostat.yaml").write_text(
        "dashboards:\n  look:\n    variables:\n      look: {values: none, default: first}\n    panels:\n"
        "      - {panel: table, query: {model: \"all | where kind = goal | as table\"}, on: {click: {set: look, from: id}}}\n")
    m = mdl.load(tmp_path)
    assert not [str(x) for x in m.problems if x.level == "error"]
