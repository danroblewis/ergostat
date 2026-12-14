"""A busy item's page asks only what it draws (SPEC §5a, *History*): its history is paged by the server (newest first,
25 a page, older pages by offset), a poll asks only what is new since its newest event (nothing new answers nothing,
without folding the item again), and the panels that draw field histories ask their latest changes alone. An item of
thousands of events: one page view's answers stay small, whatever its record holds."""

import json
import time

from ergostat import model as mdl
from ergostat.spec import items as its
from ergostat.store import Project
from ergostat.web import server
from tests.test_dashboards import write

MODEL = """\
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, doing, done]
    events:
      ticket-started:
        when: type == 'ticket.started'
        '...': data
        state: set('doing')
      ticket-paused:
        when: type == 'ticket.paused'
        '...': data
        state: set('open')
      other:
        when: true
        '...': data
"""
N = 3000
PATH = "items/ticket%2F1"


def busy(tmp_path) -> tuple[Project, server.Live]:
    p = Project(mdl.load(write(tmp_path, MODEL)))
    t = time.time() - 2 * N
    evs = [{"type": "ticket.opened", "item": "ticket/1", "data": {"title": "busy"}, "at": t}]
    for i in range(1, N):
        kind = ("ticket.started" if i % 8 == 0 else "ticket.paused") if i % 4 == 0 else "ticket.progressed"
        evs.append({"type": kind, "item": "ticket/1", "data": {"count": i, "note": f"step {i} " + "x" * 40}, "at": t + i})
    p.events.add_many(evs)
    return p, server.Live(p)


def size(x) -> int:
    return len(json.dumps(x, default=str))


def test_one_page_view_of_a_busy_item_asks_a_bounded_answer(tmp_path):
    p, live = busy(tmp_path)
    whole = server.api(live, PATH, {"history": ["all"]})            # (what the page used to ask, every 4 s)
    base = server.api(live, PATH, {})                               # the page's answer, every panel's
    assert "history" not in base and base["events"] == N and base["changes"]["count"] == N - 1
    assert len(base["moves"]) == its.MOVES_SHOWN and base["moves_total"] > its.MOVES_SHOWN     # its latest moves
    page = server.api(live, PATH, {"log": ["25"]})                  # the history panel: its newest page
    assert len(page["log"]) == 25 and page["total"] == N and page["offset"] == 0
    seqs = [x["event"]["seq"] for x in page["log"]]
    assert seqs == sorted(seqs, reverse=True) and seqs[0] == page["newest"]
    assert page["log"][0]["changes"] and page["log"][0]["changes"][0]["path"] in ("/count", "/note")
    moved = [x for x in page["log"] if x["move"]]
    assert moved and all(not any(c["path"] == "/state" for c in x["changes"]) for x in moved)   # the move says it
    chart = server.api(live, PATH, {"history": ["count"], "last": ["200"]})   # the numbers chart: its field, latest
    assert set(chart["history"]) == {"count"} and len(chart["history"]["count"]) == 200
    assert chart["history"]["count"][-1]["after"] == N - 1
    # (its answer: its latest 500 events, 500 moves, 100 steps; the page, 25 events; the chart, 200 changes more)
    assert size(base) < 300_000 and size(page) < 40_000 and size(chart) - size(base) < 60_000, \
        (size(base), size(page), size(chart))
    assert size(base) * 5 < size(whole), (size(base), size(whole))
    assert base["path_total"] > len(base["path"]) == its.PATH_SHOWN
    older = server.api(live, PATH, {"log": ["25"], "offset": ["25"]})      # an older page, asked when turned to
    assert [x["event"]["seq"] for x in older["log"]][0] == seqs[-1] - 1 and older["total"] == N


def test_a_poll_with_nothing_new_answers_nothing_new_without_folding(tmp_path, monkeypatch):
    p, live = busy(tmp_path)
    newest = server.api(live, PATH, {"log": ["25"]})["newest"]

    def no_fold(*a, **k):
        raise AssertionError("folded the item for a poll with nothing new")

    with monkeypatch.context() as m:
        m.setattr(its, "fold", no_fold)
        quiet = server.api(live, PATH, {"log": ["25"], "after": [str(newest)]})
    assert quiet["log"] == [] and quiet["newest"] == newest and size(quiet) < 200
    p.events.add("ticket.progressed", item="ticket/1", data={"count": N}, at=time.time() - 1)
    live2 = server.Live(p)
    got = server.api(live2, PATH, {"log": ["25"], "after": [str(newest)]})
    assert [x["event"]["data"]["count"] for x in got["log"]] == [N] and got["total"] == 1 and got["newest"] > newest
    assert got["log"][0]["changes"] == [{"field": "count", "path": "/count", "op": "replace", "before": N - 1, "after": N}]
