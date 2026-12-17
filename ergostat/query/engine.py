"""One request answered: each query asked of one of ergostat's two sources (``promql`` or ``sql``), the built-in kinds
through the query each generates (sources.py), grouped and capped, aggregated into the grid, transformed, and kept
under the query and the version of the data it read. Each answer of a built-in kind carries what it asked
(``compiled``: ``[{"source", "text"}]``)."""

from __future__ import annotations

import logging
import threading
import time
import weakref
from collections import OrderedDict
from dataclasses import replace

from .. import datasources
from ..datasources._interpolate import interpolate
from . import frames, graphs, sampling, shaped
from . import transforms as tf
from .buckets import Grid, grid
from .parse import FROM_START, RATE_PER, Query, Refused, SourceQuery, decode, parse
from .sources import READERS, Read, Unanswerable, bucketed, series_grid

MOST_GROUPS = 12
OTHER = "other"
LIVE_EVERY = 5.0            # a window ending now ends on a multiple of this: requests in between share an answer
MOST_CELLS = 400_000        # values kept in the cache, in all
REQUEST_SECONDS = 10.0      # a request stops starting queries after this: what is left answers that it was not read
BUSY = "busy: this request ran past"   # (what each such answer says: marked error_kind busy, asked again by the page)
LOG_READS = 4               # distinct reads of the event log one request may make (graphs.py)
LOG_AT_ONCE = 2             # reads of the event log at once, in all: the web server's workers are never all held by them
log = logging.getLogger("ergostat")


def _cells(value) -> int:
    """How many values an answer holds, whatever its shape: every number, word and null in it, at any depth (a table's
    rows, a graph's nodes and edges, a log's events, a series' points), and one for each text beyond 64 characters.
    Counted were only a series' and a frequency's lists, so a model query's table, graph or log was one cell: kept by
    the hundred thousand under MOST_CELLS, one per poll as the record moved, it grew a long run's page server ~15 MB
    a minute."""
    n, stack = 0, [value]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            stack.extend(x.values())
        elif isinstance(x, (list, tuple)):
            stack.extend(x)
        else:
            n += 1 + (len(x) // 64 if isinstance(x, str) else 0)
    return max(1, n)


class Kept:
    """Answers by query and data version, the least recently used dropped past ``MOST_CELLS`` values."""

    def __init__(self):
        self.lock = threading.Lock()
        self.got: OrderedDict = OrderedDict()
        self.cells = 0
        self.asking: dict = {}                       # what is being answered now, by key: an Event set when it is kept
        self.log_gate = threading.BoundedSemaphore(LOG_AT_ONCE)

    def get(self, key):
        with self.lock:
            v = self.got.get(key)
            if v is not None:
                self.got.move_to_end(key)
            return v

    def claim(self, key):
        """None: this caller answers ``key`` (and calls ``done``); else the Event another caller answering it sets."""
        with self.lock:
            ev = self.asking.get(key)
            if ev is None:
                self.asking[key] = threading.Event()
            return ev

    def done(self, key) -> None:
        with self.lock:
            ev = self.asking.pop(key, None)
        if ev is not None:
            ev.set()

    def put(self, key, value: dict) -> None:
        size = _cells(value)
        with self.lock:
            if key in self.got:
                return
            self.got[key] = (value, size)
            self.cells += size
            while self.cells > MOST_CELLS and len(self.got) > 1:
                _, (_, n) = self.got.popitem(last=False)
                self.cells -= n


class Work:
    """One request's budget: a deadline, and a few reads of the event log (by ergostat's own graphs: graphs.py)."""

    def __init__(self, kept: Kept):
        self.deadline = time.monotonic() + REQUEST_SECONDS
        self.gate = kept.log_gate
        self.read: dict = {}

    def late(self) -> bool:
        return time.monotonic() > self.deadline

    def charge(self, key, log: bool) -> None:
        """A read of the record made by another maker (graphs.py): never started past the deadline, and, of the event
        log, one of the request's ``LOG_READS``."""
        if self.late():
            raise Unanswerable(f"busy: this request ran past {REQUEST_SECONDS:g} s; try again")
        if log and key not in self.read:
            if len(self.read) >= LOG_READS:
                raise Unanswerable(f"busy: this request already read the event log {LOG_READS} times; ask for fewer event charts")
            self.read[key] = None

    def seconds(self) -> float:
        return self.deadline - time.monotonic()


_KEPT: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
_KEPT_LOCK = threading.Lock()


def _kept(live) -> Kept:
    with _KEPT_LOCK:
        got = _KEPT.get(live)
        if got is None:
            got = _KEPT[live] = Kept()
        return got


def capped(read: Read) -> tuple[dict, int]:
    """At most ``MOST_GROUPS`` groups, the largest, the rest added up as ``other``; and how many were folded in."""
    groups = read.rows if read.rows is not None else read.levels
    if len(groups) <= MOST_GROUPS:
        return groups, 0
    size = (lambda r: len(r)) if read.rows is not None else (lambda r: max((abs(x) for x in r if x is not None), default=0))
    ranked = sorted(groups, key=lambda n: (-size(groups[n]), n))
    keep, rest = ranked[:MOST_GROUPS], ranked[MOST_GROUPS:]
    out = {n: groups[n] for n in keep}
    if read.rows is not None:
        out[OTHER] = sorted((r for n in rest for r in groups[n]), key=lambda r: r[0])
    else:
        cols = zip(*(groups[n] for n in rest), strict=True)
        out[OTHER] = [None if all(x is None for x in c) else sum(x or 0.0 for x in c) for c in cols]
    return out, len(rest)


def _ordered(names, order: list[str]) -> list[str]:
    at = {n: i for i, n in enumerate(order)}
    return sorted(names, key=lambda n: (n == OTHER, at.get(n, len(at)), n))


def _before_record(values: list, g: Grid, first: float | None) -> list:
    """A bucket wholly before the record began holds nothing, not zero."""
    if first is None:
        return [None] * g.n
    return [None if g.start + (i + 1) * g.step <= first else v for i, v in enumerate(values)]


def _transformed(q: Query, read: Read, values: list, g: Grid) -> list:
    """Per second, for a rate: its unit of time is chosen over all the groups."""
    if q.transform == "delta":
        return tf.delta(values)
    if q.transform == "cumulative":
        return tf.cumulative(values)
    if q.transform == "moving_avg":
        return tf.moving_avg(values, q.window)
    if q.transform != "rate":
        return values
    if q.source == "series" and q.agg == "last":
        cut = g.spans[0] < g.step and read.before_t is not None
        return tf.counter_rate(values, g.spans, read.before, g.since - read.before_t if cut else 0.0)
    if q.source == "counts":
        return tf.plain_rate(tf.delta(values), g.spans)
    return tf.plain_rate(values, g.spans)


def _result(q: Query, read: Read, g: Grid, first: float | None) -> dict:
    groups, folded = capped(read)
    agg = read.agg or q.agg
    zero_fills = read.rows is not None and agg in ("count", "sum")
    names = _ordered(groups, read.order)
    if not names and not q.group_by and read.levels is None:
        names, groups = [q.field or q.measure or q.type or q.source], {q.field or q.measure or q.type or q.source: []}
    out = []
    for n in names:
        values = bucketed(groups[n], agg, g) if read.rows is not None else list(groups[n])
        if zero_fills:                                # nothing happened in a bucket: a sum of none is 0
            values = [0.0 if v is None else v for v in values]
        if zero_fills or q.source == "counts":
            values = _before_record(values, g, first)
        if read.read_from is not None:                # a bucket not wholly read is unknown, never a zero
            values = [None if g.start + i * g.step < read.read_from else v for i, v in enumerate(values)]
        out.append((n, _transformed(q, read, values, g)))
    unit = read.unit
    if q.transform == "rate":
        per = q.rate_per or tf.per_for([x for _, v in out for x in v])
        scale = RATE_PER[per]
        out = [(n, [None if x is None else x * scale for x in v]) for n, v in out]
        unit = f"{unit}/{tf.SHORT[per]}" if unit else f"/{tf.SHORT[per]}"
    got = {"id": q.id, "times": g.times, "step": g.step, "series": [{"name": n, "values": v} for n, v in out],
           "unit": unit, "capped": folded, "read_log": read.read_log, "compiled": read.compiled}
    if read.truncated:
        got["truncated"] = True
    if read.note:
        got["note"] = read.note
    return got


def _version(p, q: Query) -> tuple:
    ev = p.events
    if q.source == "series":
        m = p.measurements
        return ("m", m.version())
    return ("e", ev.generation() if hasattr(ev, "generation") else None, ev.last_seq() if hasattr(ev, "last_seq") else ev.count())


def _read(p, spec, q: Query, g: Grid, work: Work) -> Read:
    """What the query's generator asks of its source (sources.py), within what is left of the request's budget."""
    return READERS[q.source](p, spec, q, g, work.seconds())


def _one(live, p, q: Query, since: float, until: float, points: int, first: float | None,
         work: Work | None = None) -> dict:
    g = series_grid(p.measurements, q.series, since, until, points, q.bucket) if q.source == "series" else \
        grid(since, until, points, q.bucket)
    kept = _kept(live)
    key = (q, g.since, g.until, g.step, getattr(live, "mtime", None), _version(p, q))
    if (got := kept.get(key)) is not None:
        return got[0]
    work = work or Work(kept)
    if work.late():
        return {"id": q.id, "error": f"{q.source}: busy: this request ran past {REQUEST_SECONDS:g} s; try again",
                "read_log": False}
    spec = getattr(p.model, "spec", None)
    try:
        got = _result(q, _read(p, spec, q, g, work), g, first)
        got.update(sampling.scrapes(p.measurements, (q,), g.since, g.until))   # readings: sampled, known or not
    except Unanswerable as e:
        return {"id": q.id, "error": f"{q.source}: {e}", "read_log": False}
    except Exception as e:                            # one query's failure is its own: the others still answer
        log.warning("ergostat: query %s (%s) failed: %s", q.id, q.source, e)
        return {"id": q.id, "error": f"{q.source}: could not be read ({type(e).__name__}: {e})", "read_log": False}
    kept.put(key, got)
    return got


def _resolved(q: Query, by_id: dict[str, Query], refused: set[str]) -> Query:
    """Its X's query, in place of that query's id; the query it names must be a plain one in time."""
    if q.x is None or not isinstance(q.x.query, str):
        ref = q.x.query if q.x is not None else None
    else:
        if q.x.query == q.id:
            raise Unanswerable("its X cannot be itself")
        ref = by_id.get(q.x.query)
        if q.x.query in refused:
            raise Unanswerable(f"its X, query {q.x.query!r}, is itself refused")
        if ref is None:
            raise Unanswerable(f"its X names query {q.x.query!r}, which is not in this request")
        if isinstance(ref, SourceQuery):
            raise Unanswerable(f"its X, query {ref.id!r}, reads a data source; an X is one of ergostat's own queries")
        q = replace(q, x=replace(q.x, query=ref))
    if ref is not None and (ref.x is not None or ref.source == "frequency" or ref.agg == "ohlc"):
        raise Unanswerable(f"its X, query {ref.id!r}, must be a plain query in time")
    return q


def _versions(p, q: Query) -> tuple:
    if q.source == "frequency":
        return () if q.model else (_version(p, q.input), _version(p, q.output))
    return (_version(p, q), _version(p, q.x.query)) if q.x is not None and isinstance(q.x.query, Query) else (_version(p, q),)


def _build(a: shaped.Asking, q: Query, first) -> dict:
    if q.source == "frequency":
        return shaped.response(a, q)
    if q.agg == "ohlc":
        if q.x is not None:
            raise Unanswerable("candles need a time X")
        return shaped.ohlc(a, q, first)
    return {"query": shaped.paired, "field": shaped.by_field, "category": shaped.category, "bins": shaped.binned}[q.x.type](a, q)


def _shaped(live, p, q: Query, by_id: dict, refused: set, since: float, until: float, points: int, first: float | None,
            work: Work) -> dict:
    """A query that is not one value per time bucket: kept like the rest, and failing alone."""
    try:
        q = _resolved(q, by_id, refused)
        kept = _kept(live)
        key = ("shaped", q, since, until, points, getattr(live, "mtime", None), _versions(p, q))
        if (got := kept.get(key)) is not None:
            return got[0]
        if work.late():
            raise Unanswerable(f"busy: this request ran past {REQUEST_SECONDS:g} s; try again")
        spec = getattr(p.model, "spec", None)
        a = shaped.Asking(p, spec, since, until, points, lambda sub, n: _one(live, p, sub, since, until, n, first, work),
                          lambda sub, g: _read(p, spec, sub, g, work), work.seconds)
        got = _build(a, q, first)
        if a.compiled:                                # (asked here, not through a time answer: said all the same)
            got = {**got, "compiled": [*got.get("compiled", ()), *a.compiled]}
        if not q.model:                               # its values from series readings: sampled, known or not
            got = {**got, **sampling.scrapes(p.measurements, (q, q.input, q.output, getattr(q.x, "query", None)),
                                             since, until)}
    except Unanswerable as e:
        return {"id": q.id, "error": f"{q.source}: {e}", "read_log": False}
    except Exception as e:                            # one query's failure is its own: the others still answer
        log.warning("ergostat: query %s (%s) failed: %s", q.id, q.source, e)
        return {"id": q.id, "error": f"{q.source}: could not be read ({type(e).__name__}: {e})", "read_log": False}
    kept.put(key, got)
    return got


def _from_source(p, q: SourceQuery, since: float, until: float, points: int, work: Work, public: bool = False) -> dict:
    """A query in a data source's own language (``promql`` or ``sql``), asked of it through the server; never kept, its
    data having no version. Its scrape interval is not known; its range windows are read from a PromQL text."""
    spec, store = getattr(p.model, "spec", None), getattr(p, "measurements", None)
    try:
        got = datasources.query(spec, q.source, q.text, grid(since, until, points), work.deadline - time.monotonic(),
                                q.given, store=store, project=p, public=public, params=dict(q.params))
    except datasources.SourceError as e:
        return _refused(q, e)
    except Exception as e:                            # (its type only: the words may hold the source's address)
        log.warning("ergostat: query %s (source %s) failed: %s", q.id, q.source, type(e).__name__)
        return {"id": q.id, "error": f"{q.source}: could not be read ({type(e).__name__})", "read_log": False}
    promql = datasources.language(q.source) == "PromQL"
    words = {**datasources.promql_words(spec, dict(q.params), until - since), **q.given} if promql and q.params else q.given
    return {"id": q.id, **got, "scrape_s": None,
            "range_windows_s": sampling.windows(interpolate("PromQL", q.text, words)) if promql else None}
    #                                                   (read from the text as sent: a window may be a variable)


EVENTS = "events"           # the record's query language (eventquery.py): the third source, a log of the window's events
MOST_EVENTS = 200


def _events(p, q: SourceQuery, since: float, until: float, work: Work) -> dict:
    """An events-language query: the newest MOST_EVENTS events in the window it holds for, read through the record's
    index (eventquery.listed), never a scan; the page's words (``params``) and the dashboard's variables given as its
    ``$NAME``s, each a constant of its parse."""
    from ..eventquery import QueryError, listed
    if not q.text.strip():
        return {"id": q.id, "error": "events: the query text is empty; write it in the events language",
                "error_kind": "refused", "read_log": False}
    if work.late():
        return {"id": q.id, "error": f"events: busy: this request ran past {REQUEST_SECONDS:g} s; try again", "read_log": False}
    try:
        got = listed(p.events, q.text, spec=getattr(p.model, "spec", None), n=MOST_EVENTS, since=since, until=until,
                     given={**{k: [str(v)] for k, v in q.params if v is not None}, **q.given})
    except QueryError as e:
        return {"id": q.id, "error": f"events: {e}", "error_kind": "refused", "read_log": False}
    return {"id": q.id, "shape": "log", "events": got["events"], "total": got.get("total"), "read_log": False}


def _refused(q, e: datasources.SourceError) -> dict:
    return {"id": q.id, "error": f"{q.source}: {e}", "error_kind": e.kind, "read_log": False,
            **({"error_at": list(e.at)} if e.at else {}), **({"error_code": e.code} if e.code else {})}


def _graph(p, q: Query, since: float, until: float, past: bool, work: Work) -> dict:
    """One of ergostat's own graphs (graphs.py), failing alone."""
    try:
        return graphs.answer(p, q, since, until, past, work)
    except Unanswerable as e:
        return {"id": q.id, "error": f"graph: {e}", "read_log": False}
    except Exception as e:                            # one query's failure is its own: the others still answer
        log.warning("ergostat: query %s (graph) failed: %s", q.id, e)
        return {"id": q.id, "error": f"graph: could not be read ({type(e).__name__}: {e})", "read_log": False}


READER_REFUSED = datasources.READER
MODEL = "model"             # the model query (ergostat/modelquery): it writes the queries it asks, so a reader is answered


def _model(live, p, q: SourceQuery, since: float, until: float, points: int, past: bool, work: Work) -> dict:
    """A model query (modelquery/answer.py), its ``$WORD``s bound from the page's words (``params``: query/parse.py
    PARAMS, as SQL's ``:WORD``) and the dashboard's variables (``vars``: each its first value; none, as when all or
    none is chosen, ``ALL``: ``where PROP = $NAME`` then filters nothing), kept like the rest under the data's versions."""
    from ..modelquery import QueryError
    from ..modelquery.answer import answer as model_answer
    from ..modelquery.select import ALL
    if q.draft is not None:                          # a materialization's draft as tried: the model with it in, its own record
        from ..spec.trying import scratch
        if (dp := scratch(p, q.draft)) is None:
            return {"id": q.id, "error": f"model: draft {q.draft}: no longer kept (a try is kept 15 minutes): try it again",
                    "read_log": False}
        p = dp
    values: dict = {k: str(v) for k, v in q.params if v is not None}
    values.update({k: v[0] if v else ALL for k, v in q.vars})
    if _new_engine(q, values):
        return _slice_asked(live, p, q, values, since, until, past)
    ev, ms = p.events, getattr(p, "measurements", None)
    version = (ev.generation() if hasattr(ev, "generation") else None, ev.last_seq() if hasattr(ev, "last_seq") else None,
               ms.version() if hasattr(ms, "version") else None)
    kept = _kept(live)
    key = ("model", q.text, tuple(sorted(values.items())), since, until, points, getattr(live, "mtime", None), version,
           q.agg, q.draft, q.bare)
    if (got := kept.get(key)) is not None:
        return {"id": q.id, **got[0]}
    # the same query asked twice at once (the Query page's sections: a frame's count line and its panel) is answered
    # once: the second waits for the first's answer
    other = kept.claim(key)
    if other is not None:
        other.wait(max(0.0, work.seconds()))
        if (got := kept.get(key)) is not None:
            return {"id": q.id, **got[0]}
        other = kept.claim(key)                      # (the first failed or was not kept: asked here)
    try:
        return _model_asked(live, p, q, values, since, until, points, past, work, kept, key)
    finally:
        if other is None:
            kept.done(key)


def _new_engine(q: SourceQuery, values: dict) -> bool:
    """Whether the new engine answers: asked for it (``engine: slice``), or ``engine: auto`` (the Query page) and the
    new grammar reads the text strictly (slicequery.is_new); else the model query engine, as before."""
    if q.engine == "slice":
        return True
    if q.engine != "auto" or q.draft is not None:
        return False
    from ..slicequery import is_new
    from ..slicequery.api import bind
    return is_new(bind(q.text, {k: v for k, v in values.items() if isinstance(v, str)}))


def _slice_asked(live, p, q: SourceQuery, values: dict, since: float, until: float, past: bool) -> dict:
    """The new engine's answer (slicequery/api.py): the slice picture with no ``as``, else the rendering's data."""
    from ..slicequery.api import ask
    from ..slicequery.parse import QueryError as SliceError
    import re
    snap = None
    if re.search(r"\|\s*as\s+(dynamics|control)\b", q.text) and hasattr(live, "snapshot"):
        try:                                          # (only a diagram reads the state)
            snap = live.snapshot(p, until - since, until if past else None)
        except Exception:                             # (the diagrams then draw from the graph alone, said)
            snap = None
    try:
        got = ask(p, q.text, {k: v for k, v in values.items() if isinstance(v, str)}, since, until, live=live, snap=snap)
    except SliceError as e:
        return {"id": q.id, "error": f"query: {e}", "error_kind": "refused", "read_log": False}
    except Exception as e:                            # one query's failure is its own: the others still answer
        log.warning("ergostat: slice query %s failed: %s", q.id, e, exc_info=True)
        return {"id": q.id, "error": f"query: could not be answered ({type(e).__name__}: {e})", "read_log": False}
    return {"id": q.id, **got, "read_log": False}


def _model_asked(live, p, q: SourceQuery, values, since, until, points, past, work: Work, kept: Kept, key) -> dict:
    from ..modelquery import QueryError
    from ..modelquery.answer import answer as model_answer
    if work.late():
        return {"id": q.id, "error": f"model: busy: this request ran past {REQUEST_SECONDS:g} s; try again", "read_log": False}
    try:
        got = model_answer(live, p, q.text, values, since, until, points, work.deadline, past, agg=q.agg, bare=q.bare)
    except QueryError as e:
        at = e.at or (0, 0)
        line = q.text.count("\n", 0, at[0]) + 1
        column = at[0] - (q.text.rfind("\n", 0, at[0]) + 1) + 1
        return {"id": q.id, "error": f"model: {e.reason}", "error_kind": "refused", "error_span": list(at),
                "error_at": [line, column], "read_log": False}
    except Unanswerable as e:
        return {"id": q.id, "error": f"model: {e}", "read_log": False}
    except Exception as e:                            # one query's failure is its own: the others still answer
        log.warning("ergostat: model query %s failed: %s", q.id, e, exc_info=True)
        return {"id": q.id, "error": f"model: could not be answered ({type(e).__name__}: {e})", "read_log": False}
    # (a part of it not read for want of time (modelquery/ask.py: "busy: ... ran out of time") is not its answer: what
    # was left out would read as nothing recorded. Busy, never kept: the page asks it again, its panel still loading)
    if any("busy: this request ran out of time" in str(n) for n in got.get("notes") or ()):
        return {"id": q.id, "error": f"model: {BUSY} {REQUEST_SECONDS:g} s; try again", "error_kind": "busy", "read_log": False}
    got = {**got, "read_log": False}
    kept.put(key, got)
    if q.bare in ("plan", "plan-general") and not got.get("plan"):     # (not a bare slice: its answer is the plain query's too)
        kept.put(key[:-1] + (False,), got)
    return {"id": q.id, **got}


def answer(live, p, raw: str | None, reader: bool = False) -> dict:
    """``GET /api/query``: a malformed request raises ``BadQuery``; a query that is malformed or unanswerable says so in its
    result. ``reader``: anyone under a public name, whose queries in a source's own language are each refused, never
    sent; the built-in kinds still answer, each asking only the query it writes itself (SPEC §4d, §4e)."""
    asked = parse(decode(raw))
    now = time.time()
    until = asked.until if asked.until is not None else now // LIVE_EVERY * LIVE_EVERY
    first = p.events.first_time()
    # "Since start": anchored to the record's first moment (its earliest event, by its own time: itemindex.record_start),
    # a second before it so the window (from, to] holds that event, and a stopped instance's numbers hold still
    if asked.since == FROM_START:
        from ..spec.itemindex import record_start
        start = record_start(p)
        since = start - 1.0 if start is not None and start < until else until - 3600.0
    else:
        since = until - asked.since
    by_id = {q.id: q for q in asked.queries if isinstance(q, Query | SourceQuery)}
    refused = {q.id for q in asked.queries if isinstance(q, Refused)}
    work = Work(_kept(live))
    plain = lambda q: q.x is None and q.source != "frequency" and q.agg != "ohlc"   # noqa: E731
    out = {}
    for i, q in enumerate(asked.queries):
        out[i] = frames.framed(
            {"id": q.id, "error": q.error, "read_log": False} if isinstance(q, Refused)
            else _model(live, p, q, since, until, asked.points, asked.until is not None, work)
            if isinstance(q, SourceQuery) and q.source == MODEL
            else _reader_refused(q) if isinstance(q, SourceQuery) and reader
            else _events(p, q, since, until, work) if isinstance(q, SourceQuery) and q.source == EVENTS
            else _from_source(p, q, since, until, asked.points, work, reader) if isinstance(q, SourceQuery)
            else _graph(p, q, since, until, asked.until is not None, work) if q.source == "graph"
            else _one(live, p, q, since, until, asked.points, first, work) if plain(q)
            else _shaped(live, p, q, by_id, refused, since, until, asked.points, first, work), q, until - since)
    results = [out[i] for i in range(len(asked.queries))]
    for r in results:            # one not read for want of time: the page asks it again on its own (its panel still loading)
        if "error_kind" not in r and BUSY in str(r.get("error") or ""):
            r["error_kind"] = "busy"
    sampling.mixed(results)
    return {"now": now, "since": since, "until": until, "step": grid(since, until, asked.points).step, "results": results}


def _reader_refused(q) -> dict:
    return {"id": q.id, "error": f"{q.source}: {READER_REFUSED}", "error_kind": "refused", "error_code": "reader",
            "read_log": False}
