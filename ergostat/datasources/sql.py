"""The ``sql`` data source (SPEC §4e, *The SQL source*): SQLite's SQL over the stable, read-only views of the asking
project's own items (_itemviews.py): all item data, materialized into SQLite. It is one of ergostat's two sources (with
``promql``), always there, never declared: its connection is the project's record. The built-in item shortcuts (item
fields, item moves, items per state, events) are SQL written by query/sources.py and asked here (``rows``).
A query is one SELECT. ``:since``, ``:until`` and ``:step`` are the panel's window (Unix seconds); the page's words
(``:system``, ``:materialization``, ``:item``, ...: query/parse.py PARAMS) are bound parameters too, never text written into
the query: a page word (query/parse.py ADDRESS) the query reads that the page has not given is refused, naming it,
unless the query tests ``:WORD is null`` (all or one); the table's own words (``:field``, ``:n``, ...) null when not given. It may take 10 s or
less (the request's remaining time), answer 5,000 rows and 8 MB, and make values of 16 MB; past any it is stopped and
refused with ``limit``. Anything but a SELECT through the views (a write, ATTACH, PRAGMA, the index's own tables) is
refused with ``refused``: by a check of the text on an empty stand-in of the index, before it runs on the index's
views (_itemviews.check, then _itemviews.opened).

The answer is typed by its columns: a first column named ``time`` makes series, one a column after it (or, as
``time, label, value``, one a label); otherwise a table of typed columns, in its order. When its leading columns are
names and the rest numbers, each row's names once, they are also its dims and measures (what a chart of one dimension
reads). An answer of numbers only is named by row (dim ``row``: "1", "2", ...); a number meant as a name is cast to
text."""

from __future__ import annotations

import re
import sqlite3
import time

from .. import oldwords
from . import ASKING, SourceError, _frames, _itemviews

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

TYPE = "sql"
LANGUAGE = "SQL"
MOST_BYTES = 8 * 2**20          # of the answer's text and blobs (a number counts 8)
GENERATED_BYTES = 64 * 2**20    # of a generated query's rows (query/sources.py), bucketed on the server before they are sent


def _project():
    p = ASKING.get()
    spec = getattr(getattr(p, "model", None), "spec", None)
    if p is None or spec is None:
        raise SourceError("unknown", "the SQL source reads the asking project's items, and no project asked")
    return p, spec


def _refusal(e: sqlite3.Error, why: list, seconds: float) -> SourceError:
    words = str(e)
    if why:
        return SourceError(*why[0])
    if "interrupted" in words:
        return SourceError("limit", f"the query ran past {seconds:g} s and was stopped")
    if "too big" in words:
        return SourceError("limit", f"the query made a value over the {_itemviews.MOST_VALUE // 2**20} MB allowed")
    if "prohibited" in words or "not authorized" in words:
        return SourceError("refused", f"only a SELECT through the views is allowed ({words}; the views: "
                                     f"{_itemviews.VIEWS_SAID})")
    return SourceError("refused", words)


def _fetched(cur, most: int | None = None) -> list[tuple]:
    rows, size = [], 0
    most_rows, most_bytes = (_frames.MOST_ROWS, MOST_BYTES) if most is None else (most, GENERATED_BYTES)
    while batch := cur.fetchmany(500):
        rows += batch
        size += sum(len(v) if isinstance(v, str | bytes) else 8 for r in batch for v in r)
        if len(rows) > most_rows:
            raise SourceError("limit", f"the query answered more than the {most_rows} rows allowed; aggregate it")
        if size > most_bytes:
            raise SourceError("limit", f"the query answered more than the {most_bytes // 2**20} MB allowed")
    return rows


def _number(v) -> bool:
    return v is None or (isinstance(v, int | float) and not isinstance(v, bool))


# the views' columns that hold a moment (Unix seconds; _itemviews.py), a column of one of these names answered as a time
TIME_COLUMNS = frozenset(("at", "time", "first", "last", "entered", "arrived", "left", "p50", "p90", "start", "raised", "since",
                          "until", "started", "ended", "asked", "answered", "decided", "computed", "created", "updated",
                          "approved", "reviewed", "written", "opened", "closed", "resolved", "due", "when"))   # (format.ts TIME_FIELD's too)
_EPOCHS = (1e9, 1e10)                  # 2001 to 2286: a number of seconds a moment, not a count named "first"


def _times(name: str, i: int, rows: list[tuple]) -> bool:
    """Whether a numeric column is a moment, to be shown as one (its type ``time``), not as 1,796,039,255: a time's name
    (``TIME_COLUMNS``, or ending ``_at``), each of its values one."""
    if name.lower() not in TIME_COLUMNS and not name.lower().endswith("_at"):
        return False
    vals = [r[i] for r in rows if r[i] is not None]
    return bool(vals) and all(_EPOCHS[0] <= v < _EPOCHS[1] for v in vals)


def _long(rows: list[tuple]) -> dict:
    """``time, label, value`` rows as series, one a label (the Design Bible S1's long form), in the order each label
    first comes; a time a label has no row at is a gap."""
    times = sorted({r[0] for r in rows if r[0] is not None})
    at = {t: i for i, t in enumerate(times)}
    by: dict[str, list] = {}
    for t, label, v in rows:
        if t is not None:
            by.setdefault("" if label is None else str(label), [None] * len(times))[at[t]] = v
    return {"shape": "series", "time": times, "series": [{"key": k, "values": v} for k, v in by.items()]}


def _frame(cols: list[str], rows: list[tuple]) -> dict:
    """The answer typed by its columns (the module's words): series from a first column ``time`` (wide: numbers after
    it; long: ``time, label, value``), else a table: every column typed (``columns``) in its order; and, when its
    leading columns are names and the rest numbers, each name of a row once, its ``dims`` and ``measures`` (the
    profile a bar or a line of a dimension reads)."""
    numeric = [all(_number(r[i]) for r in rows) for i in range(len(cols))]
    if cols[0] == "time" and len(cols) > 1 and not rows:  # (none: wide or long, nothing to draw either way)
        return {"shape": "series", "time": [], "series": []}
    if cols[0] == "time" and len(cols) > 1 and all(numeric):
        return {"shape": "series", "time": [r[0] for r in rows],
                "series": [{"key": c, "values": [r[i] for r in rows]} for i, c in enumerate(cols) if i]}
    if cols[0] == "time" and len(cols) == 3 and numeric[0] and not numeric[1] and numeric[2]:
        return _long(rows)
    n = next((i for i, x in enumerate(numeric) if x), len(cols))
    if not n and rows and all(numeric):         # numbers only: each row is named by its place
        cols, rows, numeric = ["row", *cols], [(str(i + 1), *r) for i, r in enumerate(rows)], [False, *numeric]
        n = 1
    columns = [{"name": c, "type": ("time" if _times(c, i, rows) else "number") if x else "text"}
               for i, (c, x) in enumerate(zip(cols, numeric, strict=True))]
    profiled = n < len(cols) and all(numeric[n:]) and len({tuple(r[:n]) for r in rows}) == len(rows)
    return {"shape": "table", "columns": columns,
            "dims": [{"name": c, "type": "string"} for c in cols[:n]] if profiled else [],
            "measures": [{"name": c} for c in cols[n:]] if profiled else [],
            "rows": [["" if v is None and profiled and i < n else v for i, v in enumerate(r)] for r in rows]}


def _forecast(p, text: str) -> dict | None:
    """The forecast, when the text names a ``forecast_*`` view: as last worked out, never worked out on this query;
    with none (being worked out, failed, no run finished) the query is refused with why, never answered empty."""
    if not {x.lower() for x in _WORD.findall(text)} & {*_itemviews.FORECAST, *_itemviews.GROUP_FUNCTIONS}:
        return None
    from ..web.eta_api import current
    fc = current(p, p.model)
    if fc is None:
        raise SourceError("unknown", "the forecast is being worked out; ask again shortly")
    if fc.get("none"):
        raise SourceError("unknown", f"no forecast: {fc['none']}")
    return fc


_COMMENT = re.compile(r"^[ \t]*#.*$", re.M)


def uncommented(text: str) -> str:
    """``text`` with each line that starts with ``#`` (a comment, as the other sources read it: the query drafter's
    ``# ... !!make`` line that stays in the box) blanked, each character a space, so a place in it is where it was."""
    return _COMMENT.sub(lambda m: " " * len(m.group()), text) if "#" in text else text


def rows(p, spec, text: str, params: dict, seconds: float, transcript: bool = False,
         most: int | None = None) -> tuple[list[str], list[tuple]]:
    """``text`` asked of project ``p``'s item views as any SQL query is (checked on a stand-in, then run on the views,
    bounded in time and size): its columns and its rows. ``transcript``: read the index that folds transcripts too
    (spec/items.py ``asks_transcript``); ``most``: the rows it may answer (a generated query's own bound, past the
    panel's ``_frames.MOST_ROWS``)."""
    deadline = time.monotonic() + seconds
    text = oldwords.sql(uncommented(text))
    from ..spec.itemindex import index_for
    ix = index_for(p.events, spec, transcript)
    if ix is None:
        raise SourceError("unknown", "this project's record is kept nowhere on disk, so it has no item index to read")
    why: list = []
    fc = _forecast(p, text)
    try:                                        # (on a stand-in first: only a text that passed reaches the index)
        own = _itemviews.check(spec, deadline, text, params, why, fc)
    except sqlite3.Error as e:
        raise _refusal(e, why, seconds) from None
    except Exception as e:                      # (never fails open)
        raise SourceError("refused", f"the query could not be checked ({type(e).__name__})") from None
    try:
        with _itemviews.opened(ix, spec, deadline, text, why, own, fc) as (c, _):
            cur = c.execute(text, params)
            if cur.description is None:
                raise SourceError("refused", "the text holds no SELECT")
            return [d[0] for d in cur.description], _fetched(cur, most)
    except sqlite3.Error as e:
        raise _refusal(e, why, seconds) from None


READING_WINDOW = 3600.0     # what a sensor's SQL query binds :since to: an hour before the reading (:until, now)
READING_STEP = 60.0


def one_number(cols: list[str], rows: list[tuple]) -> tuple[float | None, str]:
    """The one number a sensor reads from a SQL answer, or None and why not: one row holding one number (``SELECT
    count(*) ...``), or a series (a first column ``time``) of one line, its latest value."""
    if cols and cols[0] == "time" and len(cols) > 1:
        f = _frame(cols, rows)
        if f["shape"] == "series":
            if len(f["series"]) != 1:
                return None, (f"it answers {len(f['series'])} series, and a sensor reads one: choose one (where ...) "
                              "or reduce them to one (sum, count, max)")
            got = [v for v in f["series"][0]["values"] if v is not None]
            return (float(got[-1]), "") if got else (None, "its series has no value in the window")
    if len(rows) != 1:
        return None, (f"it answers {len(rows)} rows, and a sensor reads one number: reduce them to one row (count, sum, "
                      "max) or choose one (where ...)")
    nums = [v for v in rows[0] if isinstance(v, int | float) and not isinstance(v, bool)]
    if not nums:
        return None, "its row holds no number"
    if len(nums) > 1:
        return None, f"its row holds {len(nums)} numbers ({', '.join(cols)}), and a sensor reads one: select only it"
    return float(nums[0]), ""


def unreadable(text: str) -> str | None:
    """Why a sensor cannot read this SQL text, which a page could: it reads one of the page's words (a sensor has no
    page), or the forecast's views (worked out for the page). None when it can."""
    from ..query.parse import ADDRESS
    from ._interpolate import sql_unbound
    if (got := sql_unbound(text, ADDRESS, set())) is not None:
        return (f":{got[0]} (line {got[1]} of the SQL) reads the page's word {got[0]}, and a sensor has no page: write "
                f"the {got[0]} it is about into the query")
    if {x.lower() for x in _WORD.findall(text)} & {*_itemviews.FORECAST, *_itemviews.GROUP_FUNCTIONS}:
        return "a sensor does not read the forecast's views: they are worked out for the page"
    return None


def reading(spec, events, text: str, seconds: float, now: float | None = None,
            binds: dict | None = None) -> tuple[float | None, str]:
    """A sensor's reading of a SQL query (``query: {source: sql, sql: ...}``) over this project's item views, as any
    SQL query is asked (checked, bounded): ``:since`` an hour before now, ``:until`` now, ``:step`` a minute, the page's
    words null (a sensor has no page), and the model's numbers (``:param_k``, ``:goal_g_setpoint``, ``:stock_s``:
    ``binds``, spec/modelvalues.py; the declared ones when not given); the number ``one_number`` reads from it, or
    None and why not."""
    why = unreadable(text)
    if why:
        return None, why
    from ..query.parse import PARAMS
    now = time.time() if now is None else now

    class _Asking:                               # what rows() reads of a project: its record (the item index's)
        pass
    p = _Asking()
    p.events = events
    if binds is None:
        from ..spec.modelvalues import sql_binds_for
        binds = sql_binds_for(spec)
    params = {**binds, **dict.fromkeys(PARAMS), "since": now - READING_WINDOW, "until": now, "step": READING_STEP}
    try:
        cols, got = rows(p, spec, text, params, max(0.5, min(seconds, 10.0)))
    except SourceError as e:
        return None, f"sql: {e}"
    return one_number(cols, got)


def _bound_vars(chosen: dict) -> dict:
    """A dashboard's variables as SQL binds them: ``:NAME`` the one value chosen, or null when none is (all, or not
    set: the query says what null means, ``:source is null or source = :source``); several chosen are refused (SQL
    takes one value), and a name that is not a plain word is refused (a parameter's name is a word)."""
    out = {}
    for k, vs in (chosen or {}).items():
        if not _WORD.fullmatch(k):
            raise SourceError("refused", f"a variable's name is a plain word, so SQL can bind it as :NAME; {k[:60]!r} is not")
        vs = list(vs)
        if len(vs) > 1:
            raise SourceError("refused", f":{k} has {len(vs)} values chosen; in SQL a variable is one value, or none (null)")
        out[k] = str(vs[0]) if vs else None
    return out


def _bound(w) -> dict:
    """What a query's ``:name``s are bound to: the window (``:since``, ``:until``, ``:step``), every one of the page's
    words (query/parse.py PARAMS: null when not asked with it) and the dashboard's variables (``_bound_vars``: a
    variable named as one of the page's words takes its place), never written into its text."""
    from ..query.parse import PARAMS
    from ..spec.modelvalues import sql_binds_for
    _, spec = _project()
    return {**sql_binds_for(spec), **dict.fromkeys(PARAMS), **(w.params or {}),   # :param_k, :goal_g_setpoint (declared)
            **_bound_vars(getattr(w, "vars", None) or {}), "since": w.since, "until": w.until, "step": w.step}


def query(src, text: str, w) -> dict:
    from ..query.parse import ADDRESS
    text = uncommented(text)
    from ._interpolate import sql_unbound
    given = {k for k, v in (w.params or {}).items() if v is not None} | set(getattr(w, "vars", None) or {})
    if (got := sql_unbound(text, ADDRESS, given)) is not None:
        word, line = got
        raise SourceError("refused", f":{word} (line {line} of the SQL) reads the page's word {word}, and this page has "
                                     f"no {word}: ask it on a page that has one, or say what none means "
                                     f"(:{word} is null or ... = :{word})")
    p, spec = _project()
    cols, got = rows(p, spec, text, _bound(w), w.seconds)
    return _frame(cols, got)


def suggest(src, what: str, prefix: str, metric: str, label: str, seconds: float, most: int) -> tuple[list, bool]:
    """Views (``metrics``) and a view's columns (``labels``, every view's when none is named); no values."""
    _, spec = _project()
    every = _itemviews.views(spec)
    if what == "metrics":
        names = list(every)
    elif what == "labels":
        names = list(every.get(metric, ())) if metric else sorted({c for cs in every.values() for c in cs})
    else:
        names = []
    got = [n for n in names if n.startswith(prefix)]
    return got[:most], len(got) > most
