"""The slice and the steps (design section 3). Every step is a function Slice -> Slice written as in the design:

  Slice  sigma = (H, W)          H the held members (a subset of the start S0, every timed one in W); the context
                                 ctx(H) = up(H) \\ H is derived, drawn as frames, never held, never a seed *(review 1)*
  NOUN K [names]                 H n down(X_G)          X_G the members of G of kind K (and named)
  where phi                      H n Surv_phi           Surv: the members whose nearest tested member at or above them
                                                         (in G) passes, or that have none *(review 2, 3)*
  without K [names]              H \\ down(X_G)
  during I                       the query's one window, applied at the start to every timed kind
  follow r                       H u (S0 n down(T)),    T the ends of the non-empty walks from H that r accepts, in S0
  between X1 and X2 [along r]    H n down(P),           P the members on a simple path between the ends (undirected,
                                                         each end with its contents as one node), or on a walk
                                                         matching r (directed)
Every narrowing but `between` is an intersection with a set fixed by G and the step's text.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import rpq

INF = math.inf


@dataclass(frozen=True)
class Slice:
    H: frozenset
    W: tuple = (-INF, INF)

    @property
    def S(self):                                       # the held members (the name the tests and renderings use)
        return self.H

    def __le__(self, o):                               # the slice order: fewer held members, a narrower window
        return self.H <= o.H and o.W[0] <= self.W[0] and self.W[1] <= o.W[1]


@dataclass
class Ctx:
    g: object
    S0: frozenset                                      # the start's members in the window (follow never leaves them)
    notes: list = field(default_factory=list)


def in_window(g, i, W):
    t = g.time(i)
    return t is None or W[0] <= t <= W[1]


def context(g, H):
    """The containers above the held members that are not held themselves: drawn as frames, never held."""
    out = set()
    for x in H:
        cur = x
        while g.parents[cur]:
            cur = g.parents[cur][0]
            if cur in out:
                break
            if cur not in H:
                out.add(cur)
    return out


def select(g, kind, names):
    """X_G: the members of G of the kind, named by any of their names (qualified or not)."""
    xs = g.by_kind.get(kind, [])
    if names:
        ns = set(names)
        xs = [x for x in xs if ns & set(g.qualified(x))]
    return set(xs)


def noun(ctx, sl, kind, names=()):
    return Slice(frozenset(sl.H & ctx.g.down(select(ctx.g, kind, names))), sl.W)


def tested(g, test, x):
    """Whether the test tests x: x's scope (its kind, or an item's materialization) declares an attribute the test
    names, and the test's scope, when written (`lead.state`), is x's *(review 3)*."""
    return test.tests(g, x)


def verdict(g, test, x, memo):
    """The test's verdict on x: that of the nearest member at or above x (in G) that the test tests; None if none."""
    chain, cur = [], x
    while True:
        if cur in memo:
            v = memo[cur]
            break
        chain.append(cur)
        if tested(g, test, cur):
            v = test.eval(g, cur) is True
            break
        if not g.parents[cur]:
            v = None
            break
        cur = g.parents[cur][0]
    for c in chain:
        memo[c] = v
    return v


def where(ctx, sl, test):
    memo = {}
    return Slice(frozenset(x for x in sl.H if verdict(ctx.g, test, x, memo) is not False), sl.W)


def except_(ctx, sl, kind, names=()):
    return Slice(frozenset(sl.H - ctx.g.down(select(ctx.g, kind, names))), sl.W)


def between(ctx, sl, lo, hi):
    """The window as a narrowing: the timed members outside [lo, hi] go (applied once, at the start)."""
    W = (max(sl.W[0], lo), min(sl.W[1], hi))
    return Slice(frozenset(x for x in sl.H if in_window(ctx.g, x, W)), W)


def follow(ctx, sl, text):
    g = ctx.g
    T, used, notes = rpq.endpoints(g, text, sl.H, ctx.S0)
    ctx.notes.extend(notes)
    unknown = sorted({lab for (lab, _, _) in used if lab != rpq.CONTAIN and lab not in g.labels})
    if unknown:
        ctx.notes.append(f"follow {text}: the model has no relation {', '.join(unknown)}; it reaches nothing by it")
    return Slice(frozenset(sl.H | (ctx.S0 & g.down(T))), sl.W)


def biconnected_on_path(adj, s, t):
    """The members on some simple s-t path of an undirected graph: the blocks (biconnected components) on the path
    from s to t in the block-cut tree (Hopcroft and Tarjan 1973). Iterative, O(V + E)."""
    if s not in adj or t not in adj:
        return set()
    index, low, blocks, estack, counter = {s: 0}, {s: 0}, [], [], [1]
    it = [(s, None, iter(adj[s]))]
    while it:
        v, parent, nbrs = it[-1]
        advanced = False
        for w in nbrs:
            if w == parent:
                continue
            if w not in index:
                estack.append((v, w))
                index[w] = low[w] = counter[0]
                counter[0] += 1
                it.append((w, v, iter(adj[w])))
                advanced = True
                break
            elif index[w] < index[v]:
                estack.append((v, w))
                low[v] = min(low[v], index[w])
        if advanced:
            continue
        it.pop()
        if parent is not None:
            low[parent] = min(low[parent], low[v])
            if low[v] >= index[parent]:                 # parent separates v's subtree: pop one block
                comp = set()
                while True:
                    e = estack.pop()
                    comp.update(e)
                    if e == (parent, v):
                        break
                blocks.append(comp)
    if t not in index:
        return set()
    member_blocks = {}
    for k, b in enumerate(blocks):
        for v in b:
            member_blocks.setdefault(v, []).append(k)
    prev, queue, seen = {}, [("v", s)], {("v", s)}
    while queue:                                       # BFS in the block-cut tree from s to t
        nxt = []
        for node in queue:
            kind, val = node
            ns = [("b", k) for k in member_blocks.get(val, [])] if kind == "v" else [("v", v) for v in blocks[val]]
            for m in ns:
                if m not in seen:
                    seen.add(m)
                    prev[m] = node
                    nxt.append(m)
        queue = nxt
    out, cur = set(), ("v", t)
    while cur != ("v", s):
        if cur[0] == "b":
            out |= blocks[cur[1]]
        cur = prev[cur]
    return out


def ends_rep(g, ends):
    def r(y):                                          # the topmost end at or above y (containment is a forest)
        top, cur = y, y
        while True:
            if cur in ends:
                top = cur
            if not g.parents[cur]:
                return top
            cur = g.parents[cur][0]
    return r


def path(ctx, sl, a, b, along=None):
    g, H = ctx.g, sl.H
    X1, X2 = select(g, *a), select(g, *b)
    A, B = H & g.down(X1), H & g.down(X2)              # an end holds its contents
    if along:
        nfa, s0, f0, _, notes = rpq.parse(along, g)
        ctx.notes.extend(notes)
        fwd = rpq.reach(g, nfa, s0, f0, A, H)
        bwd = rpq.reach(g, nfa, s0, f0, B, H, backward=True)
        P = {x for (x, q) in fwd if (x, q) in bwd}
    else:                                              # each end member is one node with its contents (a quotient)
        r = ends_rep(g, X1 | X2)
        rep = {x: r(x) for x in H}
        SRC, DST = ("<A>",), ("<B>",)
        adj = {v: set() for v in rep.values()}
        for x in H:
            for _, y in g.out[x]:
                if y in H and rep[y] != rep[x]:
                    adj[rep[x]].add(rep[y])
                    adj[rep[y]].add(rep[x])
        adj[SRC], adj[DST] = {rep[x] for x in A}, {rep[x] for x in B}
        P = (adj[SRC] & adj[DST])                      # a member that is both ends is on the empty path
        for v in adj[SRC]:
            adj[v].add(SRC)
        for v in adj[DST]:
            adj[v].add(DST)
        P |= biconnected_on_path(adj, SRC, DST) - {SRC, DST}
    return Slice(frozenset(H & g.down(P)), sl.W)


def union(slices):
    H = frozenset().union(*(s.H for s in slices))
    return Slice(H, slices[0].W)                       # one window per query: every part shares it
