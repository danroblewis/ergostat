"""How coupled two sets of parts are: the five signs of docs/proposals/model-algebra.md 10.3 (D15), each a cover
reader the evaluator calls for ``overlap`` and ``shared``. A set of parts is the graph's node ids (``materialization.task``,
``block.drafter``, ``stock.tasks-running``), as a slice holds them.

| sign | what is counted | read from |
|---|---|---|
| ``events`` | the events both sets' materializations fold | the item index's ``shared_events`` (window minutes) |
| ``readings`` | the series both sets' sensors read | the model's selectors: names, no store read |
| ``flows`` | the flows from a part of one to a part of the other | the graph's ``flow`` edges |
| ``stocks`` | one set's stocks used by the other (an ``information`` or ``signal`` edge across) | the graph |
| ``explained`` | the events one set's blocks send that none of its materializations fold, and the other's do | ``shared_events`` |

Every sign costs the model's size, or the window's minutes of ``shared_events`` (rows: minutes x the distinct
sources and sets of materializations active in them): never the record, so it does not grow as the record does.

The plain API, for the evaluator::

    from ergostat.modelquery.coupling import Coupling
    c = Coupling(model, events)                       # the flat model (its .spec), and the record (p.events)
    c.overlap(a, b, since, until)                     # the five signs, one row each
    c.events(a, b, since, until); c.readings(a, b); c.flows(a, b); c.stocks(a, b); c.explained(a, b, since, until)
    c.materializations(a); c.blocks(a); c.series(a)        # a set's own cover: its materializations, blocks, series

Each sign is a ``Sign``: ``a`` and ``b`` (each set's count, where it has one), ``shared``, ``share`` (shared over
either, a Jaccard index; None where the sign is a count of edges), and ``parts``, what the shared count is made of (the
pairs of materializations, the series, the flows, the edges)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

SIGNS = ("events", "readings", "flows", "stocks", "explained")
LEVELS = ("stock",)                       # what "one uses the other's stocks" reads from (10.3)

# a PromQL selector's metric names: an identifier not followed by "(" (a function) or inside braces or quotes
_WORDS = re.compile(r"[a-zA-Z_:][a-zA-Z0-9_:]*")
_LABEL_LISTS = {"by", "without", "on", "ignoring", "group_left", "group_right"}
_PROMQL_WORDS = {"by", "without", "on", "ignoring", "group_left", "group_right", "offset", "bool", "and", "or",
                 "unless", "atan2", "inf", "nan",
                 # the aggregations, which may come before by (...) rather than their bracket
                 "sum", "min", "max", "avg", "group", "stddev", "stdvar", "count", "count_values", "bottomk", "topk",
                 "quantile", "limitk", "limit_ratio"}


@dataclass
class Sign:
    sign: str
    a: int | None
    b: int | None
    shared: int
    share: float | None
    parts: list = field(default_factory=list)
    detail: dict = field(default_factory=dict)

    def row(self, a_name: str = "a", b_name: str = "b") -> dict:
        return {"a": a_name, "b": b_name, "sign": self.sign, "a's": self.a, "b's": self.b, "shared": self.shared,
                "share": self.share, "parts": self.parts, **({"detail": self.detail} if self.detail else {})}


def metrics_of(promql: str) -> set[str]:
    """The metric names a PromQL text selects (by name, not by its labels' values)."""
    out, depth, quote, i = set(), 0, None, 0
    while i < len(promql):
        ch = promql[i]
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"`":
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "[":                               # a range or a subquery's duration: [5m], [1h:1m]
            j = promql.find("]", i)
            i = j if j > i else i
        elif depth == 0 and (m := _WORDS.match(promql, i)) and (i == 0 or not (promql[i - 1].isalnum()
                                                                               or promql[i - 1] in "_:.")):
            w, after = m[0], promql[m.end():].lstrip()
            if w in _LABEL_LISTS and after.startswith("("):          # by (team), on (team): label names, skipped
                j = promql.find(")", m.end())
                i = j + 1 if j > 0 else len(promql)
                continue
            if w not in _PROMQL_WORDS and not after.startswith("(") and not re.fullmatch(r"\d+[smhdwy]?", w):
                out.add(w)
            i = m.end()
            continue
        i += 1
    return out


def sensor_series(s) -> set[str]:
    """What one sensor reads, as keys two sensors share when they read the same: a PromQL query's metric names (by its
    source), a SQL query's text, an items sensor's materialization and states; else its own series (shared with none)."""
    q = getattr(s, "query", None) or {}
    if q.get("promql"):
        src = q.get("source") or "promql"
        return {f"{src}:{m}" for m in metrics_of(str(q["promql"]))} or {f"sensor:{s.name}"}
    if q.get("sql"):
        return {"sql:" + " ".join(str(q["sql"]).split()).lower()}
    it = getattr(s, "items", None)
    if it:
        states = it.get("state") or it.get("entering") or it.get("leaving") or ""
        states = ",".join(sorted(states)) if isinstance(states, list) else str(states)
        return {f"items:{it.get('kind') or it.get('materialization')}:{states}"}
    return {f"sensor:{s.name}"}


class Coupling:
    """The five signs between sets of parts of one model (see the module's docstring)."""

    def __init__(self, model, events=None):
        from .graph import graph_of
        self.model = model
        self.spec = getattr(model, "spec", None)
        self.g = graph_of(model)
        self.events_ = events
        self._sensors = {}                    # the flat model's sensor names (``queue.main``) to the spec's sensors
        for s in self.spec.sensors() if self.spec is not None else ():
            self._sensors.setdefault(f"{s.of.name}.{s.name}", s)
            self._sensors.setdefault(s.name, s)

    # ------------------------------------------------------------ a set's own cover
    def _of(self, parts, kind: str) -> set[str]:
        return {self.g.nodes[p].name for p in parts if p in self.g.nodes and self.g.nodes[p].kind == kind}

    def materializations(self, parts) -> set[str]:
        return self._of(parts, "materialization")

    def blocks(self, parts) -> set[str]:
        return self._of(parts, "block")

    def sensors(self, parts) -> set[str]:
        """Its sensors, and those of its stocks, flows and auxiliaries (a part covers its sensors' series: 4.2)."""
        out = self._of(parts, "sensor")
        for p in parts:
            n = self.g.nodes.get(p)
            if n is not None and n.kind in ("stock", "flow", "auxiliary"):
                out |= {self.g.nodes[t].name for t, e in self.g.neighbours(p, ("signal",), "out")
                        if self.g.nodes[t].kind == "sensor"}
        return out

    def series(self, parts) -> dict[str, set[str]]:
        """Each series its sensors read, with the sensors that read it."""
        out: dict[str, set[str]] = {}
        for name in self.sensors(parts):
            s = self._sensors.get(name)
            for k in sensor_series(s) if s is not None else {f"sensor:{name}"}:
                out.setdefault(k, set()).add(name)
        return out

    def _counts(self, since: float, until: float) -> list[tuple[str, frozenset, int]]:
        from ..spec.itemindex import index_for
        if self.events_ is None or self.spec is None:
            return []
        ix = index_for(self.events_, self.spec, False)
        return ix.shared_counts(since, until) if ix is not None else []

    # ------------------------------------------------------------ the signs
    def events(self, a, b, since: float, until: float, counts=None) -> Sign:
        pa, pb = self.materializations(a), self.materializations(b)
        na = nb = shared = either = 0
        pairs: dict[tuple, int] = {}
        for _, ks, n in self._counts(since, until) if counts is None else counts:
            ia, ib = ks & pa, ks & pb
            na += n if ia else 0
            nb += n if ib else 0
            either += n if ia or ib else 0
            if ia and ib:
                shared += n
                for x in ia:
                    for y in ib:
                        pairs[(x, y)] = pairs.get((x, y), 0) + n
        return Sign("events", na, nb, shared, round(shared / either, 6) if either else None,
                    [{"a": f"materialization.{x}", "b": f"materialization.{y}", "events": n}
                     for (x, y), n in sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))])

    def readings(self, a, b) -> Sign:
        ra, rb = self.series(a), self.series(b)
        both = set(ra) & set(rb)
        either = set(ra) | set(rb)
        return Sign("readings", len(ra), len(rb), len(both), round(len(both) / len(either), 6) if either else None,
                    [{"series": k, "a": sorted(f"sensor.{s}" for s in ra[k]), "b": sorted(f"sensor.{s}" for s in rb[k])}
                     for k in sorted(both)])

    def flows(self, a, b) -> Sign:
        """Each flow whose way (its source stock, the flow, its target stock, as the graph has them) passes from a
        part only of one set to a part only of the other."""
        a, b = set(a), set(b)
        only_a, only_b = a - b, b - a
        got = []
        for f, n in self.g.nodes.items():
            if n.kind != "flow":
                continue
            src = [s for s, e in self.g.neighbours(f, ("flow",), "in")]
            tgt = [t for t, e in self.g.neighbours(f, ("flow",), "out")]
            way = [*src[:1], f, *tgt[:1]]
            for x, y, d in ((only_a, only_b, "a to b"), (only_b, only_a, "b to a")):
                if any(way[i] in x and way[j] in y for i in range(len(way)) for j in range(i + 1, len(way))):
                    got.append({"flow": f, "way": d, "from": src[0] if src else None, "to": tgt[0] if tgt else None})
        return Sign("flows", None, None, len(got), None, got)

    def stocks(self, a, b) -> Sign:
        """Each stock of one set that a part of the other reads: an ``information`` or ``signal`` edge out of it
        into a part only of the other (a parent's stock in a child's equation, its goal, its sensor)."""
        a, b = set(a), set(b)
        got, seen = [], set()
        for x, y, d in ((b - a, a - b, "a uses b's"), (a - b, b - a, "b uses a's")):
            for s in sorted(x):
                if s not in self.g.nodes or self.g.nodes[s].kind not in LEVELS:
                    continue
                users = sorted({t for t, e in self.g.neighbours(s, ("information", "signal"), "out") if t in y})
                if users and (s, d) not in seen:
                    seen.add((s, d))
                    got.append({"stock": s, "way": d, "by": users})
        return Sign("stocks", None, None, len(got), None, got)

    def explained(self, a, b, since: float, until: float, counts=None) -> Sign:
        """What each set's blocks send that none of its own materializations fold (its ``unexplained``, 10.2), and of that,
        what the other's materializations fold: ``a`` and ``b`` each set's unexplained events, ``shared`` both ways."""
        pa, pb, ba, bb = self.materializations(a), self.materializations(b), self.blocks(a), self.blocks(b)
        na = nb = ab = bab = 0
        by: dict[tuple, int] = {}
        for src, ks, n in self._counts(since, until) if counts is None else counts:
            if src in ba and not ks & pa:
                na += n
                if ks & pb:
                    ab += n
                    for p in ks & pb:
                        by[(f"block.{src}", f"materialization.{p}", "a's by b")] = by.get((f"block.{src}", f"materialization.{p}", "a's by b"), 0) + n
            if src in bb and not ks & pb:
                nb += n
                if ks & pa:
                    bab += n
                    for p in ks & pa:
                        by[(f"block.{src}", f"materialization.{p}", "b's by a")] = by.get((f"block.{src}", f"materialization.{p}", "b's by a"), 0) + n
        either = na + nb
        return Sign("explained", na, nb, ab + bab, round((ab + bab) / either, 6) if either else None,
                    [{"block": s, "materialization": p, "way": w, "events": n} for (s, p, w), n in sorted(by.items())],
                    {"a's by b": ab, "b's by a": bab})

    def overlap(self, a, b, since: float, until: float) -> list[Sign]:
        """The five signs, in the doc's order; the record's counts read once."""
        counts = self._counts(since, until)
        return [self.events(a, b, since, until, counts), self.readings(a, b), self.flows(a, b), self.stocks(a, b),
                self.explained(a, b, since, until, counts)]
