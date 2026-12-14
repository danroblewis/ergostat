"""What a model query asks of the other three sources (docs/bible/proposals/model-query.md section 2, 5.6): the PromQL,
SQL and event queries it writes, each kept in ``compiled`` (shown read-only, never edited), asked within the request's
budget. SQL binds every word it uses as a parameter and reads the stable views by ``materialization = :materialization`` (a
materialization's own view is never named: ``ergostat.*`` materializations have none); events are asked through the record's own
index (eventquery.py), never a scan; PromQL is asked of VictoriaMetrics as every panel's is. Nothing here reads the
record whole, so what a query costs does not grow with the record."""

from __future__ import annotations

import re
import time

from ..query.buckets import grid


class Asker:
    """One model query's asking: the project, the window, the budget, and what it asked (``compiled``) and could not
    (``notes``, once per reason)."""

    def __init__(self, live, p, since: float, until: float, points: int, deadline: float, past: bool):
        self.live, self.p = live, p
        self.model = p.model
        self.spec = getattr(self.model, "spec", None)
        self.since, self.until, self.points, self.deadline, self.past = since, until, points, deadline, past
        self.compiled: list[dict] = []
        self.computed: list[dict] = []          # the readings ergostat computes itself (no query text): part, reading
        self.notes: list[str] = []
        self.about: tuple[str, str] | None = None    # the part and the reading being read: what each query is for
        self.dry = False                        # written only, never asked (the readings a drawing's parts carry)
        self.page: dict[str, str] = {}          # the page's words and the dashboard's variables it was asked with
        self._snap = None
        self.candles = False                    # its series asked as candles (a candlestick's agg: ohlc)
        self.rollup: str | None = None          # the PromQL function each bucket of a series is read by, for a candle
        self.start: str | None = None           # the system the query starts from (a process map's readings: its)
        self.top = False                        # it starts from the top level's view ($system there), not all
        self._map: dict | None = None
        self.memo: dict = {}                    # what a reading worked out once for the query (a goal's root)

    @property
    def snap(self) -> dict:
        """The moment's snapshot (state.py), made once a request, shared with the page's other asks (Live.snapshot)."""
        if self._snap is None:
            self._snap = self.live.snapshot(self.p, self.until - self.since, self.until if self.past else None)
        return self._snap

    def process_map(self) -> dict:
        """The process map of the system the query starts from, as the Diagrams page's Process view draws it with no
        choice of its own (web/server.py ``drawn``: kept a few seconds, so the diagram's ask and this share one
        reading of the window's events)."""
        if self.dry:
            return {}
        if self._map is None:
            from ..web.server import drawn
            self._map = drawn(self.live, self.p, self.snap, self.until if self.past else None, "process",
                              system=self.start, process={"materializations": None, "by": None, "paths": None})
        return self._map

    def seconds(self) -> float:
        return max(0.0, self.deadline - time.monotonic())

    def note(self, words: str) -> None:
        if words not in self.notes:
            self.notes.append(words)

    def _kept(self, source: str, text: str, params: dict | None = None) -> None:
        copy, written = custom(source, text, params or {}, self.page)
        x = {"source": source, "text": text, **({"params": params} if params else {}),
             **({"part": self.about[0], "reading": self.about[1]} if self.about else {}),
             "copy": copy, **({"written_in": written} if written else {})}
        if x not in self.compiled:
            self.compiled.append(x)

    def computed_reading(self, part: str, reading: str) -> None:
        """A reading ergostat computes itself (the snapshot, state.py, stuck.py): no query text to show."""
        x = {"part": part, "reading": reading}
        if x not in self.computed:
            self.computed.append(x)

    def reading(self, part: str, reading: str, how, *args):
        """``how(*args)``, the queries it writes kept as this part's reading's (``part``, ``reading`` in compiled)."""
        was, self.about = self.about, (part, reading)
        try:
            return how(*args)
        finally:
            self.about = was

    def sql(self, text: str, params: dict) -> tuple[list[str], list[tuple]] | None:
        """The rows of a SQL query this query wrote (``params`` bound, never written in); None when it cannot be
        asked (said in ``notes``)."""
        self._kept("sql", text, params)
        if self.dry:
            return None
        from ..datasources import SourceError
        from ..datasources import sql as source
        if self.seconds() <= 0:
            self.note("sql: busy: this request ran out of time; try again")
            return None
        try:
            return source.rows(self.p, self.spec, text, {**params, "since": self.since, "until": self.until,
                                                       "step": (self.until - self.since) / max(1, self.points - 1)},
                               min(self.seconds(), 10.0))
        except SourceError as e:
            self.note(f"sql: {e}")
            return None

    def promql(self, text: str) -> dict | None:
        """The answer of a PromQL query this query wrote, over the window (``times``, ``series``); None when it cannot
        be asked (said in ``notes``)."""
        if self.rollup:                         # (a candle's open, high, low, close or count: each bucket's, by VictoriaMetrics)
            step = grid(self.since, self.until, self.points).step
            plain = re.fullmatch(r"[A-Za-z_:][A-Za-z0-9_:]*(\{[^{}]*\})?", text)
            text = f"{self.rollup}({text}[{step:g}s])" if plain else f"{self.rollup}(({text})[{step:g}s:])"
        self._kept("promql", text)
        if self.dry:
            return None
        from .. import datasources
        if self.seconds() <= 0:
            self.note("promql: busy: this request ran out of time; try again")
            return None
        try:
            return datasources.query(self.spec, "promql", text, grid(self.since, self.until, self.points),
                                     self.seconds(), {"window": [window(self.since, self.until)]},
                                     store=getattr(self.p, "measurements", None), project=self.p)
        except datasources.SourceError as e:
            self.note(f"promql: {e}")
            return None
        except Exception as e:                        # (its type only: the words may hold the source's address)
            self.note(f"promql: could not be read ({type(e).__name__})")
            return None

    def now(self, text: str) -> float | None:
        """A PromQL query's newest value in the window (its series summed), or None."""
        got = self.promql(text)
        if not got:
            return None
        cols = [s.get("values") or [] for s in got.get("series") or []]
        for i in range(max((len(c) for c in cols), default=0) - 1, -1, -1):
            vals = [c[i] for c in cols if i < len(c) and c[i] is not None]
            if vals:
                return float(sum(vals))
        return None

    def events(self, text: str, n: int, whole: bool = False, offset: int = 0) -> dict | None:
        """The newest ``n`` events the events-language query ``text`` holds for in the window (``whole``: whenever they
        were recorded, a session read whole), past the newest ``offset`` (a page further back), through the record's
        index (eventquery.listed); None when it cannot be asked."""
        self._kept("events", text)
        if self.dry:
            return None
        from ..eventquery import QueryError, listed
        if self.seconds() <= 0:
            self.note("events: busy: this request ran out of time; try again")
            return None
        try:
            return listed(self.p.events, text, spec=self.spec, n=n, since=None if whole else self.since,
                          until=None if whole else self.until, offset=offset)
        except QueryError as e:
            self.note(f"events: {e}")
            return None
        except Exception as e:
            self.note(f"events: could not be read ({type(e).__name__}: {e})")
            return None


    def history(self, item: str, terms: list[str], n: int, offset: int) -> dict | None:
        """One item's history a page at a time (spec/items.history): the events its materialization folds into it, from its
        start to the window's end, those the events-language ``terms`` hold for, newest first past ``offset``, each
        with what it made of it; never the record's other events. None when it cannot be asked (a term the events
        language holds only against the index: unexplained())."""
        self._kept("events", " and ".join([f"key == {text(item)}", *terms]))
        if self.dry:
            return None
        from ..eventquery import QueryError, compile_query, _env, _uses_unexplained
        from ..spec.handlers import evaluate
        from ..spec.items import history
        q = None
        if terms:
            try:
                q = compile_query(" and ".join(terms))
            except QueryError as e:
                self.note(f"events: {e}")
                return None
            if _uses_unexplained(q):
                return None
        try:
            return history(self.p.events, self.spec, item, (lambda e: bool(evaluate(q, _env(e)))) if q else None,
                           n=n, offset=offset, until=self.until if self.past else None)
        except Exception as e:
            self.note(f"events: {item}'s history could not be read ({type(e).__name__}: {e})")
            return None

    def refused(self, item: str) -> list[dict] | None:
        """One item's refused changes, newest first (spec/items.refused): from its fold as its history keeps it, costing
        that item's events only, never the record's. None when it cannot be read (said in ``notes``)."""
        self._kept("events", f"key == {text(item)}")
        if self.dry:
            return None
        from ..spec.items import refused
        try:
            return refused(self.p.events, self.spec, item, until=self.until if self.past else None)
        except Exception as e:
            self.note(f"refused: {item}'s fold could not be read ({type(e).__name__}: {e})")
            return None

    def item_part(self, what: str, item: str) -> dict | None:
        """One item's ``spans`` or ``relations`` (spec/items.spans, spec/items.relations): from its fold as its history
        keeps it, costing that item's events only, never the record's. None when it cannot be read (said in
        ``notes``) or it has none."""
        self._kept("events", f"key == {text(item)}")
        if self.dry:
            return None
        from ..spec import items
        try:
            return getattr(items, what)(self.p.events, self.spec, item, until=self.until if self.past else None)
        except Exception as e:
            self.note(f"{what}: {item}'s fold could not be read ({type(e).__name__}: {e})")
            return None

    def buckets(self, item: str, materialization: str | None, n: int) -> dict | None:
        """One item's own events (not its transcript's lines) per round time bucket over its whole life, by kind
        (spec/itemstats.item_events: that item's fold's events, never the record's); None when it cannot be read."""
        self._kept("events", f"key == {text(item)}")
        if self.dry:
            return None
        from ..spec.itemstats import item_events
        try:
            return item_events(self.p.events, self.spec, item, materialization, until=self.until if self.past else None, n=n)
        except Exception as e:
            self.note(f"buckets: {item}'s events could not be read ({type(e).__name__}: {e})")
            return None

    def counted(self, sources: list[str], since: float, step: float | None = None, points: int = 0,
                until: float | None = None) -> dict | None:
        """How many events each source (a block, as a source) recorded from ``since`` to the window's end, a bucket of
        ``step`` seconds too, ``points`` of them ending at ``until``, (eventquery.by_source: the index's own (source, time) index, never the
        record); None when it cannot be asked."""
        for s in sources:
            self._kept("events", f"source == {s!r} or source.startswith({(s + '/')!r})")
        if self.dry:
            return None
        from ..eventquery import by_source
        try:
            return by_source(self.p.events, sources, since, self.until if until is None else until, step, points)
        except Exception as e:
            self.note(f"events: could not be counted ({type(e).__name__}: {e})")
            return None


WINDOW_WORDS = ("since", "until", "step")       # the window: every SQL query is asked with them (datasources/sql.py)


def window(since: float, until: float) -> str:
    """``$window`` as PromQL takes it (datasources.promql_words)."""
    return f"{max(1, round(until - since))}s"


def custom(source: str, text: str, params: dict, page: dict[str, str]) -> tuple[str, list[str]]:
    """A compiled query as a custom panel of its own asks it ("Copy as a custom panel"), following the page as the
    compiled one does: the window and the page's words (and the dashboard's variables) stay parameters (SQL's ``:NAME``,
    PromQL's ``$window`` and ``$NAME``); a value the model query put in that some page word holds is that word; only a
    value no page word holds is written in, as a literal, and named in what it returns beside the text."""
    import re
    if source == "sql":
        written: list[str] = []

        def one(m):
            k = m.group(1)
            if k in WINDOW_WORDS or k not in params:
                return m.group(0)
            v = params[k]
            if v is not None and page.get(k) == str(v):
                return m.group(0)                          # the page's own word, bound as the page binds it
            same = next((w for w, pv in sorted(page.items()) if v is not None and pv == str(v)), None)
            if same is not None:
                return f":{same}"
            written.append(k)
            return str(v) if isinstance(v, int | float) and not isinstance(v, bool) else "null" if v is None \
                else "'" + str(v).replace("'", "''") + "'"
        return re.sub(r"(?<!:):([A-Za-z_]\w*)", one, text), list(dict.fromkeys(written))
    if source == "promql":                           # a label value a page word holds: that word, written in by its rules
        def lab(m):
            v = m.group(2).replace('\\"', '"').replace("\\\\", "\\")
            same = next((w for w, pv in sorted(page.items()) if pv == v), None)
            return f'{m.group(1)}"${same}"' if same else m.group(0)
        return re.sub(r'(=~?|!=)"((?:[^"\\]|\\.)*)"', lab, text), []
    return text, []


def label(v: str) -> str:
    """A label value as PromQL writes it in a selector."""
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def regex(names) -> str:
    """Names as one PromQL regex (``=~``), each matched as itself."""
    import re
    return label("|".join(re.escape(str(n)) for n in names))


def text(v: str) -> str:
    """A text as the events language writes it (a Python literal: never read as the language)."""
    return repr(str(v))


def selector(spec, series: str) -> str:
    """A series' PromQL selector, under the model's own names (promnames.py)."""
    from ..promnames import names_for
    got = names_for(spec).labels(series)
    name = got.pop("__name__")
    return name + ("{" + ", ".join(f"{k}={label(v)}" for k, v in sorted(got.items())) + "}" if got else "")
