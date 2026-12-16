"""The Process map's readings and options (the Design Bible's C11; the sheet K-Process; v3's proposals 1, 3 and 4): what
the model query's ``as process`` answer carries for the map on its grid and the value stream (each declared state with
the items in it now and the first of them, its median and p90 stay and its oldest wait, how often it was entered; the
lead-time ladder's stays; each block's rung; a move's p90), all compiled SQL with the materialization bound; a kept
materialization drawn; and the diagram panel's ``draw:`` options, checked and offered to the editor."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web import dashboard_api
from ergostat.web.server import Live
from tests.test_dashboard_behaviours import board

ROOT = Path(__file__).resolve().parent
NOW = time.time()
UX = "ergostat.unexplained"


@pytest.fixture(scope="module")
def pl(tmp_path_factory):
    d = tmp_path_factory.mktemp("pm") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    for n, states in ((1, ("unexplained", "judging", "reviewing", "explained")), (2, ("unexplained",)),
                      (3, ("unexplained", "judging", "reviewing", "sent-back"))):
        for j, s in enumerate(states):
            p.events.add(f"{UX}.{s}", item=f"{UX}/feed-{n}", data={"source": f"feed-{n}"}, at=NOW - 900 + 60 * n + 40 * j)
    return p, Live(p)


def ask(pl, text, values=None):
    p, live = pl
    return answer(live, p, text, values or {"system": "modelling"}, NOW - 3600, NOW, 60, time.monotonic() + 10)


def test_each_state_carries_its_items_stays_and_oldest_wait(pl):
    got = ask(pl, "modelling | materialization ergostat.unexplained | as process")
    rows = {r["state"]: r for r in got["states"][UX]}
    assert list(rows) == ["unexplained", "judging", "reviewing", "sent-back", "waiting", "explained", "held", "ignored"]
    assert rows["unexplained"]["now"] == 1 and rows["unexplained"]["ids"] == [f"{UX}/feed-2"]
    assert rows["unexplained"]["oldest"] == pytest.approx(780, abs=5)            # feed-2 has waited 13 min
    assert rows["judging"]["now"] == 0 and rows["judging"]["median"] == pytest.approx(40)
    assert rows["explained"]["finished"] and rows["explained"]["oldest"] is None    # a finished state waits for nothing
    assert rows["held"]["entered"] == 0 and rows["reviewing"]["entered"] == 2       # not reached; reached twice
    sql = [c for c in got["compiled"] if c["source"] == "sql"]
    mine = [c for c in sql if "materialization_events" not in c["text"]]     # (the stream's written end: the model's own)
    assert mine and all(c["params"].get("materialization") == UX and f"'{UX}'" not in c["text"] for c in mine)
    assert all(c["params"].get("materialization") != UX for c in sql if c not in mine)


def test_the_ladder_is_the_last_finished_and_the_longest_open_or_the_item_asked(pl):
    got = ask(pl, "modelling | materialization ergostat.unexplained | as process")
    ids = {r["id"] for r in got["ladder"]}
    assert ids == {f"{UX}/feed-1", f"{UX}/feed-2"}
    one = [r for r in got["ladder"] if r["id"] == f"{UX}/feed-1"]
    assert [r["state"] for r in one] == ["unexplained", "judging", "reviewing", "explained"] and one[-1]["left"] is None
    mine = ask(pl, "modelling | materialization ergostat.unexplained | as process", {"system": "modelling", "item": f"{UX}/feed-3"})
    assert {r["id"] for r in mine["ladder"]} == {f"{UX}/feed-3"}


def test_a_move_says_its_median_and_p90_and_a_block_its_rung(pl):
    got = ask(pl, "modelling | materialization ergostat.unexplained | as process")
    move = next(e for e in got["edges"] if e["from"] == "unexplained" and e["to"] == "judging")
    assert move["count"] == 2 and move["median"] == pytest.approx(40) and move["p90"] == pytest.approx(40)
    assert got["blocks"]["modeller"] == {"rung": "ai", "model": "haiku"} and got["blocks"]["fixer"]["rung"] == "program"


def test_a_kept_materialization_is_drawn(pl):
    got = ask(pl, "(all; ergostat) | keep materialization.ergostat.unexplained, materialization.task | as process")
    assert {k["name"] for k in got["materializations"]} == {UX, "task"} and set(got["states"]) == {UX, "task"}


def test_known_moves_are_carried_whatever_the_window(pl):
    """A window with no move in it still says the moves the materialization is known to make (the owner, 2026-12-01: a
    fault's open and cleared drawn with nothing between them): all time from the item index, counted."""
    p, live = pl
    got = answer(live, p, "modelling | materialization ergostat.unexplained | as process", {"system": "modelling"},
                 NOW - 120, NOW - 60, 60, time.monotonic() + 10)
    assert not [e for e in got["edges"] if e.get("kind") == "follows" and e["from"] != "^"]   # (none in that window)
    known = {(m["from"], m["to"]): m for m in got["known"] if m["materialization"] == UX}
    assert known[("unexplained", "judging")]["n"] == 2 and known[("unexplained", "judging")]["how"] == "record"
    assert ("reviewing", "explained") in known and ("reviewing", "sent-back") in known


def test_a_materialization_with_no_move_recorded_is_known_by_its_declared_order(tmp_path):
    from ergostat.process import known_moves
    d = tmp_path / "plain"
    d.mkdir()
    (d / "ergostat.yaml").write_text("name: plain\n")
    p = Project(mdl.load(d))
    got = [(m["from"], m["to"], m["how"]) for m in known_moves(p.events, p.model.spec, "ergostat.fault")]
    assert got == [("open", "cleared", "declared")]


@pytest.mark.parametrize("draw, says", [
    ("{node: {wip: true, median: true, tokens: true}, tokens_most: 5, counts: true, times: median, "
     "hide_unreached: true, grid: 152}", None),
    ("{value_stream: {steps: [Group, {name: Draft, states: [judging], queue: [unexplained], who: drafter}], "
     "suppliers: [{name: fixer, into: Draft}], owner: {states: [waiting], after: Draft, before: Draft}, "
     "queues: true, bottleneck: true, ladder: true}}", None),
    ("{shape: round}", "'shape' is not an option of a diagram"),
    ("{node: {size: 3}}", "draw.node: a map of wip, median, tokens"),
    ("{tokens_most: 40}", "tokens_most: a whole number from 1 to 10"),
    ("{times: p50}", "times: one of none, median, p90"),
    ("{grid: 20}", "grid: a width in px"),
    ("{value_stream: {lanes: 2}}", "value_stream: true, or a map of steps"),
    ("{value_stream: {steps: [{states: [a]}]}}", "value_stream.steps: a list"),
])
def test_a_diagram_s_draw_options_are_checked(tmp_path, draw, says):
    got = board(tmp_path, "    panels:\n      - {panel: diagram, query: {model: \"$system | as process\"}, "
                          f"draw: {draw}}}\n")
    assert (got == []) if says is None else (len(got) == 1 and says in got[0]), got


def test_a_click_on_a_state_may_set_a_variable_and_the_editor_is_offered_the_options(tmp_path):
    got = board(tmp_path, "    variables:\n      state: {values: none, default: none}\n    panels:\n"
                          "      - {panel: diagram, query: {model: \"$system | as process\"}, draw: {counts: true},\n"
                          "         on: {click: {set: state, from: state}, hover: detail}}\n")
    assert got == []
    kinds = dashboard_api.kinds()
    assert {"node", "value_stream", "hide_unreached", "counts", "times", "grid"} <= set(kinds["diagram"]["draw"])
    assert "on" in kinds["diagram"]["shared"] and "source" not in kinds["diagram"]["draw"]   # (not built: see C11)
