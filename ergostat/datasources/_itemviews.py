"""The views the SQL data source answers from (sql.py; SPEC §4e, *The SQL source*): documented, stable and read only,
over the item index (spec/itemindex.py), whose own tables are never readable. All item data is here: the built-in item
shortcuts (query/sources.py) are SQL over these views and nothing else.

- ``transitions(id, materialization, at, from_state, to_state, event, type)``: every move of every item; an arrival has no
  ``from_state``.
- ``item_fields(id, materialization, field, value)``: each item's fields now, one row a top-level field (a list or a map as JSON).
- ``item_spans(id, materialization, state, entered, left, entry, reason)``: one row per move of an item into a state: when it
  ``entered``, when it ``left`` (null while it is there: an open item's current span), ``entry`` (1 the first time it is
  in that state, 2 when it came back, ...) and ``reason``: the finished state the item ended in (null while it is open).
- the forecast as last worked out (numbers/forecast.py, never worked out for a query; a query naming one while there
  is none is refused with why): ``forecast_items`` one row an open item, and the aggregates by labels the model
  bounds, ``forecast_materializations`` (a materialization), ``forecast_stages`` (a materialization's state with open items) and ``forecast_groups``
  (a group's parent, at most ``forecast.MOST_GROUPS``). Each row says ``p50``, ``p90`` (Unix seconds), ``runs``, when
  it was ``computed``, the moment it is ``at``, its ``version``, ``estimate`` (1, or 0 with ``none``: why not); an
  item its ``basis`` ("block dev", "state review") and ``sample``, the record's runs or stays that is drawn from. A
  group also its counts (numbers/yields.py; null when not counted): ``members`` (its open members that can move, the
  parent not one), the expected number ``out`` and ``lost`` within the horizon and the ``yield``; ``forecast_group_by`` one row
  for each k-th member out (``n``): the date it is out by in half (``p50``) and nine tenths (``p90``) of the runs; and
  the functions ``GROUP_FUNCTIONS`` answer a group's counts by any date (``_group_functions``).
- ``item_list(id, materialization, state, first, last, entered, events, latest, arrived)``: every item of every materialization,
  as it is now; ``latest`` the type of its latest event (as the index keeps it while it folds). Two time bases, said
  plainly: ``first`` and ``last`` are when its first and its latest event were *recorded* (reached ergostat);
  ``arrived`` (its first move, into its first state) and ``entered`` (into the state it is in) are by its events' *own*
  time, the materialization's ``time:`` (a cloud event's ``data.time``), else when recorded too. So a backfill or a late
  delivery has ``arrived`` (and ``entered``) before ``first``: compare a time with one of its own base
  (``entered - arrived``: how long it took to reach its state), and the spans and ``transitions.at`` are own time too.
- ``item_numbers(id, materialization, field, at, value, delta)``: each change of an item's numeric field (the item fields shortcut).
- ``item_labels(id, materialization, label, value)``: what an item is labelled by for a filter or a group: ``state``, and each
  top-level field as a word (query/labels.py ``word``: an empty or missing one ``none``, a list or a map ``many``).
- ``item_state_groups(id, materialization, state_group)``: each item's stage in its group's progress (spec/grouptally.py), made in
  Python when a text names it.
- ``events(type, source, at, n)``: how many events of each type and source were recorded in the minute ending ``at``
  (every event, about an item or not, by its own time; transcript lines aside), as the index counts them as they
  arrive: ``select source, sum(n) as n from events where at > :since group by source`` is the events per source.
- ``item_links(id, materialization, relation, target, facts)``: each item's relations to other items (a relation field's, or
  one made by its events: ``from:``), and the facts a link made by an event keeps (JSON; null for a field's).
- ``association_counts(materialization, relation, links, from_linked, to_linked, from_most, to_most)``: per association
  (the declaring materialization and its relation), its links, the items at each end with at least one, and the most links
  one item has at each end, as the index keeps them while it folds (docs/proposals/associations.md): a read, never a
  count over the links.
- ``materialization_steps(materialization, from_state, to_state, n)``: how many times a materialization's items moved from one state to
  another (``from_state`` null: arrived), as the index counts them while it folds.
- ``materialization_events(materialization, kind, at, n)``: how many of a materialization's events each of its kinds of event took
  in the minute starting ``at`` (an event of ergostat's own, or of a materialization with no kinds of event: by its type;
  the events it reads that no kind takes, its remainder: ``kind`` null).
- the model's own, made from the model when a text names one (the Design Bible C.0; ``model_rows``, once per version
  of the model): ``model_materializations(materialization, id, system, description, key, source)`` (``key`` its key fields as a
  JSON list, ``source`` its definition as YAML), ``model_states(materialization, state, ord, finished)``,
  ``model_fields(materialization, field, type, values, fold, unit, description, is_key, computed, from)`` (``values`` a
  JSON list), ``model_goals(goal, system, of, op, setpoint, tolerance, unit, description)`` and
  ``model_contains(system, kind, name, ancillary)`` (what each system contains: spec/scope.py, "" the top level).
- one view per materialization, named for the materialization (``-`` read as ``_``; a name that is not then a plain word, or that is one
  of the views above, has none): ``(id, state, first, last, entered, events, arrived, <the materialization's fields>)``: its
  ``show:`` fields first, then every other field the model names for it (its ``fields:``, its ``from:`` fields, its key,
  what its kinds of event set by name), each a plain word; a field only a spread (``'...': data``) sets is read through
  ``item_fields``, and a query naming a column a view lacks is refused with the view's columns said
  (the times as ``item_list`` says them), read
  from the materialization's own table of the index (an id several materializations match is a row of each, folded by each one's
  rules). The views above hold every materialization's rows, each with its ``materialization``: an id two materializations match is
  two rows of ``item_list``, one per materialization.

Each view of the items is one SELECT a materialization over its own table, its name a constant, so a query of one
materialization (``materialization = :materialization``) reads that materialization's rows alone (tests/test_query_params.py).

Times are Unix seconds. Each view names its columns, so a change of the index's own tables (a column or a table added,
the columns in another order, the file built again) leaves what a view answers as it was
(tests/test_sql_source.py). Each query's text is first prepared on an empty stand-in of the index (``check``), where
only SELECT, reads of the views and the text's own ``WITH`` names, and the functions named in FUNCTIONS are allowed
(SQLite's authorizer). Only a text that passed is run, on a connection of its own opened read only, where each view is
a temp view over the index's tables and reads of only those tables are allowed (``opened``). Both are bounded in time
(a progress handler), in each value's size and in memory (tests/test_sql_views.py)."""

from __future__ import annotations

import collections
import contextlib
import json
import math
import re
import sqlite3
import threading
import time

from .. import stages
from ..spec import codec
from ..spec.itemindex import UNMATERIALIZED, layout, table_of

STATE_GROUPS = "item_state_groups"
STABLE = {
    "transitions": ("id", "materialization", "at", "from_state", "to_state", "event", "type"),
    "item_fields": ("id", "materialization", "field", "value"),
    "item_spans": ("id", "materialization", "state", "entered", "left", "entry", "reason"),
    "item_list": ("id", "materialization", "state", "first", "last", "entered", "events", "latest", "arrived"),
    "item_numbers": ("id", "materialization", "field", "at", "value", "delta"),
    "item_labels": ("id", "materialization", "label", "value"),
    "events": ("type", "source", "at", "n"),
    "item_links": ("id", "materialization", "relation", "target", "facts"),
    "association_counts": ("materialization", "relation", "links", "from_linked", "to_linked", "from_most", "to_most"),
    "materialization_steps": ("materialization", "from_state", "to_state", "n"),
    "materialization_events": ("materialization", "kind", "at", "n"),
    **stages.COLUMNS,                                   # (made from the items' stages, here: _stage_tables)
    STATE_GROUPS: ("id", "materialization", "state_group"),        # (made from the items' groups, here: _state_group_table)
}
_SAID = ("p50", "p90", "runs", "computed", "at", "version", "estimate", "none")
FORECAST = {                                            # (made from the forecast: _forecast_tables)
    "forecast_items": ("id", "materialization", "state", "p50", "p90", "mean", "start", "dead", "out", "runs", "basis", "sample",
                       "computed", "at", "version", "estimate", "none", "why"),
    "forecast_materializations": ("materialization", "open", "unscheduled", *_SAID),
    "forecast_stages": ("materialization", "state", "open", "unscheduled", *_SAID),
    "forecast_groups": ("parent", "open", "unscheduled", *_SAID, "members", "out", "lost", "yield"),
    "forecast_group_by": ("parent", "n", "p50", "p90", "computed", "at", "version"),
}
GROUP_FUNCTIONS = ("forecast_out", "forecast_lost", "forecast_chance", "forecast_start")   # (a group's counts asked)
MODEL = {                                               # (made from the model: _model_tables; the Design Bible C.0)
    "model_materializations": ("materialization", "id", "system", "description", "key", "source"),
    "model_states": ("materialization", "state", "ord", "finished"),
    "model_fields": ("materialization", "field", "type", "values", "fold", "unit", "description", "is_key", "computed", "from"),
    "model_goals": ("goal", "system", "of", "op", "setpoint", "tolerance", "unit", "description"),
    "model_contains": ("system", "kind", "name", "ancillary"),
}
KIND_COLUMNS = ("id", "state", "first", "last", "entered", "events", "arrived")
# the views a refusal names, so the one who wrote it knows what it may read
VIEWS_SAID = ", ".join([*STABLE, *MODEL, *FORECAST])
FUNCTIONS = frozenset((
    "abs char coalesce concat concat_ws format glob hex ifnull iif instr length like likely unlikely likelihood lower "
    "ltrim max min nullif octet_length printf quote replace round rtrim sign substr substring trim typeof unicode upper "
    "date time datetime julianday unixepoch strftime timediff "
    "avg count group_concat string_agg sum total "
    "row_number rank dense_rank percent_rank cume_dist ntile lag lead first_value last_value nth_value "
    "acos asin atan atan2 ceil ceiling cos degrees exp floor ln log log10 log2 mod pi pow power radians sin sqrt tan trunc "
    "json json_array json_array_length json_extract json_object json_type json_valid json_quote json_group_array "
    "json_group_object -> ->> "
    "median percentile percentile_cont").split()) | set(GROUP_FUNCTIONS)
MOST_VALUE = 16 * 2**20         # bytes of one string or blob a query may make (SQLITE_LIMIT_LENGTH)
MOST_VALUES = 1_000_000         # numbers one median or percentile may hold
CACHE_KB = 8000                 # SQLite's page cache, for the index and for the query's own temporaries each
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_SELECT, _READ, _FUNCTION = sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION
_RECURSIVE = getattr(sqlite3, "SQLITE_RECURSIVE", 33)


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def named_fields(k) -> list[str]:
    """Every field the model names for a materialization, ``show:`` first: its ``fields:``, its ``from:`` fields, its key, and
    what its kinds of event set by name (never a spread's, ``'...'``, whose fields only its events say)."""
    told = [f for e in (getattr(k, "kinds", None) or []) for f in (getattr(e, "fields", None) or {})]
    told += [f for h in (getattr(k, "handlers", None) or {}).values() if isinstance(h, dict) for f in h]
    return list(dict.fromkeys([*k.show, *(getattr(k, "declared", None) or {}), *(f for f, _ in getattr(k, "computed", None) or []),
                               *(str(x) for x in (getattr(k, "key", None) or [])), *told]))


def kind_views(spec) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Each kind's view: its name, the kind and the fields that are columns (plain words, not taken): ``named_fields``."""
    out = {}
    for name, k in sorted((getattr(spec, "items", None) or {}).items()):
        view = name.replace("-", "_")
        if _WORD.fullmatch(view) and view not in STABLE and view not in FORECAST and view not in MODEL and view.lower() not in out:
            cols: dict[str, str] = {}               # (one column a name, whatever its case: SQLite's are not cased)
            for f in named_fields(k):
                if _WORD.fullmatch(f) and f.lower() not in KIND_COLUMNS and f.lower() != "state":
                    cols.setdefault(f.lower(), f)
            out[view] = (name, tuple(cols.values()))
    return out


def missing_column(spec, text: str, words: str) -> str | None:
    """A refusal's words for a column no view has (SQLite's ``no such column: X``): the views the text reads with their
    columns, and how to read a field the model does not name. None for any other error."""
    m = re.search(r"no such column: ([\w.]+)", words)
    if not m:
        return None
    col = m.group(1).split(".")[-1]
    every = views(spec)
    read = [v for v in dict.fromkeys(w.lower() for w in _WORD.findall(text)) if v in {x.lower() for x in every}]
    said = "; ".join(f"{v}: {', '.join(next(c for x, c in every.items() if x.lower() == v))}" for v in read[:3])
    own = {v: kind for v, (kind, _) in kind_views(spec).items()}
    kinds = [own[v] for v in read if v in own]
    how = (f" To read {col} of {kinds[0]}, name it in the materialization (fields: or show:), or read it through item_fields "
           f"(select ... from item_fields where materialization = '{kinds[0]}' and field = '{col}')") if kinds else ""
    return f"no column {col}" + (f" (the columns: {said})" if said else "") + "." + how


def views(spec) -> dict[str, tuple[str, ...]]:
    """Every view a query may read, and its columns, in order."""
    return {**STABLE, **FORECAST, **MODEL, **{v: (*KIND_COLUMNS, *shown) for v, (_, shown) in kind_views(spec).items()}}


def _definitions(spec, finished: dict[str, list[str]]) -> dict[str, str]:
    """Each view's SELECT over the index's tables, as they are laid out now (spec/itemindex.py, ``SCHEMA``)."""
    names = "left join main.names {a} on {a}.id = {c}"
    moved = " ".join(names.format(a=a, c=c) for a, c in (("f", "m.frm"), ("y", "m.type")))
    kinds = sorted(getattr(spec, "items", None) or {})

    def each(select, none: str) -> str:
        """A view as the UNION ALL of one SELECT a materialization, each over its own table with its name a constant: a
        query of one materialization (``materialization = :materialization``) reads that materialization's rows alone, the others' parts
        being false before a row is read (never every materialization's rows, as through ``items``, which grow with the
        record wherever one materialization does: a run's)."""
        return " union all ".join(select(k, _q(k), f"main.{table_of(k)}") for k in kinds) or none

    def ended(kind: str) -> str:
        fs = finished.get(kind) or []
        return f"case when n.name in ({', '.join(map(_q, fs))}) then n.name end" if fs else "null"
    # (transitions: each materialization's moves joined to its own table, so a query of one materialization reads its moves once;
    #  joined to ``items``, the UNION ALL of every materialization's table, an SQLite before 3.51 read them once a table)
    out = {
        "transitions": each(lambda k, q, t: (
            f"select i.id as id, {q} as materialization, m.t as at, f.name as from_state, d.name as to_state, "
            f"m.event as event, y.name as type from main.names k join main.moves m on m.kind = k.id "
            f"join main.names d on d.id = m.dst join {t} i on i.rid = m.rid {moved} where k.name = {q}"),
            "select null as id, null as materialization, null as at, null as from_state, null as to_state, null as event, "
            "null as type where 0"),
        "item_fields": each(lambda k, q, t: (
            f"select i.id as id, {q} as materialization, j.key as field, j.value as value "
            f"from {t} i join json_each(_fields(i.body)) j"),
            "select null as id, null as materialization, null as field, null as value where 0"),
        "item_spans": each(lambda k, q, t: (
            # (a window over the materialization's moves: a query of one item reads them all; of one item, transitions; a move
            #  recorded before the one it follows, by its own time, leaves a stay of 0, never one that ends before it began)
            f"select i.id as id, {q} as materialization, d.name as state, s.t as entered, max(s.nxt, s.t) as \"left\", "
            f"s.entry as entry, {ended(k)} as reason from (select m.rid as rid, m.dst as dst, m.t as t, "
            "lead(m.t) over (partition by m.rid order by m.rowid) as nxt, "
            "row_number() over (partition by m.rid, m.dst order by m.rowid) as entry "
            f"from main.names k join main.moves m on m.kind = k.id where k.name = {q}) s join {t} i on i.rid = s.rid "
            + " ".join(names.format(a=a, c=c) for a, c in (("d", "s.dst"), ("n", "i.state")))),
            "select null as id, null as materialization, null as state, null as entered, null as \"left\", null as entry, "
            "null as reason where 0"),
    }
    out["item_list"] = each(lambda k, q, t: (
        f"select i.id as id, {q} as materialization, n.name as state, i.first as first, i.last as last, "
        f"i.entered as entered, i.n as events, y.name as latest, i.arrived as arrived from {t} i "
        + names.format(a="n", c="i.state")
        + " " + names.format(a="y", c="i.latest")),
        "select null as id, null as materialization, null as state, null as first, null as last, null as entered, "
        "null as events, null as latest, null as arrived where 0")
    out["item_numbers"] = each(lambda k, q, t: (
        f"select i.id as id, {q} as materialization, f.name as field, l.t as at, l.value as value, "
        f"l.delta as delta from {t} i cross join main.number_log l on l.rid = i.rid join main.names f on f.id = l.field"),
        "select null as id, null as materialization, null as field, null as at, null as value, null as delta where 0")
    out["item_labels"] = each(lambda k, q, t: (
        f"select i.id as id, {q} as materialization, 'state' as label, coalesce(n.name, 'none') as value "
        f"from {t} i " + names.format(a="n", c="i.state")
        + f" union all select i.id, {q}, j.key, case j.type when 'null' then 'none' "
        "when 'true' then 'true' when 'false' then 'false' "
        "when 'text' then case when j.value = '' then 'none' else j.value end "
        "when 'integer' then cast(j.value as text) "
        "when 'real' then case when j.value = cast(j.value as integer) "
        "then cast(cast(j.value as integer) as text) else cast(j.value as text) end else 'many' end "
        f"from {t} i join json_each(_fields(i.body)) j where j.key != 'state'"),
        "select null as id, null as materialization, null as label, null as value where 0")
    out["events"] = "select e.type as type, e.source as source, e.at as at, e.n as n from main.event_counts e"
    out["item_links"] = each(lambda k, q, t: (
        f"select i.id as id, {q} as materialization, r.name as relation, l.dst as target, l.facts as facts from {t} i "
        "join main.links l on l.rid = i.rid join main.names r on r.id = l.rel"),
        "select null as id, null as materialization, null as relation, null as target, null as facts where 0")
    out["association_counts"] = (
        "select k.name as materialization, r.name as relation, c.links as links, c.linked0 as from_linked, "
        "c.linked1 as to_linked, (select max(e.n) from main.link_ends e where e.kind is c.kind and e.rel = c.rel "
        "and e.side = 0) as from_most, (select max(e.n) from main.link_ends e where e.kind is c.kind and e.rel = c.rel "
        "and e.side = 1) as to_most from main.link_counts c left join main.names k on k.id = c.kind "
        "join main.names r on r.id = c.rel")
    out["materialization_steps"] = ("select k.name as materialization, f.name as from_state, d.name as to_state, s.n as n "
                               "from main.steps s join main.names k on k.id = s.kind join main.names d on d.id = s.dst "
                               "left join main.names f on f.id = s.frm where s.n > 0")
    out["materialization_events"] = ("select k.name as materialization, e.name as kind, x.at as at, x.n as n from main.kind_events x "
                                "join main.names k on k.id = x.kind left join main.names e on e.id = x.ev")   # (ev 0: the remainder, null)
    for view, (kind, shown) in kind_views(spec).items():
        cols = "".join(f", json_extract(_fields(i.body), '$.{f}') as \"{f}\"" for f in shown)
        out[view] = (f"select i.id as id, n.name as state, i.first as first, i.last as last, i.entered as entered, "
                     f"i.n as events, i.arrived as arrived{cols} from main.{table_of(kind)} i "
                     + names.format(a="n", c="i.state"))
    return out


def _fields(body):
    """An item's fields, as JSON (its document as the index packs it)."""
    return json.dumps(codec.unpack(body)["f"], default=str) if body is not None else "{}"


def _ranked(why: list, scale: float, lo: float, hi: float):
    """An aggregate over a group's numbers, at the fraction ``p * scale`` of the way through them, interpolated
    linearly between the two nearest (as PostgreSQL's ``percentile_cont``); null for no numbers."""
    class Ranked:
        def __init__(self):
            self.xs, self.p = [], None

        def step(self, x, p=0.5 / scale):
            if self.p is None:
                if isinstance(p, bool) or not isinstance(p, int | float) or not lo <= p <= hi:
                    why.append(("refused", f"a percentile is a number from {lo:g} to {hi:g}, not {p!r}"))
                    raise ValueError(p)
                self.p = p
            elif p != self.p:
                why.append(("refused", "a percentile is one number for the whole group"))
                raise ValueError(p)
            if x is None:
                return
            if isinstance(x, bool) or not isinstance(x, int | float) or not math.isfinite(x):
                why.append(("refused", f"a median or percentile takes numbers, not {x!r}"))
                raise ValueError(x)
            if len(self.xs) >= MOST_VALUES:
                why.append(("limit", f"a median or percentile holds at most {MOST_VALUES:,} numbers"))
                raise OverflowError(len(self.xs))
            self.xs.append(float(x))

        def finalize(self):
            if not self.xs:
                return None
            xs = sorted(self.xs)
            h = (len(xs) - 1) * self.p * scale
            i = math.floor(h)
            return xs[i] if i + 1 >= len(xs) else xs[i] + (h - i) * (xs[i + 1] - xs[i])
    return Ranked


def _finished(c, spec) -> dict[str, list[str]]:
    """Each kind's finished states (spec/finished.py), from the states its items have left as ``c`` reads them."""
    from ..spec.finished import finish_of
    left: dict[str, set[str]] = {}
    for kind, state in c.execute('select k.name, s.name from main."left" l join main.names k on k.id = l.kind '
                                 "join main.names s on s.id = l.state"):
        left.setdefault(kind, set()).add(state)
    return {k: finish_of(spec, k, left.get(k, set()))["finished"] for k in spec.items}


def stage_rows(c, spec, finished: dict[str, list[str]], now: float) -> list[dict]:
    """The stages of the items of each kind that declares ``pipeline:`` (stages.rows), as ``c`` reads the index."""
    kinds = [k for k, x in spec.items.items() if x.pipeline is not None]
    if not kinds:
        return []
    got = c.execute("select i.id, k.name, n.name, i.body from main.items i join main.names k on k.id = i.kind "
                    f"left join main.names n on n.id = i.state where k.name in ({', '.join('?' * len(kinds))})", kinds)
    return stages.rows(((i, k, s not in finished.get(k, []), codec.unpack(b)["f"] if b is not None else {})
                        for i, k, s, b in got), now)


def stage_metrics(p) -> str:
    """``GET /api/stages/metrics``: the finished stages of each kind declaring ``pipeline:``, as Prometheus histograms
    (stages.exposition), read in one snapshot of the item index; a record kept nowhere on disk raises, never empty."""
    from ..spec.itemindex import index_for
    spec = getattr(p.model, "spec", None)
    declared = {n: k.pipeline["stages"] for n, k in (getattr(spec, "items", None) or {}).items() if k.pipeline}
    if not declared:
        return stages.exposition([], {})
    if (ix := index_for(p.events, spec, False)) is None:
        raise RuntimeError("this project's record is kept nowhere on disk, so its stages cannot be read")
    with ix.reading() as c:
        c.execute("begin")
        rs = stage_rows(c, spec, _finished(c, spec), time.time())
        c.execute("commit")
    return stages.exposition(rs, declared)


def _stage_tables(c, spec, finished: dict[str, list[str]], now: float) -> None:
    rs = stage_rows(c, spec, finished, now)
    est = stages.estimates(rs)
    made = {"item_stages": rs, "item_progress": stages.progress(rs, est, now),
            "stage_estimates": [{"materialization": k, "run_kind": rk, "stage": s, "expected": e, "samples": n}
                                for (k, rk, s), (e, n) in sorted(est.items())]}
    for view, cols in stages.COLUMNS.items():
        c.execute(f'create temp table "{view}" ({", ".join(chr(34) + x + chr(34) for x in cols)})')
        c.executemany(f'insert into temp."{view}" values ({", ".join("?" * len(cols))})',
                      [tuple(r[x] for x in cols) for r in made[view]])


def _state_group_table(c, ix, spec) -> None:
    """``item_state_groups``: each item of a kind whose items are in a group's progress, its stage there (done, in
    progress, waiting, stopped; spec/grouptally.py), as the query engine's ``state_group`` label reads it."""
    from ..spec.grouptally import stages as group_stages
    c.execute(f'create temp table "{STATE_GROUPS}" ("id", "materialization", "state_group")')
    for kind, k in sorted((getattr(spec, "items", None) or {}).items()):
        if not k.states:
            continue
        try:
            by_id = ix.guard(lambda kind=kind: group_stages(ix, getattr(ix, "spec", None) or spec, kind))
        except Exception:                               # (a kind its groups cannot be told for: none of its items)
            continue
        c.executemany(f'insert into temp."{STATE_GROUPS}" values (?, ?, ?)', [(i, kind, g) for i, g in by_id.items()])


def _bounded(c, deadline: float, why: list) -> None:
    """A query's connection's bounds (time, values, memory; no ATTACH) and its aggregates."""
    c.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    for k, v in ((sqlite3.SQLITE_LIMIT_LENGTH, MOST_VALUE), (sqlite3.SQLITE_LIMIT_ATTACHED, 0),
                 (sqlite3.SQLITE_LIMIT_COLUMN, 200), (sqlite3.SQLITE_LIMIT_WORKER_THREADS, 0)):
        c.setlimit(k, v)
    for p in (f"cache_size = -{CACHE_KB}", f"temp.cache_size = -{CACHE_KB}", "temp_store = file", "mmap_size = 0"):
        c.execute(f"pragma {p}")
    c.create_aggregate("median", 1, _ranked(why, 1.0, 0.0, 1.0))
    c.create_aggregate("percentile_cont", 2, _ranked(why, 1.0, 0.0, 1.0))
    c.create_aggregate("percentile", 2, _ranked(why, 0.01, 0.0, 100.0))


def _authorizer(why: list, readable, functions=FUNCTIONS, own: set | None = None):
    """Only SELECT, reads ``readable(db, table)`` allows, and ``functions``; anything else is refused, its words in
    ``why``. A name read for no column (``count(*)``) comes with no database, whether it is a table or a ``WITH`` name:
    it is allowed if it is in ``own``; with no ``own``, it is kept in ``.unsure`` and the ``WITH`` names seen (a
    SELECT inside one) in ``.ctes``, for the caller to judge once the text is prepared."""
    unsure, ctes = set(), set()

    def denied(what: str) -> int:
        why.append(("refused", f"only a SELECT of the views is allowed, and this {what} (the views: {VIEWS_SAID})"))
        return sqlite3.SQLITE_DENY

    def allowed(action, a, b, db, inside):
        if action in (_SELECT, _RECURSIVE):
            ctes.add((inside or "").lower())
            return sqlite3.SQLITE_OK
        if action == _READ and db is None and own is None:
            unsure.add((a or "").lower())
            return sqlite3.SQLITE_OK
        if action == _READ:
            ok = (a or "").lower() in own if db is None else readable(db, (a or "").lower())
            return sqlite3.SQLITE_OK if ok else denied(f"reads {db or 'main'}.{a}")
        if action == _FUNCTION:
            return sqlite3.SQLITE_OK if (b or "").lower() in functions else denied(f"calls {b}")
        return denied(f"is not a SELECT (SQLite's action {action})")
    allowed.unsure, allowed.ctes = unsure, ctes
    return allowed


def _prepared(c, text: str, params: dict) -> None:
    """The check's run: ``explain`` of the text, so the whole text is prepared (and authorized) under the deadline, and
    only its program listed, not run. (SQLite may call the progress handler while it plans, so stopping early would
    leave the rest of the text unauthorized.)"""
    c.execute(f"explain {text}", params)


def _resolves(c, name: str) -> bool:
    """Whether ``name`` names a table, a schema table or a table-valued function on the stand-in (any error but no such
    table: yes)."""
    try:
        c.execute(f'select 1 from "{name.replace(chr(34), chr(34) * 2)}" limit 0')
    except sqlite3.OperationalError as e:
        return "no such table" not in str(e)
    return True


def check(spec, deadline: float, text: str, params: dict, why: list, forecast: dict | None = None) -> set[str]:
    """Prepare all of ``text`` (``_prepared``: its ``explain``) on a stand-in of the index: an in-memory database of the
    index's own tables, empty, in its ``main`` (so a name resolves as on the index, and is refused by the same words)
    and an empty temp table per view (its name and columns), bounded and authorized as a query is. Returns, only if the
    text passed, the names it may read with no database: the views, and its ``WITH`` names that name nothing else (so
    each read of one is a ``WITH``'s, wherever it is); raises otherwise (a refusal's words in ``why``).

    A text that passed is remembered with what it passed on (the stand-in's schema, the views and their columns, the
    words bound, whether the forecast's functions were there): the same text checked again on the same is passed at
    once, never prepared again. A page asks the same few dozen texts every few seconds, and building the stand-in each
    time was a third of what a page's poll cost."""
    from ..spec import itemindex, materializations
    schema = itemindex.SCHEMA + layout(getattr(spec, "items", None) or {}) + materializations.SCHEMA
    every = views(spec)
    key = (schema, tuple(every.items()), text, tuple(sorted(params)), forecast is not None)
    with _PASSED_LOCK:
        if (got := _PASSED.get(key)) is not None:
            _PASSED.move_to_end(key)
            return set(got)
    own = _check(spec, deadline, text, params, why, forecast, schema, every)
    with _PASSED_LOCK:
        _PASSED[key] = frozenset(own)
        while len(_PASSED) > PASSED_MOST:
            _PASSED.popitem(last=False)
    return own


PASSED_MOST = 512               # the texts remembered as passed (check), the least recently asked forgotten first
_PASSED: collections.OrderedDict = collections.OrderedDict()
_PASSED_LOCK = threading.Lock()


def _check(spec, deadline: float, text: str, params: dict, why: list, forecast: dict | None, schema: str,
           every: dict) -> set[str]:
    c = sqlite3.connect(":memory:", isolation_level=None)
    try:
        c.executescript(schema)
        _bounded(c, deadline, why)
        if forecast is not None:            # (the group functions, as on the index: only their names are checked)
            _group_functions(c, forecast, why)
        for view, cols in every.items():
            c.execute(f'create temp table "{view}" ({", ".join(chr(34) + x + chr(34) for x in cols)})')
        names = {v.lower() for v in every}
        auth = _authorizer(why, lambda db, a: db == "temp" and a in names)
        c.set_authorizer(auth)
        try:
            _prepared(c, text, params)      # (any error raises: a refusal, the deadline, anything else)
        except sqlite3.OperationalError as e:
            if not why and (said := missing_column(spec, text, str(e))):
                why.append(("refused", said))
            raise
        c.set_authorizer(None)
        own = names | {n for n in auth.unsure & auth.ctes if not _resolves(c, n)}
        if bad := sorted(auth.unsure - own):
            why.append(("refused", f"only a SELECT of the views is allowed, and this reads main.{bad[0]} "
                                   f"(the views: {VIEWS_SAID})"))
        if why or time.monotonic() > deadline:
            raise sqlite3.OperationalError("interrupted")
        return own
    finally:
        c.close()


def forecast_rows(fc: dict) -> dict[str, list[tuple]]:
    """Each ``forecast_*`` view's rows, from one forecast (numbers/forecast.py): an item's ``basis`` as words ("block
    dev", "state review") and ``sample`` the record's runs or stays it is drawn from; ``estimate`` 1 or 0, and
    ``none`` why not."""
    head = {"at": fc.get("at"), "version": fc.get("version")}

    def row(view: str, e: dict, **key) -> tuple:
        got = {**head, **e, **key, "estimate": int(e.get("p50") is not None)}
        b = e.get("basis") or {}
        if view == "forecast_items":
            got |= {"basis": f"{b.get('from')} {b.get('name')}" if b else None, "sample": b.get("sample")}
        if view == "forecast_groups":                  # its counts' means (numbers/yields.py), null when not counted
            n = e.get("count") or {}
            got |= {"members": n.get("members"), "out": (n.get("out") or {}).get("mean"),
                    "lost": (n.get("lost") or {}).get("mean"), "yield": n.get("yield")}
        return tuple(got.get(c) for c in FORECAST[view])
    by = [(g, k, p50, p90, e.get("computed"), fc.get("at"), fc.get("version"))
          for g, e in sorted(fc.get("groups", {}).items()) for k, p50, p90 in (e.get("count") or {}).get("by", [])]
    return {"forecast_group_by": by,"forecast_items": [row("forecast_items", e, id=i) for i, e in sorted(fc.get("items", {}).items())],
            "forecast_materializations": [row("forecast_materializations", e, materialization=k)
                                     for k, e in sorted(fc.get("materializations", {}).items())],
            "forecast_stages": [row("forecast_stages", e) for _, e in sorted(fc.get("stages", {}).items())],
            "forecast_groups": [row("forecast_groups", e, parent=g) for g, e in sorted(fc.get("groups", {}).items())]}


def model_rows(spec) -> dict[str, list[tuple]]:
    """Each ``model_*`` view's rows (the Design Bible C.0): what the model declares, so a query joins a materialization's
    definition (its key, states, fields and their types) to what its objects hold. Worked out once per version of the
    model (kept with its lookups), never per event: a function of the model alone. ``model_states.finished`` is filled
    in where the index's states left are known (``_model_tables``)."""
    try:
        kept = spec.lookups().kept
    except Exception:                                   # (a model with no lookups: worked out each time)
        kept = {}
    stamp = (id(spec.items), len(spec.items), id(spec.goals), len(spec.goals), tuple(spec.systems))
    got = kept.get("model_views")
    if got is not None and got[0] == stamp:
        return got[1]
    import yaml
    from ..spec.itemnumbers import unit_of
    from ..spec.scope import KINDS, scope
    out: dict[str, list[tuple]] = {v: [] for v in MODEL}
    for name, k in sorted((getattr(spec, "items", None) or {}).items()):
        key = [str(x) for x in (k.key or [])]
        try:
            source = yaml.safe_dump({x: v for x, v in k.definition().items() if v is not None},   # (no time: null)
                                    sort_keys=False, allow_unicode=True, width=100)
        except Exception:                               # (a definition that cannot be written out: none)
            source = None
        out["model_materializations"].append((name, k.id, k.system, k.description or None, json.dumps(key) if key else None,
                                         source))
        out["model_states"] += [(name, s, i, None) for i, s in enumerate(k.states)]
        for f, d in (k.declared or {}).items():
            t = d.type
            out["model_fields"].append((name, f, "text" if t.base == "values" else str(t),
                                        json.dumps(list(t.values)) if t.base == "values" else None,
                                        d.fold + (f"({d.bound})" if d.bound else ""), unit_of(f), d.description or None,
                                        int(f in key), int(bool(d.expr)), d.expr or None))
        if k.states and "state" not in (k.declared or {}):
            out["model_fields"].append((name, "state", "text", json.dumps(list(k.states)), "replace", None,
                                        "the state it is in", int("state" in key), 0, None))
        for f in key:
            if f not in (k.declared or {}) and f != "state":
                out["model_fields"].append((name, f, "any", None, "replace", None, None, 1, 0, None))
    for name, g in sorted((getattr(spec, "goals", None) or {}).items()):
        from ..spec.findings import unit_of as part_unit
        try:
            unit = part_unit(spec, g.of)
        except Exception:
            unit = ""
        out["model_goals"].append((name, g.system, str(g.of), g.hold.op, g.hold.value, g.tolerance, unit or None,
                                   g.description or None))
    try:
        every = scope(spec)
    except Exception:                                   # (a model whose systems cannot be worked out: none)
        every = {}
    for system, s in sorted(every.items()):
        for kind, plural in KINDS:
            for x in (s.get("contains") or {}).get(plural) or []:
                out["model_contains"].append((system, kind, x["name"], int(x.get("status") == "ancillary")))
    kept["model_views"] = (stamp, out)
    return out


def _model_tables(c, spec, finished: dict[str, list[str]], words: set | None) -> set[str]:
    """The ``model_*`` views a text names (every one, for None), as temp tables of ``model_rows``."""
    made = set()
    for view, rows in model_rows(spec).items():
        if words is not None and view not in words:
            continue
        if view == "model_states":                      # (finished: as the index's states left tell it now)
            rows = [(k, s, i, int(s in finished.get(k, ()))) for k, s, i, _ in rows]
        cols = MODEL[view]
        c.execute(f'create temp table "{view}" ({", ".join(chr(34) + x + chr(34) for x in cols)})')
        c.executemany(f'insert into temp."{view}" values ({", ".join("?" * len(cols))})', rows)
        made.add(view)
    return made


def _forecast_tables(c, fc: dict, words: set | None) -> set[str]:
    made = set()
    for view, rows in forecast_rows(fc).items():
        if words is None or view in words:
            cols = FORECAST[view]
            c.execute(f'create temp table "{view}" ({", ".join(chr(34) + x + chr(34) for x in cols)})')
            c.executemany(f'insert into temp."{view}" values ({", ".join("?" * len(cols))})', rows)
            made.add(view)
    return made


def _group_functions(c, fc: dict, why: list) -> None:
    """A group's counts asked of the forecast (numbers/forecast.py ``asked``), as SQL: ``forecast_out(parent, by)``
    and ``forecast_lost(parent, by)`` the expected number out and lost by ``by`` (null: the horizon),
    ``forecast_chance(parent, at_least, by)`` the chance at least that many are out, ``forecast_start(parent,
    at_least, confidence, by)`` how many to start; null when the group is not counted, a bad value refused."""
    from ..numbers.forecast import asked
    from ..numbers.yields import parse

    def answer(parent, **ask):
        try:
            got = parse({"group": parent, **{k: v for k, v in ask.items() if v is not None}})
        except ValueError as e:
            why.append(("refused", f"a group's count: {e}"))
            raise
        return asked(fc, got)
    c.create_function("forecast_out", 2, lambda g, by: (answer(g, by=by).get("out") or {}).get("mean"))
    c.create_function("forecast_lost", 2, lambda g, by: (answer(g, by=by).get("lost") or {}).get("mean"))
    c.create_function("forecast_chance", 3, lambda g, n, by: answer(g, at_least=n, by=by).get("chance"))
    c.create_function("forecast_start", 4, lambda g, n, conf, by: (answer(g, at_least=n, confidence=conf, by=by)
                                                                   .get("start") or {}).get("n"))


@contextlib.contextmanager
def opened(ix, spec, deadline: float, text: str | None = None, why: list | None = None, own: set | None = None,
           forecast: dict | None = None):
    """``(connection, why)``: the index's file opened read only, each view a temp view over the index's tables, and then
    only SELECT allowed, reading those views' own tables, until ``deadline`` (``time.monotonic()``). ``why``: the words
    of a refusal, the authorizer's or an aggregate's. A text is run here only after it passed ``check``: SQLite does
    not tell the authorizer which view a read is for, so here a query's own read of ``main.items`` would pass.

    The views over the index are made only when ``text`` (every one, for None) names them, as the stages' and the
    forecast's, made in Python and copied into temp tables, are: a page's poll opens dozens of these connections, and
    making every view on each was a fifth of what it cost.
    The states each kind's items finish in (``reason``) and the query are read in one read transaction, committed on
    leaving, so a catch-up committed meanwhile is not seen, and a query joining two views sees each item the same in
    both."""
    why = [] if why is None else why
    words = {w.lower() for w in _WORD.findall(text)} if text is not None else None
    with ix.reading() as c:
        _bounded(c, deadline, why)
        c.create_function("_fields", 1, _fields, deterministic=True)
        c.execute("begin")                   # (one snapshot of the index, from the first read to the commit)
        finished = _finished(c, spec)
        names = set()
        for view, select in _definitions(spec, finished).items():
            if words is not None and view.lower() not in words:    # (only the views its text names: each reads the
                continue                                           # index's tables alone, never another view)
            c.execute(f'create temp view "{view}" as {select}')
            names.add(view.lower())
        if words is None or words & set(stages.COLUMNS):
            _stage_tables(c, spec, finished, time.time())
            names |= set(stages.COLUMNS)
        if forecast is not None:
            names |= _forecast_tables(c, forecast, words)
            _group_functions(c, forecast, why)
        if words is None or STATE_GROUPS in words:
            _state_group_table(c, ix, spec)
            names.add(STATE_GROUPS)
        names |= _model_tables(c, spec, finished, words)
        c.execute("pragma query_only = 1")
        tables = {"items", "moves", "names", "number_log", "event_counts", "json_each", "links", "steps", "kind_events",
                  "link_counts", "link_ends",
                  UNMATERIALIZED,
                  *(table_of(k)[1:-1].replace('""', '"').lower() for k in getattr(ix, "kinds", None) or {})}
        #             (what the definitions read: the materializations' tables, through ``items`` or each its own; json_each
        #              is item_fields' and item_labels')
        c.set_authorizer(_authorizer(why, lambda db, a: (db == "main" and a in tables) or (db == "temp" and a in names),
                                     FUNCTIONS | {"_fields", "json_each"}, names | tables | (own or set())))
        #   (``tables`` read with no database too: an SQLite before 3.51 reads each table of ``items``' UNION ALL
        #    with no column and no database when a definition reads none of its columns; the text passed ``check``,
        #    which refused a read of them of its own)
        yield c, why
        c.set_authorizer(None)
        c.execute("commit")
