"""A materialization's states summed by their stages over time, and its finished in the window with the median time they
took: the model query's `states | show stage, items | as series` and a materialization's readings `finished` and `median
took` (round 6 of deleting old panel kinds: `states` and `materialization-now` are a Time chart of these)."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent
NOW = time.time()


def _chirp(d: Path, yaml_edit=None):
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    if yaml_edit:
        f = d / "ergostat.yaml"
        f.write_text(yaml_edit(f.read_text()))
    p = Project(mdl.load(d))
    # task/1 arrived and runs; task/2 waits; task/3 arrived, ran 10 s and stopped (its finished state) 400 s ago
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",)), (3, ("arrived", "started", "stopped"))):
        for j, s in enumerate(states):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=NOW - 600 + 60 * n + 10 * j)
    return p, Live(p)


@pytest.fixture(scope="module")
def chirp(tmp_path_factory):
    return _chirp(tmp_path_factory.mktemp("sg") / "chirp")


def ask(pl, text, values=None):
    p, live = pl
    return answer(live, p, text, values or {}, NOW - 3600, NOW, 60, time.monotonic() + 10, False)


def test_each_state_says_its_stage(chirp):
    got = ask(chirp, "chirp | materialization task | states | show stage | as table")
    assert {r[0]: r[-1] for r in got["rows"]} == {"pending": "waiting", "running": "working", "stopped": "done"}


def test_states_by_stage_over_time_are_summed_in_the_stages_order(chirp):
    got = ask(chirp, "chirp | materialization task | states | show stage, items | as series")
    assert [s["name"] for s in got["series"]] == ["waiting", "working", "done"]
    waiting, working, done = (s["values"] for s in got["series"])
    assert waiting[0] == working[0] == done[0] == 0                       # none an hour ago
    assert (waiting[-1], working[-1], done[-1]) == (1, 1, 1)               # one waiting, one running, one stopped now
    assert all(s["role"] == "level" for s in got["series"]) and got["unit"] == "items"


def test_a_state_none_was_in_is_not_drawn_and_none_at_all_says_why(chirp):
    got = ask(chirp, "chirp | materialization task | states | where state = stopped | show items | as series")
    assert [s["name"] for s in got["series"]] == ["stopped"]
    p, _live = chirp
    empty = ask(chirp, "chirp | materialization task | states | show items | as series")
    assert [s["name"] for s in empty["series"]] == ["pending", "running", "stopped"]
    # before any item arrived: nothing to draw, and it says so (never a flat zero, never a blank)
    p2 = answer(chirp[1], p, "chirp | materialization task | states | show items | as series", {}, NOW - 7200, NOW - 3600,
                60, time.monotonic() + 10, True)
    assert p2["series"] == [] and "none of task's items was in these states in the window" in p2["empty"]


def test_a_materialization_with_undeclared_states_says_so(tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    (d / "ergostat.yaml").write_text("name: m\nmaterializations:\n  instance:\n    query: key.startswith('i/')\n"
                                     "    fields:\n      state: {type: text}\n    events:\n      seen:\n"
                                     "        when: type == 'i.seen'\n        state: data.state\n")
    p = Project(mdl.load(d))
    p.events.add("i.seen", item="i/1", data={"state": "running"}, at=NOW - 60)
    got = ask((p, Live(p)), "all | materialization instance | states | show items | as series")
    assert got["series"] == [] and "states are not declared" in got["empty"]


def test_finished_in_the_window_and_the_median_they_took(chirp):
    got = ask(chirp, "all | where kind = materialization and name = task | show finished, median took | as table")
    row = dict(zip([c["name"] for c in got["columns"]], got["rows"][0], strict=True))
    assert row["finished"] == 1 and row["median took"] == pytest.approx(20.0)      # task/3: arrived, stopped 20 s on
    assert got["readings"]["finished"] == got["readings"]["median took"] == "compiled"
    p, live = chirp
    before = answer(live, p, "all | where kind = materialization and name = task | show finished, median took | as table", {}, NOW - 7200,
                    NOW - 3600, 60, time.monotonic() + 10, True)
    row = dict(zip([c["name"] for c in before["columns"]], before["rows"][0], strict=True))
    assert row["finished"] == 0 and row["median took"] is None


def test_a_materialization_says_its_process_maps_address(chirp):
    got = ask(chirp, "all | where kind = materialization and name = task | show process map | as table")
    assert got["rows"][0][-1] == "/diagrams?view=process&materializations=task"


def test_states_over_time_are_counted_by_step_in_sql_and_match_each_move(tmp_path):
    """Hundreds of moves over the window: a row a state and a step comes back (never a row a move, which a long window
    would cut at the source's rows), and each level is what the moves say at that time."""
    from ergostat.query.buckets import grid
    p, live = _chirp(tmp_path / "chirp")
    moves = {f"task/{n}": [(NOW - 600 + 60 * n + 10 * j, s) for j, s in enumerate(states)]
             for n, states in ((1, ("pending", "running")), (2, ("pending",)), (3, ("pending", "running", "stopped")))}
    for n in range(10, 400):
        t0 = NOW - 3500 + 8 * n
        ms = [(t0, "arrived", "pending"), (t0 + 5 + n % 37, "started", "running")]
        if n % 3:
            ms.append((t0 + 60 + n % 211, "stopped", "stopped"))
        for at, kind, _s in ms:
            p.events.add(f"task.{kind}", item=f"task/{n}", at=at)
        moves[f"task/{n}"] = [(at, s) for at, _k, s in ms]
    got = ask((p, live), "chirp | materialization task | states | show items | as series")
    [sql] = [c for c in got["compiled"] if c["source"] == "sql" and "union all" in c["text"]]
    assert "group by 1, 2" in sql["text"]

    def level(state, t):
        k = 0
        for ms in moves.values():
            now = None
            for at, s in sorted(ms):
                if at <= t:
                    now = s
            k += now == state
        return float(k)
    times = grid(NOW - 3600, NOW, 60).times[:-1] + [NOW]       # (the last point: the window's end, now)
    by = {s["name"]: s["values"] for s in got["series"]}
    for state in ("pending", "running", "stopped"):
        assert by[state] == [level(state, t) for t in times], state


def test_the_last_point_is_now_as_the_materializations_own_count_is(tmp_path):
    """usersim3 (sre): the Now chart said working 32 beside the header's 28 not finished, its last point a step old."""
    from ergostat.query.buckets import grid
    p, live = _chirp(tmp_path / "chirp")
    last = grid(NOW - 3600, NOW, 60).times[-1]
    p.events.add("task.arrived", item="task/9", at=(last + NOW) / 2)   # in the last bucket, never past the window's end
    got = ask((p, live), "chirp | materialization task | states | show stage, items | as series")
    waiting = next(s["values"] for s in got["series"] if s["name"] == "waiting")
    row = ask((p, live), "all | where kind = materialization and name = task | show not finished | as table")["rows"][0]
    assert waiting[-1] == 2 and row[-1] == 3                                    # task/2 and task/9 wait; task/1 runs


def test_a_materialization_says_its_finished_states_and_none_when_it_has_none(chirp, tmp_path):
    got = ask(chirp, "all | where kind = materialization and name = task | show finished states | as table")
    assert got["rows"][0][-1] == "stopped"
    d = tmp_path / "m"
    d.mkdir()
    (d / "ergostat.yaml").write_text("name: m\nmaterializations:\n  box:\n    query: key.startswith('b/')\n"
                                     "    fields:\n      state: {values: [a, b]}\n    events:\n      moved:\n"
                                     "        when: true\n        state: data.state\n")
    p = Project(mdl.load(d))
    for at, st in ((NOW - 60, "b"), (NOW - 50, "a")):       # (b left: no state is finished, none declared)
        p.events.add("b.moved", item="b/1", data={"state": st}, at=at)
    got = ask((p, Live(p)), "all | where kind = materialization and name = box | show finished states, finished, system | as table")
    assert got["rows"][0][-3:] == [None, 0, ""]          # (in no system: none said, never "other")
