"""The model query's readings only the engine's snapshot holds (docs/bible/proposals/model-query.md section 12, round 3
of docs/roadmap/panels-consolidation.md), each of the part it belongs to and of class computed: a goal's time off and
back in, a sensor's health, a block's failing run, open fault and raised alarm, a daemon's state and restarts, a
system's quiet sentence; a goal's loop step by step and its changes' funnel; an item's why and its estimate. Each read
on a fixture against what the snapshot (or the endpoint it replaces) says."""

from __future__ import annotations

import importlib.util
import json
import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat import state as st
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web import server
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent


def ask(p, text, values=None, live=None):
    now = time.time()
    return answer(live or Live(p), p, text, values or {}, now - 3600, now, 60, time.monotonic() + 30)


def table(got) -> list[dict]:
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=True)) for r in got["rows"]]


def classes(got) -> dict:
    return {c["name"]: c["class"] for c in got["columns"]}


@pytest.fixture
def chirp(tmp_path):
    d = tmp_path / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    now = time.time()
    for n, states in ((1, ("arrived", "started")), (2, ("arrived",))):
        for j, s in enumerate(states):
            p.events.add(f"task.{s}", item=f"task/{n}", data={"cost": n}, at=now - 600 + 60 * n + 10 * j)
    return p


@pytest.fixture
def stuck(tmp_path):
    """The first loop with its inbox far past its setpoint: inbox-short off, its worker never run (stuck)."""
    d = tmp_path / "first-loop"
    shutil.copytree(ROOT / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    p = Project(mdl.load(d))
    (s,) = p.model.spec.stocks["inbox"].sensors.values()
    for i in range(3):
        p.measurements.add(s.series, 40.0, time.time() - 20 + 5 * i)
    return p


def test_a_goals_time_off_back_in_and_how_far_are_its_loops_in_the_snapshot(stuck):
    live = Live(stuck)
    got = ask(stuck, "all | where kind = goal and name = inbox-short | show state, why, how far, time off, off since, "
                     "back in, times off, acted | as table", live=live)
    [row] = table(got)
    lp = live.snapshot(stuck, 3600, None)["loops"]["inbox-short"]
    assert row["state"] == "stuck" == lp["word"]
    assert (row["how far"], row["time off"], row["off since"], row["back in"], row["times off"], row["acted"]) == (
        lp["off_by_words"], lp["off_share"], lp["off_since"], lp["back_in"], lp["times_off"], lp["observed"])
    assert row["how far"].startswith("off by ")              # (its time off counted from its crossings: none recorded here)
    assert {classes(got)[c] for c in ("how far", "time off", "back in", "acted")} == {"computed"}
    assert {"part": "goal.inbox-short", "reading": "time off"} in got["computed"]


def test_a_goals_loop_step_by_step_and_its_changes_funnel_while_it_misses(stuck):
    got = ask(stuck, "all | goal inbox-short | steps | as table")
    rows = table(got)
    assert rows and any(r["stuck"] and "the worker has never run" in r["says"] for r in rows)
    first = [r for r in rows if r["first"]]
    assert len(first) == 1 and first[0]["stops"] == "it stops here" and first[0]["link"].endswith("/worker")
    lp = Live(stuck).snapshot(stuck, 3600, None)["loops"]["inbox-short"]
    assert [r["says"] for r in rows] == [x["says"] for x in lp["stuck"]["steps"]]   # (stuck.py's, as the page drew them)
    assert classes(got)["says"] == "computed" and {"part": "goal.inbox-short", "reading": "steps"} in got["computed"]
    assert table(ask(stuck, "all | goal inbox-short | funnel | as table")) == []   # (no maker of changes acts on it)


def test_a_goal_met_or_unmeasured_has_no_steps_so_a_quiet_panel_is_not_drawn(chirp):
    for step in ("steps", "funnel"):
        got = ask(chirp, f"all | goal pending-short | {step} | as table")
        assert got["rows"] == [] and got["columns"]
    got = ask(chirp, "all | materialization task | steps | as table")      # (no goal among them: none, said, 5.4 item 3)
    assert got["rows"] == [] and any("no goal" in n for n in got.get("notes") or [])


def test_a_funnel_is_the_maker_of_changes_steps(monkeypatch, chirp):
    from ergostat import correction
    stuck_ = {"steps": [{"step": "changes", "says": "3 changes", "stuck": True, "link": "/inbox",
                         "counts": [{"what": "you", "says": "wait for you", "n": 2, "link": "/inbox"},
                                    {"what": "rejected", "says": "rejected", "n": 1, "link": None}]}]}
    real = Live.snapshot

    def snap(self, *a, **k):
        s = real(self, *a, **k)
        s["loops"]["pending-short"].update(word="stuck", stuck=stuck_)
        return s
    monkeypatch.setattr(Live, "snapshot", snap)
    rows = table(ask(chirp, "all | goal pending-short | funnel | as table"))
    assert [(r["step"], r["changes"]) for r in rows] == [(x["step"], x["n"]) for x in correction.funnel(stuck_)]
    assert rows[-1]["stopped by"] == ["1 rejected"] and rows[0]["says"] == "drafted"


def test_a_sensors_health_and_last_read(chirp):
    now = time.time()
    chirp.events.add("sensor.failed", item="tasks-pending.main", data={"why": "the source refused"}, at=now - 30)
    rows = {r["id"]: r for r in table(ask(chirp, "chirp | where kind = sensor | show health, failing, failed in a row, "
                                                 "last read | as table"))}
    bad = rows["sensor.tasks-pending.main"]
    assert (bad["health"], bad["failing"], bad["failed in a row"]) == ("failing", "the source refused", 1)
    assert all(r["health"] == "never read" for k, r in rows.items() if k != "sensor.tasks-pending.main")
    snap = Live(chirp).snapshot(chirp, 3600, None)
    assert [x["sensor"] for x in snap["sensors_failing"]] == ["tasks-pending.main"]


def test_a_blocks_failing_run_and_its_open_faults(chirp):
    now = time.time()
    chirp.events.add("agent.failed", item="starter", data={"note": "exit 2"}, at=now - 40)
    (chirp.dir / "faults.json").write_text(json.dumps({"block/starter/costs": {
        "what": "starter's run costs", "why": "OSError: disk full", "since": now - 120}}))
    rows = {r["id"]: r for r in table(ask(chirp, "chirp | where kind = block | show failing, fault, alarm | as table"))}
    assert rows["block.starter"]["failing"] == "exit 2"
    assert rows["block.starter"]["fault"].startswith("starter's run costs failing since ")
    assert rows["block.starter"]["fault"].endswith(": OSError: disk full")
    assert rows["block.ec2-feed"]["failing"] is None and rows["block.ec2-feed"]["fault"] is None
    assert [r["id"] for r in table(ask(chirp, "chirp | where kind = block and failing | as table"))] == ["block.starter"]


def test_an_alarm_raised_is_its_blocks_reading(tmp_path):
    (tmp_path / "ergostat.yaml").write_text("name: q\nstocks:\n  queue:\n    unit: jobs\n    sensor:\n      manual: true\n"
                                            "blocks:\n  hot:\n    type: alarm\n    in: stock.queue\n    above: 5\n")
    p = Project(mdl.load(tmp_path))
    [row] = table(ask(p, "all | where kind = block | show alarm | as table"))
    assert row["alarm"] is None
    p.measurements.add("block/hot", 1.0, at=time.time() - 5)
    [row] = table(ask(p, "all | where kind = block | show alarm | as table"))
    assert row["alarm"].startswith("raised since ") and row["alarm"].endswith("stock.queue above 5")


_SPEC = importlib.util.spec_from_file_location("story1_build", ROOT / "fixtures" / "story1" / "build.py")


@pytest.fixture(scope="module")
def story1(tmp_path_factory):
    story = importlib.util.module_from_spec(_SPEC)
    _SPEC.loader.exec_module(story)
    return story.build(tmp_path_factory.mktemp("story1") / "chirp", time.time())


def test_each_daemon_is_a_part_with_the_engines_state_of_it(story1):
    p = story1
    now = time.time()
    (p.dir / "daemons.json").write_text(json.dumps({"at": now, "pid": 1, "daemons": {
        "ec2-feed": {"state": "running", "pid": 11, "why": "", "alarm": None, "last_line": now - 4, "restarts": 1,
                     "restarts_total": 3, "in_flight": 0, "concurrency": 10, "users": ["block.ec2-feed"], "cpu": 2.5,
                     "memory": 42e6},
        "rds-feed": {"state": "failed", "pid": None, "why": "exit 1, given up", "restarts": 6, "restarts_total": 6,
                     "alarm": {"at": now - 60, "why": "restarted 6 times in 10 min: given up"}, "users": []}}}))
    got = ask(p, "all | where kind = daemon | show state, why, serves, restarts, restarts in all, last line, in flight, "
                 "concurrency, cpu, memory, alarm, object | as table")
    rows = {r["id"]: r for r in table(got)}
    assert set(rows) == {"daemon.ec2-feed", "daemon.ebs-feed", "daemon.ecs-feed", "daemon.rds-feed"}
    ec2, rds = rows["daemon.ec2-feed"], rows["daemon.rds-feed"]
    assert (ec2["state"], ec2["restarts"], ec2["restarts in all"], ec2["last line"], ec2["cpu"], ec2["memory"]) == (
        "running", 1, 3, pytest.approx(now - 4), 2.5, 42.0)
    assert ec2["serves"] == ["block.ec2-feed"] and ec2["concurrency"] == 10 and ec2["alarm"] is None
    assert ec2["object"] == "ergostat.daemon/ec2-feed"
    assert (rds["state"], rds["why"], rds["alarm"]) == ("failed", "exit 1, given up", "restarted 6 times in 10 min: given up")
    assert rows["daemon.ebs-feed"]["state"] == "not started" and rows["daemon.ebs-feed"]["serves"] == ["ebs-feed"]
    assert classes(got)["state"] == "computed" and classes(got)["object"] == "literal"
    assert [r["id"] for r in table(ask(p, "all | where kind = daemon and alarm | as table"))] == ["daemon.rds-feed"]
    blocks = table(ask(p, "all | where kind = block and daemon | show daemon | as table"))   # (a block's own, still)
    assert {r["id"]: r["daemon"] for r in blocks} == {f"block.{n}": n for n in ("ec2-feed", "ebs-feed", "ecs-feed", "rds-feed")}


def test_each_system_is_a_part_with_its_quiet_sentence(monkeypatch, story1):
    p = story1
    live = Live(p)
    got = table(ask(p, "(all; ergostat) | where kind = system | show quiet, goals | as table", live=live))
    systems = {s["name"]: s["quiet"] for s in server.api(live, "systems", {})}
    assert {r["id"][len("system."):]: r["quiet"] for r in got} == systems      # (the endpoint's sentence, the same)
    monkeypatch.setattr(st, "quiet", lambda p_, snap, s: "all 1 goal met, nothing being worked" if s == "modelling" else None)
    got = table(ask(p, "(all; ergostat) | where kind = system and quiet | show name, quiet | as table"))
    assert [(r["name"], r["quiet"]) for r in got] == [("modelling", "all 1 goal met, nothing being worked")]


def test_the_new_parts_are_never_drawn(chirp):
    got = ask(chirp, "all | as dynamics")
    ids = {n.get("id") for n in got["nodes"]}
    assert not any(str(i).startswith(("system.", "daemon.")) for i in ids)      # (a closed system: its module, system:NAME)


def test_an_items_why_and_its_estimate(chirp):
    got = ask(chirp, "all | item $item | items | show waiting, next, why, evidence, expected done | as table",
              {"item": "task/2"})
    [row] = table(got)
    from ergostat.why import answer as why
    w = why(chirp, "task/2")
    assert row["waiting"] == w["root"]["says"] and row["why"] == w["summary"]
    assert row["next"].startswith(f"{w['root']['owner']} to {w['root']['action']}")
    assert [x["text"] for x in row["evidence"]] == [x["says"] for x in w.get("evidence") or []][:6]   # (link pairs)
    assert classes(got)["waiting"] == classes(got)["expected done"] == "computed"
    quiet = ask(chirp, "all | item $item | items | show waiting | where waiting | as table", {"item": "ergostat.goal/x"})
    assert quiet["rows"] == []                       # (ergostat's own bookkeeping, or no materialization: no row)
    gone = ask(chirp, "all | materialization task | items | where id = 'task/9' | show waiting | as table")
    assert gone["rows"] == []
