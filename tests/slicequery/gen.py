"""Generated graphs and steps for the engine's law and differential tests (design section 8, Appendix G.3), drawn from a
seeded random (no extra dependency), and a naive evaluator written straight from the design's set definitions
(fixpoints by iteration, simple paths by enumeration, paths by Brzozowski derivatives with their own parser), sharing
no code with the engine (ergostat/slicequery) or the reference (tests/slicequery/reference)."""

from __future__ import annotations

import random
import re

from ergostat.slicequery.graph import Graph as EngineGraph
from tests.slicequery.reference.graph import Graph as RefGraph

LABELS = ("r1", "r2", "src")


def graph_data(rng: random.Random, max_items=6, max_events=3, max_rel=14):
    """(nodes, contains, relations): a system with blocks and stocks, one or two materializations with two states, items
    in them (m0's declaring `a`, m1's not), their event entries (sharing `a` with them, named like items and
    materializations), and relation edges of three labels anywhere."""
    nodes, contains, rels = [{"id": "sys", "kind": "system", "name": "sys", "attrs": {}}], [], []

    def add(i, kind, name, parent, **attrs):
        nodes.append({"id": i, "kind": kind, "name": name, "attrs": attrs})
        contains.append([parent, i])
    for b in range(rng.randint(1, 3)):
        add(f"block.b{b}", "block", f"b{b}", "sys", cost=rng.randint(0, 3), a=rng.choice([0, 1]))
    for s in range(rng.randint(0, 2)):
        add(f"stock.s{s}", "stock", f"s{s}", "sys")
    events = 0
    for m in range(rng.randint(1, 2)):
        add(f"mat.m{m}", "materialization", f"m{m}", "sys", b=rng.choice(["x", "y"]))
        states = [f"st.m{m}.{n}" for n in ("open", "done")]
        for sid in states:
            add(sid, "state", sid.split(".")[-1], f"mat.m{m}")
        for i in range(rng.randint(0, max_items)):
            a = rng.choice([0, 1, 2, None])
            attrs = {"b": rng.choice(["x", "y"])}
            if a is not None and m == 0:
                attrs["a"] = a
            iid = f"item.m{m}.{i}"
            add(iid, "item", f"i{m}{i}", rng.choice(states), **attrs)
            for e in range(rng.randint(0, max_events)):
                ev = {"time": rng.randint(0, 9), "type": rng.choice(["t1", "t2"]), "event": f"E{rng.randint(0, 5)}"}
                if rng.random() < 0.5:
                    ev["a"] = rng.choice([0, 1, 2])
                add(f"ev.{iid}.{e}", "event", rng.choice([f"e{events}", "i00", "m0"]), iid, **ev)
                events += 1
    ids = [n["id"] for n in nodes if n["kind"] != "system"]
    for _ in range(rng.randint(0, max_rel)):
        rels.append([rng.choice(ids), rng.choice(LABELS), rng.choice(ids)])
    return nodes, contains, rels


def graphs(seed: int, n: int, **kw):
    """n pairs (engine graph, reference graph) of the same data."""
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        nodes, contains, rels = graph_data(rng, **kw)
        out.append((EngineGraph(nodes, contains, rels), RefGraph([dict(x) for x in nodes], contains, rels)))
    return out


NOUNS = ["blocks", "stocks", "materializations", "materializations m0", "states", "states open", "items", "events",
         "blocks b0", "items m0.i00", "states m1.done"]
PATHS = ["r1", "^r2", "r1*", "r1/r2", "src", "contains/src", "(r1,r2)+", "^src/r1?", "r2{1,3}", "in", "r1{0,0}",
         "r1{2}", "(r1,^r1){0,2}", "item.r1", "m0.r1", "r2{3,1}", "contains", "in/contains", "r1{1,}"]
TESTS = ["a = 1", "a != 0", "b = x", "type = t1", "a > 0 or b = y", "not a = 2", "has a", "cost >= 1", "time <= 5",
         "kind = item", "name = i00", "name = m0", "m0.a = 1", "event.a = 2", "item.b = y", 'name ~ "("',
         "a in (0, 2)", "m0.b = x and not type = t2"]
NARROW = NOUNS + [f"where {t}" for t in TESTS] + [
    "without blocks b0", "without states done", "without events", "during 2 to 7", "during 0 to 4", "wher a = 1",
    "unicorns x", "between blocks b0 and materializations m0", "between items and blocks",
    "between items and blocks through the record", "between blocks b0 and materializations m0 through the record",
    "between stocks and blocks along r1*", "between blocks and items along (r1,r2,src)+"]
ALL = NARROW + [f"follow {p}" for p in PATHS]
WINDOWLESS = [s for s in ALL if not s.startswith("during")]


def pipeline(rng: random.Random, pool=ALL, most=4) -> list[str]:
    return [rng.choice(pool) for _ in range(rng.randint(0, most))]


# ---- the naive evaluator, over the reference graph's string ids ----------------------------------------------------

def down(g, X):
    out = set(X)
    changed = True
    while changed:                                    # a fixpoint by iteration
        more = {c for x in out for c in g.children[x]} - out
        changed = bool(more)
        out |= more
    return out


def chain(g, x):
    out = [x]
    while g.parents[out[-1]]:
        out.append(g.parents[out[-1]][0])
    return out


def scope(g, m):
    if g.kind[m] != "item":
        return g.kind[m]
    for c in chain(g, m)[1:]:
        if g.kind[c] == "materialization":
            return g.name[c]
    return "item"


def named(g, kind, names):
    out = set()
    for x in g.order:
        if g.kind[x] != kind:
            continue
        if not names:
            out.add(x)
            continue
        if g.kind[x] == "item":
            ns = {g.name[x], f"{scope(g, x)}.{g.name[x]}"}
        else:
            p = g.parents[x][0] if g.parents[x] else None
            ns = {g.name[x]} | ({f"{g.name[p]}.{g.name[x]}"} if p and g.parents[p] else set())
        if ns & set(names):
            out.add(x)
    return out


def simple_paths_nodes(adj, srcs, dsts):
    """Every node on some simple path from a source to a destination, by enumerating the simple paths."""
    out = set()
    for s in srcs:
        stack = [(s, (s,))]
        while stack:
            v, path = stack.pop()
            if v in dsts:
                out.update(path)
            for w in adj.get(v, ()):
                if w not in path:
                    stack.append((w, path + (w,)))
    return out


EMPTY, EPS = ("empty",), ("eps",)


def _alt(*xs):
    flat = set()
    for x in xs:
        if x == EMPTY:
            continue
        flat |= set(x[1]) if x[0] == "alt" else {x}
    if not flat:
        return EMPTY
    if len(flat) == 1:
        return next(iter(flat))
    return ("alt", frozenset(flat))


def _cat(a, b):
    if a == EMPTY or b == EMPTY:
        return EMPTY
    if a == EPS:
        return b
    if b == EPS:
        return a
    if a[0] == "cat":
        return _cat(a[1], _cat(a[2], b))
    return ("cat", a, b)


def _star(a):
    if a in (EMPTY, EPS):
        return EPS
    if a[0] == "star":
        return a
    return ("star", a)


def path_ast(text, g):
    toks = re.findall(r"\{\d+(?:,\d*)?\}|[(),/*+?^]|[A-Za-z_][\w.\-]*", text)
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def take():
        pos[0] += 1
        return toks[pos[0] - 1]

    def atom(name, inv):
        if name == "contains":
            return ("sym", ("contains", inv, None))
        if name == "in":
            return ("sym", ("contains", not inv, None))
        if name in g.labels:
            return ("sym", (name, inv, None))
        if name in g.inverses:
            return _alt(*[("sym", (lb, not inv, None)) for lb in g.inverses[name]])
        if "." in name and name.rsplit(".", 1)[1] in g.labels:
            q, lb = name.rsplit(".", 1)
            return ("sym", (lb, inv, q))
        return EMPTY

    def prim():
        t = take()
        if t == "(":
            e = alt()
            take()
            return e
        if t == "^":
            return atom(take(), True)
        return atom(t, False)

    def post():
        e = prim()
        while peek() and (peek() in "*+?" or peek().startswith("{")):
            t = take()
            if t == "*":
                e = _star(e)
            elif t == "+":
                e = _cat(e, _star(e))
            elif t == "?":
                e = _alt(EPS, e)
            else:
                body = t[1:-1]
                lo, hi = (body.split(",") + [""])[:2] if "," in body else (body, body)
                lo = int(lo)
                if hi != "" and int(hi) < lo:
                    e = EMPTY
                    continue
                out = EPS
                for _ in range(lo):
                    out = _cat(out, e)
                if hi == "":
                    out = _cat(out, _star(e))
                else:
                    opt = EPS
                    for _ in range(int(hi) - lo):
                        opt = _alt(EPS, _cat(e, opt))
                    out = _cat(out, opt)
                e = out
        return e

    def seq():
        e = post()
        while peek() == "/":
            take()
            e = _cat(e, post())
        return e

    def alt():
        e = seq()
        while peek() == ",":
            take()
            e = _alt(e, seq())
        return e
    try:
        e = alt()
        return e if peek() is None else EMPTY
    except IndexError:
        return EMPTY


def nullable(e):
    k = e[0]
    if k in ("eps", "star"):
        return True
    if k in ("empty", "sym"):
        return False
    if k == "alt":
        return any(nullable(x) for x in e[1])
    return nullable(e[1]) and nullable(e[2])


def deriv(e, sym_ok):
    k = e[0]
    if k in ("eps", "empty"):
        return EMPTY
    if k == "sym":
        return EPS if sym_ok(e[1]) else EMPTY
    if k == "alt":
        return _alt(*[deriv(x, sym_ok) for x in e[1]])
    if k == "star":
        return _cat(deriv(e[1], sym_ok), e)
    d = _cat(deriv(e[1], sym_ok), e[2])
    return _alt(d, deriv(e[2], sym_ok)) if nullable(e[1]) else d


def edges(g, x, allowed):
    for lab, y in g.out[x]:
        if y in allowed:
            yield (lab, False, x), y
    for lab, y in g.inn[x]:
        if y in allowed:
            yield (lab, True, y), y
    for c in g.children[x]:
        if c in allowed:
            yield ("contains", False, None), c
    for p in g.parents[x]:
        if p in allowed:
            yield ("contains", True, None), p


def matcher(g, desc):
    lab, inv, src = desc

    def ok(atom):
        al, ainv, q = atom
        if al != lab or bool(ainv) != inv:
            return False
        return q is None or src is None or q in (scope(g, src), g.kind[src])
    return ok


def product(g, starts, allowed):
    seen, after, stack = set(starts), set(), list(starts)
    while stack:
        x, e = stack.pop()
        for desc, y in edges(g, x, allowed):
            d = deriv(e, matcher(g, desc))
            if d != EMPTY and (y, d) not in after:
                after.add((y, d))
                seen.add((y, d))
                stack.append((y, d))
    return seen, after


def follow_ends(g, text, H, S0):
    e = path_ast(text, g)
    _, after = product(g, {(x, e) for x in H if x in S0}, S0)
    return {y for (y, d) in after if nullable(d)}


def along_members(g, text, A, B, H):
    e = path_ast(text, g)
    seen, _ = product(g, {(x, e) for x in A}, H)
    out = set()
    for (x, d) in seen:
        if x in out:
            continue
        reach, _ = product(g, {(x, d)}, H)
        if any(y in B and nullable(d2) for (y, d2) in reach):
            out.add(x)
    return out


def between_naive(g, H, a, b, along=None, record=False):
    """Section 3.2 by brute force: the quotient by "the topmost end at or above", simple paths by enumeration; the
    default walks only edges with neither end a member of the record (events, moves)."""
    X1, X2 = named(g, *a), named(g, *b)
    A, B = H & down(g, X1), H & down(g, X2)
    if along:
        P = along_members(g, along, A, B, H)
    else:
        ends = X1 | X2

        def r(y):
            found = [c for c in chain(g, y) if c in ends]
            return found[-1] if found else y
        ok = (lambda i: True) if record else (lambda i: g.kind[i] not in ("event", "move"))
        adj = {}
        for x in H:
            for _, y in g.out[x]:
                if y in H and ok(x) and ok(y) and r(x) != r(y):
                    adj.setdefault(r(x), set()).add(r(y))
                    adj.setdefault(r(y), set()).add(r(x))
        RA, RB = {r(x) for x in A}, {r(x) for x in B}
        P = simple_paths_nodes(adj, RA, RB) | (RA & RB)
    return H & down(g, P)
