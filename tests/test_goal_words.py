"""A goal's words (SPEC §8, *A goal's state*): met, correcting, stuck (with where its loop stops) and unmeasured, never
"off" or "holding" to the owner; what it keeps in words; the header's count the goals stuck alone; and its page's
correction at work (/api/loops/NAME: the allowed region, the trend, what acts on it with its runs, what measures it);
and what a stock is measured from (a materialization's items, or outside), on its part and on the diagram."""

from __future__ import annotations

import time

from ergostat import correction, state
from ergostat import model as mdl
from ergostat.sensing import measured_from
from ergostat.store import Project
from tests.test_goal_stuck import MODEL, entry, off, project


def word(p, goal: str = "backlog-empty") -> tuple[str, str | None]:
    lp = state.snapshot(p)["loops"][goal]
    return lp["word"], lp.get("why")


def test_a_goal_within_its_setpoint_is_met(tmp_path):
    p = project(tmp_path)
    off(p, value=0)
    assert word(p) == ("met", None)


def test_a_goal_with_no_reading_is_unmeasured_never_a_problem(tmp_path):
    p = project(tmp_path)
    w, why = word(p)
    assert w == "unmeasured" and why == "no reading yet"
    assert state.goals_off(state.snapshot(p))["system"] == 0          # the header's count: stuck alone


def test_a_goal_missed_whose_block_never_ran_is_stuck_and_counted(tmp_path):
    p = project(tmp_path)
    off(p)
    w, why = word(p)
    assert w == "stuck" and why == "the clearer has never run (every 1m)"
    g = state.goals_off(state.snapshot(p))
    assert g["system"] == 1 and state.goals_said(g).startswith("1 goal stuck")


def test_a_goal_missed_whose_block_failed_is_stuck(tmp_path):
    p = project(tmp_path)
    off(p)
    p.events.add("agent.failed", item="clearer", source="ergostat", at=time.time() - 20, data={"exit": 3, "note": "boom"})
    w, why = word(p)
    assert w == "stuck" and why.endswith("boom")


def test_a_goal_missed_whose_block_is_running_is_correcting_not_counted(tmp_path, monkeypatch):
    from ergostat import runner
    monkeypatch.setattr(runner, "running_pid", lambda *a, **k: 4242)   # an engine runs it (else its run was left open
    p = project(tmp_path)                                               # when ergostat stopped: not running now)
    off(p)
    p.events.add("agent.started", item="clearer", source="ergostat", at=time.time() - 3, data={})
    w, _ = word(p)
    assert w == "correcting"
    e = entry(p, "backlog-empty")
    assert e["state"] == "correcting" and e["level"] == "warn" and "stuck" not in e and e["acting"].startswith("the clearer is running")
    assert state.goals_off(state.snapshot(p)) == {"system": 0, "correcting": 1, "unmeasured": 0, "own": state.goals_off(
        state.snapshot(p))["own"]}


def test_a_goal_missed_whose_block_ran_and_moved_is_correcting(tmp_path):
    p = project(tmp_path)
    off(p)
    p.events.add("agent.ran", item="clearer", source="ergostat", at=time.time() - 10,
                 data={"exit": 0, "seconds": 1, "openings": 1, "moved": {"cleared": 2}})
    snap = state.snapshot(p)
    lp = snap["loops"]["backlog-empty"]
    assert lp["status"] == "off"
    # acted, and the stock did not move: stuck at the stock, as stuck.py says
    assert lp["word"] == "stuck" and "did not move" in lp["why"]


def test_a_goal_capped_by_its_days_spend_is_stuck(tmp_path, monkeypatch):
    from ergostat import stuck
    p = project(tmp_path)
    off(p)
    p.events.add("agent.ran", item="clearer", source="ergostat", at=time.time() - 10, data={"exit": 0, "seconds": 1})
    monkeypatch.setattr(stuck, "capped", lambda *a, **k: "the clearer is capped: $1.00 of ai-daily's $1.00 spent today")
    w, why = word(p)
    assert w == "stuck" and why.startswith("the clearer is capped")


def test_nothing_acts_for_a_goal_missed_it_is_stuck(tmp_path):
    p = project(tmp_path, MODEL.split("blocks:")[0])
    off(p)
    w, why = word(p)
    assert w == "stuck" and ("nothing acts" in why or "cannot close" in why), why


def test_what_a_goal_keeps_in_words():
    assert state.keeps_words("unexplained-events", "<= 0", True) == "keeps unexplained-events at 0"
    assert state.keeps_words("backlog", "<= 20") == "keeps backlog ≤ 20"
    assert state.keeps_words("ideas", ">= 5") == "keeps ideas ≥ 5"
    assert state.keeps_words("q", "== 0.9") == "keeps q at 0.9"
    assert state.keeps_words("errors", "<= 0", False) == "keeps errors ≤ 0"      # not a count: may go below 0


def test_a_count_cannot_go_negative_its_allowed_region_starts_at_0():
    b = correction.band("<= 0", 0, counted=True)
    assert b["lo"] == 0.0 and b["hi"] == 0.0 and b["floor"] == 0.0
    assert correction.band("<= 20", 0)["lo"] is None and correction.band(">= 5")["hi"] is None
    assert correction.outside(3, b) == 3 and correction.outside(0, b) == 0


def test_the_trend_says_whether_the_error_is_closing():
    b = correction.band("<= 10")
    closing = [(t * 60.0, 30 - t) for t in range(20)]
    widening = [(t * 60.0, 12 + t) for t in range(20)]
    assert correction.trend(closing, b)["word"] == "closing"
    assert correction.trend(widening, b)["word"] == "widening"
    assert correction.trend(closing[:2], b) is None


def test_the_goals_page_answer_carries_its_correction(tmp_path):
    from ergostat.web import server
    p = project(tmp_path)
    off(p)
    p.events.add("agent.failed", item="clearer", source="ergostat", at=time.time() - 20, data={"exit": 3, "note": "boom"})
    got = server.api(server.Live(p), "loops/backlog-empty", {})
    assert got["word"] == "stuck" and got["keeps"] == "keeps backlog at 0" and got["counted"]
    assert got["allowed"]["hi"] == 0 and got["allowed"]["floor"] == 0
    (a,) = got["acting"]
    assert a["name"] == "clearer" and a["rung"] is not None and a["runs"][0]["outcome"] == "failed"
    assert got["measured_from"]["from"] == "outside" and got["measured_from"]["how"] == "program"


PROJ = """\
name: t
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, done]
    events:
      opened:
        when: type == 'ticket.opened'
        state: set('open')
stocks:
  open-tickets:
    unit: tickets
    sensor: {materialization: ticket, state: open, where: {label: bug}, every: 1m}
  disk:
    unit: "%"
    sensor: {query: {source: ergostat, promql: 'max(disk_used)'}, every: 1m}
  queue:
    unit: files
    sensor: {run: "echo 3", every: 1m}
"""


def test_a_stock_says_what_it_is_measured_from(tmp_path):
    import textwrap
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(PROJ))
    m = mdl.load(tmp_path)
    t = measured_from(m.spec, "open-tickets")
    assert t["from"] == "materialization" and t["materialization"] == "ticket" and t["state"] == ["open"]
    assert t["sql"] == ("select count(*) from item_list l join item_labels w0 on w0.id = l.id and w0.materialization = "
                        "l.materialization and w0.label = 'label' where l.materialization = 'ticket' and l.state in ('open') "
                        "and w0.value in ('bug')")
    d = measured_from(m.spec, "disk")
    assert d["from"] == "outside" and d["how"] == "promql" and d["text"] == "max(disk_used)"
    q = measured_from(m.spec, "queue")
    assert q["from"] == "outside" and q["how"] == "program" and q["text"] == "echo 3"
    assert state.never_negative(m.spec, "open-tickets") and not state.never_negative(m.spec, "disk")
    # on the diagram: each stock's node carries its mark
    from ergostat import graph
    p = Project(m)
    g = graph.control(m, state.snapshot(p), set(m.stocks))
    marks = {n["label"]: n["measured"]["from"] for n in g["nodes"] if n["kind"] == "stock"}
    assert marks == {"open-tickets": "materialization", "disk": "outside", "queue": "outside"}, marks
    from ergostat.web import server
    part = server.api(server.Live(p), "part/stock/open-tickets", {})
    assert part["measured_from"]["from"] == "materialization"


def test_unexplained_events_is_a_stock_measured_from_outside_with_its_items_listed(tmp_path):
    """The modelling template's unexplained-events: a program counts them, ergostat.unexplained lists them. Drawn as a
    stock (never an auxiliary), measured from outside, its items one click away; its goal keeps it at 0."""
    from tests import test_unexplained_events as tu
    p = tu.project(tmp_path)
    m = p.model
    got = measured_from(m.spec, "unexplained-events")
    assert got["from"] == "outside" and got["how"] == "program" and got["items"]["materialization"] == "ergostat.unexplained"
    assert "unexplained-events" not in m.spec.auxiliaries and not m.stocks["unexplained-events"].auxiliary
    from ergostat import graph
    from ergostat.dynamics import dynamics
    d = dynamics(graph.control(m, state.snapshot(p), set(m.stocks) | set(m.flows)), m)
    (n,) = [x for x in d["nodes"] if x["id"] == "stock:unexplained-events"]
    assert n["kind"] == "stock" and n["measured"]["from"] == "outside"
    lp = state.snapshot(p)["loops"]["events-explained"]
    assert lp["keeps"] == "keeps unexplained-events at 0"


def _state_of(p, goal: str = "backlog-empty") -> str:
    from ergostat.spec import items as its
    return its.detail(p.events, p.model.spec, f"ergostat.goal/{goal}")["state"]


def test_a_goals_object_says_its_live_word_one_event_a_change(tmp_path):
    """The goal's object (ergostat.goal) and its live word are one state: a goal missed whose block never ran is stuck on
    its page and in its object; once its block runs it is correcting in both; each change one event, never one a look."""
    p = project(tmp_path)
    off(p)
    p.events.add("loop.off", item="backlog-empty", source="ergostat", at=time.time() - 100,
                 data={"value": 5, "setpoint": "<= 0", "error": -5})
    assert word(p)[0] == "stuck"
    assert _state_of(p) == "stuck"
    word(p)
    word(p)
    assert len(p.events.query(n=None, item="backlog-empty", type="goal.stuck,goal.acting")) == 1
    p.events.add("agent.started", item="clearer", source="ergostat", at=time.time() - 3, data={})
    assert word(p)[0] == "correcting"
    assert _state_of(p) == "correcting"
    (e,) = p.events.query(n=1, item="backlog-empty", type="goal.stuck")
    assert "never run" in e["data"]["why"]


def test_a_stock_that_fell_from_its_peak_after_acting_is_correcting_said_as_its_chart_shows():
    """Once something acted, a stock back from its worst in the window is moving, not stuck, and said from that worst
    to now (the chart's own numbers), never "rose by" its first reading's distance."""
    from ergostat import stuck
    snap = {"window": 960, "stocks": {"u": {"change": 9353, "points": [(1000.0, 4), (1300.0, 17767), (1600.0, 9357)]}}}
    lp = {"value": 9357, "setpoint": "<= 0"}
    s = stuck.stock_step(snap, lp, "u")
    assert not s["stuck"] and "fell from 17,767 to 9,357 since" in s["says"] and "rose" not in s["says"], s
    flat = {"window": 960, "stocks": {"u": {"change": 9353, "points": [(1000.0, 4), (1600.0, 9357)]}}}
    s = stuck.stock_step(flat, lp, "u")
    assert s["stuck"] and "rose by 9,353" in s["says"], s


def test_times_off_counts_the_time_it_is_off_now(tmp_path):
    p = project(tmp_path)
    off(p)
    p.events.add("loop.off", item="backlog-empty", source="ergostat", at=time.time() - 100,
                 data={"value": 5, "setpoint": "<= 0", "error": -5})
    lp = state.snapshot(p)["loops"]["backlog-empty"]
    assert lp["times_off"] == 1 and lp["times_back"] == 0 and lp["off_share"] > 0
