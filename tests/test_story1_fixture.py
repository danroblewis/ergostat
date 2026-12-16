"""The "Story 1 at 15 minutes" fixture (tests/fixtures/story1): the record the design reviews and browser tests use."""

import importlib.util
import re
import time
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    now = time.time()
    return story1.build(tmp_path_factory.mktemp("story1") / "chirp", now), now


def test_since_start_is_anchored_to_the_record_so_a_stopped_instance_holds_still(seeded, monkeypatch):
    """"Since start" measured back from now slid with the clock: the engineer's Process map counted 44, 41, 42 on three
    reloads of a stopped instance, and covered 44 of the record's 955 tasks. since=start is from the record's first
    moment (its earliest event, by its own time) wherever now is: the same counts a minute later, every task, and a
    query's window begins there."""
    import base64
    import json

    from ergostat.web import server
    from ergostat.web.server import Live, api
    p, now = seeded
    live = Live(p)
    real = time.time

    def counts(t):
        monkeypatch.setattr(time, "time", lambda: t)
        g = api(live, "graph", {"view": ["process"], "since": ["start"], "system": ["chirp"]})
        monkeypatch.setattr(time, "time", real)
        return {n["label"]: n.get("count") for n in g["nodes"] if n.get("kind") == "activity"}
    a, b = counts(now + 30), counts(now + 95)
    assert a == b and a["provisioning"] == 955          # the whole record: every task, by its events' own time
    from ergostat.spec.itemindex import record_start
    first = record_start(p)
    assert first < p.events.first_time() - 5 * 3600    # (the backfill's own times, hours before it was recorded)
    assert server.from_start(p, str(now + 60)) == f"{now + 60 - first + 1:.3f}s"
    q = base64.urlsafe_b64encode(json.dumps({"since": "start", "queries": [
        {"id": "a", "source": "model", "text": "chirp | where kind = stock | as series"}]}).encode()).decode()
    got = api(live, "query", {"q": [q]})
    assert got["since"] == pytest.approx(first - 1)


def test_a_stock_s_significant_residual_is_drawn_as_an_inferred_flow_to_a_cloud(seeded):
    """Invariants 7 and 11, as the owner decided (2026-11-30): what a stock's known flows leave unexplained is drawn,
    a flow of its own to a cloud (from one, when it rose more than they say), with its rate, marked inferred; a stock
    whose flows explain it draws none."""
    from ergostat import graph, state
    from ergostat.dynamics import dynamics
    p, _ = seeded
    m = p.model
    snap = state.snapshot(p)
    assert not [n for n in dynamics(graph.control(m, snap, graph.select(m)), m)["nodes"] if n.get("residual")]
    snap["residuals"]["tasks-pending"] = {"unexplained": -46.0, "explained": 46.0, "change": 0.0, "significant": True,
                                         "hours": 6.0}
    g = dynamics(graph.control(m, snap, graph.select(m)), m)
    [f] = [n for n in g["nodes"] if n["id"] == "residual:tasks-pending"]
    assert f["inferred"] and f["kind"] == "disturbance" and f["rate"] == pytest.approx(46 / 6) and "tasks" in f["rateText"]
    pipes = {(e["source"], e["target"]) for e in g["edges"] if e.get("residual") == "tasks-pending"}
    assert pipes == {("stock:tasks-pending", "residual:tasks-pending"), ("residual:tasks-pending", "cloud:residual:tasks-pending")}


def test_the_record_is_the_story(seeded):
    p, now = seeded
    events = p.events.query(n=None)
    assert len(events) > 15000
    ids = set(p.events.item_ids())
    assert any(i.startswith("ergostat.unexplained/") for i in ids)
    assert len([i for i in ids if i.startswith("ergostat.model-change/")]) == 4
    sessions = [i for i in ids if i.startswith("session/")]
    assert len(sessions) == 3                       # (the drafter's two, and the owner's own on a task: Story 4)
    for s in sessions:
        assert any(e["type"].startswith("claude.") for e in p.events.query(n=None, item=s))
    assert p.measurements.range("sensor/unexplained-events.main", now - 3600)


def test_the_record_began_fifteen_minutes_ago(seeded):
    p, now = seeded
    first = min(e["time"] for e in p.events.query(n=None))
    assert now - 16 * 60 <= first <= now - 14 * 60


def test_unexplained_arrived_is_read_by_source_from_the_tally(seeded):
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p, now = seeded
    got = answer(Live(p), p, "(all; ergostat) | around stock.unexplained-events within 0 along flow | as dynamics", {}, now - 900, now,
                 60, time.monotonic() + 30)
    [n] = [n for n in got["nodes"] if n.get("id") == "flow:unexplained-arrived"]
    by = {x["value"]: x["rate"] for x in n["by"]["source"]}
    assert set(by) == {"ec2-feed", "ebs-feed", "rds-feed"} and all(r > 0 for r in by.values())   # (ecs-feed's: explained)
    assert list(by) == sorted(by, key=lambda s: -by[s])                                          # the most first


def test_a_stay_never_ends_before_it_began_so_little_s_l_is_never_negative(seeded):
    """An item's moves recorded out of their own times' order (its first event read after a later one: the fixture's
    ergostat.unexplained items, raised when the record is read and sent back at an earlier time) leave a stay of 0,
    never a negative one; v3's Little's law per step then says L, the mean number in a state, at 0 or more."""
    import json

    from ergostat.datasources import sql
    p, now = seeded
    w = {"since": now - 900, "until": time.time(), "step": 60}
    _, spans = sql.rows(p, p.model.spec, "select entered, \"left\" from item_spans where materialization = "
                        "'ergostat.unexplained'", w, 10)
    assert spans and all(left is None or left >= entered for entered, left in spans)
    # (design v3's Little's law panel, removed with the design on 2026-12-05: its model query kept here)
    little = {"query": {"model": "$slice | states | where step and not finished | show step, items now, wip, arrivals, "
                                 "stay, median stay, p90 stay | as table"}}
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    a = answer(Live(p), p, little["query"]["model"],
               {"goal": "events-explained", "slice": "(all; ergostat) | goal events-explained"}, w["since"], w["until"], 60,
               time.monotonic() + 30)
    got = [dict(zip([c["name"] for c in a["columns"]], r, strict=True)) for r in a["rows"]]
    assert got and all(r["wip"] >= 0 for r in got), got
    assert any(r["step"] == "before Draft" for r in got)          # (the step the model names: modelling's process)


def test_a_materialization_being_drafted_is_named_by_the_materialization_its_change_drafts(seeded):
    """The pending frames (v1 and v3's Diagrams): instance and volume, as their model changes draft them, each with its
    source on a line of its own; rds-feed's, not drafted yet, by its source; never an item's hash."""
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p, now = seeded
    got = answer(Live(p), p, "all | drop where internal | as dynamics", {}, now - 900, now, 60, time.monotonic() + 30)
    by = {x["materialization"]: x for x in got["pending"]}
    assert {"instance", "volume", "source: rds-feed"} <= set(by), list(by)
    assert by["instance"]["source"] == "source: ec2-feed" and by["volume"]["source"] == "source: ebs-feed"
    assert "source" not in by["source: rds-feed"]
    assert not any("ergostat.unexplained/" in k for k in by)


def test_a_change_s_path_comes_in_by_the_flow_whose_where_it_holds(seeded):
    """A model change made by the drafter came into pending-changes by changes-made-by-drafter (its sensor's where:
    made_by: drafter), never by changes-made (the improver's), the first flow entering made."""
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p, now = seeded
    got = answer(Live(p), p, "(all; ergostat) | item $item | as dynamics", {"item": "ergostat.model-change/7f3a9c"}, now - 900, now,
                 60, time.monotonic() + 30)
    flows = {n["id"] for n in got["nodes"] if n.get("kind") == "valve"}
    assert "flow:changes-made-by-drafter" in flows and "flow:changes-made" not in flows, flows
    assert all(e.get("polarity") in ("+", "-") for e in got["edges"] if e["kind"] == "connector" and not e.get("cut"))


V1_CHAIN = ("modelling | keep stock.unexplained-events, stock.pending-changes, stock.changes-testing, stock.passed-changes, "
            "stock.accepted-changes, flow.unexplained-arrived, flow.events-taken, flow.changes-made-by-drafter, "
            "flow.changes-made-by-fixer, flow.tests-started, flow.changes-failed, flow.changes-passed, "
            "flow.changes-sent-back, flow.changes-accepted, goal.events-explained | as dynamics")


def test_the_events_explained_chain_draws_only_what_it_means(seeded):
    """v1's Overview: the chain alone, a stock's other flows one stub a side, no information stub, every sign known, the
    judge moving each stock's own flows (not every flow from every stock), and the rework loop R1 declared."""
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p, now = seeded
    got = answer(Live(p), p, V1_CHAIN, {}, now - 900, now, 60, time.monotonic() + 30)
    stubs = {n["id"]: n for n in got["nodes"] if n.get("role") == "stub"}
    assert set(stubs) == {"stub:cut:stock:pending-changes:in", "stub:cut:flow.changes-superseded"}
    assert stubs["stub:cut:stock:pending-changes:in"]["label"] == "4 more inflows"     # (the owner's own among them)
    assert set(stubs["stub:cut:stock:pending-changes:in"]["names"]) == {"changes-made", "changes-made-by-modeller",
                                                                         "changes-made-by-redesigner", "changes-made-by-owner"}
    conns = {(e["source"], e["target"]): e for e in got["edges"] if e["kind"] == "connector" and not e.get("cut")}
    assert all(e["polarity"] in ("+", "-") for e in conns.values())
    assert ("stock:pending-changes", "flow:changes-accepted") not in conns        # (the judge starts what waits)
    assert ("stock:pending-changes", "flow:tests-started") in conns
    assert conns[("flow:changes-sent-back", "flow:changes-made-by-drafter")]["polarity"] == "+"
    tags = {c["name"]: (c["label"], c["minor"]) for c in got["causalLoops"]}
    assert tags["rework"] == ("R1", False)


def test_the_fixers_chain_its_two_goals_met_and_one_decision_waiting(seeded):
    """The chain of task as the fixer drafts it (eight stocks, in system tasks within chirp, each read), its two goals
    met, and the one decision waiting in the Inbox: the fixer's third goal, to accept or dismiss."""
    from ergostat.spec import items as its
    from ergostat.spec.ir import INBOX
    from ergostat.web.server import Live
    p, now = seeded
    spec = p.model.spec
    states = ("provisioning", "pending", "activating", "running", "deactivating", "stopping", "deprovisioning", "stopped")
    assert {s for s in spec.stocks if s.startswith("tasks-")} == {f"tasks-{s}" for s in states}
    assert spec.within.get("tasks") == "chirp"
    for s in states:
        assert p.measurements.range(f"sensor/tasks-{s}.main", now - 900)
    loops = Live(p).snapshot(p, 900, None)["loops"]
    assert loops["tasks-provisioning-held"]["word"] == loops["tasks-running-on-time"]["word"] == "met"
    _, _, waiting = its.in_states(p.events, spec, INBOX, ["waiting"], items=True)
    [d] = waiting
    assert d.fields["title"].startswith("Goal tasks-pending-held") and d.fields["verbs"] == ["approve", "deny"]


def test_the_chain_has_every_move_of_the_record_so_each_stock_balances(seeded):
    """Every move the record shows is a flow of the chain, the rare one too (tasks failing in pending go straight to
    deprovisioning): the engineer found tasks-pending's outflow short of its inflow at a level of 0, and a residual on
    the Goals page the diagram did not draw. Now no task stock has a residual its flows leave unexplained."""
    from ergostat.numbers import chaindraft as cd
    from ergostat.web.server import Live
    p, now = seeded
    spec = p.model.spec
    rec = cd.record_of(p, spec, "task")
    drawn = {(spec.flows[f].source, spec.flows[f].target) for f in spec.flows if f.startswith("tasks-")}
    for (a, b), n in rec["raw"].items():
        if n:
            assert (f"tasks-{a}" if a else None, f"tasks-{b}") in drawn, (a, b, n)
    residuals = Live(p).snapshot(p, 900, None)["residuals"]
    assert not [s for s, r in residuals.items() if s.startswith("tasks-") and r["significant"]]


def test_each_goal_s_excess_is_actual_minus_desired_signed_and_read_though_nothing_acts(seeded):
    """Sterman's goal gap for a ceiling: excess = actual − desired, the actual into it +, the desired −, for a goal on
    a stock and one on an auxiliary alike; its value known from the reading though no valve acts on it (the engineer
    found "–" on both, a reading and a setpoint drawn beside it)."""
    from ergostat.web.server import Live, api
    p, _ = seeded
    g = api(Live(p), "graph", {"view": ["dynamics"]})
    sign = {(e["source"], e["target"]): e.get("polarity") for e in g["edges"]}
    nodes = {n["id"]: n for n in g["nodes"]}
    for goal, of in (("tasks-provisioning-held", "tasks-provisioning"), ("tasks-running-on-time", "oldest-task-running")):
        assert sign[(f"stock:{of}", f"gap:{goal}")] == "+" and sign[(f"desired:{goal}", f"gap:{goal}")] == "-"
        assert nodes[f"gap:{goal}"]["label"] == f"excess {of}" and nodes[f"gap:{goal}"]["valueText"] == "0"   # (met)


def test_the_blocks_say_what_they_know_every_stock_an_integrator_a_module_its_drawn_outputs_by_inputs(seeded):
    """The engineer's Blocks findings: P_pending-changes "not identified" beside P_changes-testing = 1/s (every stock
    is an integrator, its flows that follow other signals through G); the modelling module "0×3" though drawn with
    three references in and three outputs out; its description ending "allows.."; a MIMO block whose panel promised a
    matrix it did not show (its structure and inputs now sent with it)."""
    from ergostat.web.server import Live, api
    p, _ = seeded
    live = Live(p)
    top = {n["id"]: n for n in api(live, "graph", {"view": ["blocks"]})["nodes"]}
    mod = top["sys:modelling"]
    assert mod["fn"]["expr"] == "3×3" and ".." not in mod["says"]
    inner = api(live, "graph", {"view": ["blocks"], "system": ["modelling"]})["nodes"]
    stocks = [n for n in inner if n["id"].startswith("proc:stock.")]
    assert stocks and all(n["fn"]["expr"] == "1/s" for n in stocks)
    ptasks = next(n for n in top.values() if n.get("mimo"))
    assert ptasks["pattern_in"] == ["flow.tasks-arrived"] and set(ptasks["pattern"]) == {"stock.tasks-provisioning", "auxiliary.oldest-task-running"}
    assert "integrator (1/s)" in ptasks["says"]


def test_the_decision_says_what_the_owner_needs_before_accepting(seeded):
    """The Inbox's one decision (the fixer's goal tasks-pending-held), as the owner found it short: the fit said
    "whole model – → –" (now why there is none), the "max 4" behind its setpoint on no chart (now where it comes
    from, and a link to the items it counts), and that nothing would act on the goal said only after Accept (now on
    the card)."""
    from ergostat.inbox.entries import entries
    p, _ = seeded
    [e] = [x for x in entries(p) if x["kind"] == "change" and "tasks-pending-held" in x["title"]]
    assert "–" not in e["evidence"]["fit"]["said"] and "not measured" in e["evidence"]["fit"]["said"]
    assert e["warn"].startswith("nothing would act on it") and "tasks-pending" in e["warn"]
    assert {"link": "/task?state=pending"}.items() <= e["links"][0].items()
    assert "by their moves over the last" in e["why"] and "max" in e["why"]
    # round 3: the link opened the items in pending now ("Nothing to show"), not the record the max was read from;
    # the card carries that record (the level over the span it read) to draw, with what was found in it
    lv = e["evidence"]["level"]
    assert lv["part"] == "stock.tasks-pending" and lv["state"] == "pending" and lv["hold"] == 4
    assert lv["max"] == max(v for _, v in lv["points"]) == 4 and lv["over_h"] > 6
    assert lv["points"][-1][1] == lv["now"] and lv["points"][-1][0] - lv["points"][0][0] == pytest.approx(lv["over_h"] * 3600, rel=0.01)
    assert e["links"][0]["label"].startswith("The task items in pending now")


def test_a_suggested_level_s_points_keep_its_max_and_end_at_its_moment():
    from ergostat.numbers.chaindraft import level_points
    pairs = [(10.0, 1), (5.0, 7), (20.0, 2)] * 200                   # 600 spans, 7000 s
    pts = level_points(pairs, 10_000.0, most=50)
    assert len(pts) <= 52 and max(v for _, v in pts) == 7
    assert pts[0][0] == 10_000.0 - 7000 and pts[-1] == [10_000.0, 2]
    assert level_points([(30.0, 3)], 100.0) == [[70.0, 3], [100.0, 3]]


def test_the_fixer_s_page_says_its_program_and_the_run_that_raised_the_change(seeded):
    """The morning's owner on the fixer's page: the runner's docstring ("as ``${lib} PROGRAM ...``") in place of what
    the fixer runs, and "0 runs" beside the change it raised. Now its program's own words (modelling rules), and its
    run in the record, the change caused by it."""
    from ergostat.web import agent_spec
    p, _ = seeded
    own = agent_spec.spec(p, {"at": time.time(), "window": 900}, "fixer")["own"]
    assert "${lib}" not in own["doc"] and "``" not in own["doc"] and own["doc"].startswith("the rule tier")
    assert own["module"] == "ergostat.library.run modelling rules"
    [run] = p.events.query(n=1, item="fixer", type="agent.ran")
    [made] = p.events.query(n=1, item="ergostat.model-change/c9d2e1", type="ergostat.model-change.made")
    assert made["causedby"] == run["causedby"] == made["data"]["run"]


def test_every_reading_is_what_its_sensor_reads_of_the_record(seeded):
    """The fixture's readings agree with its record (round 6's testers found them made up): a stock's last reading is
    its materialization's count, a flow's rate the moves of its last hour by the events' own time, the unexplained events
    the tally's, so no two panels say two numbers for one quantity."""
    from ergostat.numbers import unexplained as ux
    from ergostat.spec import items as its
    p, now = seeded
    spec = p.model.spec
    last = lambda name: p.measurements.range(f"sensor/{name}.main", now - 900, now)[-1][1]     # noqa: E731
    for s in ("running", "stopped"):
        assert last(f"tasks-{s}") == its.in_states(p.events, spec, "task", [s], until=now)[0]
    flow = spec.flows["tasks-deprovisioning-to-stopped"].sensors["main"]
    assert last("tasks-deprovisioning-to-stopped") == pytest.approx(its.measure(p.events, spec, flow, now=now)[0], abs=8)
    assert 60 < last("tasks-deprovisioning-to-stopped") < 400              # tasks an hour, at --speed 60: not 2, not 3,000
    assert last("unexplained-events") == ux.total(ux.groups(p))
    stays = its.in_states(p.events, spec, "task", ["running"], until=now, items=True)[2]
    assert last("oldest-task-running") == pytest.approx(max(now - i.entered for i in stays) / 3600, abs=0.01)


def test_one_cost_for_the_drafter_s_session_its_run_and_the_day(seeded):
    """The finished session's cost is its transcript's turns' (their tokens at the model's price), its run's end says
    the same, and the run's cost series (what the Overview and the day's spend read) holds it."""
    p, now = seeded
    [ran] = p.events.query(n=1, item="session/drafter-d7c1", type="session.ran")
    [end] = p.events.query(n=1, item="drafter", type="agent.ran")
    assert ran["data"]["cost_usd"] > 0 and ran["data"]["turns"] == 2
    assert end["data"]["ai"]["cost_usd"] == pytest.approx(ran["data"]["cost_usd"])
    assert [v for _, v in p.measurements.range("run/drafter/cost_usd", now - 900, now)] == [end["data"]["ai"]["cost_usd"]]


def test_the_goals_objects_say_what_their_readings_say(seeded):
    """Each goal's object (ergostat.goal) crossed as its readings did, so the Goals page's states and the snapshot's
    words agree: none of the measured goals is left unmeasured."""
    from ergostat.spec import items as its
    from ergostat.web.server import Live
    p, now = seeded
    loops = Live(p).snapshot(p, 900, None)["loops"]
    for name in ("tasks-provisioning-held", "tasks-running-on-time", "requests-handled", "events-explained"):
        it = its.one(p.events, p.model.spec, f"ergostat.goal/{name}", "ergostat.goal")
        assert it is not None and it.state == loops[name]["word"], (name, it and it.state, loops[name]["word"])


def test_every_goal_and_agent_is_an_object_with_its_rung_and_its_one_state(seeded):
    """The model's start is on the record (model.changed): every goal is an object, model-fits too (no reading:
    unmeasured, as its word), and every agent with its rung (the drafter ai, never "-"); the drafter's finished run
    says what it proposed, never "moved nothing"."""
    from ergostat.spec import items as its
    from ergostat.spec.runitems import moved_text
    from ergostat.web.server import Live
    p, now = seeded
    loops = Live(p).snapshot(p, 900, None)["loops"]
    for name, lp in loops.items():
        it = its.one(p.events, p.model.spec, f"ergostat.goal/{name}", "ergostat.goal")
        assert it is not None and it.state == lp["word"], (name, it and it.state, lp["word"])
    drafter = its.one(p.events, p.model.spec, "ergostat.agent/drafter", "ergostat.agent")
    assert drafter is not None and drafter.fields.get("rung") == "ai", drafter and drafter.fields
    [end] = p.events.query(n=1, item="drafter", type="agent.ran")
    assert moved_text(end["data"]) == "2 proposed"


def test_the_task_materialization_writes_each_field_it_declares_its_events_carry(seeded):
    """The task materialization writes cluster and task_definition, which every ECS task event carries (clusterArn,
    taskDefinitionArn)."""
    from ergostat.spec import items as its
    p, now = seeded
    _, _, items = its.in_states(p.events, p.model.spec, "task", items=True)
    sample = list(items)[:20]
    assert sample
    assert all(str(x.fields.get("cluster") or "").startswith("arn:aws:ecs:") for x in sample), [x.fields for x in sample[:2]]
    assert all(":task-definition/" in str(x.fields.get("task_definition") or "") for x in sample)


def test_agents_that_acted_say_what_they_did_and_the_header_says_what_is_not_running(seeded):
    """An agent with no run on this record that acted is said by what it did (the fixer made the Inbox's change, the
    model-reviewer sent one back, the judge judged them), never "never ran"; the improver says its free stand-in runs
    it; and the status says ergostat is not running here, since its start, and why."""
    from ergostat.web.server import Live, api
    p, now = seeded
    snap = Live(p).snapshot(p, 900, None)
    ag = snap["agents"]
    assert ag["fixer"]["acted"]["says"] == "made 1 change"
    assert ag["model-reviewer"]["acted"]["says"] == "reviewed 1 change"
    assert ag["judge"]["acted"]["judged"] == 4
    assert ag["improver"].get("stand_in") and not ag["drafter"].get("stand_in")
    st = api(Live(p), "status", {})
    assert not st["running"] and st["engine"]["started"] == pytest.approx(now - 15 * 60, abs=1)
    assert "its process is gone" in st["engine"]["why"]


def test_an_agent_with_a_run_open_says_running_for_from_its_open_run_never_idle(seeded, monkeypatch):
    """The drafter's second run has begun and not ended: its object (ergostat.agent, never given a running state of its
    own) is said "running for Nm (since HH:MM)" from its open run in ergostat.run, on its item's answer, in the
    materialization's list and as the model query's block `state`; the fixer, with no run open, keeps its own state. (While
    an engine runs the project: the seeded copy has none, so one is said to run here.)"""
    from ergostat import runner
    from ergostat.modelquery.answer import answer
    from ergostat.spec import items as its
    from ergostat.spec.modelitems import AGENT
    from ergostat.web.server import Live, api
    monkeypatch.setattr(runner, "running_pid", lambda *a, **k: 4242)
    p, now = seeded
    live = Live(p)
    d = its.detail(p.events, p.model.spec, f"{AGENT}/drafter")
    assert d["state"] == "idle"                                       # its object's own state is untouched
    assert d["running_run"].startswith("ergostat.run/drafter/")
    assert now - 15 * 60 < d["running_since"] < now
    assert "running_since" not in its.detail(p.events, p.model.spec, f"{AGENT}/fixer")
    by = {i["id"]: i for i in api(live, "items", {"materialization": [AGENT], "n": ["50"]})["items"]}
    assert by[f"{AGENT}/drafter"]["running_since"] == d["running_since"]
    assert "running_since" not in by[f"{AGENT}/fixer"]
    asked = time.time()                   # its "running for" is as of the moment asked (until), however long it takes
    got = answer(live, p, "(all; ergostat) | where kind = block | show name, state, running since, running for | as table", {},
                 now - 3600, asked, 60, time.monotonic() + 30)
    names = [c["name"] for c in got["columns"]]
    rows = {r[names.index("name")]: dict(zip(names, r, strict=True)) for r in got["rows"]}
    assert rows["drafter"]["state"].startswith("running for ") and "(since " in rows["drafter"]["state"]
    assert rows["drafter"]["running since"] == pytest.approx(d["running_since"])
    assert rows["drafter"]["running for"] == pytest.approx(asked - d["running_since"])
    assert rows["fixer"]["state"] == "idle" and rows["fixer"]["running since"] is None
    got = answer(live, p, f"ergostat | materialization {AGENT} | items | show id, state | as table", {},
                 now - 3600, time.time(), 60, time.monotonic() + 30)   # its objects' list (the Agents page's items)
    names = [c["name"] for c in got["columns"]]
    rows = {r[names.index("id")]: dict(zip(names, r, strict=True)) for r in got["rows"]}
    assert re.match(r"running for \S+ \(since \d\d:\d\d\)$", rows[f"{AGENT}/drafter"]["state"])
    assert rows[f"{AGENT}/fixer"]["state"] == "idle"
    got = answer(live, p, f"ergostat | materialization {AGENT} | items | where state = idle | show id | as table", {},
                 now - 3600, time.time(), 60, time.monotonic() + 30)   # its object's own state, as a filter reads it
    assert f"{AGENT}/drafter" in [r[0] for r in got["rows"]]


def test_unexplained_events_add_up_on_the_drawing_its_estimated_rise_drawn_inferred(seeded):
    """Round 3 (engineer 7, 9, 15): unexplained-events read in 624/min, out 533/min, yet fell from 17,767 to 9,357:
    dS/dt ≠ in − out, and no residual drawn. Its outflow events-taken sums each change's explained events (``sum:``),
    which the residual counted as one change each; and its rise, estimated from the stock, was drawn as if measured.
    Now the outflow is what it moved in the window, the rise what the stock's change leaves (the residual, named),
    drawn inferred (dashed, hollow), and in − out over the window is the stock's change."""
    from ergostat import graph, state
    p, now = seeded
    snap = state.snapshot(p, window=3600, now=now)
    r = snap["residuals"]["unexplained-events"]
    assert r["explained"] == pytest.approx(-8698, abs=1)       # each change's explained, summed (was −1: one change)
    fl = snap["flows"]
    assert fl["unexplained-arrived"]["estimated"] and fl["events-taken"]["how"].startswith("measured")
    hours = max(now - max(now - 3600, p.events.first_time()), 60.0) / 3600.0
    net = (fl["unexplained-arrived"]["rate"] - fl["events-taken"]["rate"]) * hours
    assert net == pytest.approx(snap["stocks"]["unexplained-events"]["change"], rel=0.06)
    g = graph.control(p.model, snap, set(p.model.stocks) | set(p.model.flows))
    node = next(n for n in g["nodes"] if n["id"] == "flow:unexplained-arrived")
    assert node["inferred"] and "estimated from unexplained-events" in node["how"]
    assert all(e.get("inferred") for e in g["edges"] if e.get("flow") == "unexplained-arrived")
    assert not any(n["id"] == "residual:unexplained-events" for n in g["nodes"])    # (absorbed: drawn once, named)


def test_a_time_kept_in_hours_reads_as_a_duration_and_one_diagram_has_one_rate_unit(seeded):
    """Round 3 (all four testers): oldest-task-running, kept in hours, read "0.629 hours" beside its setpoint ≤ 45m, and
    tasks/min sat beside tasks/h in one diagram. A time is said as the duration it is, a number from 1,000 grouped,
    and a diagram's rates share one unit."""
    from ergostat import graph, state
    p, now = seeded
    assert state.said(0.629, "hours") == "37m" and state.said(9357.0, "events") == "9,357" and state.said(0.0, "h") == "0"
    snap = state.snapshot(p, now=now)
    g = graph.control(p.model, snap, set(p.model.stocks) | set(p.model.flows))
    aux = next(n for n in g["nodes"] if n["id"] == "stock:oldest-task-running")
    assert re.fullmatch(r"\d+m", aux["valueText"]) and aux["unit"] == "" and aux["keptIn"] == "hours"
    tails = {re.sub(r"^[^/]*", "", n["rateText"]) for n in g["nodes"] if n.get("flow") and n.get("rateText")}
    assert len(tails) == 1, tails


def test_a_single_goal_s_values_carry_its_unit_and_what_it_holds_says_its_kind(seeded):
    """Round 3: the goal page called oldest-task-running a stock, and said its value bare (0.629). A goal's value, y and
    e columns carry its part's unit (the page says a time as one), and what it holds is called an auxiliary."""
    import base64
    import json

    from ergostat.web.server import Live, api
    p, _ = seeded
    q = base64.urlsafe_b64encode(json.dumps({"since": "start", "queries": [{"id": "a", "source": "model", "text":
        "all | goal tasks-running-on-time | where kind = goal | show stock, value, y, e | as table"}]}).encode()).decode()
    got = api(Live(p), "query", {"q": [q]})["results"][0]
    units = {c["name"]: c.get("unit") for c in got["columns"]}
    assert units["value"] == units["y"] == units["e"] == "hours"
    assert got["rows"][0][1] == "oldest-task-running, an auxiliary"


def test_model_fits_is_measured_beside_the_fit_the_fit_page_shows(seeded):
    """Round 3 (engineer 21): model-fits said "unmeasured, no reading yet" while the Fit page showed nmse 0.352: the
    fixture's model-error had no reading. It has its sensor's readings, the fit the Fit page shows."""
    from ergostat import state
    p, now = seeded
    snap = state.snapshot(p, now=now)
    assert snap["stocks"]["model-error"]["value"] == pytest.approx(0.352, abs=0.01)
    assert snap["loops"]["model-fits"]["status"] != "unknown"


def test_a_run_left_open_when_ergostat_stopped_was_running_then_not_now(seeded):
    """Round 3 (morning 2, 5, 9): the seeded instance is not running, yet the drafter's open run said "the drafter is
    running (for 7m50s)" and "running for 9m" beside "Not running". A run begun and not ended when ergostat stopped
    (here its process gone: its newest run event on the record) was running then: said so, and never running now."""
    from ergostat.modelquery.answer import answer
    from ergostat.spec.modelitems import AGENT
    from ergostat.stuck import block_step
    from ergostat.web.server import Live, api
    p, now = seeded
    live = Live(p)
    snap = live.snapshot(p, 900, None)
    assert snap["agents"]["drafter"]["running_stopped"] >= snap["agents"]["drafter"]["running_since"]
    step = block_step(p, snap, p.model, p.model.spec, "drafter", time.time(), None)
    assert step["says"].startswith("the drafter was running when ergostat stopped (") and "is running" not in step["says"]
    by = {i["id"]: i for i in api(live, "items", {"materialization": [AGENT], "n": ["50"]})["items"]}
    assert by[f"{AGENT}/drafter"]["running_stopped"] == snap["agents"]["drafter"]["running_stopped"]
    got = answer(live, p, "(all; ergostat) | where kind = block | show name, state, running for | as table", {},
                 now - 3600, time.time(), 60, time.monotonic() + 30)
    names = [c["name"] for c in got["columns"]]
    rows = {r[names.index("name")]: dict(zip(names, r, strict=True)) for r in got["rows"]}
    assert re.match(r"was running when ergostat stopped \(\d\d:\d\d\)$", rows["drafter"]["state"])
    assert rows["drafter"]["running for"] is None


def test_a_session_links_the_changes_its_run_made(seeded):
    """Round 3 (morning 10, and round 2): the drafter's session said what the AI did, not the change it made. Its
    summary's "belongs to" links each change its run made (caused by the run its session began in)."""
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p, now = seeded
    got = answer(Live(p), p, "all | item $item | items | show belongs to | as document", {"item": "session/drafter-d7c1"},
                 now - 3600, time.time(), 60, time.monotonic() + 30)
    names = [c["name"] for c in got["columns"]]
    links = got["rows"][0][names.index("belongs to")]
    assert links[0]["text"] == "Its run made 2 changes to the model:"
    assert {x["text"] for x in links[1:]} == {"materialization task drafted (3a11c0)", "materialization instance drafted (7f3a9c)"}
    assert all("ergostat.model-change" in x["to"] for x in links[1:])


def test_a_task_s_work_log_holds_its_events_its_session_and_the_run_that_took_it(seeded):
    """Story 4 on this record: the owner's own Claude Code session names the task it worked on, and a run of the fixer
    took it; the task's work log reads both through relations, each one row, among the task's own events."""
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p, now = seeded
    task = story1.worked_task(p)
    q = "all | item $item | items | with runs | with sessions | events | as log"
    got = answer(Live(p), p, q, {"item": task}, now - 3600, time.time(), 60, time.monotonic() + 30)
    assert {"event", "session", "run"} <= {e.get("row") for e in got["events"]}
    [s] = [e for e in got["events"] if e["row"] == "session"]
    assert s["item"] == story1.WORKED and s["data"]["turns"] == 2
    head = answer(Live(p), p, "all | item $item | items | show sessions n, runs n | as document", {"item": task},
                  now - 3600, time.time(), 60, time.monotonic() + 30)["value"]
    assert head == {"sessions n": 1, "runs n": 1}
