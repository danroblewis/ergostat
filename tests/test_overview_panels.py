"""A system's Overview, its own panels (SPEC §4f, *A system's Overview*): the runs panel's answer (GET /api/runs:
started per bucket by outcome, each block's durations and cost, bounded by the item index's runs), the chart split
into stocks and flows (`parts:`), the compact diagram (`compact:`), each projection card's moves, and a goal with no
reading yet is not on the attention list (not measurable yet is not a problem)."""

import time

import pytest

from ergostat import model as mdl
from ergostat import state as st
from ergostat.spec import itemstats
from ergostat.spec.dashboards import KINDS
from ergostat.store import Project
from ergostat.web import dashboard_api, server
from tests.test_dashboards import errors, write

MODEL = """\
systems:
  desk:
    description: the desk
projections:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, done]
    events:
      opened:
        when: type == 'ticket.opened'
        state: set('open')
      done:
        when: type == 'ticket.done'
        state: set('done')
"""


@pytest.fixture
def runs(tmp_path):
    p = Project(mdl.load(write(tmp_path, MODEL)))
    now = time.time()
    for i in range(12):
        block = "fixer" if i % 3 else "improver"
        start = p.events.add("agent.started", item=block, at=now - 3000 + 200 * i, data={"trigger": "schedule"})
        if i == 11:
            continue                                   # still running
        kind = "agent.failed" if i == 4 else "agent.ran"
        p.events.add(kind, item=block, causedby=start["id"], at=now - 3000 + 200 * i + 10 + i,
                     data={"seconds": 10.0 + i, **({"note": "exit 1"} if i == 4 else {}),
                           **({"ai": {"cost_usd": 0.25}} if block == "improver" else {})})
    for n in range(3):
        p.events.add("ticket.opened", item=f"ticket/{n}", at=now - 500 + n)
    p.events.add("ticket.done", item="ticket/0", at=now - 100)
    return p, now


def test_runs_counts_each_blocks_runs_by_outcome_with_durations_and_cost(runs):
    p, now = runs
    got = itemstats.runs(p, p.model.spec, now - 3600, now, 12)
    assert got["objects"] == 12 and got["sampled"] == 12
    by = {b["block"]: b for b in got["blocks"]}
    assert by["fixer"]["runs"] == 8 and by["improver"]["runs"] == 4
    assert by["fixer"]["outcomes"] == {"ran": 6, "failed": 1, "running": 1}
    assert by["improver"]["cost_usd"] == pytest.approx(1.0) and by["fixer"]["cost_usd"] is None
    s = by["fixer"]["seconds"]
    assert s["max"] == 20.0 and s["p50"] <= s["p90"] <= s["max"]
    assert sum(r[2] for r in s["histogram"]) == 7                       # a duration for each run that ended
    assert len(got["times"]) == len(next(iter(got["outcomes"].values())))
    assert sum(sum(v) for v in got["outcomes"].values()) == 12          # each started in the window, once
    assert list(got["outcomes"])[0] == "ran"                            # the outcomes in their fixed order


def test_the_runs_endpoint_and_its_panel_kind(runs):
    p, _ = runs
    got = server._answer(server.Live(p), "runs", {"points": ["12"]}, p)
    assert got["projection"] == "ergostat.run" and {b["block"] for b in got["blocks"]} == {"fixer", "improver"}
    assert "runs" not in dashboard_api.PATHS and "glance" not in dashboard_api.PATHS     # (round 6: a table and a time chart)
    assert {"parts"} <= KINDS["chart"] and {"compact"} <= KINDS["diagram"] and "glance" not in KINDS


def test_each_projection_card_carries_its_moves(runs):
    p, _ = runs
    got = server._answer(server.Live(p), "items-overview", {}, p)
    k = next(x for x in got["projections"] if x["name"] == "ticket")
    assert {(m["from"], m["to"]): m["n"] for m in k["moves"]} == {(None, "open"): 3, ("open", "done"): 1}


@pytest.mark.parametrize("panel, bad", [("{panel: chart, parts: stocks, system: desk}", False), ("{panel: chart, parts: levels, system: desk}", True),
                                        ("{panel: diagram, query: {model: 'desk | as dynamics'}, compact: true}", False),
                                        ("{panel: diagram, query: {model: 'desk | as dynamics'}, compact: yes please}", True),
                                        ("{panel: diagram, address: /diagrams, compact: true}", True),
                                        ("{panel: runs, n: 5}", True), ("{panel: glance, system: desk}", True)])
def test_parts_compact_runs_and_glance_are_checked(tmp_path, panel, bad):
    got = errors(tmp_path, MODEL + f"""
dashboards:
  board:
    title: Board
    panels:
      - {panel}
""")
    assert bool(got) == bad, got


def test_a_goal_with_no_reading_yet_is_not_on_the_attention_list():
    import inspect
    src = inspect.getsource(st.attention)
    assert "cannot tell whether it holds" not in src
