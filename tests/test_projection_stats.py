"""What a projection's objects look like, for its pages' panels (SPEC §4f, §5a; ergostat/spec/itemstats.py): each
field's distribution, its events over time by kind, its items in each state over time with its arrivals and finishes,
its time in each state, and how one item compares. A projection of thousands of objects: every answer is bounded (the
newest objects sampled, the window's minutes read), and an item's own answer no longer carries its events whole."""

import json
import time

import pytest

from ergostat import model as mdl
from ergostat.spec import dashboards as dash
from ergostat.spec import itemindex, itemstats
from ergostat.store import Project
from ergostat.web import server
from tests.test_dashboards import write

MODEL = """\
projections:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, doing, done]
      cost:
        type: number
        description: what it cost
      team:
        values: [core, web, ops]
      urgent: boolean
      meta: map
    events:
      ticket-opened:
        when: type == 'ticket.opened'
        '...': data
        state: set('open')
      ticket-started:
        when: type == 'ticket.started'
        state: set('doing')
      ticket-done:
        when: type == 'ticket.done'
        state: set('done')
"""
N = 3000


@pytest.fixture(scope="module")
def busy(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("stats")
    p = Project(mdl.load(write(tmp, MODEL)))
    t0 = time.time() - 6000
    evs = []
    for i in range(N):
        at = t0 + i
        evs.append({"type": "ticket.opened", "item": f"ticket/{i}", "at": at,
                    "data": {"cost": float(i % 100), "team": ("core", "web", "ops")[i % 3], "urgent": i % 10 == 0,
                             "meta": {"a": 1, **({"b": 2} if i % 2 else {})}}})
        evs.append({"type": "ticket.started", "item": f"ticket/{i}", "at": at + 60})
        if i % 2 == 0:
            evs.append({"type": "ticket.done", "item": f"ticket/{i}", "at": at + 60 + (300 if i % 4 else 1200)})
    p.events.add_many(evs)
    return p, server.Live(p)


def size(x) -> int:
    return len(json.dumps(x, default=str))


def test_the_fields_are_read_from_the_newest_objects_only(busy, monkeypatch):
    p, live = busy
    asked = []
    real = itemindex.Index.items
    monkeypatch.setattr(itemindex.Index, "items", lambda self, *a, **k: (asked.append(k.get("n")) if (a[:1] or [k.get("kind")])[0] == "ticket" and k.get("ids") is None
                                              else None) or real(self, *a, **k))
    itemstats._kept.clear()
    d = server.api(live, "projection-fields", {"projection": ["ticket"]})
    assert asked == [itemstats.SAMPLE]                                   # the newest SAMPLE, never every object
    assert d["objects"] == N and d["sampled"] == itemstats.SAMPLE
    by = {f["field"]: f for f in d["fields"]}
    assert by["state"]["values"] == ["open", "doing", "done"]
    cost = by["cost"]
    assert cost["type"] == "number" and cost["description"] == "what it cost" and cost["have"] == itemstats.SAMPLE
    assert cost["min"] == 0 and cost["max"] == 99 and cost["median"] is not None and len(cost["histogram"]) == 10
    assert {v for v, _ in by["team"]["top"]} == {"core", "web", "ops"} and by["team"]["values"] == ["core", "web", "ops"]
    assert by["urgent"]["booleans"]["true"] + by["urgent"]["booleans"]["false"] == itemstats.SAMPLE
    assert dict(by["meta"]["keys"])["a"] == itemstats.SAMPLE
    assert "values" not in d and size(d) < 20_000
    server.api(live, "projection-fields", {"projection": ["ticket"]})   # kept: nothing new folded, nothing read again
    assert len(asked) == 1


def test_events_over_time_are_the_window_minutes_counted_by_kind(busy):
    """The preset projection-events (its endpoint is gone: the panel is the preset's): the window's minutes counted
    by kind of event, from the index's per-minute counts, small whatever the record holds."""
    import base64

    from ergostat.query.presets import expand
    p, live = busy
    until = time.time()
    body = {"since": 7200.0, "until": until, "points": 60,
            "queries": expand({"preset": "projection-events", "projection": "ticket"})}
    q = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    [d] = server.api(live, "query", {"q": [q]})["results"]
    assert "error" not in d, d
    kinds = {s["name"]: round(sum(v or 0 for v in s["values"]) * d["step"] / 60) for s in d["series"]}
    assert kinds == {"ticket-opened": N, "ticket-started": N, "ticket-done": N // 2}
    assert d["step"] >= 60 and all(len(s["values"]) <= 61 for s in d["series"])
    assert size(d) < 20_000


def test_items_in_each_state_over_time_with_arrivals_and_finishes(busy):
    p, live = busy
    d = server.api(live, "items-flow", {"projection": ["ticket"], "points": ["60"], "since": ["2h"]})
    assert sum(d["arrived"]) == N and sum(d["done"]) == N // 2 and len(d["arrived"]) == 60 and d["bucket"] > 0
    assert d["finished_states"] == ["done"]


def test_time_in_each_state_from_the_newest_items_moves(busy):
    p, live = busy
    d = itemstats.stays(p, p.model.spec, "ticket")                      # (what item-compare places an item against)
    by = {r["state"]: r for r in d["states"]}
    assert by["open"]["p50"] == pytest.approx(60) and by["open"]["count"] <= itemstats.STAYS
    assert by["doing"]["p50"] in (300, 1200) and by["doing"]["p90"] == pytest.approx(1200)
    assert d["items"] == itemstats.STAYS


def test_an_item_compared_with_its_peers(busy):
    p, live = busy
    d = server.api(live, "item-compare", {"item": ["ticket/2996"]})      # cost 96: above most; done after 1200 s
    assert d["projection"] == "ticket"
    states = {r["state"]: r for r in d["states"]}
    assert states["doing"]["took"] == pytest.approx(1200) and states["doing"]["p90"] == pytest.approx(1200)
    assert "done" not in states                                          # a finished state: no time to compare
    fields = {x["field"]: x for x in d["fields"]}
    assert fields["cost"]["above_share"] > 0.9 and fields["team"]["share"] == pytest.approx(1 / 3, abs=0.02)
    assert "meta" not in fields
    open_ = server.api(live, "item-compare", {"item": ["ticket/2999"]})  # still doing: so far
    assert {r["state"]: r for r in open_["states"]}["doing"]["now"] is True


def test_an_items_answer_carries_no_events_whole_and_its_histogram_is_counted(busy):
    p, live = busy
    base = server.api(live, "items/ticket%2F0", {})
    assert base["record"] == [] and base["record_total"] == 3
    assert base["moves"][0].get("kind") == "ticket-opened"              # each move says its event
    b = server.api(live, "items/ticket%2F0", {"buckets": ["30"]})
    assert sum(sum(c) for c in b["counts"]) == 3 and b["total"] == 3 and len(b["counts"][0]) <= 30
    assert set(b["kinds"]) == {"ticket-opened", "ticket-started", "ticket-done"}


def test_a_busy_items_answer_is_small_without_its_events(tmp_path):
    from tests.test_item_history_paged import PATH, busy as busy_item
    p, live = busy_item(tmp_path)
    base = server.api(live, PATH, {})
    whole = server.api(live, PATH, {"record": ["all"]})
    assert base["record"] == [] and len(whole["record"]) == 500
    assert size(base) < 120_000 and size(whole) - size(base) > 100_000, (size(base), size(whole))
    b = server.api(live, PATH, {"buckets": ["30"]})
    assert b["total"] == 3000 and size(b) < 5_000


def test_the_kinds_are_declared_and_need_their_parameter():
    assert dash.KINDS["projection-fields"] >= {"projection"} and dash.NEEDS["projection-fields"] == "projection"
    for k in ("projection-events", "projection-states-over-time", "projection-arrivals", "projection-stays"):
        assert k not in dash.KINDS and k in dash.DELETED          # components and presets now (the inventory)
    assert dash.NEEDS["item-compare"] == "item"
