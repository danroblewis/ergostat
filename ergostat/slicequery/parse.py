"""The grammar (design section 1)::

    query     = [ "budget" DURATION ":" ] start ( "|" step )* [ "|" "as" rendering ]
    start     = "all" | SYSTEM | "meta" [ "(" query ")" ] | "(" query ( ";" query )* ")"
    step      = NOUN [ NAME ( "," NAME )* ]          one generated plural noun per kind
              | "where" TEST                         keep what passes (or is not tested), with its contents
              | "without" NOUN [ NAME, ... ]         remove the named members and what they contain
              | "during" ( LENGTH | TIME "to" TIME ) the query's one window (wherever written)
              | "at" TIME                            the query as of TIME
              | "follow" PATH                        add what the path reaches from the held members
              | "between" NOUN [NAME, ...] "and" NOUN [NAME, ...] [ "along" PATH | "through the record" ]
    TEST      = TEST "or" TEST | TEST "and" TEST | "not" TEST | ATTR OP VALUE | ATTR "in" "(" VALUE, ... ")" | "has" ATTR
    rendering = R [ "of" NOUN ] [ "by" ATTR, ... ] [ MEASURE, ... ] [ "sorted by" ATTR [ "desc" ] ] [ "first" N ]

A word that is not a step is no step: the slice is unchanged and a note says so (review 10). ``strict`` reading
(``is_new``) is what decides which engine answers the Query page: a text every step of which is a word of this
grammar, whose start is one of its starts and whose ``as`` is one of its renderings with its options."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from . import meta
from .steps import Bool, Cmp, Not

RENDERINGS = ("table", "stat", "bars", "graph", "series", "dynamics", "control", "process")
MEASURES = ("count", "min", "max", "mean", "sum", "p50", "p90", "distinct")
WORDS = ("where", "without", "during", "at", "follow", "between", "as", "meta")
OPS = ("=", "!=", "<", "<=", ">", ">=", "~")

TOK = re.compile(r'\s*("[^"]*"|<=|>=|!=|[=<>~(),;|]|[^\s=<>~(),;|!]+)')
DUR = re.compile(r"^(\d+(?:\.\d+)?)([smhdw])$")
UNIT = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
NAME = re.compile(r"^[A-Za-z0-9_$][\w.\-/:@$]*$")


class QueryError(ValueError):
    """A text that cannot be read as a query of this grammar at all (only ever raised to the dispatcher: a query that
    is read never refuses: its unknown words are notes)."""


def lex(text: str) -> list[str]:
    out, pos = [], 0
    while pos < len(text):
        if not text[pos:].strip():
            break
        m = TOK.match(text, pos)
        if not m:
            raise QueryError(f"cannot read {text[pos:]!r}")
        out.append(m.group(1))
        pos = m.end()
    return out


def split_top(text: str, sep: str) -> list[str]:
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


def strip_comments(text: str) -> str:
    return "\n".join(line.split("#", 1)[0] if not line.lstrip().startswith("#") else "" for line in text.splitlines())


class P:
    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self, k: int = 0):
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
            sc, a = scoped(self.take())
            return Cmp(a, "has", None, sc)
        sc, attr = scoped(self.take())
        op = self.take()
        if op == "in":
            self.take("(")
            vs = [self.value()]
            while self.peek() == ",":
                self.take()
                vs.append(self.value())
            self.take(")")
            return Cmp(attr, "in", vs, sc)
        if op not in OPS:
            raise QueryError(f"{op!r} is not a comparison (=, !=, <, <=, >, >=, ~, in)")
        return Cmp(attr, op, self.value(), sc)


def scoped(a: str) -> tuple[str | None, str]:
    """``lead.state``: (lead, state); ``state``: (None, state). A scope is a kind or a materialization."""
    if "." in a:
        sc, at = a.rsplit(".", 1)
        return sc, at
    return None, a


def names_until(p: P, stop) -> list[str]:
    ns = []
    while p.peek() is not None and p.peek() not in stop:
        tok = p.take()
        if tok != ",":
            ns.append(tok[1:-1] if tok.startswith('"') else tok)
    return ns


def parse_time(s: str) -> float:
    try:
        return float(s)
    except ValueError:
        pass
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError as e:
        raise QueryError(f"{s!r} is not a time (seconds since 1970, or a date: 2026-12-02, 2026-12-02T09:00)") from e


@dataclass
class Step:
    text: str
    word: str                  # noun, where, without, during, at, follow, between, unknown
    args: tuple = ()


@dataclass
class Rendering:
    text: str
    r: str
    of: str | None = None
    by: list = field(default_factory=list)
    measures: list = field(default_factory=list)
    sorted: str | None = None
    desc: bool = False
    first: int | None = None
    unknown: list = field(default_factory=list)


@dataclass
class Query:
    text: str
    start: tuple               # ("all",) | ("system", NAME) | ("meta", Query | None) | ("group", [Query])
    steps: list
    rendering: Rendering | None = None
    budget: float | None = None


def noun_kind(word: str, extra=()) -> str | None:
    return meta.kind_of_noun(word, extra)


def parse_step(text: str, extra=()) -> Step:
    """One step; ``extra``: a graph's own kinds (meta's) whose nouns are steps too."""
    p = P(lex(text))
    w = p.take()
    if w == "where":
        t = p.test()
        if p.peek() is not None:
            raise QueryError(f"unexpected {p.peek()!r} after the test")
        return Step(text, "where", (t,))
    if w == "without":
        k = p.take()
        kind = noun_kind(k, extra)
        if kind is None:
            return Step(text, "unknown", (f"without {k}",))
        return Step(text, "without", (kind, tuple(names_until(p, ()))))
    if w == "during":
        a = p.take()
        if p.peek() == "to":
            p.take()
            return Step(text, "during", (parse_time(a), parse_time(p.take())))
        m = DUR.match(a)
        if not m:
            raise QueryError(f"during takes a length (7d, 1h) or two times: {a!r}")
        return Step(text, "during", (-float(m.group(1)) * UNIT[m.group(2)], None))
    if w == "at":
        return Step(text, "at", (parse_time(p.take()),))
    if w == "follow":
        rest = text.strip().split(None, 1)
        return Step(text, "follow", (rest[1] if len(rest) > 1 else "",))
    if w == "between":
        k1 = p.take()
        n1 = names_until(p, ("and",))
        p.take("and")
        k2 = p.take()
        n2 = names_until(p, ("along", "through"))
        along, record = None, False
        if p.peek() == "along":
            along = re.split(r"\balong\b", text, maxsplit=1)[1].strip()
        elif p.peek() == "through":
            p.take()
            if [p.take() if p.peek() else None, p.take() if p.peek() else None] != ["the", "record"] or p.peek():
                raise QueryError("between ... through the record")
            record = True
        a, b = noun_kind(k1, extra), noun_kind(k2, extra)
        if a is None or b is None:
            return Step(text, "unknown", (k1 if a is None else k2,))
        return Step(text, "between", ((a, tuple(n1)), (b, tuple(n2)), along, record))
    kind = noun_kind(w, extra)
    if kind is not None:
        return Step(text, "noun", (kind, tuple(names_until(p, ()))))
    return Step(text, "unknown", (w,))


def parse_rendering(text: str, extra=()) -> Rendering:
    p = P(lex(text))
    p.take("as")
    r = p.take() if p.peek() else ""
    out = Rendering(text, r)
    while p.peek() is not None:
        w = p.take()
        if w == ",":
            continue
        if w == "of":
            k = p.take() if p.peek() else ""
            out.of = noun_kind(k, extra) or k
        elif w == "by":
            out.by.append(p.take())
            while p.peek() == "," and p.peek(1) not in MEASURES:
                p.take()
                out.by.append(p.take())
        elif w in MEASURES:
            out.measures.append((w, None if w == "count" else p.take()))
        elif w == "sorted":
            p.take("by")
            out.sorted = p.take()
            if p.peek() == "desc":
                p.take()
                out.desc = True
        elif w == "first":
            try:
                out.first = int(p.take())
            except ValueError:
                out.unknown.append("first")
        else:
            out.unknown.append(w)
    return out


def parse(text: str, extra=()) -> Query:
    body = strip_comments(text).strip()
    budget = None
    m = re.match(r"^budget\s+(\S+)\s*:\s*", body)
    if m:
        d = DUR.match(m.group(1))
        if not d:
            raise QueryError(f"budget takes a length (30s, 2m): {m.group(1)!r}")
        budget = float(d.group(1)) * UNIT[d.group(2)]
        body = body[m.end():]
    parts = split_top(body, "|")
    head = parts[0]
    if not head:
        raise QueryError("a query starts with all, a system, meta or (Q; Q)")
    if head == "all":
        start = ("all",)
    elif head == "meta" or head.startswith("meta ") or head.startswith("meta("):
        rest = head[4:].strip()
        if not rest:
            start = ("meta", None)
        elif rest.startswith("(") and rest.endswith(")"):
            start = ("meta", parse(rest[1:-1]))
        else:
            raise QueryError("meta takes a query in brackets: meta (all | items)")
    elif head.startswith("(") and head.endswith(")"):
        start = ("group", [parse(q) for q in split_top(head[1:-1], ";")])
    elif NAME.match(head) and head not in WORDS:
        start = ("system", head)
    else:
        raise QueryError(f"a query starts with all, a system, meta or (Q; Q): {head!r}")
    meta_kinds = ("metamodel", "kind", "attribute", "value", "relation", "next", "word", "rendering") if start[0] == "meta" else ()
    steps, rendering = [], None
    for i, t in enumerate(parts[1:]):
        if not t:
            raise QueryError("an empty step between two |")
        if t == "as" or t.startswith("as "):
            if i != len(parts) - 2:
                raise QueryError("as ends a query: it draws the slice")
            rendering = parse_rendering(t, meta_kinds)
            break
        try:
            steps.append(parse_step(t, meta_kinds))
        except (QueryError, ValueError) as e:          # a step that cannot be read: a note, the slice unchanged
            steps.append(Step(t, "unreadable", (str(e),)))
    return Query(text, start, steps, rendering, budget)


def is_new(text: str) -> bool:
    """Whether the text is a query of this grammar, read strictly: every step a word of it (a noun this metamodel
    generates, or one of its words), each step's arguments read, an ``as`` one of its renderings with only its options.
    What decides the engine on the Query page: a text the old grammar wrote (``materialization lead``, ``| count``,
    ``as datasheet``) is not, and keeps the old engine."""
    try:
        q = parse(text)
    except (QueryError, ValueError):
        return False
    return _strict(q)


def _strict(q: Query) -> bool:
    if q.start[0] == "meta" and q.start[1] is not None and not _strict(q.start[1]):
        return False
    if q.start[0] == "group" and not all(_strict(x) for x in q.start[1]):
        return False
    if q.start[0] == "meta":
        return True                                    # (meta's nouns are its own graph's: read on it)
    for s in q.steps:
        if s.word in ("unknown", "unreadable"):
            return False
        if s.word == "follow":
            from .paths import PathError, tokens
            try:
                if not tokens(s.args[0]):
                    return False
            except PathError:
                return False
    if q.rendering is not None:
        r = q.rendering
        if r.r not in RENDERINGS or r.unknown or (r.of is not None and r.of not in meta.KINDS):
            return False
    return True


def window_of(q: Query, now: float, lo: float, hi: float) -> tuple[float, float]:
    """The query's one window (rule 8): the page's ``[lo, hi]`` intersected with every ``during`` written anywhere in
    the query, sub-queries included; ``at T`` bounds it above. Where it is written does not matter."""
    inner = []
    if q.start[0] == "meta" and q.start[1] is not None:
        inner = [q.start[1]]
    elif q.start[0] == "group":
        inner = q.start[1]
    for sub in inner:
        lo, hi = window_of(sub, now, lo, hi)
    for s in q.steps:
        if s.word == "during":
            a, b = s.args
            a, b = (now + a, now) if b is None else (a, b)
            lo, hi = max(lo, a), min(hi, b)
        elif s.word == "at":
            hi = min(hi, s.args[0])
    return lo, hi


def at_of(q: Query) -> float | None:
    """The moment of the query's ``at`` (the earliest, when several), sub-queries included; None: now."""
    ts = [s.args[0] for s in q.steps if s.word == "at"]
    subs = [q.start[1]] if q.start[0] == "meta" and q.start[1] is not None else q.start[1] if q.start[0] == "group" else []
    ts += [t for sub in subs if (t := at_of(sub)) is not None]
    return min(ts) if ts else None
