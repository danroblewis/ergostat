"""A query as asked: decoded, checked and bounded, or refused with words naming what is wrong."""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass, replace

from ..durations import parse_duration
from ..spec.item_sets import BadSet

SOURCES = ("items", "moves", "counts", "series", "events", "frequency", "graph")
DIAGRAMS = ("dependency", "process", "service")     # the graphs ergostat works out itself (graphs.py), by name
AGGS = ("count", "sum", "avg", "min", "max", "last", "p50", "p90", "p95", "p99", "ohlc")
NO_AGG = "none"            # each item counts by itself (an X of type field, or a category's spread)
TRANSFORMS = ("none", "rate", "delta", "cumulative", "moving_avg")
MEASURES = ("entries", "exits", "time_in_state")
RATE_PER = {"second": 1.0, "minute": 60.0, "hour": 3600.0, "day": 86400.0}
MOST_ENCODED = 48_000       # characters of ``q`` (an address must stay an address)
MOST_QUERIES = 64           # a page of 24 panels, a few queries each
MOST_POINTS = 1000
POINTS = 120
MOST_WINDOW = 400 * 86400.0
MOST_AVERAGED = 200         # buckets in a moving average
KEYS = {"id", "source", "projection", "field", "where", "group_by", "agg", "transform", "rate_per", "bucket", "window",
        "measure", "state", "series", "type", "first_only", "include_open", "x", "input", "output", "segments", "model",
        "diagram"}
DEFAULT_AGG = {"items": "sum", "moves": "count", "counts": "last", "series": "avg", "events": "count", "frequency": "avg",
               "graph": "count"}
X_KEYS = {"type", "query", "field", "by", "bins", "size", "color_by"}
X_TYPES = ("time", "query", "field", "category", "bins")
MOST_BINS = 200
BINS = 20
SEGMENTS = 4
MOST_SEGMENTS = 64


class BadQuery(BadSet):
    """A query that cannot be asked: answered 400 with these words."""


@dataclass(frozen=True)
class X:
    """A non-time X axis. ``query``: another query's id in this request, or the query itself."""
    type: str
    query: object = None
    field: str | None = None
    by: str | None = None
    bins: int = BINS
    size: str | None = None
    color_by: str | None = None


@dataclass(frozen=True)
class Query:
    id: str
    source: str
    agg: str
    transform: str = "none"
    kind: str | None = None
    field: str | None = None
    where: tuple = ()               # ((name, (value, ...)), ...)
    group_by: str | None = None
    rate_per: str | None = None
    bucket: float | None = None
    window: int = 5
    measure: str | None = None
    state: tuple | None = None
    series: str | None = None
    type: str | None = None
    x: X | None = None              # None: time
    input: Query | None = None      # frequency: what is put in, what comes out, or a goal's model
    output: Query | None = None
    segments: int = SEGMENTS
    model: str | None = None
    first_only: bool = False        # entries: only each item's first entry to the state, never a return to it
    include_open: bool = False      # time_in_state: also the items in the state now, at their age so far
    diagram: str | None = None      # graph: which of ergostat's own graphs (DIAGRAMS); ``projection`` narrows it to one projection


@dataclass(frozen=True)
class SourceQuery:
    """A query in a data source's own language (``{"source": "promql" | "sql", "text": ...}``; ergostat/datasources)."""
    id: str
    source: str
    text: str
    vars: tuple = ()        # a dashboard's variables it may use: (name, (value, ...)), ...
    params: tuple = ()      # the page's words it is asked with (PARAMS): (name, value), ...; SQL binds them
    agg: str | None = None  # a model query's series asked as candles (``ohlc``: a candlestick asks it, lib/forms.ts)
    draft: str | None = None   # a model query asked of a projection's draft as tried (spec/trying.py scratch), by its id
    bare: bool | str = False   # a model query as the Query page asks a bare slice (story 11): true, plan, or a section
    design: str | None = None  # a model query asked of a loop design (loopdesign/page.py): its name, or $design
    version: str | None = None  # ... at a step: a number, latest, or $version (none: the newest)
    move: str | None = None    # ... with a move typed and not made: a preview (``$move``)

    @property
    def given(self) -> dict:
        return {k: list(v) for k, v in self.vars}

    @property
    def bound(self) -> dict:
        """Every one of PARAMS by name, None when not asked with it (so ``:field is null`` reads a missing one)."""
        return {**dict.fromkeys(PARAMS), **dict(self.params)}


MOST_VARS, MOST_VAR_VALUES, MOST_VAR_VALUE = 8, 200, 200
BARE = (True, "plan", "member", "dynamics", "control", "process", "parts", "items", "readings", "events", "runs")
#      (modelquery/answer.py ASKED, written out: this module reads no model query's code)
DRAFT_ID = re.compile(r"^[0-9a-zA-Z_-]{1,64}$")    # a try's id (spec/trying.py): a bound value, never text of the query
# the words a page binds into a query (the Design Bible 5.2): SQL takes each as ``:name``, a bound parameter, never
# text written in; PromQL as ``$name``, written in by its rules (datasources/_interpolate.py). A fixed list: no other.
PARAMS = ("system", "projection", "item", "agent", "goal", "session", "field", "state", "n", "offset", "q", "sort",
          "finished", "slice")
# (slice: the page's address, which a model query's $slice reads as its page's query: docs/proposals/model-algebra.md
#  12.6, modelquery/slices.py)
# the page's own words, from its address (the rest a table's controls bind: B8, and finished: hide while a table's
# finished items are not shown): a query's ``:WORD`` (SQL) or ``$WORD`` (a
# model or an event query) reads the page's word itself, nothing written beside it; one the page has not is an error
ADDRESS = PARAMS[:6]


def source_params(v, who: str) -> tuple:
    """``params`` as asked: names of PARAMS, each a short text, a finite number or null."""
    if v is None:
        return ()
    if not isinstance(v, dict):
        raise BadQuery(f"{who}: params must be an object of the page's words ({', '.join(PARAMS)})")
    out = []
    for k, x in sorted(v.items()):
        if k not in PARAMS:
            raise BadQuery(f"{who}: params: {k!r} is not one of the words a query is asked with ({', '.join(PARAMS)})")
        ok = x is None or (isinstance(x, str) and len(x) <= MOST_VAR_VALUE) or (
            isinstance(x, int | float) and not isinstance(x, bool) and abs(x) < 1e15 and x == x)
        if not ok:
            raise BadQuery(f"{who}: params.{k}: a text of at most {MOST_VAR_VALUE} characters, or a number")
        out.append((k, x))
    return tuple(out)


def source_vars(v, who: str) -> tuple:
    """``vars`` as asked: an object of at most MOST_VARS names, each a list of at most MOST_VAR_VALUES short texts."""
    if v is None:
        return ()
    ok = isinstance(v, dict) and len(v) <= MOST_VARS and all(
        isinstance(k, str) and 0 < len(k) <= 64 and isinstance(x, list) and len(x) <= MOST_VAR_VALUES
        and all(isinstance(e, str) and len(e) <= MOST_VAR_VALUE for e in x) for k, x in v.items())
    if not ok:
        raise BadQuery(f"{who}: vars must be at most {MOST_VARS} names, each a list of at most {MOST_VAR_VALUES} "
                       f"texts of {MOST_VAR_VALUE} characters")
    return tuple(sorted((k, tuple(x)) for k, x in v.items()))


def _source_query(d: dict, id_: str, who: str, depth: int) -> SourceQuery:
    if depth:
        raise BadQuery(f"{who}: a data source's query cannot be an X, an input or an output")
    source, text = d.get("source"), d.get("text")
    keys = {"id", "source", "text", "vars", "params", *(("agg", "draft", "bare", "design", "version", "move") if source == "model" else ())}
    if extra := sorted(set(d) - keys):
        raise BadQuery(f"{who}: {extra[0]!r} is not a key of a data source's query (source, text, vars and params)")
    if d.get("agg") not in (None, "ohlc"):
        raise BadQuery(f"{who}: a model query's agg is ohlc (its series as candles), or none")
    if d.get("draft") is not None and not (isinstance(d["draft"], str) and DRAFT_ID.match(d["draft"])):
        raise BadQuery(f"{who}: a model query's draft is the id a try of a projection gave (POST /api/projections/try)")
    if d.get("bare") not in (None, False, *BARE):
        raise BadQuery(f"{who}: a model query's bare is true, plan, member or a section of the bare slice "
                       f"({', '.join(str(x) for x in BARE[3:])})")
    for k in ("design", "version", "move"):           # a loop design at a step (loopdesign/page.py): bound, never text
        v = d.get(k)
        if v is not None and not (isinstance(v, str) and 0 < len(v) <= (200 if k == "move" else 64)
                                  or isinstance(v, int) and not isinstance(v, bool)):
            raise BadQuery(f"{who}: a model query's {k} is a loop design's name (or $design) and its step (a number, "
                           f"latest, or $version)")
    if not isinstance(source, str) or not source or len(source) > 200:
        raise BadQuery(f"{who}: source is missing (promql or sql)")
    if not isinstance(text, str):
        raise BadQuery(f"{who}: text must be the query, in the source's own language")
    return SourceQuery(id_, source, text, source_vars(d.get("vars"), who), source_params(d.get("params"), who),
                       d.get("agg"), d.get("draft"), d.get("bare") or False,
                       None if d.get("design") is None else str(d["design"]),
                       None if d.get("version") is None else str(d["version"]),
                       None if d.get("move") is None else str(d["move"]))


@dataclass(frozen=True)
class Refused:
    """A query that cannot be asked: it answers with these words, and the others still answer."""
    id: str
    error: str


@dataclass(frozen=True)
class Asked:
    since: float                    # the window, in seconds back from ``until`` (FROM_START: from the record's first moment)
    until: float | None
    points: int
    queries: tuple[Query | SourceQuery | Refused, ...]


def decode(q: str | None) -> dict:
    """``q``, base64url of JSON (padded or not)."""
    if not q:
        raise BadQuery("query: q is missing (base64url of a JSON object)")
    if len(q) > MOST_ENCODED:
        raise BadQuery(f"query: q is {len(q)} characters, more than the {MOST_ENCODED} allowed")
    try:
        got = json.loads(base64.b64decode(q + "=" * (-len(q) % 4), altchars=b"-_", validate=True))
    except (binascii.Error, ValueError, RecursionError) as e:
        raise BadQuery("query: q is not base64url of JSON") from e
    if not isinstance(got, dict):
        raise BadQuery("query: q must be a JSON object")
    return got


def _word(d: dict, key: str, allowed, default, who: str) -> str:
    v = d.get(key)
    if v is None:
        return default
    if v not in allowed:
        raise BadQuery(f"{who}: {key} {v!r} is not one of {', '.join(allowed)}")
    return v


def _text(d: dict, key: str, who: str) -> str | None:
    v = d.get(key)
    if v is not None and (not isinstance(v, str) or not v or len(v) > 200):
        raise BadQuery(f"{who}: {key} must be a short text")
    return v


def _texts(v, what: str) -> tuple:
    v = [v] if isinstance(v, str | int | float) and not isinstance(v, bool) else v
    if not isinstance(v, list) or not v or len(v) > 64 or not all(isinstance(x, str | int | float) for x in v):
        raise BadQuery(f"{what} must be a value or a list of at most 64")
    return tuple(str(x) for x in v)


def _where(d: dict, who: str) -> tuple:
    w = d.get("where")
    if w is None:
        return ()
    if not isinstance(w, dict) or len(w) > 8:
        raise BadQuery(f"{who}: where must be an object of at most 8 fields")
    return tuple(sorted((str(k), _texts(v, f"{who}: where.{k}")) for k, v in w.items()))


def _bucket(d: dict, who: str) -> float | None:
    v = d.get("bucket")
    if v in (None, "auto"):
        return None
    try:
        got = parse_duration(v) if isinstance(v, str) else float(v)
    except (TypeError, ValueError) as e:
        raise BadQuery(f"{who}: bucket {v!r} is not auto or a duration") from e
    if isinstance(v, bool) or not 1 <= got <= MOST_WINDOW:
        raise BadQuery(f"{who}: bucket {v!r} is not auto or a duration")
    return got


def _x(d: dict, who: str, depth: int) -> X | None:
    v = d.get("x")
    if v is None:
        return None
    if not isinstance(v, dict):
        raise BadQuery(f"{who}: x must be an object with a type")
    if extra := sorted(set(v) - X_KEYS):
        raise BadQuery(f"{who}: x has {extra[0]!r}, which is not an x key")
    ty = _word(v, "type", X_TYPES, None, f"{who}: x")
    if ty is None:
        raise BadQuery(f"{who}: x.type is missing (one of {', '.join(X_TYPES)})")
    if ty == "time":
        return None
    ref = v.get("query")
    if isinstance(ref, dict):
        if depth:
            raise BadQuery(f"{who}: x.query cannot itself hold a query")
        ref = _query({"id": "x", **ref}, 0, depth + 1)
    elif ref is not None and (not isinstance(ref, str | int) or isinstance(ref, bool) or not str(ref) or len(str(ref)) > 64):
        raise BadQuery(f"{who}: x.query must be another query's id, or a query")
    elif ref is not None:
        ref = str(ref)
    bins = v.get("bins", BINS)
    if isinstance(bins, bool) or not isinstance(bins, int) or not 1 <= bins <= MOST_BINS:
        raise BadQuery(f"{who}: x.bins must be a whole number from 1 to {MOST_BINS}")
    got = X(ty, ref, _text(v, "field", f"{who}: x"), _text(v, "by", f"{who}: x"), bins,
            _text(v, "size", f"{who}: x"), _text(v, "color_by", f"{who}: x"))
    if ty == "query" and got.query is None:
        raise BadQuery(f"{who}: x.query is missing (the id of another query in this request)")
    if ty == "field" and not got.field:
        raise BadQuery(f"{who}: x.field is missing (a numeric field of the projection)")
    if ty == "category" and not got.by:
        raise BadQuery(f"{who}: x.by is missing (state, projection or a low-cardinality field)")
    if ty == "bins" and got.field and got.query is not None:
        raise BadQuery(f"{who}: x takes a field or a query to bin, not both")
    return got


def _frequency(d: dict, q: Query, who: str, depth: int) -> Query:
    if depth:
        raise BadQuery(f"{who}: a frequency response cannot be an input, an output or an X")
    segments = d.get("segments", SEGMENTS)
    if isinstance(segments, bool) or not isinstance(segments, int) or not 2 <= segments <= MOST_SEGMENTS:
        raise BadQuery(f"{who}: segments must be a whole number from 2 to {MOST_SEGMENTS}")
    model = d.get("model")
    if model is not None:
        goal = model.get("goal") if isinstance(model, dict) else None
        if not isinstance(goal, str) or not goal or len(goal) > 200:
            raise BadQuery(f"{who}: model must be {{\"goal\": name}}")
        if d.get("input") is not None or d.get("output") is not None:
            raise BadQuery(f"{who}: a model's response takes no input or output")
        return replace(q, model=goal, segments=segments)
    for side in ("input", "output"):
        if not isinstance(d.get(side), dict):
            raise BadQuery(f"{who}: {side} is missing (a query)")
    return replace(q, input=_query({"id": "input", **d["input"]}, 0, depth + 1),
                   output=_query({"id": "output", **d["output"]}, 0, depth + 1), segments=segments)


def _query(d, i: int, depth: int = 0) -> Query | SourceQuery:
    if not isinstance(d, dict):
        raise BadQuery(f"queries[{i}] must be an object")
    id_ = d.get("id", str(i))
    if not isinstance(id_, str | int) or isinstance(id_, bool) or len(str(id_)) > 64:
        raise BadQuery(f"queries[{i}]: id must be a short text")
    who = f"query {id_}"
    if "text" in d:
        return _source_query(d, str(id_), who, depth)
    if extra := sorted(set(d) - KEYS):
        raise BadQuery(f"{who}: {extra[0]!r} is not a query key")
    source = _word(d, "source", SOURCES, None, who)
    if source is None:
        raise BadQuery(f"{who}: source is missing (one of {', '.join(SOURCES)})")
    if source == "graph" or "diagram" in d:
        extra = sorted(set(d) - {"id", "source", "diagram", "projection"})
        if depth or source != "graph" or extra or d.get("diagram") not in DIAGRAMS:
            raise BadQuery(f"{who}: a graph is asked as {{source: graph, diagram: {' | '.join(DIAGRAMS)}, projection?}}, "
                           f"and is never an X, an input or an output" + (f"; {extra[0]!r} is not one of its keys" if extra else ""))
        return Query(id=str(id_), source=source, agg="count", kind=_text(d, "projection", who), diagram=d["diagram"])
    measure = _word(d, "measure", MEASURES, None, who)
    if source == "moves" and measure is None:
        raise BadQuery(f"{who}: measure is missing (one of {', '.join(MEASURES)})")
    x = _x(d, who, depth)
    default = "p50" if measure == "time_in_state" else DEFAULT_AGG[source]
    default = NO_AGG if x and x.type == "field" else "count" if x and x.type == "bins" else default
    agg = _word(d, "agg", (*AGGS, NO_AGG), default, who)
    if agg == NO_AGG and not (x and x.type in ("field", "category")):
        raise BadQuery(f"{who}: agg 'none' is only for an x of type field, where each point is one item, "
                       "or category, where each category answers with its items' spread")
    q = Query(id=str(id_), source=source, agg=agg, x=x,
              transform=_word(d, "transform", TRANSFORMS, "none", who), kind=_text(d, "projection", who),
              field=_text(d, "field", who), where=_where(d, who), group_by=_text(d, "group_by", who),
              rate_per=_word(d, "rate_per", tuple(RATE_PER), None, who), bucket=_bucket(d, who),
              window=_window(d, who), measure=measure,
              state=None if d.get("state") is None else _texts(d["state"], f"{who}: state"),
              series=_text(d, "series", who), type=_text(d, "type", who), first_only=_flag(d, "first_only", "entries", measure, who),
              include_open=_flag(d, "include_open", "time_in_state", measure, who))
    if source == "frequency":
        return _frequency(d, q, who, depth)
    if source == "items" and not q.field and x and x.type == "bins" and x.field:
        q = replace(q, field=x.field)
    if source == "items" and not q.field:
        raise BadQuery(f"{who}: field is missing (a numeric field of the projection)")
    if source == "series" and not q.series:
        raise BadQuery(f"{who}: series is missing (a metric's name)")
    return q


def _flag(d: dict, key: str, needs: str, measure: str | None, who: str) -> bool:
    v = d.get(key, False)
    if not isinstance(v, bool):
        raise BadQuery(f"{who}: {key} must be true or false")
    if v and measure != needs:
        raise BadQuery(f"{who}: {key} is for the measure {needs}")
    return v


def _window(d: dict, who: str) -> int:
    v = d.get("window", 5)
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MOST_AVERAGED:
        raise BadQuery(f"{who}: window must be a whole number of buckets, 1 to {MOST_AVERAGED}")
    return v


def _id_of(x, i: int) -> str:
    """The id its answer goes under, even for a query that is not well formed."""
    v = x.get("id", i) if isinstance(x, dict) else i
    return str(v) if isinstance(v, str | int) and not isinstance(v, bool) and len(str(v)) <= 64 else str(i)


FROM_START = 0.0        # Asked.since for since: "start": from the record's first moment (engine.answer reads it)


def _since(v) -> float:
    if v is None:
        return 86400.0
    if v == "start":
        return FROM_START
    try:
        got = parse_duration(v) if isinstance(v, str) else float(v)
    except (TypeError, ValueError) as e:
        raise BadQuery(f"query: since {v!r} is not a duration") from e
    if isinstance(v, bool) or not 1 <= got <= MOST_WINDOW:
        raise BadQuery(f"query: since {v!r} must be between 1 second and {int(MOST_WINDOW // 86400)} days")
    return got


def parse(d: dict) -> Asked:
    """The request, checked: one that is not well formed is refused whole, a query that is not answers with why."""
    until = d.get("until")
    if until is not None and (isinstance(until, bool) or not isinstance(until, int | float) or not 0 < until < 1e11):
        raise BadQuery("query: until must be a Unix time, or null for now")
    points = d.get("points", POINTS)
    if isinstance(points, bool) or not isinstance(points, int) or not 2 <= points <= MOST_POINTS:
        raise BadQuery(f"query: points must be a whole number from 2 to {MOST_POINTS}")
    qs = d.get("queries")
    if not isinstance(qs, list) or not qs:
        raise BadQuery("query: queries must be a list of at least one")
    got: list[Query | SourceQuery | Refused] = []
    seen: set[str] = set()
    for i, x in enumerate(qs):
        id_ = _id_of(x, i)
        if i >= MOST_QUERIES:
            got.append(Refused(id_, f"query {id_}: not answered, past the {MOST_QUERIES} queries one request may ask"))
        elif id_ in seen:
            got.append(Refused(id_, f"query {id_}: two queries have the same id"))
        else:
            try:
                got.append(_query(x, i))
            except BadQuery as e:
                got.append(Refused(id_, str(e)))
        seen.add(id_)
    got = tuple(got)
    return Asked(_since(d.get("since")), None if until is None else float(until), points, got)
