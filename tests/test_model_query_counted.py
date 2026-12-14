"""What in the model counts a materialization, each with why it is there: the model query's expand step `counted` after a
materialization (round 6 of deleting old panel kinds: `materialization-model` is a table of it)."""

from __future__ import annotations

import time

from ergostat.modelquery.answer import answer
from ergostat.web.server import Live

from .test_series import spec_project


def ask(p, text):
    now = time.time()
    return answer(Live(p), p, text, {}, now - 3600, now, 60, time.monotonic() + 10, False)


def rows(got):
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r)) for r in got["rows"]]


def test_a_materialization_s_counted_parts_blocks_goals_loops_and_uncounted_states_each_say_why(tmp_path):
    p = spec_project(tmp_path)
    got = ask(p, "all | materialization pr | counted | as table")
    assert [c["name"] for c in got["columns"]] == ["id", "kind", "name", "why", "system", "state", "link",
                                                     "stuck at"]
    by = {(r["kind"], r["name"]): r for r in rows(got)}
    stock = by[("stock", "in-review")]
    assert stock["why"] == "counts its items in review" and stock["link"] == "/diagrams?around=stock/in-review"
    assert by[("flow", "merging")]["why"] == "counts its items entering merged"
    goal = by[("goal", "few-in-review")]
    assert goal["why"].startswith("keeps in-review ") and "on stock in-review" in goal["why"]
    assert goal["link"] == "/goals/few-in-review" and goal["state"]
    assert {r["name"] for r in rows(got) if r["kind"] == "state"} == {"open", "closed"}   # nothing counts these
    assert all(r["why"] for r in rows(got)) and got["readings"]["why"] == "literal"


def test_counted_follows_a_materialization_not_rows(tmp_path):
    import pytest

    from ergostat.modelquery.parse import QueryError
    p = spec_project(tmp_path)
    with pytest.raises(QueryError, match="not a materialization"):
        ask(p, "all | materialization nothing | counted | as table")
    with pytest.raises(QueryError, match="follows a materialization"):
        ask(p, "all | materialization pr | states | counted | as table")


def test_a_materializations_rate_out_and_whether_it_is_quiet_are_readings(tmp_path):
    """The Overview's row a materialization (round 6: the materializations kind deleted): its items finished an hour over the
    window, and whether it took no event in it (quiet: named in a line, not given a row)."""
    p = spec_project(tmp_path)
    now = time.time()
    for n in range(3):
        p.events.add("pr.opened", item=f"pr/{n}", at=now - 1800 + n)
    p.events.add("pr.merged", item="pr/0", at=now - 900)
    got = rows(ask(p, "all | where kind = materialization and name = pr | show finished an hour, quiet | as table"))[0]
    assert got["quiet"] is False and abs(got["finished an hour"] - 1.0) < 0.01      # one merged (finished) in the hour
    quiet = ask(p, "all | where kind = materialization and name = pr | show quiet | where not quiet | as table")
    assert len(quiet["rows"]) == 1
    (tmp_path / "empty").mkdir()
    p2 = spec_project(tmp_path / "empty")
    assert rows(ask(p2, "all | where kind = materialization and name = pr | show quiet | as table"))[0]["quiet"] is True
