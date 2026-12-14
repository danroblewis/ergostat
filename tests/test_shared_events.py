"""The item index's shared-event counts (``shared_events``; docs/proposals/model-algebra.md 10.3, 10.5, D15) and the
coupling readers that read them (modelquery/coupling.py): on a generated record, every count equals a brute-force
count over the record (each event routed as the fold routes it), as events arrive, after a prune, and built again; a
window reads its minutes only, and as much whatever the record before it holds."""

from __future__ import annotations

import random
import textwrap
from collections import Counter

from ergostat import model as mdl
from ergostat.modelquery.coupling import Coupling, metrics_of
from ergostat.spec import itemindex
from ergostat.spec import items as its
from ergostat.store import Project

T0 = 1_700_000_040.0            # (a minute's start)

MODEL = """\
systems:
  left:
    description: the jobs
  right:
    description: the a-jobs, looked at again
materializations:
  job:
    system: left
    query: key.startswith('job/')
  alpha:
    system: right
    query: key.startswith('job/a')
  ab:
    system: right
    query: key.startswith('job/ab')
  other:
    system: left
    query: key.startswith('other/')
stocks:
  queue:
    system: left
    sensor:
      query: {source: promql, promql: 'sum(rate(jobs_waiting_total{team="x"}[5m])) by (team)'}
  backlog:
    system: right
    sensor:
      query: {source: promql, promql: 'jobs_waiting_total + on(team) group_left jobs_cap'}
  done:
    system: right
flows:
  hand-over:
    system: left
    from: queue
    to: done
auxiliaries:
  pressure:
    system: right
    driven-by: +stock.queue
    equation: stock.queue * 2
blocks:
  pusher:
    type: program
    system: left
    run: "true"
  puller:
    type: program
    system: right
    run: "true"
"""

IDS = ("job/a1", "job/ab2", "job/b3", "other/x", "job/abc", None)
SOURCES = ("pusher", "pusher/run-7", "puller", "feed", None)


def _project(tmp_path) -> Project:
    (tmp_path / "ergostat.yaml").write_text(MODEL)
    return Project(mdl.load(tmp_path))


def _record(r: random.Random, n: int, t0: float = T0, step: float = 7.0) -> list[dict]:
    out, t = [], t0
    for i in range(n):
        t += r.random() * step
        e = {"id": f"e{t0:.0f}-{i}", "at": t, "type": r.choice(["job.moved", "job.noted"])}
        item, src = r.choice(IDS), r.choice(SOURCES)
        if item:
            e["item"] = item
        if src:
            e["source"] = src
        out.append(e)
    return out


def _brute(p, since: float, until: float) -> Counter:
    """Every event of the window in the record, routed as the fold routes it: (source's block, materializations) -> n."""
    got: Counter = Counter()
    lo = since // 60 * 60
    for e in p.events.query(n=None):
        if not lo <= e["time"] // 60 * 60 <= until:
            continue
        ks = frozenset(k.name for k, _ in its.routes(p.model.spec, e) if k is not None)
        got[(str(e.get("source") or "").split("/", 1)[0], ks)] += 1
    return got


def _table(p, since: float, until: float) -> Counter:
    ix = itemindex.index_for(p.events, p.model.spec, False)
    return Counter({(src, ks): n for src, ks, n in ix.shared_counts(since, until)})


def test_the_counts_are_the_record_s_as_it_arrives_and_when_built_again(tmp_path):
    p = _project(tmp_path)
    evs = _record(random.Random(1), 3000)
    end = max(e["at"] for e in evs) + 60
    p.events.add_many(evs[:1000])
    assert _table(p, 0, end) == _brute(p, 0, end)
    p.events.add_many(evs[1000:])                     # followed: only what is new counted
    assert _table(p, 0, end) == _brute(p, 0, end)
    for lo, hi in ((T0 + 600, T0 + 3000), (T0 + 5000, T0 + 5001), (T0 + 7000, end)):   # windows, minute by minute
        assert _table(p, lo, hi) == _brute(p, lo, hi), (lo, hi)
    itemindex.reindex(p.events, p.model.spec)       # built again from the record: the same
    assert _table(p, 0, end) == _brute(p, 0, end)
    before = _table(p, 0, end)
    from ergostat.rollup import compact
    compact(p, now=end + p.storage.rollup_after)     # rolled up: what was counted is kept, as kind_events
    assert len(p.events.query(n=None)) < len(evs)
    assert _table(p, 0, end) == before
    # an event both job and alpha fold, and one of the three, are counted once each, under their set
    both = sum(n for (_, ks), n in _table(p, 0, end).items() if {"job", "alpha"} <= ks)
    assert both == sum(1 for e in evs if str(e.get("item") or "").startswith("job/a"))


def test_coupling_reads_the_events_signs_from_the_table(tmp_path):
    p = _project(tmp_path)
    evs = _record(random.Random(2), 2000)
    p.events.add_many(evs)
    end = max(e["at"] for e in evs) + 60
    c = Coupling(p.model, p.events)
    left = {"materialization.job", "materialization.other", "block.pusher", "stock.queue", "flow.hand-over"}
    right = {"materialization.alpha", "materialization.ab", "block.puller", "stock.backlog", "stock.done", "auxiliary.pressure"}
    ev = c.events(left, right, 0, end)
    a_ = {"job", "other"}
    b_ = {"alpha", "ab"}
    took = [(e, {k.name for k, _ in its.routes(p.model.spec, {**e, "time": e["at"]}) if k}) for e in evs]
    assert ev.a == sum(1 for _, ks in took if ks & a_)
    assert ev.b == sum(1 for _, ks in took if ks & b_)
    assert ev.shared == sum(1 for _, ks in took if ks & a_ and ks & b_) > 0
    assert ev.share == round(ev.shared / sum(1 for _, ks in took if ks & (a_ | b_)), 6)
    assert {(x["a"], x["b"]) for x in ev.parts} == {("materialization.job", "materialization.alpha"), ("materialization.job", "materialization.ab")}
    ex = c.explained(left, right, 0, end)
    src = lambda e: str(e.get("source") or "").split("/", 1)[0]            # noqa: E731
    assert ex.a == sum(1 for e, ks in took if src(e) == "pusher" and not ks & a_)
    assert ex.detail["a's by b"] == sum(1 for e, ks in took if src(e) == "pusher" and not ks & a_ and ks & b_)
    assert ex.b == sum(1 for e, ks in took if src(e) == "puller" and not ks & b_)
    assert ex.detail["b's by a"] == sum(1 for e, ks in took if src(e) == "puller" and not ks & b_ and ks & a_) > 0
    assert [s.sign for s in c.overlap(left, right, 0, end)] == ["events", "readings", "flows", "stocks", "explained"]


def test_the_graph_signs(tmp_path):
    p = _project(tmp_path)
    c = Coupling(p.model)
    left = {"stock.queue", "flow.hand-over", "block.pusher"}
    right = {"stock.backlog", "stock.done", "auxiliary.pressure"}
    rd = c.readings(left, right)
    assert [x["series"] for x in rd.parts] == ["promql:jobs_waiting_total"] and rd.share == 0.5
    fl = c.flows(left, right)
    assert [(x["flow"], x["way"]) for x in fl.parts] == [("flow.hand-over", "a to b")]
    st = c.stocks(left, right)
    assert [(x["stock"], x["way"], x["by"]) for x in st.parts] == [("stock.queue", "b uses a's", ["auxiliary.pressure"])]
    assert c.flows(left, left).shared == 0 and c.stocks(left, left).shared == 0     # nothing crosses a set itself


def test_metric_names_of_a_promql_text():
    assert metrics_of('sum(rate(a_total{x="b_total"}[5m])) by (team) / on(team) group_left c') == {"a_total", "c"}
    assert metrics_of("histogram_quantile(0.9, sum by (le) (rate(lat_bucket[1h:1m])))") == {"lat_bucket"}


def _rows_read(ix, since, until) -> int:
    """The rows of ``shared_events`` a window's read visits (SQLite's own count, through its plan's range)."""
    import math
    with ix.snapshot():
        return ix.db.execute("select count(*) from shared_events where at >= ? and at <= ?",
                             (math.floor(since / 60) * 60.0, until)).fetchone()[0]


def test_a_window_reads_its_minutes_whatever_the_record_before_it(tmp_path):
    """Cost: a fold adds one row per minute, source and set (not per materialization pair), and a window's read is a range
    of its minutes by the primary key, whatever the record before it holds."""
    p = _project(tmp_path)
    r = random.Random(3)
    last = T0
    sizes = []
    for _ in range(3):
        evs = _record(r, 20_000, t0=last, step=3.0)
        p.events.add_many(evs)
        last = max(e["at"] for e in evs)
        ix = itemindex.index_for(p.events, p.model.spec, False)
        with ix.snapshot():
            plan = " ".join(str(x) for x in ix.db.execute(
                "explain query plan select src, projs, sum(n) from shared_events where at >= ? and at <= ? group by 1, 2",
                (last - 3600, last)).fetchall())
        assert "SEARCH" in plan and "at>?" in plan.replace(" ", ""), plan
        sizes.append(_rows_read(ix, last - 3600, last))
        assert _table(p, last - 3600, last) == _brute(p, last - 3600, last)
    assert max(sizes) <= 61 * len(SOURCES) * 6, sizes                     # an hour's minutes x sources x sets, at most
    assert max(sizes) - min(sizes) <= max(sizes) // 4, sizes              # and about the same as the record grows
