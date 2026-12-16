"""Story 5, why is this item stuck (docs/stories/05-why-is-this-item-stuck.md): what the item page asks of the model
query, on the Story 1 fixture with its goal stuck (tests/fixtures/story1/build.py, held=True: tasks-running-held, its
on-delay 10m, missed for 15m): the stuck goals it is part of with where each stops (counted's ``stuck at``), its path
on its process map (G1), its and its related items' spans a lane each (G2), what is bad (G3: ``bad``), the bad events
(a goal missed past its on-delay, ``goal.delayed``; an alarm raised) as ``goal G | alarms``, and the item page's
configuration. Each read from the items' folds and the record's index, never the record through."""

from __future__ import annotations

import base64
import importlib.util
import json
import textwrap
import time
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("story1_build", Path(__file__).parent / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)

GOAL = "tasks-running-held"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    from ergostat import state
    from ergostat.web.server import Live
    p = story1.build(tmp_path_factory.mktemp("story5") / "chirp", time.time(), held=True)
    state.record_delays(p, state.snapshot(p))        # (as the live status does, each look: the goal past its on-delay)
    return p, Live(p), story1.worked_task(p)


def ask(site, text, params=None):
    from ergostat.web.server import api
    q = {"since": "start", "queries": [{"id": "a", "source": "model", "text": text, **({"params": params} if params else {})}]}
    got = api(site[1], "query", {"q": [base64.urlsafe_b64encode(json.dumps(q).encode()).decode()]})["results"][0]
    assert "error" not in got, got.get("error")
    return got


def rows(got) -> list[dict]:
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=False)) for r in got["rows"]]


def test_the_stuck_goals_it_is_part_of_say_where_each_stops(site):
    """1b: counted's goal rows carry ``stuck at`` (where the loop stops), and lead with the part's id (a repeat's $row)."""
    got = rows(ask(site, "all | item $item | counted | where kind = goal and state = stuck | show name, stuck at "
                         "| as table", {"item": site[2]}))
    assert [r["name"] for r in got] == [GOAL]
    assert got[0]["id"] == f"goal.{GOAL}" and "stopper" in got[0]["stuck at"]
    met = rows(ask(site, "all | item $item | counted | where kind = goal and state = met | show stuck at | as table",
                   {"item": site[2]}))
    assert met and all(r["stuck at"] is None for r in met)


def test_its_path_on_its_process_map(site):
    """G1: ``item I | as process`` carries the item's own states, moves and where it is now."""
    got = ask(site, "all | item $item | as process", {"item": site[2]})
    path = got["path"]
    assert path["materialization"] == "task" and path["item"] == site[2] and path["now"] == "running"
    assert path["moves"][0] == ["^", "provisioning"] and ["activating", "running"] in path["moves"]
    assert not path["finished"]
    assert "path" not in ask(site, "all | materialization task | as process")      # (a materialization's map alone: none)


def test_its_and_its_related_items_spans_a_lane_each(site):
    """G2: ``with relations | spans``: the task itself, its session (by the session's task relation) and the run that
    took it, each item's own spans, ``item`` the lane; G3: the session's and run's ``ran`` are not bad."""
    got = rows(ask(site, "all | item $item | items | with relations | spans | as table", {"item": site[2]}))
    by = {}
    for r in got:
        by.setdefault(r["item"], (r["via"], []))[1].append(r["state"])
    assert by[site[2]] == ("itself", ["provisioning", "pending", "activating", "running"])
    assert by["session/dev-t1"][0] == "sessions" and by["session/dev-t1"][1][-1] == "ran"
    assert any(v == "runs" for v, _ in by.values())
    assert not any(r["bad"] for r in got)


def test_a_lost_state_is_bad(tmp_path):
    """G3: a span in one of its materialization's ``lost:`` states is bad (a failed session: the built-in session's lost)."""
    from ergostat import model as mdl
    from ergostat.modelquery.answer import answer
    from ergostat.store import Project
    from ergostat.web.server import Live
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent("""
        materializations:
          job:
            query: key.startswith('job/')
            fields: {state: {values: [queued, running, done, failed]}}
            finished: [done, failed]
            lost: [failed]
            events:
              seen: {when: "type == 'job.seen'", state: data.state}
        """))
    p = Project(mdl.load(tmp_path))
    now = time.time()
    for i, s in enumerate(("queued", "running", "failed")):
        p.events.add("job.seen", item="job/1", data={"state": s}, at=now - 300 + 60 * i)
    got = answer(Live(p), p, "all | item $item | items | spans | as table", {"item": "job/1"}, now - 3600, now + 5,
                 60, time.monotonic() + 10, False)
    names = [c["name"] for c in got["columns"]]
    rs = [dict(zip(names, r, strict=False)) for r in got["rows"]]
    assert [(r["state"], r["bad"]) for r in rs] == [("queued", False), ("running", False), ("failed", True)]


def test_a_goal_missed_past_its_on_delay_is_recorded_once_and_is_a_bad_event(site):
    """The owner's bad events: the goal stuck past its ``on-delay:`` (10m) is ``goal.delayed`` once a spell (another
    look writes nothing), caused by the miss; ``goal G | alarms`` answers it, bad; its object's stuck span is bad from
    then on."""
    from ergostat import state
    p = site[0]
    state.record_delays(p, state.snapshot(p))
    got = p.events.query(n=None, item=GOAL, type=state.DELAYED)
    assert len(got) == 1
    d = got[0]["data"]
    assert d["on_delay"] == 600 and d["from"] == "its on-delay" and d["word"] == "stuck"
    assert d["says"].startswith("stuck for ") and "past its on-delay of 10m" in d["says"]
    off = p.events.query(n=1, item=GOAL, type="loop.off")[-1]
    assert got[0]["causedby"] == off["id"] and d["off_since"] == off["time"]
    (a,) = rows(ask(site, f"all | goal {GOAL} | alarms | as table"))
    assert a["by"] == "on-delay" and a["bad"] and a["alarm"] == d["says"]
    assert rows(ask(site, "all | goal tasks-provisioning-held | alarms | as table")) == []
    spans = rows(ask(site, "all | item $item | items | spans | as table", {"item": f"ergostat.goal/{GOAL}"}))
    assert spans[-1]["bad"] and not spans[0]["bad"]


def test_an_open_loop_missed_past_its_on_delay_is_recorded_too():
    """A goal nothing acts for is an open loop (status open, word stuck): missed past its on-delay, it is late too."""
    from types import SimpleNamespace

    from ergostat import state
    added, off = [], {"id": "off1", "time": 1000.0, "type": "loop.off"}

    class Events:
        def query(self, n=None, item=None, type=None, **kw):
            return [off] if type == "loop.*" else []

        def add(self, t, **kw):
            added.append((t, kw))

    spec = SimpleNamespace(goals={"g": SimpleNamespace(on_delay=60.0)})
    p = SimpleNamespace(events=Events(), model=SimpleNamespace(spec=spec))
    snap = {"at": 1100.0, "loops": {"g": {"status": "open", "missed": True, "word": "stuck", "value": 5}}}
    state.record_delays(p, snap)
    assert [t for t, _ in added] == [state.DELAYED] and added[0][1]["causedby"] == "off1" and added[0][1]["at"] == 1100.0
    state.record_delays(p, snap)                         # (once a spell)
    assert len(added) == 1


def test_an_on_delay_defaults_from_its_loop_s_measured_return():
    """None declared: the slowest it came back in the window (at least 5 minutes); never back: an hour."""
    from ergostat.state import DELAY_DEFAULT, DELAY_FLOOR, on_delay
    assert on_delay(None, "g", {"back_in_slowest": 1800.0}) == (1800.0, "the slowest it came back in the window")
    assert on_delay(None, "g", {"back_in_slowest": 20.0})[0] == DELAY_FLOOR
    assert on_delay(None, "g", {})[0] == DELAY_DEFAULT


def test_an_alarm_raised_on_its_part_is_a_bad_event(tmp_path):
    """An alarm block watching the goal's stock: its raisings are the goal's alarms, with when each was cleared."""
    from ergostat import model as mdl
    from ergostat.modelquery.answer import answer
    from ergostat.store import Project
    from ergostat.web.server import Live
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent("""
        stocks:
          queue: {unit: items}
        goals:
          short-queue: {stock: queue, hold: "<= 5", on-delay: 15m}
        blocks:
          too-long: {type: alarm, in: stock.queue, above: 8, for: 60}
        """))
    p = Project(mdl.load(tmp_path))
    assert p.model.spec.goals["short-queue"].on_delay == 900
    now = time.time()
    r = p.events.add("alarm.raised", id="r1", item="ergostat.alarm/too-long/r1", source="ergostat", at=now - 120,
                     data={"block": "too-long", "why": "stock.queue at 9, above 8 for 60s", "raised": now - 120})
    p.events.add("alarm.cleared", item="ergostat.alarm/too-long/r1", source="ergostat", causedby=r["id"], at=now - 30,
                 data={"block": "too-long", "cleared": now - 30})
    got = answer(Live(p), p, "all | goal short-queue | alarms | as table", {}, now - 3600, now + 5, 60,
                 time.monotonic() + 10, False)
    names = [c["name"] for c in got["columns"]]
    (a,) = [dict(zip(names, x, strict=False)) for x in got["rows"]]
    assert a["by"] == "too-long" and a["alarm"] == "alarm too-long: stock.queue at 9, above 8 for 60s"
    assert a["cleared"] == pytest.approx(now - 30) and a["bad"] and a["link"] == "/ergostat.alarm/too-long/r1"


def test_a_bad_on_delay_is_refused(tmp_path):
    from ergostat import model as mdl
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent("""
        stocks:
          queue: {unit: items}
        goals:
          short-queue: {stock: queue, hold: "<= 5", on-delay: soon}
        """))
    with pytest.raises(Exception, match="on-delay"):
        mdl.load(tmp_path)


def test_the_item_page_is_story_5_s_mockup_as_configuration():
    """Every design draws current's item page: its boxes in the mockup's order, each a model query. Story 20's design
    round 3 (the Explore it row, a prototype ahead of approval) put its life strip, the parts it went through and what
    changed after the summary, in place of story 5's timeline and events over time; the stuck goal's chart is kept."""
    page = json.loads((Path(__file__).parents[1] / "ergostat/web/ui/src/lib/designs/current.json").read_text())["pages"]["item"]
    every = [y for x in page["panels"] for y in (x["panels"] if "row" in x else [x])]   # (story 7: its parts as rows)
    ids = [x.get("id") for x in every]
    # (the items drill-down, 2026-12-15: lineage after the head, why beside what; each block's reason after why; the
    #  runs that touched it before its writers)
    # (what it says, then what its linked items say, one table a relation: content-emphasis.md)
    assert ids[:20] == ["page-query", "head", "lineage", "what", "stands-out", "summary", "linked", "life-strip",
                        "through", "changed", "record", "touched", "where", "next", "why", "blocking", "fields", "worked",
                        "writers", "stuck-goals"]
    assert ids.index("goal") < ids.index("work-log")
    by = {x.get("id"): x for x in every}
    assert by["life-strip"]["draw"]["range"] == "spans" and "| changes | as spans" in by["life-strip"]["query"]["model"]
    assert by["goal"]["draw"]["marks"] == {"query": ["moves", "bad"], "label": ["alarm", "state"], "emphasis": "bad"}
    assert by["goal"]["draw"]["range"] == {"query": "life"}
