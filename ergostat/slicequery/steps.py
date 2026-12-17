"""The steps (design section 3), each a function ``Slice -> Slice`` written as its formula:

    NOUN K [names]                 H n down(X)            X: the members of G of kind K (named)
    where phi                      H n Surv_phi           the members whose nearest tested member at or above them
                                                          (in G) passes, or that have none (review 2, 3)
    without K [names]              H \\ down(X)
    during, at                     the query's one window, applied at the start to every timed kind (rule 8)
    follow r                       H u (S0 n down(T))     T: the ends of the non-empty walks from H that r accepts, in S0
    between X1 and X2              H n down(P)            P: the members on a simple path between the ends in the
                                                          undirected graph of the model's relations among H (the
                                                          record's only with `through the record`), each end with its
                                                          contents one node; or, `along r`, on a walk matching r

Every narrowing but ``between`` is an intersection with a set fixed by G and the step's text (Lemma F)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import meta, paths
from .slice import Ctx, Slice, in_window

# ---- tests: three-valued, as SQL: a missing attribute is unknown, and where keeps only true or untested -----------


def num(v):
    if isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def compare(a, op: str, b):
    """Values as written (review 9): a number literal equals the stored number; ``true``/``false`` a boolean; text is
    compared exactly, case included. Ordering is for numbers (and times) only: ordering text is unknown."""
    if a is None:
        return None
    if op == "~":
        try:
            return re.search(str(b), str(a)) is not None
        except re.error:                               # not a regular expression: matched as the text it is
            return str(b) in str(a)
    if isinstance(a, bool):
        bb = {"true": True, "false": False}.get(str(b), b)
        return {"=": a == bb, "!=": a != bb}.get(op)
    na, nb = num(a), num(b)
    if na is not None and nb is not None and not isinstance(a, str):
        a, b = na, nb
    elif op in ("<", "<=", ">", ">="):
        return None
    else:
        a, b = str(a), str(b)
    return {"=": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


@dataclass
class Cmp:
    attr: str
    op: str
    value: object
    scope: str | None = None                           # `where lead.state = read`: only lead's items are tested

    def leaves(self):
        return [self]

    def tests(self, g, x: int) -> bool:
        sc = g.scope(x)
        return (self.scope is None or sc == self.scope or g.kind[x] == self.scope) and self.attr in g.scope_attrs[sc]

    def eval(self, g, x: int):
        v = g.get(x, self.attr)
        if self.op == "in":
            return None if v is None else any(compare(v, "=", w) for w in self.value)
        if self.op == "has":
            return v is not None
        return compare(v, self.op, self.value)

    def text(self) -> str:
        a = f"{self.scope}.{self.attr}" if self.scope else self.attr
        if self.op == "has":
            return f"has {a}"
        if self.op == "in":
            return f"{a} in ({', '.join(map(str, self.value))})"
        return f"{a} {self.op} {self.value}"


@dataclass
class Not:
    t: object

    def leaves(self):
        return self.t.leaves()

    def tests(self, g, x):
        return self.t.tests(g, x)

    def eval(self, g, x):
        v = self.t.eval(g, x)
        return None if v is None else not v

    def text(self):
        return f"not {self.t.text()}"


@dataclass
class Bool:
    op: str
    parts: list

    def leaves(self):
        return [c for p in self.parts for c in p.leaves()]

    def tests(self, g, x):
        return any(p.tests(g, x) for p in self.parts)

    def eval(self, g, x):
        vs = [p.eval(g, x) for p in self.parts]
        if self.op == "and":
            return False if False in vs else (None if None in vs else True)
        return True if True in vs else (None if None in vs else False)

    def text(self):
        return f" {self.op} ".join(p.text() for p in self.parts)


# ---- the steps ----------------------------------------------------------------------------------------------------


def noun(ctx: Ctx, sl: Slice, kind: str, names=()) -> Slice:
    g = ctx.g
    X = g.select(kind, names)
    return Slice(frozenset(_within(g, sl.H, X)), sl.W)


def _within(g, H, X) -> set[int]:
    """H n down(X): each held member whose chain meets X (or the ranges of X's contents, when fewer)."""
    if not X:
        return set()
    rs = g.ranges(X)
    size = sum(b - a for a, b in rs)
    if size < len(H):
        return {i for a, b in rs for i in range(a, b) if i in H}
    par = g.parent
    out = set()
    for x in H:
        c = x
        while c >= 0:
            if c in X:
                out.add(x)
                break
            c = par[c]
    return out


def without(ctx: Ctx, sl: Slice, kind: str, names=()) -> Slice:
    g = ctx.g
    X = g.select(kind, names)
    return Slice(sl.H - frozenset(_within(g, sl.H, X)), sl.W)


def verdict(g, test, x: int, memo: dict):
    """The test's verdict on x: that of the nearest member at or above x (in G) the test tests; None when none is."""
    chain, cur = [], x
    while True:
        if cur in memo:
            v = memo[cur]
            break
        chain.append(cur)
        if test.tests(g, cur):
            v = test.eval(g, cur) is True
            break
        p = g.parent[cur]
        if p < 0:
            v = None
            break
        cur = p
    for c in chain:
        memo[c] = v
    return v


def where(ctx: Ctx, sl: Slice, test) -> Slice:
    g, memo = ctx.g, {}
    return Slice(frozenset(x for x in sl.H if verdict(g, test, x, memo) is not False), sl.W)


def window(ctx: Ctx, sl: Slice, lo: float, hi: float) -> Slice:
    """The window as a narrowing: the timed members outside [lo, hi] go (applied once, at the start)."""
    W = (max(sl.W[0], lo), min(sl.W[1], hi))
    return Slice(frozenset(x for x in sl.H if in_window(ctx.g, x, W)), W)


def follow(ctx: Ctx, sl: Slice, text: str) -> Slice:
    g = ctx.g
    T, used, notes = paths.endpoints(g, text, sl.H, ctx.S0)
    ctx.notes.extend(notes)
    unknown = sorted({lab for (lab, _, _) in used if lab != paths.CONTAIN and lab not in g.labels})
    if unknown:
        ctx.notes.append(f"follow {text}: the model has no relation {', '.join(unknown)}; it reaches nothing by it")
    shared = sorted({lab for (lab, _, q) in used if lab in g.labels and q is None and len(g.label_kinds[lab]) > 1
                     and len({a for a, _ in g.label_kinds[lab]}) > 1})
    for lab in shared:
        ctx.notes.append(f"follow {text}: {lab} is the name of relations from "
                         f"{', '.join(sorted({a for a, _ in g.label_kinds[lab]}))}; it walks them all "
                         f"(SCOPE.{lab} walks one)")
    add = _within(g, ctx.S0, T)
    return Slice(sl.H | frozenset(add), sl.W)


def _ends_rep(g, ends: set[int]):
    memo: dict[int, int] = {}

    def r(y: int) -> int:                              # the topmost end at or above y, else y itself
        if y in memo:
            return memo[y]
        top, cur = y, y
        while cur >= 0:
            if cur in ends:
                top = cur
            cur = g.parent[cur]
        memo[y] = top
        return top
    return r


def between(ctx: Ctx, sl: Slice, a, b, along: str | None = None, record: bool = False) -> Slice:
    """``a``, ``b``: (kind, names). The default walks the model's own relations (parts, schema, items' associations);
    ``record``: the record's too (event entries and moves: `through the record`, open question 3)."""
    g, H = ctx.g, sl.H
    X1, X2 = g.select(*a), g.select(*b)
    A, B = _within(g, H, X1), _within(g, H, X2)
    if along:
        P, used, notes = paths.along(g, along, A, B, H)
        ctx.notes.extend(notes)
        return Slice(frozenset(_within(g, H, P)), sl.W)
    r = _ends_rep(g, X1 | X2)
    # (the default's edges: those of the model, neither end a member of the record; fixed by G, so L2 holds)
    keep = (lambda i: True) if record else (lambda i: g.kind[i] not in meta.RECORD)
    rep = {x: r(x) for x in H}
    SRC, DST = ("<A>",), ("<B>",)
    adj: dict = {v: set() for v in rep.values()}
    for x in H:
        if not keep(x):
            continue
        for _, y in g.out[x]:
            if y in H and rep[y] != rep[x] and keep(y):
                adj[rep[x]].add(rep[y])
                adj[rep[y]].add(rep[x])
    adj[SRC], adj[DST] = {rep[x] for x in A}, {rep[x] for x in B}
    P = adj[SRC] & adj[DST]                            # a member that is both ends is on the empty path
    for v in adj[SRC]:
        adj[v].add(SRC)
    for v in adj[DST]:
        adj[v].add(DST)
    P |= paths.on_simple_paths(adj, SRC, DST) - {SRC, DST}
    return Slice(frozenset(_within(g, H, P)), sl.W)
