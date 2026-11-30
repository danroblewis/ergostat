"""What a projection's objects look like, read for its pages' panels (SPEC §4f, §5a): each field's distribution across
its objects (``projection-fields``), its events per time bucket by kind (``projection-events``, ``item-events-histogram``),
how long its items stay in each state (``projection-stays``), and how one item compares with its peers
(``item-compare``).

Every answer is bounded, whatever the record holds: the fields are read from the item index's table of folded objects,
the newest ``SAMPLE`` of them when there are more (and the answer says so); the events from the index's per-minute
counts (``kind_events``) over the window alone; the stays from the index's moves of the newest ``STAYS`` items. Each is
kept while the index has folded nothing new (``_kept``), so a page polling it costs one lookup."""

from __future__ import annotations

import math
import statistics
import threading
import time
from collections import Counter, OrderedDict

from . import items as its

SAMPLE = 2000          # folded objects read for the fields' distributions, the newest first
STAYS = 2000           # items whose moves are read for the time in each state, the newest first
TOP = 8                # a field's commonest values shown
KEYS = 8               # a map's commonest keys shown
BUCKETS = 10           # a number's histogram
PEERS = 5              # an item is placed among its peers only when at least this many have the field
KEPT = 64              # answers kept, the latest asked
# the bucket sizes an events histogram uses, in seconds (ItemCharts.tsx says each in words)
SIZES = (1, 5, 15, 30, 60, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800, 2592000)

_kept: OrderedDict = OrderedDict()
_lock = threading.Lock()


def _cached(key: tuple, make):
    with _lock:
        if key in _kept:
            _kept.move_to_end(key)
            return _kept[key]
    got = make()
    with _lock:
        _kept[key] = got
        while len(_kept) > KEPT:
            _kept.popitem(last=False)
    return got


def _index(p, spec, k):
    return its._index(p.events, spec, its.asks_transcript([k]))


def _version(ix) -> tuple:
    return (id(ix), getattr(ix, "gen", None), getattr(ix, "seq", None))


def bucket_size(span: float, n: int) -> int:
    """The smallest round size that covers ``span`` in at most ``n`` buckets."""
    return next((s for s in SIZES if s * n >= span), SIZES[-1])


def _buckets(kinds: list[str], per: dict[str, dict[int, int]], start: float, size: int, m: int) -> dict:
    return {"start": start, "size": size, "kinds": kinds,
            "counts": [[per[k].get(i, 0) for i in range(m)] for k in kinds]}


# ---- events over time

def projection_events(p, spec, kind: str, since: float, until: float, n: int = 60) -> dict | None:
    """The projection's events in the window per round time bucket (``n`` at most), by kind of event (its kind that took
    each, else the type): ``{start, size, kinds, counts, total}``, from the index's per-minute counts. None: no such
    projection."""
    k = its.kinds_of(spec).get(kind)
    if k is None:
        return None
    size = max(60, bucket_size(until - since, n))     # (counted per minute: no bucket smaller)
    start = math.floor(since / size) * size
    m = max(1, math.ceil((until - start) / size))
    ix = _index(p, spec, k)
    if ix is None:                                      # a record kept nowhere on disk: its events read, as few as asked
        per: dict[str, dict[int, int]] = {}
        for e in p.events.query(n=20000, since=since, until=until):
            if e["type"] == its.SNAPSHOT or not k.reads(e):
                continue
            ek = k.kind_of(e) if k.handlers is not None and not e["type"].startswith("ergostat.") else None
            name = ek.name if ek is not None else "(the remainder)" if k.left_over(e) else e["type"]
            b = min(m - 1, int((e["time"] - start) // size))
            per.setdefault(name, {})[b] = per.setdefault(name, {}).get(b, 0) + 1
        kinds = sorted(per, key=lambda x: (-sum(per[x].values()), x))
    else:
        with ix.lock:
            kinds, per = ix.kind_events(kind, start, until, size)
    out = _buckets(kinds, per, start, size, m)
    return {"projection": kind, "since": since, "until": until, **out,
            "total": sum(sum(c) for c in out["counts"])}


def item_events(events, spec, id: str, kind: str | None = None, until: float | None = None, n: int = 30) -> dict | None:
    """An item's own events (not its transcript's lines) per round time bucket from its first to its last (``n`` at
    most), by kind of event: ``{start, size, kinds, counts, total}``; None when nothing is recorded about it."""
    k = its.projection(spec, id, kind)
    if kind is not None and k is None:
        return None
    evs = [e for e in its.events_for(events, k, id, until, spec=spec) if not e["type"].startswith("claude.") and e["type"] != its.SNAPSHOT]
    if not evs:
        return None
    lo, hi = min(e["time"] for e in evs), max(e["time"] for e in evs)
    size = next((s for s in SIZES if s * (n - 1) >= hi - lo), SIZES[-1])
    start = math.floor(lo / size) * size
    m = max(1, math.floor((hi - start) / size) + 1)
    per: dict[str, dict[int, int]] = {}
    for e in its._kinds_named(k, evs):
        name = e.get("kind") or e["type"]
        b = min(m - 1, int((e["time"] - start) // size))
        per.setdefault(name, {})[b] = per.setdefault(name, {}).get(b, 0) + 1
    kinds = sorted(per, key=lambda x: (-sum(per[x].values()), x))
    return {"id": id, "projection": k.name if k else None, **_buckets(kinds, per, start, size, m), "total": len(evs)}


# ---- fields

def _sample(p, spec, k) -> tuple[list, int]:
    """The newest ``SAMPLE`` folded objects, and how many there are."""
    ix = _index(p, spec, k)
    if ix is None:
        got = its.project(p.events, spec, k.name)
        got.sort(key=lambda i: -i.last)
        return got[:SAMPLE], len(got)
    with ix.lock:
        return ix.items(k.name, n=SAMPLE, moves=False), ix.total(k.name)


def _fields(p, spec, k) -> dict:
    from .workbench import distributions
    items, total = _sample(p, spec, k)
    rows = distributions(k, items)
    key = [str(x) for x in (k.key or [])]
    values: dict[str, list] = {}
    for r in rows:
        f = r["field"]
        d = k.declared.get(f)
        vals = [(it.state if f == "state" and k.states else it.fields.get(f)) for it in items]
        have = [v for v in vals if v is not None]
        values[f] = have
        if f == "state" and k.states:
            r.update(type="state", values=list(k.states), description="the state it is in")
        if d is not None:
            r["fold"] = d.fold + (f"({d.bound})" if d.bound else "")
            if d.description:
                r["description"] = d.description
            if d.type.base == "values":
                r["values"] = list(d.type.values)
        elif f in k.fold:
            r["fold"] = k.fold[f]
        if f in key:
            r["key"] = True
        nums = [v for v in have if isinstance(v, int | float) and not isinstance(v, bool)]
        if r.get("histogram") and nums and not isinstance(r.get("min"), str):
            r["median"] = statistics.median(nums)
        bools = [v for v in have if isinstance(v, bool)]
        if bools and len(bools) == len(have):
            r["booleans"] = {"true": sum(bools), "false": len(bools) - sum(bools)}
        maps = [v for v in have if isinstance(v, dict)]
        if maps:
            c = Counter(x for v in maps for x in v)
            r["keys"] = [[x, n] for x, n in c.most_common(KEYS)]
        lists = [len(v) for v in have if isinstance(v, list)]
        if lists:
            c = Counter(lists)
            r["lengths"] = [[x, n] for x, n in c.most_common(KEYS)]
    return {"projection": k.name, "objects": total, "sampled": len(items), "fields": rows, "values": values}


def fields(p, spec, kind: str) -> dict | None:
    """Each field of the projection (its declared ones first: type, values, fold, description, key or computed) and
    what its folded objects hold: how many have it, and its distribution (``workbench.distributions``: a number's
    histogram with its median, a time's earliest and latest, a text's commonest values, true and false, a map's
    commonest keys, a list's lengths). Over the newest ``SAMPLE`` objects (``sampled`` of ``objects``)."""
    k = its.kinds_of(spec).get(kind)
    if k is None:
        return None
    got = _kept_fields(p, spec, k)
    return {x: v for x, v in got.items() if x != "values"}


def _kept_fields(p, spec, k) -> dict:
    ix = _index(p, spec, k)
    if ix is None:
        return _fields(p, spec, k)
    return _cached(("fields", k.name, _version(ix)), lambda: _fields(p, spec, k))


# ---- time in each state

def _pct(xs: list[float], q: float) -> float:
    """The ``q`` quantile of sorted ``xs`` (nearest rank)."""
    return xs[min(len(xs) - 1, max(0, math.ceil(q * len(xs)) - 1))]


def _stays(p, spec, k, until: float | None) -> dict:
    from .finished import finish_of
    ix = _index(p, spec, k)
    if ix is None:
        got: dict[str, list[float]] = {}
        for it in sorted(its.project(p.events, spec, k.name, until=until), key=lambda i: -i.last)[:STAYS]:
            for a, b in zip(it.moves, it.moves[1:], strict=False):
                if a["to"] is not None:
                    got.setdefault(a["to"], []).append(max(0.0, b["time"] - a["time"]))
        done, read = [], None
    else:
        with ix.lock:
            done = finish_of(spec, k.name, ix.left(k.name))["finished"]
            got = ix.stays(k.name, STAYS, done, until=until)[0]
            read = min(STAYS, ix.total(k.name))
    order = [s for s in k.states if s in got] + sorted(s for s in got if s not in k.states)
    rows = []
    for s in order:
        xs = sorted(got[s])
        rows.append({"state": s, "count": len(xs), "p50": _pct(xs, 0.5), "p90": _pct(xs, 0.9), "max": xs[-1],
                     "mean": sum(xs) / len(xs)})
    return {"projection": k.name, "states": rows, "finished_states": done, "items": read, "most": STAYS}


def stays(p, spec, kind: str, until: float | None = None) -> dict | None:
    """How long the projection's items stayed in each state they left: per state, how many stays, the median (p50), the
    90th percentile, the longest and the mean, over the moves of its newest ``STAYS`` items (``until``: as of then)."""
    k = its.kinds_of(spec).get(kind)
    if k is None:
        return None
    ix = _index(p, spec, k)
    if ix is None:
        return _stays(p, spec, k, until)
    return _cached(("stays", k.name, until, _version(ix)), lambda: _stays(p, spec, k, until))


# ---- one item among its peers

def _placed(f: str, v, peers: list, row: dict) -> dict | None:
    """Where ``v`` stands among ``peers``' values of ``f``: a number above what share of them, a text's or a boolean's
    share among them; None when it says nothing (too few peers, every peer alike, a value each has its own)."""
    if len(peers) < PEERS or isinstance(v, dict | list):
        return None
    if isinstance(v, int | float) and not isinstance(v, bool):
        nums = [x for x in peers if isinstance(x, int | float) and not isinstance(x, bool)]
        if len(nums) < PEERS or min(nums) == max(nums) or isinstance(row.get("min"), str):
            return None
        below = sum(1 for x in nums if x < v)
        same = sum(1 for x in nums if x == v)
        return {"field": f, "value": v, "as": "number", "below": below, "same": same, "peers": len(nums),
                "above_share": below / len(nums), "median": statistics.median(nums), "min": min(nums), "max": max(nums)}
    if isinstance(v, str | bool):
        c = Counter(x if isinstance(x, str | bool) else None for x in peers)
        c.pop(None, None)
        if len(c) < 2 or c[v] <= 1 and len(c) > len(peers) / 2:
            return None                                      # all alike, or a value of its own (an id, a title)
        rank = 1 + sum(1 for x, n in c.items() if n > c[v])
        return {"field": f, "value": v, "as": "boolean" if isinstance(v, bool) else "text", "same": c[v],
                "peers": sum(c.values()), "share": c[v] / sum(c.values()), "rank": rank, "distinct": len(c)}
    return None


def compare(p, spec, id: str, kind: str | None = None, now: float | None = None) -> dict | None:
    """How item ``id`` compares with its projection's other items: its time in each state it has been in (the last so
    far, when it is still there) beside the projection's p50 and p90 there (``stays``), and each of its fields whose
    place among its peers says something (``_placed``), over the same objects as ``fields``. None: nothing about it."""
    k = its.projection(spec, id, kind)
    if k is None:
        return None
    ix = _index(p, spec, k)
    if ix is not None:
        with ix.lock:
            got = ix.items(k.name, ids=[id])
    else:
        got = [i for i in its.project(p.events, spec, k.name) if i.id == id]
    if not got:
        return None
    it = got[0]
    now = time.time() if now is None else now
    spent: dict[str, float] = {}
    visits: Counter = Counter()
    mv = sorted(it.moves, key=lambda m: m["time"])
    for i, m in enumerate(mv):
        if m["to"] is None:
            continue
        end = mv[i + 1]["time"] if i + 1 < len(mv) else None
        if end is None:
            continue
        spent[m["to"]] = spent.get(m["to"], 0.0) + max(0.0, end - m["time"])
        visits[m["to"]] += 1
    st = stays(p, spec, k.name) or {"states": []}
    by = {r["state"]: r for r in st["states"]}
    current = mv[-1]["to"] if mv else it.state
    finished = set(st.get("finished_states") or [])
    rows = []
    for s in [x for x in k.states if x in spent or x == current] + sorted(x for x in spent if x not in k.states):
        if s in finished:
            continue
        r = by.get(s)
        so_far = s == current and mv
        took = spent.get(s, 0.0) + (max(0.0, now - mv[-1]["time"]) if so_far else 0.0)
        rows.append({"state": s, "took": took, "now": bool(so_far), "visits": visits[s] + (1 if so_far else 0),
                     **({"p50": r["p50"], "p90": r["p90"], "count": r["count"]} if r else {})})
    fs = _kept_fields(p, spec, k)
    placed = []
    for r in fs["fields"]:
        f = r["field"]
        if f == "state" or r.get("key"):
            continue
        v = it.fields.get(f)
        if v is None:
            continue
        x = _placed(f, v, fs["values"].get(f, []), r)
        if x is not None:
            placed.append(x)
    return {"id": id, "projection": k.name, "state": it.state, "states": rows, "fields": placed,
            "objects": fs["objects"], "sampled": fs["sampled"], "stays_items": st.get("items")}
# ---- runs (ergostat.run): how its blocks' runs went

RUN_HIST = 12          # a block's durations histogram


def _hist(xs: list[float], n: int = RUN_HIST) -> list[list]:
    """``xs`` (sorted) in ``n`` equal buckets from its least to its most: ``[lo, hi, count]`` each."""
    if not xs:
        return []
    lo, hi = xs[0], xs[-1]
    if hi <= lo:
        return [[lo, hi, len(xs)]]
    w = (hi - lo) / n
    out = [[lo + i * w, lo + (i + 1) * w, 0] for i in range(n)]
    for x in xs:
        out[min(n - 1, int((x - lo) / w))][2] += 1
    return out


def _runs(p, spec, k, since: float, until: float, n: int) -> dict:
    items, total = _sample(p, spec, k)
    size = bucket_size(max(1.0, until - since), n)
    start = since - since % size
    m = max(1, math.ceil((until - start) / size))
    outcomes: dict[str, list[int]] = {}
    blocks: dict[str, dict] = {}
    for it in items:
        f = it.fields or {}
        block = str(f.get("block") or (it.id.split("/")[1] if it.id.count("/") >= 2 else "?"))
        outcome = str(f.get("outcome") or it.state or "running")
        b = blocks.setdefault(block, {"block": block, "runs": 0, "outcomes": Counter(), "seconds": [], "cost": 0.0,
                                      "costed": 0, "last": 0.0})
        b["runs"] += 1
        b["outcomes"][outcome] += 1
        b["last"] = max(b["last"], it.last)
        s = f.get("seconds")
        if isinstance(s, int | float) and not isinstance(s, bool) and s >= 0:
            b["seconds"].append(float(s))
        c = f.get("cost_usd")
        if isinstance(c, int | float) and not isinstance(c, bool):
            b["cost"] += float(c)
            b["costed"] += 1
        if since <= it.first <= until:
            outcomes.setdefault(outcome, [0] * m)[min(m - 1, int((it.first - start) // size))] += 1
    rows = []
    for b in sorted(blocks.values(), key=lambda b: (-b["runs"], b["block"])):
        xs = sorted(b["seconds"])
        rows.append({"block": b["block"], "runs": b["runs"], "outcomes": dict(b["outcomes"].most_common()),
                     "last": b["last"], "seconds": {"p50": _pct(xs, 0.5), "p90": _pct(xs, 0.9), "max": xs[-1],
                                                    "histogram": _hist(xs)} if xs else None,
                     "cost_usd": round(b["cost"], 6) if b["costed"] else None})
    order = sorted(outcomes, key=lambda o: (OUTCOMES.index(o) if o in OUTCOMES else len(OUTCOMES), o))
    return {"projection": k.name, "objects": total, "sampled": len(items), "since": since, "until": until,
            "size": size, "times": [start + i * size for i in range(m)],
            "outcomes": {o: outcomes[o] for o in order}, "blocks": rows}


OUTCOMES = ("ran", "running", "stopped", "held", "timed-out", "failed")


def runs(p, spec, since: float, until: float, n: int = 30) -> dict | None:
    """The runs of every block (``ergostat.run``, SPEC §9.1), as a system's Overview reads them: how many started in
    each time bucket by how they ended (ran, failed, timed-out, stopped, still running), and per block its runs, their
    outcomes, its durations (p50, p90, the longest, a histogram) and what they cost. Over the newest ``SAMPLE`` runs the
    item index keeps (each block's newest ``runitems.KEPT``), so bounded whatever the record holds."""
    from .runitems import RUN
    k = its.kinds_of(spec).get(RUN)
    if k is None:
        return None
    ix = _index(p, spec, k)
    if ix is None:
        return _runs(p, spec, k, since, until, n)
    span = round(until - since)
    return _cached(("runs", _version(ix), span // 60, round(until) // 60, n), lambda: _runs(p, spec, k, since, until, n))
