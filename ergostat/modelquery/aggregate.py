"""The model algebra's section 21 (docs/proposals/model-algebra.md, approved by the owner 2026-12-04): the steps that
summarise what a query has, and the ones the design sets still needed.

- the aggregations (21.2): ``count``, ``rate``, ``sum C``, ``mean C``, ``min C``, ``max C``, ``p50 C``, ``p90 C``,
  joined by commas, ``by`` columns and ``time [D]``; asked of the item index, the materializations' count table or the
  transitions index where the rows came from one (``sql_aggregate``), else over the rows read, a cut said;
- ``say`` (21.3), a row of words, or each row re-said; ``has`` and ``lacks`` (21.4), the slice whole or nothing;
- ``moved`` (21.5), each move as a row; and ``as series`` of rows with a time (21.6).

Each is a converting step (Rows or Slice → Rows), except ``has`` and ``lacks``, which narrow (``WALKING``)."""

from __future__ import annotations

import copy
import re

from . import rows as R
from .parse import RATE_PER, Query, QueryError, Step

COMPUTED = R.COMPUTED
NONE = "none"                       # a group's value that is none, said
MOVED_MOST = R.MOST_ROWS            # a slice's moves read at most, newest first (its total counted)
TITLED = ("title", "name", "question", "summary")      # an item's words: the first of its fields it has (as made says)


# ---- the aggregations (21.2)
def _bucket(st, s: Step) -> float | None:
    from .select import number_of
    for g in s.args["by"]:
        if g["time"] and g["bucket"] is not None:
            return number_of(st.b.text(g["bucket"]), g["bucket"].at)
    return None


def grid_of(st, s: Step):
    from ..query.buckets import grid
    a = st.a
    return grid(a.since, a.until, a.points, _bucket(st, s))


def time_column(rows: R.Rows) -> str | None:
    """The rows' own time: an aggregation's ``time``, else the first time column they carry."""
    names = rows.names()
    if "time" in names:
        return "time"
    return next((c["name"] for c in rows.columns if c.get("type") == "time"), None) or (
        "time" if rows.kind == "events" else None)


def _num(v) -> float | None:
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, int | float):
        return float(v)
    try:
        return float(v) if v is not None and str(v).strip() != "" else None
    except (TypeError, ValueError):
        return None


def _measure(fn: str, xs: list) -> float | None:
    from ..query.buckets import percentile
    if fn in ("count", "rate"):
        return len(xs)
    vals = [v for v in (_num(x) for x in xs) if v is not None]
    if fn == "sum":                                   # (whole numbers stay whole: a count's sum)
        return sum(int(v) for v in vals) if all(v == int(v) for v in vals) else float(sum(vals))
    if not vals:
        return None
    if fn == "mean":
        return sum(vals) / len(vals)
    if fn == "min":
        return min(vals)
    if fn == "max":
        return max(vals)
    return percentile(vals, float(fn[1:]))


def _said(v):
    return NONE if v is None or v == "" else v


def _columns(st, s: Step, src: R.Rows | None) -> list[dict]:
    """The aggregation's columns: its groups (``time`` a time), then its measures, typed from the input's."""
    by_name = {c["name"]: c for c in (src.columns if src is not None else [])}
    out = []
    for g in s.args["by"]:
        if g["time"]:
            out.append(R.col("time", "time", "time", COMPUTED))
        else:
            base = by_name.get(g["column"], {})
            out.append(R.col(g["column"], base.get("type", "text") if base.get("type") in ("number", "bool") else "text",
                             "dim", COMPUTED))
    for m in s.args["measures"]:
        if m["fn"] == "count":
            out.append(R.col("count", "number", "measure", COMPUTED))
        elif m["fn"] == "rate":
            out.append(R.col("rate", "number", "measure", COMPUTED, unit=f"per {m.get('per', 'second')}"))
        else:
            base = by_name.get(m["column"], {})
            ty = base.get("type") if base.get("type") in ("duration", "number") else "number"
            # (the field it measures and the statistic, so a datasheet says a field's readings together: C19)
            out.append({**R.col(m["name"], ty, "measure", COMPUTED, unit=base.get("unit", "")),
                        "field": m["column"], "stat": m["fn"]})
    return out


def finish(st, s: Step, got: list[tuple[tuple, list]], src: R.Rows | None, gr=None) -> R.Rows:
    """The aggregation's rows from ``got``: (each group's values, a time bucket's index first when grouped by time;
    each measure's value, a rate as its count), every time bucket there for each other group seen (a count of 0)."""
    groups, measures = s.args["by"], s.args["measures"]
    timed = [i for i, g in enumerate(groups) if g["time"]]
    cols = _columns(st, s, src)
    names = [c["name"] for c in cols]
    span = (st.a.until - st.a.since) or 1.0
    rows: dict[tuple, list] = {}
    for key, vals in got:
        rows[tuple(_said(k) if i not in timed else k for i, k in enumerate(key))] = list(vals)
    if timed and gr is not None:                     # every bucket, for each other group seen (none seen: one line)
        t = timed[0]
        others = {k[:t] + k[t + 1:] for k in rows} or ({()} if len(groups) == 1 else set())
        for o in others:
            for b in range(gr.n):
                k = o[:t] + (b,) + o[t:]
                rows.setdefault(k, [0 if m["fn"] in ("count", "rate", "sum") else None for m in measures])
    out = []
    for key in sorted(rows, key=lambda k: tuple((0, x) if isinstance(x, int | float) else (1, str(x)) for x in k)):
        r = {}
        for i, g in enumerate(groups):
            r[names[i]] = gr.times[key[i]] if g["time"] and gr is not None else key[i]
        for j, m in enumerate(measures):
            v = rows[key][j]
            if m["fn"] == "rate" and v is not None:
                secs = (gr.spans[key[timed[0]]] if timed and gr is not None else span) or 1.0
                v = v / secs * RATE_PER[m.get("per", "second")]
            r[names[len(groups) + j]] = v
        out.append(r)
    if timed:
        out.sort(key=lambda r: r["time"])
    return R.Rows("aggregate", cols, out, doc={"groups": [g["column"] for g in groups],
                                                "measures": [m["name"] for m in measures],
                                                "time": bool(timed), **({"step": gr.step} if timed and gr else {}),
                                                # (what it counted: the rows it took, by their kind, for a line's name)
                                                **({"of": src.kind} if src is not None and getattr(src, "kind", None)
                                                   else {})})


def over_rows(st, s: Step) -> R.Rows:
    """An aggregation over the rows the step before read (or the slice's parts, as rows): bounded by that step's own
    limit, a cut said in the answer's notes."""
    from .answer import _parts_rows_of
    src = st.rows
    if src is None:                                   # (a slice: its parts as rows, the readings it names)
        need = [g["column"] for g in s.args["by"] if not g["time"]] + \
            [m["column"] for m in s.args["measures"] if m["column"]]
        ids = st.order if st.order is not None else sorted(st.sel.parts)
        ids = [i for i in ids if i in st.sel.parts]
        was = st.shown
        st.shown = [c for c in dict.fromkeys(need) if c not in ("id",)] or None
        try:
            src = _parts_rows_of(st, ids)
        finally:
            st.shown = was
    names = set(src.names()) | {k for r in src.rows[:1] for k in r}
    for g in s.args["by"]:
        if not g["time"] and g["column"] not in names and src.rows:
            raise QueryError(f"{g['column']} is not a column of these rows ({', '.join(src.names())})", g["at"])
    for m in s.args["measures"]:
        if m["column"] and m["column"] not in names and src.rows:
            raise QueryError(f"{m['column']} is not a column of these rows ({', '.join(src.names())})", m["at"])
    gr = None
    tcol = None
    if any(g["time"] for g in s.args["by"]):
        tcol = time_column(src)
        if tcol is None:
            g = next(g for g in s.args["by"] if g["time"])
            raise QueryError(f"by time: rows of {src.kind} have no time to count them by", g["at"])
        gr = grid_of(st, s)
    acc: dict[tuple, list[list]] = {}
    a = st.a
    for r in src.rows:
        key = []
        for g in s.args["by"]:
            if g["time"]:
                t = _num(r.get(tcol))
                if t is None or t < a.since or t > a.until:
                    key = None
                    break
                key.append(gr.at(t))
            else:
                v = r.get(g["column"])
                key.append(", ".join(map(str, v)) if isinstance(v, list) else v)
        if key is None:
            continue
        cells = acc.setdefault(tuple(key), [[] for _ in s.args["measures"]])
        for j, m in enumerate(s.args["measures"]):
            cells[j].append(r if m["column"] is None else r.get(m["column"]))
    got = [(k, [_measure(m["fn"], cells[j]) for j, m in enumerate(s.args["measures"])]) for k, cells in acc.items()]
    total = (src.doc or {}).get("total") if isinstance(src.doc, dict) else None
    if isinstance(total, int) and total > len(src.rows):
        a.note(f"counted over the {len(src.rows):,} {src.kind} read of {total:,} (that step's own limit)")
    return finish(st, s, got, src, gr)


def sql_aggregate(st, s: Step, expr: dict[str, str], types: dict, base: str, params: dict, time_expr: str,
                  src_cols: list[dict], of: str = "source") -> R.Rows | None:
    """The aggregation asked of an index (21.2's cost): ``select groups, measures from BASE group by groups``, each
    column by its expression in ``expr`` (a field's subquery, a move's column), the window's buckets bound. None when a
    column has no expression (then it is counted over the rows read)."""
    a = st.a
    sel, grp, p = [], [], dict(params)
    gr = None
    where = []
    for i, g in enumerate(s.args["by"]):
        if g["time"]:
            gr = grid_of(st, s)
            p.update({"agg_start": gr.start, "agg_step": gr.step, "agg_since": a.since, "agg_until": a.until})
            sel.append(f"cast(({time_expr} - :agg_start) / :agg_step as integer)")
            where.append(f"{time_expr} >= :agg_since and {time_expr} <= :agg_until")
        else:
            e = expr.get(g["column"])
            if e is None:
                return None
            sel.append(e)
        grp.append(str(i + 1))
    for m in s.args["measures"]:
        if m["fn"] in ("count", "rate"):
            sel.append("count(*)")
            continue
        e = expr.get(m["column"])
        if e is None:
            return None
        v = f"cast({e} as real)"
        sel.append({"sum": f"coalesce(sum({v}), 0)", "mean": f"avg({v})", "min": f"min({v})", "max": f"max({v})"}.get(
            m["fn"]) or f"percentile({v}, {int(m['fn'][1:])})")
    text = f"select {', '.join(sel)} from {base}" + "".join(f" and ({w})" for w in where) + \
        (f" group by {', '.join(grp)}" if grp else "")
    got = a.sql(text, p)
    n = len(s.args["by"])
    out = []
    for row in (got[1] if got else []):
        key = list(row[:n])
        if gr is not None:
            for i, g in enumerate(s.args["by"]):
                if g["time"]:
                    key[i] = min(gr.n - 1, max(0, int(key[i]))) if key[i] is not None else 0
        out.append((tuple(key), list(row[n:])))
    if gr is not None:                                # (two rows in one bucket after the clamp: added)
        merged: dict = {}
        for k, v in out:
            if k in merged:
                merged[k] = [(x or 0) + (y or 0) if m["fn"] in ("count", "rate", "sum") else x
                             for x, y, m in zip(merged[k], v, s.args["measures"], strict=True)]
            else:
                merged[k] = v
        out = list(merged.items())
    src = R.Rows(of, src_cols, [])                   # (what it counted: a materialization's items, by its name; a move)
    return finish(st, s, out, src, gr)


def pushable(s: Step | None, ok: set[str]) -> bool:
    """An aggregation whose every column is one of ``ok`` (and ``time``)."""
    if s is None or s.name != "aggregate":
        return False
    return all(g["time"] or g["column"] in ok for g in s.args["by"]) and all(
        m["column"] is None or m["column"] in ok for m in s.args["measures"])


def columns_named(s: Step) -> list[tuple[str, tuple[int, int]]]:
    """The columns an aggregation or a ``say`` names of the rows it is given (an items step reads them as fields)."""
    if s.name == "aggregate":
        return [(g["column"], g["at"]) for g in s.args["by"] if not g["time"]] + \
            [(m["column"], m["at"]) for m in s.args["measures"] if m["column"]]
    if s.name == "say":
        out = []
        for x in s.args["said"]:
            v = x.get("value")
            if v is not None and v.kind == "string":
                out += [(c, x["at"]) for c in TEMPLATE_COLUMNS.findall(v.text)]
        return out
    return []


# ---- events of materializations, counted by the kind of event that took them (the count table)
def events_counted(st, s: Step, ks: list[str]) -> R.Rows:
    """``events | count by time, kind`` on a slice covering materializations: the materializations' count table
    (``materialization_events``, a row a minute, a kind each: the remainder ``(the remainder)``), never an event."""
    inside = ", ".join(f":ev_k{i}" for i in range(len(ks))) or "null"
    params = {f"ev_k{i}": k for i, k in enumerate(ks)}
    expr = {"kind": f"coalesce(e.kind, '{R.REMAINDER}')", "materialization": "e.materialization"}
    base = f"materialization_events e where e.materialization in ({inside}) and e.at > :since - 60 and e.at <= :until"
    # (a count is the sum of each minute's n: the measures are asked as sums of n, not rows)
    gr = None
    p = dict(params)
    sel, grp = [], []
    for i, g in enumerate(s.args["by"]):
        if g["time"]:
            gr = grid_of(st, s)
            p.update({"agg_start": gr.start, "agg_step": gr.step})
            sel.append("cast((e.at - :agg_start) / :agg_step as integer)")
        else:
            sel.append(expr[g["column"]])
        grp.append(str(i + 1))
    sel += ["coalesce(sum(e.n), 0)" for _ in s.args["measures"]]
    text = f"select {', '.join(sel)} from {base}" + (f" group by {', '.join(grp)}" if grp else "")
    got = st.a.sql(text, p)
    n = len(s.args["by"])
    out: dict = {}
    for row in (got[1] if got else []):
        key = list(row[:n])
        for i, g in enumerate(s.args["by"]):
            if g["time"]:
                key[i] = min(gr.n - 1, max(0, int(key[i] or 0)))
        k = tuple(key)
        out[k] = [(x or 0) + int(y or 0) for x, y in zip(out.get(k, [0] * len(row[n:])), row[n:], strict=True)]
    st.a.note("counted from the materializations' count table: the events each kind of event took, a minute at a time")
    return finish(st, s, list(out.items()), R.Rows("events", [R.col("kind"), R.col("materialization")], []), gr)


# ---- moved (21.5): each move as a row
MOVED_EXPR = {"from": "t.from_state", "to": "t.to_state", "item": "t.id", "materialization": "t.materialization",
              "event": "t.type", "time": "t.at"}


def _moved_where(c, b, params: dict) -> str | None:
    """A ``where`` right after ``moved`` as SQL over the transitions, when it tests only its columns (``to``, ``from``,
    ``item``, ``event``, ``materialization``) by =, != or in; else None (then it is tested on the rows read)."""
    if c.op in ("and", "or"):
        xs = [_moved_where(x, b, params) for x in c.args]
        return None if any(x is None for x in xs) else "(" + f" {c.op} ".join(xs) + ")"
    if c.op == "not":
        x = _moved_where(c.args[0], b, params)
        return None if x is None else f"not ({x})"
    e = MOVED_EXPR.get(c.prop or "")
    if e is None or c.prop == "time":
        return None
    if c.op == "cmp" and c.value[0] in ("=", "!="):
        v = b.text(c.value[1])
        if v == NONE:
            return f"{e} is {'not ' if c.value[0] == '!=' else ''}null"
        k = f"mv{len(params)}"
        params[k] = v
        return f"{e} {c.value[0]} :{k}" if c.value[0] == "=" else f"({e} is null or {e} != :{k})"
    if c.op == "in":
        ks = []
        for v in c.value:
            k = f"mv{len(params)}"
            params[k] = b.text(v)
            ks.append(f":{k}")
        return f"{e} in ({', '.join(ks)})"
    return None


def moved(st, s: Step, steps: list[Step], i: int, ks: list[str], ids: list[str] | None) -> tuple[R.Rows, int]:
    """``moved``: a slice's moves in the window (its materializations', newest first, at most 500, its total counted), or
    items' whole history (oldest first); a ``where`` on its columns right after it, and an aggregation, asked of the
    transitions index. Returns the rows and how many steps after it it took."""
    a, b = st.a, st.b
    params: dict = {f"mv_k{j}": k for j, k in enumerate(ks)}
    wheres = [f"t.materialization in ({', '.join(f':mv_k{j}' for j in range(len(ks))) or 'null'})"]
    if ids is not None:
        params.update({f"mv_i{j}": x for j, x in enumerate(ids[:R.MOST_IDS])})
        wheres.append(f"t.id in ({', '.join(f':mv_i{j}' for j in range(len(ids[:R.MOST_IDS]))) or 'null'})")
    else:
        params.update({"mv_since": a.since, "mv_until": a.until})
        wheres.append("t.at >= :mv_since and t.at <= :mv_until")
    took = 0
    j = i + 1
    while j < len(steps) and steps[j].name == "where":
        got = _moved_where(steps[j].args["where"], b, params)
        if got is None:
            break
        wheres.append(got)
        took += 1
        j += 1
    done: list[str] = sorted({x for k in ks for x in R.finished_of(a, k)})
    fin = ", ".join(f":mv_f{j2}" for j2 in range(len(done)))
    params.update({f"mv_f{j2}": x for j2, x in enumerate(done)})
    expr = {**MOVED_EXPR, "arrived": "(case when t.from_state is null then 1 else 0 end)",
            "finished": f"(case when t.to_state in ({fin}) then 1 else 0 end)" if done else "0"}
    cols = [R.col("time", "time", "time"), R.col("item", role="link"), R.col("from", role="dim"),
            R.col("to", role="dim"), R.col("event", role="dim"), R.col("materialization", role="dim"),
            R.col("arrived", "number", "measure"), R.col("finished", "number", "measure"), R.col("title", cls=COMPUTED)]
    nxt = steps[j] if j < len(steps) else None
    base = "transitions t where " + " and ".join(wheres)
    if pushable(nxt, set(expr)):
        got = sql_aggregate(st, nxt, expr, {}, base, params, "t.at", cols, of="moved")
        if got is not None:
            return got, took + 1
    order = "t.at asc" if ids is not None else "t.at desc"
    text = (f"select {expr['time']}, {expr['item']}, {expr['from']}, {expr['to']}, {expr['event']}, "
            f"{expr['materialization']}, {expr['arrived']}, {expr['finished']} from {base} order by {order} "
            f"limit {MOVED_MOST}")
    got = a.sql(text, params)
    names = ["time", "item", "from", "to", "event", "materialization", "arrived", "finished"]
    rows = [dict(zip(names, r, strict=False)) for r in (got[1] if got else [])]
    _titles(a, rows)
    out = R.Rows("moved", cols, rows, materialization=ks[0] if len(ks) == 1 else None)
    if len(rows) >= MOVED_MOST:
        c = a.sql(f"select count(*) from {base}", params)
        if c and c[1]:
            out.doc = {"total": int(c[1][0][0])}
    return out, took


def _titles(a, rows: list[dict]) -> None:
    """Each moved item's words (its title, name, question or summary), one query by the ids read."""
    ids = sorted({str(r["item"]) for r in rows if r.get("item")})[:R.MOST_ROWS]
    if not ids or a.dry:
        return
    p = {f"tt{j}": x for j, x in enumerate(ids)}
    got = a.sql(f"select f.id, f.field, f.value from item_fields f where f.field in ({', '.join(repr(x) for x in TITLED)}) "
                f"and f.id in ({', '.join(f':tt{j}' for j in range(len(ids)))})", p)
    by: dict[str, dict] = {}
    for i, f, v in (got[1] if got else []):
        by.setdefault(i, {})[f] = v
    for r in rows:
        f = by.get(str(r.get("item")), {})
        r["title"] = next((f[k] for k in TITLED if f.get(k)), None)


# ---- say (21.3)
TEMPLATE = re.compile(r"\{(\$?[A-Za-z_][\w .\[\]\-]*?)(?:\s+or\s+([^}]*))?\}")
TEMPLATE_COLUMNS = re.compile(r"\{([A-Za-z_][\w .\[\]\-]*?)(?:\s+or\s+[^}]*)?\}")


def _word(v: str):
    try:
        return int(v) if re.fullmatch(r"-?\d+", v) else float(v) if re.fullmatch(r"-?\d+\.\d+", v) else v
    except ValueError:
        return v


def _fill(text: str, b, row: dict | None):
    """A quoted value: each ``{$var}`` (``{$var or words}`` when it has none) and ``{column}`` of the row filled in; a
    text that is one ``{column}`` alone keeps the column's own value (a number stays a number)."""
    def value(name: str, alt: str | None):
        if name.startswith("$"):
            v = b.values.get(name[1:])
            if v is None or v == "":
                if alt is not None:
                    return alt.strip()
                if v is None:
                    from .select import unbound
                    raise unbound(name[1:], (0, 0))
            return v
        v = (row or {}).get(name)
        return alt.strip() if (v is None or v == "") and alt is not None else v
    m = TEMPLATE.fullmatch(text)
    if m is not None and row is not None and not m.group(1).startswith("$"):
        return value(m.group(1), m.group(2))
    return TEMPLATE.sub(lambda m: "" if (x := value(m.group(1), m.group(2))) is None else str(x), text)


def relative(st, q: Query):
    """A sub-query's State: its own (a start), or the input slice's steps when it begins with a step (21.3)."""
    from . import algebra as A
    from .answer import State, _run, _unfiltered_steps
    if q.start.kind != "input":
        return A.sub_answer(st, q)
    sub = State(st.a, st.g, st.b, copy.deepcopy(st.sel))
    sub.order, sub.named = st.order, list(st.named)
    sub.text = q.text
    _run(sub, _unfiltered_steps(list(q.steps), st.b))
    return sub


def count_of(st, q: Query) -> int:
    """``count (Q)``: how many rows or parts Q answers, asked as ``Q | count`` so its source counts them (the item
    index's count after ``items``, never its first 500 rows)."""
    if q.steps and q.steps[-1].name in ("aggregate", "say"):
        sub = relative(st, q)
        return len(sub.rows.rows) if sub.rows is not None else len(sub.sel.parts)
    end = q.steps[-1].at[1] if q.steps else q.start.at[1]
    counted = Query(q.start, [*q.steps, Step("aggregate", (end, end), {
        "measures": [{"fn": "count", "column": None, "at": (end, end), "name": "count"}], "by": []})], q.text)
    sub = relative(st, counted)
    rows = sub.rows.rows if sub.rows is not None else []
    return int(rows[0]["count"]) if rows else 0


def value_of(st, q: Query):
    """``(Q)``: the last column of Q's first row (``show C`` chooses it); none when it answers nothing."""
    from .answer import _parts_rows
    sub = relative(st, q)
    rows = sub.rows if sub.rows is not None else (_parts_rows(sub) if sub.sel.parts else None)
    if rows is None or not rows.rows:
        return None
    return rows.rows[0].get(rows.columns[-1]["name"]) if rows.columns else None


def say(st, s: Step) -> None:
    """``say C = V, …`` (21.3): from a slice, one row (none when it holds no part); from rows, each row re-said."""
    b = st.b
    said = s.args["said"]
    fixed: dict[int, object] = {}
    for k, x in enumerate(said):
        if "count" in x:
            if st.rows is not None and x["count"].start.kind == "input":
                raise QueryError("say after rows: count (Q) begins with a start (all, $system, a system)", x["at"])
            fixed[k] = count_of(st, x["count"])
        elif "of" in x:
            if st.rows is not None and x["of"].start.kind == "input":
                raise QueryError("say after rows: (Q) begins with a start (all, $system, a system)", x["at"])
            fixed[k] = value_of(st, x["of"])

    def one(row: dict | None) -> dict:
        r = {}
        for k, x in enumerate(said):
            if k in fixed:
                r[x["name"]] = fixed[k]
                continue
            v = x["value"]
            r[x["name"]] = _fill(v.text, b, row) if v.kind == "string" else b.text(v) if v.kind == "var" else _word(v.text)
        return r
    src = st.rows
    if src is None:
        rows = [one(None)] if st.sel.parts else []
    else:
        rows = [one(r) for r in src.rows]
    cols = []
    for x in said:
        vals = [r[x["name"]] for r in rows if r.get(x["name"]) is not None]
        ty = "number" if vals and all(isinstance(v, int | float) and not isinstance(v, bool) for v in vals) else "text"
        v = x.get("value")
        m = TEMPLATE.fullmatch(v.text) if v is not None and v.kind == "string" else None
        own = m.group(1) if m is not None and not m.group(1).startswith("$") else None
        base = next((c for c in (src.columns if src is not None else []) if c["name"] == own), None)
        cols.append(R.col(x["name"], base.get("type", ty) if base else ty, base.get("role") if base else (
            "measure" if ty == "number" else None), R.LITERAL, unit=(base or {}).get("unit", "")))
    doc = src.doc if src is not None and isinstance(src.doc, dict) else {}
    st.rows = R.Rows("said", cols, rows, doc={k: doc[k] for k in ("step", "total") if k in doc} or None)
    st.shown = None


# ---- has and lacks (21.4)
def test_step(st, s: Step) -> None:
    """``has``/``lacks``: the input slice whole, or nothing."""
    if st.rows is not None:
        raise QueryError(f"{s.name} tests a slice: it comes before the rows are expanded", s.at)
    if "sub" in s.args:
        sub = relative(st, s.args["sub"])
        there = bool(sub.rows.rows) if sub.rows is not None else bool(sub.sel.parts)
        keep = there if s.name == "has" else not there
    else:
        named = [st.b.text(v) for v in s.args["parts"]]
        held = [p in st.sel.parts for p in named]
        keep = all(held) if s.name == "has" else not any(held)
    if keep:
        return
    sel = st.sel
    sel.parts = set()
    sel.narrowed = True
    sel.restriction = set()
    sel.goals, sel.materializations = [], []
    sel.materialization = sel.item = sel.focus = None
    if st.order is not None:
        st.order = []


# ---- as series of rows (21.6)
def rows_series(st, at) -> dict | None:
    """Rows with a time and numbers as series: an aggregation by ``time`` (a line a measure and a value of its other
    groups, over the grid's buckets), or rows whose first shown column is a time (a line a number column, each over
    the rows' own times). None when the rows have no time."""
    rows = st.rows
    doc = rows.doc if isinstance(rows.doc, dict) else {}
    if rows.kind == "aggregate" and doc.get("time"):
        groups = [g for g in doc["groups"] if g != "time"]
        measures = doc["measures"]
        times = sorted({r["time"] for r in rows.rows})
        lines: dict[str, dict] = {}
        units = {c["name"]: c.get("unit", "") for c in rows.columns}
        for r in rows.rows:
            label = ", ".join(str(r[g]) for g in groups)
            for m in measures:
                # (a count with no group to name it is named by what it counts: "runs", "events", not "count")
                # (by its noun when the step's word is not one: "compared" counts comparisons, R.NOUNS)
                of = doc.get("of")
                bare = R.NOUNS.get(of, of) if m == "count" and len(measures) == 1 and of not in (None, "aggregate", "source") \
                    else m
                name = (f"{label} {m}" if len(measures) > 1 else label) if label else bare
                line = lines.setdefault(name, {"name": name, "values": {}, "unit": units.get(m, ""), "measure": m})
                line["values"][r["time"]] = r[m]
        kind = "count" if all(m in ("count", "rate") or m.startswith("sum ") for m in measures) else "level"
        out = [{"name": x["name"], "times": times, "values": [x["values"].get(t) for t in times], "role": kind,
                "kind": kind, "unit": x["unit"] or ("events" if rows.kind == "events" else "")} for x in lines.values()]
        # (each line in the order it first has a value, as rows in time order would give them; never by its name)
        first = {x["name"]: next((k for k, v in enumerate(x["values"]) if v), len(times)) for x in out}
        out.sort(key=lambda x: first[x["name"]])
        unit = out[0]["unit"] if out and len({x["unit"] for x in out}) == 1 else ""
        return {"shape": "series", "times": times, "step": doc.get("step"), "series": out, "unit": unit,
                **({} if out else {"empty": "none in the window"})}
    shown = st.shown or rows.names()
    typed = {c["name"]: c for c in rows.columns}
    tcol = next((c for c in shown if typed.get(c, {}).get("type") == "time"), None)
    if tcol is None or shown.index(tcol) != next((k for k, c in enumerate(shown) if c != "id"), 0):
        return None
    nums = [c for c in shown if c not in (tcol, "id") and typed.get(c, {}).get("type") in ("number", "duration")]
    if not nums:
        return None
    a = st.a
    pts = sorted(((r[tcol], k), r) for k, r in enumerate(rows.rows)
                 if _num(r.get(tcol)) is not None and a.since <= _num(r.get(tcol)) <= a.until)
    pts = [(t, r) for (t, _k), r in pts]
    out = []
    for c in nums:
        xs = [(t, _num(r.get(c))) for t, r in pts if _num(r.get(c)) is not None]
        role = "count" if doc.get("step") else "level"      # (counts an aggregation by time made, re-said)
        out.append({"name": c, "times": [t for t, _ in xs], "values": [v for _, v in xs], "role": role,
                    "kind": role, "unit": typed[c].get("unit", "")})
    times = sorted({t for t, _ in pts})
    return {"shape": "series", "times": times, "step": doc.get("step"), "series": out, "unit": "",
            **({} if any(x["values"] for x in out) else {"empty": "none in the window"})}
