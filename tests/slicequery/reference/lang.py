"""The surface syntax (design section 4) and evaluation with the trail.

  query  = start ("|" step)* ["|" "as" rendering]
  start  = "all" | "meta" ["(" query ")"] | "(" query (";" query)* ")"
  step   = NOUN [NAME ("," NAME)*]                     one plural noun per kind, generated from the metamodel
         | "where" TEST
         | "without" NOUN [NAME, ...]
         | "during" (DURATION | TIME "to" TIME)
         | "follow" PATH
         | "between" NOUN [NAME, ...] "and" NOUN [NAME, ...] ["along" PATH]
  TEST   = disjunction of conjunctions of [not] (ATTR OP VALUE | ATTR in (V, ...) | has ATTR)
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import core

PLURAL = {"auxiliary": "auxiliaries", "kind": "kinds", "system": "systems", "next": "next"}


def noun_of(kind):
    return PLURAL.get(kind, kind + "s")


KINDS = ("system", "stock", "flow", "auxiliary", "parameter", "sensor", "controller", "valve", "block", "goal",
         "materialization", "state", "field", "eventkind", "item", "event", "move", "reading")
PLURAL.update({"eventkind": "eventkinds"})


def nouns(g):
    """The generated nouns: one per kind of the metamodel (and of G, for meta's own kinds)."""
    return {noun_of(k): k for k in set(KINDS) | set(g.by_kind)}


class QueryError(ValueError):
    pass


# ---- tests (three-valued, as SQL: a missing attribute is unknown, and where keeps only true) -------------------

def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def compare(a, op, b):
    """Values as written *(review 9)*: a number literal equals the stored number; `true`/`false` a boolean; text is
    compared exactly. Ordering is for numbers (and times) only: ordering text is unknown."""
    if a is None:
        return None
    if op == "~":
        try:
            return re.search(str(b), str(a)) is not None
        except re.error:                               # not a regular expression: matched as the text it is
            return str(b) in str(a)
    if isinstance(a, bool):
        a, b = a, {"true": True, "false": False}.get(str(b), b)
        return {"=": a == b, "!=": a != b}.get(op)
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

    def attrs(self):
        return {self.attr}

    def tests(self, g, x):
        return (self.scope is None or g.scope(x) == self.scope or g.kind[x] == self.scope) and \
            self.attr in g.scope_attrs[g.scope(x)]

    def eval(self, g, x):
        if self.op == "in":
            v = g.get(x, self.attr)
            return None if v is None else any(compare(v, "=", w) for w in self.value)
        if self.op == "has":
            return g.get(x, self.attr) is not None
        return compare(g.get(x, self.attr), self.op, self.value)


@dataclass
class Not:
    t: object

    def attrs(self):
        return self.t.attrs()

    def tests(self, g, x):
        return self.t.tests(g, x)

    def eval(self, g, x):
        v = self.t.eval(g, x)
        return None if v is None else not v


@dataclass
class Bool:
    op: str
    parts: list

    def attrs(self):
        return set().union(*(p.attrs() for p in self.parts))

    def tests(self, g, x):
        return any(p.tests(g, x) for p in self.parts)

    def eval(self, g, x):
        vs = [p.eval(g, x) for p in self.parts]
        if self.op == "and":
            return False if False in vs else (None if None in vs else True)
        return True if True in vs else (None if None in vs else False)


TOK = re.compile(r'\s*("[^"]*"|<=|>=|!=|[=<>~(),;|]|[^\s=<>~(),;|!]+)')


def lex(text):
    out, pos = [], 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = TOK.match(text, pos)
        if not m:
            raise QueryError(f"cannot read {text[pos:]!r}")
        out.append(m.group(1))
        pos = m.end()
    return out


class P:
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else None

    def take(self, want=None):
        tok = self.peek()
        if tok is None or (want and tok != want):
            raise QueryError(f"expected {want or 'more'}, found {tok!r}")
        self.i += 1
        return tok

    def value(self):
        v = self.take()
        return v[1:-1] if v.startswith('"') else v

    def test(self):
        parts = [self.conj()]
        while self.peek() == "or":
            self.take()
            parts.append(self.conj())
        return parts[0] if len(parts) == 1 else Bool("or", parts)

    def conj(self):
        parts = [self.neg()]
        while self.peek() == "and":
            self.take()
            parts.append(self.neg())
        return parts[0] if len(parts) == 1 else Bool("and", parts)

    def neg(self):
        if self.peek() == "not":
            self.take()
            return Not(self.neg())
        if self.peek() == "(":
            self.take()
            t = self.test()
            self.take(")")
            return t
        if self.peek() == "has":
            self.take()
            a = self.take()
            sc, a = a.rsplit(".", 1) if "." in a else (None, a)
            return Cmp(a, "has", None, sc)
        attr = self.take()
        scope = None
        if "." in attr:                                # a scoped attribute: KIND.ATTR or MATERIALIZATION.ATTR
            scope, attr = attr.rsplit(".", 1)
        op = self.take()
        if op == "in":
            self.take("(")
            vs = [self.value()]
            while self.peek() == ",":
                self.take()
                vs.append(self.value())
            self.take(")")
            return Cmp(attr, "in", vs, scope)
        if op not in ("=", "!=", "<", "<=", ">", ">=", "~"):
            raise QueryError(f"{op!r} is not a comparison (=, !=, <, <=, >, >=, ~, in)")
        return Cmp(attr, op, self.value(), scope)


def split_top(text, sep):
    out, depth, cur, q = [], 0, "", False
    for ch in text:
        if ch == '"':
            q = not q
        if not q:
            depth += ch == "("
            depth -= ch == ")"
            if ch == sep and depth == 0:
                out.append(cur)
                cur = ""
                continue
        cur += ch
    out.append(cur)
    return [s.strip() for s in out]


def names_until(p, stop):
    ns = []
    while p.peek() is not None and p.peek() not in stop:
        tok = p.take()
        if tok != ",":
            ns.append(tok[1:-1] if tok.startswith('"') else tok)
    return ns


DUR = re.compile(r"^(\d+(?:\.\d+)?)([smhdw])$")
UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


@dataclass
class Step:
    text: str
    word: str
    args: tuple


def parse_step(text, g):
    p = P(lex(text))
    w = p.take()
    ns = nouns(g)
    if w == "where":
        return Step(text, "where", (p.test(),))
    if w == "without":
        k = p.take()
        return Step(text, "without", (ns.get(k, k), names_until(p, ())))
    if w == "during":
        a = p.take()
        if p.peek() == "to":
            p.take()
            return Step(text, "during", (float(a), float(p.take())))
        m = DUR.match(a)
        if not m:
            raise QueryError(f"during takes a length (7d, 1h) or two times: {a!r}")
        return Step(text, "during", (-float(m.group(1)) * UNIT[m.group(2)], None))
    if w == "follow":
        return Step(text, "follow", (text.split(None, 1)[1] if len(text.split(None, 1)) > 1 else "",))
    if w == "between":
        k1 = p.take()
        n1 = names_until(p, ("and",))
        p.take("and")
        k2 = p.take()
        n2 = names_until(p, ("along",))
        along = None
        if p.peek() == "along":
            along = text.split(" along ", 1)[1]
        return Step(text, "between", ((ns.get(k1, k1), n1), (ns.get(k2, k2), n2), along))
    if w == "as":
        return Step(text, "as", (text.split(None, 1)[1] if len(text.split(None, 1)) > 1 else "",))
    if w == "at":
        return Step(text, "at", (float(p.take()),))
    # a noun: generated from the metamodel's kinds; an unknown word is no step: the slice is unchanged, with a note
    if w in ns:
        return Step(text, "noun", (ns[w], names_until(p, ())))
    return Step(text, "unknown", (w,))


def apply(ctx, sl, st, now):
    g = ctx.g
    if st.word == "noun":
        return core.noun(ctx, sl, *st.args)
    if st.word == "where":
        return core.where(ctx, sl, st.args[0])
    if st.word == "without":
        return core.except_(ctx, sl, *st.args)
    if st.word == "during":
        a, b = st.args
        return core.between(ctx, sl, now + a, now) if b is None else core.between(ctx, sl, a, b)
    if st.word == "follow":
        return core.follow(ctx, sl, st.args[0])
    if st.word == "between":
        return core.path(ctx, sl, *st.args)
    if st.word == "unknown":
        ctx.notes.append(f"{st.args[0]!r} is not a step (a noun, where, without, during, at, follow, between, as): "
                         "the slice is unchanged")
        return sl
    if st.word == "at":
        return sl                                      # applied with the window, at the start
    raise QueryError(st.word)


@dataclass
class Answer:
    slice: core.Slice
    trail: list            # [(step text, Slice)] for every prefix, the start first
    render: str | None
    ctx: object


def window(g, text, now):
    """The query's one window *(rule 8)*: the page's (here: the record's extent in G) intersected with every `during`
    written anywhere in the query, sub-queries included; `at T` bounds it above. Where it is written does not
    matter; it bounds every timed kind from the start."""
    lo, hi = g.extent()
    parts = split_top(text, "|")
    head = parts[0].strip()
    inner = []
    if head.startswith("meta") and "(" in head:
        inner = [head[head.index("(") + 1:-1]]
    elif head.startswith("("):
        inner = split_top(head[1:-1], ";")
    for q in inner:
        a, b = window(g, q, now)
        lo, hi = max(lo, a), min(hi, b)
    for t in parts[1:]:
        if t.startswith("during") or t.startswith("at "):
            st = parse_step(t, g)
            if st.word == "at":
                hi = min(hi, st.args[0])
                continue
            a, b = st.args
            a, b = (now + a, now) if b is None else (a, b)
            lo, hi = max(lo, a), min(hi, b)
    return lo, hi


def merge(graphs):
    """The disjoint union of the graphs a group's parts start from (a model and its metamodel)."""
    from .graph import Graph
    if all(x is graphs[0] for x in graphs):
        return graphs[0]
    nodes, contains, rels, seen = [], [], [], set()
    for g in graphs:
        if id(g) in seen:
            continue
        seen.add(id(g))
        nodes += [{"id": i, "kind": g.kind[i], "name": g.name[i], "attrs": g.attrs[i]} for i in g.order]
        contains += [[g.parents[i][0], i] for i in g.order if g.parents[i]]
        rels += [[a, lab, b] for a in g.order for lab, b in g.out[a]]
    return Graph(nodes, contains, rels)


def start(g, text, meta_of, W, now):
    """(the graph, the start's held members, S0): S0 is what `follow` may reach *(review 5)*."""
    text = text.strip()
    if text == "all":
        return g, frozenset(g.order)
    if text.startswith("meta"):
        rest = text[4:].strip()
        inner = None
        if rest:
            if not (rest.startswith("(") and rest.endswith(")")):
                raise QueryError("meta takes a query in brackets: meta (all | items)")
            inner = run(g, rest[1:-1], now, W)
        mg = meta_of(inner.ctx.g if inner else g, inner)
        return mg, frozenset(mg.order)
    if text.startswith("(") and text.endswith(")"):
        parts = [run(g, q, now, W) for q in split_top(text[1:-1], ";")]
        g2 = merge([a.ctx.g for a in parts])
        return g2, frozenset().union(*(a.slice.H for a in parts)), frozenset().union(*(a.ctx.S0 for a in parts))
    if text in [g.name[x] for x in g.by_kind.get("system", [])]:     # SYSTEM: all | systems SYSTEM
        return g, frozenset(g.down(core.select(g, "system", [text])))
    raise QueryError(f"a query starts with all, a system, meta or (Q; Q): {text!r}")


def run(g, text, now=None, W=None):
    from .meta import meta_of
    parts = split_top(text, "|")
    now = now if now is not None else g.extent()[1]     # now: the clock; in the reference, the newest time in G
    if W is None:
        W = window(g, text, now)
    got = start(g, parts[0], meta_of, W, now)
    g2, H_all = got[0], got[1]
    S0_all = got[2] if len(got) > 2 else H_all
    ctx0 = core.Ctx(g2, S0_all)
    sl = core.between(ctx0, core.Slice(H_all, (-core.INF, core.INF)), *W)
    trail = [(parts[0], sl)]
    ctx = core.Ctx(g2, frozenset(x for x in S0_all if core.in_window(g2, x, W)))
    render = None
    for i, t in enumerate(parts[1:]):
        if t.startswith("as ") or t == "as":
            if i != len(parts) - 2:
                raise QueryError("as ends a query: it draws the slice")
            render = t
            break
        if t.startswith("during") or t.startswith("at "):
            continue                                    # applied with the query's one window, at the start
        sl = apply(ctx, sl, parse_step(t, g2), now)
        trail.append((t, sl))
    return Answer(sl, trail, render, ctx)
