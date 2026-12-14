"""C7's ``page`` (docs/DESIGN-BIBLE.md C7): a log asked a page further back, past its newest ``offset`` events, through
the record's index (never a scan of the record), for its model query (``as log``, the page's words ``n`` and
``offset``) and its event query (GET /api/events ``offset``); one item's events as its history, from its start to the
window's end, its transcript's lines left out and said."""

from __future__ import annotations

from ergostat.eventquery import listed
from ergostat.spec import items as its
from tests.test_model_query import NOW, ask, chirp  # noqa: F401

HISTORY = "all | item task/3 | items | events | where not type ~ claude.* | as log"


def types(got):
    return [e["type"] for e in sorted(got["events"], key=lambda e: -e["seq"])]       # (newest first)


def test_a_model_log_is_asked_a_page_at_a_time(chirp):
    whole = ask(chirp, HISTORY, {"item": "task/3"})
    assert types(whole) == ["task.stopped", "task.started", "task.arrived"] and whole["total"] == 3
    assert whole["offset"] == 0
    page = ask(chirp, HISTORY, {"item": "task/3", "n": "1", "offset": "1"})
    assert types(page) == ["task.started"] and page["total"] == 3 and page["offset"] == 1
    assert page["events"][0]["move"] == {"from": "pending", "to": "running"}          # (its changes, as on the first)
    last = ask(chirp, HISTORY, {"item": "task/3", "n": "2", "offset": "2"})
    assert types(last) == ["task.arrived"]


def test_an_item_s_history_is_its_whole_life_to_the_window_s_end(chirp):
    p, _ = chirp
    p.events.add("task.started", item="task/2", data={"cost": 2}, at=NOW - 5 * 3600)   # (before the window)
    got = ask(chirp, HISTORY.replace("task/3", "task/2"))
    assert "task.started" in types(got)
    assert got.get("transcript_events", 0) == its.log(p.events, p.model.spec, "task/2")["transcript_events"]
    p.events.add("claude.text", item="x/9", data={"text": "hi"}, at=NOW - 50)    # (an id no materialization reads: each
    p.events.add("feed.saw", item="x/9", source="ec2-feed", data={"a": 2}, at=NOW - 40)   # event about it its own)
    got = its.history(p.events, p.model.spec, "x/9", lambda e: not e["type"].startswith("claude."))
    assert [e["type"] for e in got["events"]] == ["feed.saw"] and got["total"] == 1
    assert got["transcript_events"] == 1 == its.log(p.events, p.model.spec, "x/9")["transcript_events"]
    assert "transcript_events" not in its.history(p.events, p.model.spec, "x/9")      # (none left out: not said)

def test_the_event_query_pages_past_its_newest(chirp):
    p, _ = chirp
    first = listed(p.events, "key == 'task/1'", n=1)
    second = listed(p.events, "key == 'task/1'", n=1, offset=1)
    assert first["total"] == second["total"] == 2 and second["offset"] == 1
    assert first["events"][0]["seq"] > second["events"][0]["seq"]
    assert listed(p.events, "key == 'task/1'", n=5, offset=2)["events"] == []


def test_a_goals_history_is_its_objects_events(tmp_path):
    import shutil
    import time as _t

    from ergostat import history
    from ergostat import model as mdl
    from ergostat.modelquery.answer import answer
    from ergostat.store import Project
    from ergostat.web.server import Live
    from tests.test_model_objects import ROOT
    d = tmp_path / "first-loop"
    shutil.copytree(ROOT / "tests" / "fixtures" / "first-loop", d, ignore=shutil.ignore_patterns("run", "__pycache__", "inbox"))
    p = Project(mdl.load(d))
    history.note(p)
    p.events.add("loop.off", item="inbox-short", source="ergostat", data={"value": 30, "setpoint": "<= 20", "error": 10})
    p.events.add("loop.holding", item="inbox-short", source="ergostat", data={"value": 12, "setpoint": "<= 20", "error": 0})
    now = _t.time() + 5
    got = answer(Live(p), p, HISTORY.replace("task/3", "ergostat.goal/inbox-short"), {}, now - 3600, now, 60,
                 _t.monotonic() + 10)
    log = its.log(p.events, p.model.spec, "ergostat.goal/inbox-short")
    assert types(got) == [e["event"]["type"] for e in log["log"]]


def test_a_log_s_page_is_checked_at_its_line(tmp_path):
    from tests.test_dashboards import MODEL, errors
    head = MODEL.split("dashboards:")[0] + "dashboards:\n  ops:\n    panels:\n"
    ok = '      - {panel: log, query: {events: "type == \'x\'"}, draw: {page: 25}}\n'
    assert errors(tmp_path, head + ok) == []
    for bad in ("0", "true", "501", "ten"):
        got = errors(tmp_path, head + ok.replace("page: 25", f"page: {bad}"))
        assert [p.code for p in got] == ["bad-dashboard"] and "draw.page" in str(got[0]), (bad, got)
