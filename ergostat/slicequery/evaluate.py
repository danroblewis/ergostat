"""A query evaluated on a graph: the start, the one window, each step in order, and the trail (the slice after each
step). The composition of the steps of section 3; every prefix is a query (L7)."""

from __future__ import annotations

from dataclasses import dataclass

from . import steps as st
from .parse import Query, at_of, parse, window_of
from .slice import INF, Ctx, Slice


@dataclass
class Answer:
    query: Query
    slice: Slice
    trail: list            # [(step text, Slice)] for every prefix, the start first
    ctx: Ctx
    now: float

    @property
    def g(self):
        return self.ctx.g


def evaluate(g, text_or_query, now: float | None = None, W=None, graph_at=None) -> Answer:
    """``now``: the clock (a page reads it once; tests give it; none: the newest time in G). ``W``: the page's window
    (none: the record's extent in G, review 6). ``graph_at(t)``: G as of t, for ``at`` (none: G with its record cut
    at t, which is G_t where nothing but the record is timed)."""
    q = text_or_query if isinstance(text_or_query, Query) else parse(text_or_query)
    if now is None:
        now = g.extent()[1]
    t = at_of(q)
    if t is not None and graph_at is not None:
        g = graph_at(t)
    lo, hi = W if W is not None else g.extent()
    W = window_of(q, now, lo, hi)
    return _run(g, q, now, W, graph_at)


def _run(g, q: Query, now: float, W, graph_at) -> Answer:
    g2, H_all, S0_all, notes = _start(g, q, now, W, graph_at)
    ctx0 = Ctx(g2, S0_all)
    sl = st.window(ctx0, Slice(H_all, (-INF, INF)), *W)
    ctx = Ctx(g2, frozenset(x for x in S0_all if g2.time[x] is None or W[0] <= g2.time[x] <= W[1]), list(notes))
    trail = [(_start_text(q), sl)]
    for s in q.steps:
        if s.word in ("during", "at"):
            continue                                   # the query's one window, applied at the start
        sl = apply(ctx, sl, s)
        trail.append((s.text, sl))
    if q.rendering is not None and q.rendering.unknown:
        ctx.notes.append(f"as {q.rendering.r}: {', '.join(q.rendering.unknown)} is not a word of as "
                         "(of, by, a measure, sorted by, first): drawn without it")
    return Answer(q, sl, trail, ctx, now)


def _start_text(q: Query) -> str:
    return _head(q.text)


def _head(text: str) -> str:
    from .parse import split_top, strip_comments
    return split_top(strip_comments(text).strip(), "|")[0]


def _start(g, q: Query, now, W, graph_at):
    kind = q.start[0]
    if kind == "all":
        H = frozenset(range(g.n))
        return g, H, H, []
    if kind == "system":
        name = q.start[1]
        X = g.select("system", [name])
        if not X:
            known = ", ".join(sorted(g.name[i] for i in g.by_kind.get("system", ())))
            return g, frozenset(), frozenset(), [f"{name} is not a system of this model ({known}): it holds nothing"]
        H = frozenset(g.down(X))
        return g, H, H, []
    if kind == "meta":
        from .reflect import meta_graph
        inner = _run(g, q.start[1], now, W, graph_at) if q.start[1] is not None else None
        mg = meta_graph(inner.g if inner else g, inner)
        H = frozenset(range(mg.n))
        return mg, H, H, []
    # a group: the union of its parts' held members; its S0 the union of theirs (review 5: (Q) | s = Q | s)
    parts = [_run(g, sub, now, W, graph_at) for sub in q.start[1]]
    graphs = []
    for a in parts:
        if all(a.g is not x for x in graphs):
            graphs.append(a.g)
    if len(graphs) == 1:
        H = frozenset().union(*(a.slice.H for a in parts))
        S0 = frozenset().union(*(a.ctx.S0 for a in parts))
        return graphs[0], H, S0, [n for a in parts for n in a.ctx.notes]
    from .reflect import union_graph
    g2, maps = union_graph(graphs)
    H, S0 = set(), set()
    for a in parts:
        m = maps[id(a.g)]
        H |= {m[x] for x in a.slice.H}
        S0 |= {m[x] for x in a.ctx.S0}
    return g2, frozenset(H), frozenset(S0), [n for a in parts for n in a.ctx.notes]


def apply(ctx: Ctx, sl: Slice, s) -> Slice:
    w = s.word
    if w == "noun":
        kind, names = s.args
        out = st.noun(ctx, sl, kind, names)
        if names:
            lost = [nm for nm in names if not ctx.g.select(kind, [nm])]
            if lost:
                ctx.notes.append(f"{s.text}: the model has no {kind} {', '.join(lost)}; nothing of it is kept")
        return out
    if w == "where":
        return st.where(ctx, sl, s.args[0])
    if w == "without":
        return st.without(ctx, sl, *s.args)
    if w == "follow":
        return st.follow(ctx, sl, s.args[0])
    if w == "between":
        a, b, along, record = s.args
        return st.between(ctx, sl, a, b, along, record)
    if w == "during" and s.args[1] is not None:       # (a step alone: the window as a narrowing, as the start applies it)
        return st.window(ctx, sl, *s.args)
    if w == "unknown":
        ctx.notes.append(f"{s.args[0]!r} is not a step (a noun, where, without, during, at, follow, between, as): "
                         "the slice is unchanged")
        return sl
    if w == "unreadable":
        ctx.notes.append(f"{s.text}: {s.args[0]}: the slice is unchanged")
        return sl
    return sl
