"""What a materialization's objects look like, for its pages' panels (SPEC §4f, §5a; ergostat/spec/itemstats.py): each
field's distribution, its events over time by kind, its items in each state over time with its arrivals and finishes,
its time in each state, and how one item compares. A materialization of thousands of objects: every answer is bounded (the
newest objects sampled, the window's minutes read), and an item's own answer no longer carries its events whole."""

import json
import time

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.spec import dashboards as dash
from ergostat.spec import itemindex, itemstats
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


def ask(live, p, text: str) -> list[dict]:
    """A model query's rows, as maps (a table's answer)."""
    got = answer(live, p, text, {}, time.time() - 7200, time.time() + 5, 60, time.monotonic() + 20, False)
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r)) for r in got["rows"]]


def test_the_fields_are_read_from_the_newest_objects_only(busy, monkeypatch):
    p, live = busy
    asked = []
    real = itemindex.Index.items
    monkeypatch.setattr(itemindex.Index, "items", lambda self, *a, **k: (asked.append(k.get("n")) if (a[:1] or [k.get("kind")])[0] == "ticket" and k.get("ids") is None
                                              else None) or real(self, *a, **k))
    itemstats._kept.clear()
    d = itemstats.fields(p, p.model.spec, "ticket")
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
    itemstats.fields(p, p.model.spec, "ticket")      # kept: nothing new folded, nothing read again
    assert len(asked) == 1


def test_the_schema_says_each_fields_fold_description_and_what_its_objects_hold(busy):
    """What the materialization-fields kind drew (deleted): ``materialization P | as schema``'s rows carry each field's fold,
    description, from and unit (the model's) and ``holds`` (a number's min, median and max, a time's earliest and
    latest, true and false counted, a map's commonest keys, a list's lengths) and ``not its type``, from the same
    bounded answer (the newest 2,000 objects, kept until the index folds something new)."""
    p, live = busy
    by = {r["field"]: r for r in ask(live, p, "all | materialization ticket | as schema")}
    assert by["cost"]["description"] == "what it cost" and by["cost"]["fold"] == "replace"
    assert by["cost"]["holds"].startswith("min 0 · median") and by["cost"]["holds"].endswith("max 99")
    assert by["urgent"]["holds"].startswith("true ") and " · false " in by["urgent"]["holds"]
    assert by["meta"]["holds"].startswith(f"commonest keys: a ({itemstats.SAMPLE:,}), b (")
    assert by["team"]["not its type"] is None


def test_events_over_time_are_the_window_minutes_counted_by_kind(busy):
    """The preset materialization-events (its endpoint is gone: the panel is the preset's): the window's minutes counted
    by kind of event, from the index's per-minute counts, small whatever the record holds."""
    import base64

    from ergostat.query.presets import expand
    p, live = busy
    until = time.time()
    body = {"since": 7200.0, "until": until, "points": 60,
            "queries": expand({"preset": "materialization-events", "materialization": "ticket"})}
    q = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    [d] = server.api(live, "query", {"q": [q]})["results"]
    assert "error" not in d, d
    kinds = {s["name"]: round(sum(v or 0 for v in s["values"]) * d["step"] / 60) for s in d["series"]}
    assert kinds == {"ticket-opened": N, "ticket-started": N, "ticket-done": N // 2}
    assert d["step"] >= 60 and all(len(s["values"]) <= 61 for s in d["series"])
    assert size(d) < 20_000


def test_items_in_each_state_over_time_with_arrivals_and_finishes(busy):
    p, live = busy
    d = server.api(live, "items-flow", {"materialization": ["ticket"], "points": ["60"], "since": ["2h"]})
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
    """What the item-compare kind drew (deleted): ``item I | items | compare`` (its time in each state against its
    peers' p50 and p90, past the p90 said) and ``placed`` (its fields among its peers', in words)."""
    p, live = busy
    states = {r["state"]: r for r in ask(live, p, "all | item ticket/2996 | items | compare | as table")}
    assert states["doing"]["took"] == pytest.approx(1200) and states["doing"]["p90"] == pytest.approx(1200)
    assert states["doing"]["past"] is False and states["open"]["stays"] > 0
    assert "done" not in states                                          # a finished state: no time to compare
    fields = {x["field"]: x for x in ask(live, p, "all | item ticket/2996 | items | placed | as table")}
    assert fields["cost"]["placed"].startswith("96: above 9")
    assert fields["team"]["placed"].startswith("ops: as 33% of them")
    assert "meta" not in fields
    open_ = {r["state"]: r for r in ask(live, p, "all | item ticket/2999 | items | compare | as table")}
    assert open_["doing"]["now"] == "now"                                # still doing: so far
    with pytest.raises(Exception):
        ask(live, p, "all | materialization ticket | items | compare | as table")   # one item's, never many


def test_an_items_answer_carries_no_events_whole_and_its_histogram_is_counted(busy):
    p, live = busy
    base = server.api(live, "items/ticket%2F0", {})
    assert base["record"] == [] and base["record_total"] == 3
    assert base["moves"][0].get("kind") == "ticket-opened"              # each move says its event
    # its histogram: the model query's buckets (the ?buckets= endpoint went with item-events-histogram)
    b = _buckets(p, live, "ticket/0")
    assert sum(r[2] for r in b["rows"]) == 3 and {r[4] for r in b["rows"]} == {3}
    assert len({r[0] for r in b["rows"]}) <= 30
    assert {r[1] for r in b["rows"]} == {"ticket-opened", "ticket-started", "ticket-done"}


def _buckets(p, live, item):
    from ergostat.modelquery.answer import answer
    now = time.time()
    return answer(live, p, "all | item $item | items | buckets | as table", {"item": item}, now - 3600, now + 5,
                  60, time.monotonic() + 10, False)


def test_a_busy_items_answer_is_small_without_its_events(tmp_path):
    from tests.test_item_history_paged import PATH, busy as busy_item
    p, live = busy_item(tmp_path)
    base = server.api(live, PATH, {})
    whole = server.api(live, PATH, {"record": ["all"]})
    assert base["record"] == [] and len(whole["record"]) == 500
    assert size(base) < 120_000 and size(whole) - size(base) > 100_000, (size(base), size(whole))
    b = _buckets(p, live, "ticket/1")
    assert {r[4] for r in b["rows"]} == {3000} and size(b) < 20_000


def test_the_kinds_are_deleted_each_saying_the_panel_to_write():
    for k in ("materialization-events", "materialization-states-over-time", "materialization-arrivals", "materialization-stays",
              "materialization-fields", "item-compare"):
        assert k not in dash.KINDS and k in dash.DELETED          # components and presets now (the inventory)
