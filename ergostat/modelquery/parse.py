"""The model query's text, read: the model algebra's grammar (docs/proposals/model-algebra.md, revision 4, 20.1),
which grew today's (docs/bible/proposals/model-query.md 5.3) in place. A query is a source and a pipeline of steps,
``|`` between them; ``#`` starts a comment; outside a group's brackets a line break is a space.

    query      = source { "|" step } ;
    source     = start | "(" query { SEP query } ")" ;          (* a group: the union of its members' slices *)
    start      = system | "all" | variable ;
    step       = nouns | singular | select | narrow | time | data | expand | shape | lens | group | render ;
    group      = "(" steps { SEP steps } ")" ;                  (* after a pipe: x | (a ; b) = (x | a ; x | b) *)
    steps      = step { "|" step } ;                            (* a member may start with qualities alone *)
    nouns      = NOUN { "," NOUN } { quality } ;                (* goals stuck, correcting; blocks ai in $system *)
    quality    = [ "not" ] word { "," word } | "in" system ;
    singular   = ( "goal" | "materialization" | "block" | "item" | "loop" | "budget" | "system" | "scope" ) ( names | "in" sub ) ;
    select     = "focus" "on" ( sub | parts )                 (* the set, its loops, what feeds and drains it, their goals *)
               | "keep" parts | "connecting" parts [ along ] | "path" part "to" part [ along ]
               | "around" part [ "within" int ] [ along ] | "about" name | "loops" "through" ( parts | sub ) ;
    narrow     = "where" cond | "drop" ( "where" cond | sub | nouns | quality { quality } ) | "in" sub
               | "first" int | "sort" order ;
    time       = "during" ( duration | variable ) | "since" ( "start" | moment | duration ) | "between" moment "and" moment
               | "as" "of" moment ;                              (* "of" is reserved: never a shape *)
    data       = "unexplained" | "shared" ;
    expand     = EXPAND | "feedback" | "follow" name | "with" names | "field" path | "overlap"
               | "against" ( duration "ago" | "(" query ")" ) ;
    shape      = "where" cond | "show" columns | "sort" order | "first" int ;
    aggregate  = measure { "," measure } [ "by" group { "," group } ] ;      (* section 21.2: converting *)
    measure    = "count" | "rate" [ "per" ( "second" | "minute" | "hour" ) ]
               | ( "sum" | "mean" | "min" | "max" | "p50" | "p90" ) column ;
    group      = "time" [ duration | variable ] | column ;
    say        = "say" column "=" value { "," column "=" value } ;          (* 21.3: value | "count" sub | sub *)
    test       = ( "has" | "lacks" ) ( parts | sub ) ;                     (* 21.4: the slice whole, or nothing *)
    lens       = "fold" systems | "open" systems | "drop" "edges" kinds ;
    render     = "as" ( ( SHAPE | KIND ) tail | "(" rendering { SEP rendering } ")" ) ;   (* the fork: a list of renderings *)
    rendering  = { step "|" } ( SHAPE | KIND ) tail ;
    tail       = { WORD value } ;                 (* the rendering's choices in words (TAIL), each said once, in any
                                                     order: as datasheet of fields, as datasheet per item fields 8,
                                                     as graph nodes as schema; what changes the data is a step before
                                                     as (| first 5 | as datasheet), never a word after it *)
    sub        = "(" query ")" ;
    cond       = conj { "or" conj } ;   conj = term { "and" term } ;
    term       = "not" term | "(" cond ")" | prop [ ( "=" | "!=" | "~" | "<" | ">" | "<=" | ">=" ) value
               | "in" "(" value { "," value } ")" ] ;
    part       = nodekind "." name | variable ;   column = word { word } | variable ;   variable = "$" word ;

**SEP** separates a group's members: ``;``, or a line break at the group's own depth, except when the next line begins
with ``|`` or ``)``, or the line ends with ``|``, ``,`` or ``(`` (a member plainly not finished; 9.2). A blank or a
comment line is no member.

**The step lists the laws read** (20.2) live here beside the grammar: ``WIDENING`` (the steps allowed to grow what
they are given), ``FIXED`` (an intersection with a fixed set: they commute, L3, L7, L9) and ``WALKING`` (they walk
what is left: L1 and L2 only). A new widening step changes ``WIDENING`` and its guard test together (6.1).

A variable is a token of the parse, bound from the request's values when the query is answered, never spliced into
the text: no value can change what a query means. Every error carries where it is (``at``: the first character and
the one after the last, counted from 0) and a reason the editor underlines."""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import oldwords
from .graph import EDGE_KINDS, NODE_KINDS

# the model algebra's revision this parser and its evaluator speak (docs/proposals/model-algebra.md): migrate.py
# suggests and writes the new words only once it is set (new_engine)
ALGEBRA = 4

SELECT = ("connecting", "path", "around", "goal", "loop", "item", "about", "materialization", "budget", "keep", "drop", "fold",
          "open", "block", "system", "focus", "scope")
EXPAND = ("states", "stays", "fields", "items", "moves", "kinds", "runs", "episodes", "sessions", "events", "definition", "inbox",
          "steps", "funnel", "loops", "follow", "field", "attention", "refused", "spans", "relations", "parts", "decisions", "crossings", "alarms",
          "compare", "placed", "proposals", "numbers", "buckets", "counted", "costs", "with", "assist", "questions", "made", "compared",
          "next", "lineage", "blocking", "writers", "readers", "causes", "caused", "neighbours", "associations", "feedback", "overlap",
          "queue", "moved", "turns", "scopes",
          "changes", "through",                    # (one item explored: docs/stories/20)
          "happened", "forecast", "progress",      # (the perspectives: docs/stories/16 to 19, owner 2026-12-05)
          "assumptions")                           # (what modelling could not settle: docs/stories/21)
SHAPE_STEPS = ("where", "show", "sort", "first")
SHAPES = ("series", "table", "pivot", "distribution", "graph", "dynamics", "control", "process", "schema", "log",
          "document", "points", "response")
# the plural nouns (7.1): each keeps the parts of its kind; words after it are its qualities (7.3)
NOUN_KIND = {"goals": "goal", "blocks": "block", "stocks": "stock", "flows": "flow", "sensors": "sensor",
             "valves": "valve", "controllers": "controller", "auxiliaries": "auxiliary", "parameters": "parameter",
             "materializations": "materialization", "systems": "system", "budgets": "budget", "daemons": "daemon"}
NOUNS = tuple(NOUN_KIND)
SINGULAR = ("goal", "materialization", "block", "item", "loop", "budget", "system", "scope")   # a name, or in (Q): a submodel (7.2)
TIME = ("during", "since", "between")                  # and "as of": the slice's window (section 11)
DATA = ("unexplained", "shared")                       # narrow the data only (section 10)
COMPARE = ("against",)                                 # a slice with itself at another time (9.9, D11)
# the aggregations (21.2): each a measure, joined by commas, then by its groups; a converting step, Rows → Rows
MEASURES = ("count", "rate", "sum", "mean", "min", "max", "p50", "p90")
RATE_PER = {"second": 1.0, "minute": 60.0, "hour": 3600.0}
SAID = ("say",)                                         # a row of words (21.3): converting
TESTS = ("has", "lacks")                                # is a part there (21.4): the slice whole, or nothing
STEPS = (*SELECT, *EXPAND, *SHAPE_STEPS, "as", *NOUNS, "in", *TIME, *DATA, *COMPARE, *MEASURES, *SAID, *TESTS)
# the steps that take a slice and give a slice (the analyser's and the evaluator's word for them)
SLICE_STEPS = (*SELECT, "nouns", "quals", "loops through", "in", "group", *TIME, "as of", *DATA, *TESTS)

# ---- the step lists the laws read (20.2; tests/model_algebra/test_laws.py): never restated in the tests
# WIDENING: the steps allowed to grow what they are given (6.1, 6.2). A new one changes this list and the guard test
# together, so a reviewer sees both. The two watched rules (a box's cover, 4.4; the process view drawing the materialization
# that counts a selected stock) are kept with their reasons in 6.2 and are not steps, so never precedent.
WIDENING = ("with", "group at the start", "group after a pipe with a widening member")
# FIXED: an intersection with a set the model fixes, whatever else is left: they commute (L3), distribute over a group
# (L7) and into one (L9)
FIXED = ("nouns", "quality", "goal", "materialization", "block", "item", "loop", "budget", "system", "scope", "keep", "where", "drop",
         "loops through", "about", "in", "group after a pipe of fixed members")
# WALKING: their answer depends on what is left (a walk of it, or its order): never grow (L1), idempotent (L2) only
WALKING = ("around", "connecting", "path", "first", "has", "lacks")
RENAMED = {"blocks": "control", "parts": "table"}      # revision 3's words, revision 4's shapes
# a kind of panel's name after as, where it draws one shape plainly: that shape, the kind to draw it with (the panel
# follows it); a kind that draws several (MANY) is an error naming the shapes to write
PANELS = {"stat": "table", "bars": "table", "spans": "table", "decisions": "table", "time-chart": "series",
          "candlestick": "series", "xy": "points", "frequency": "response", "transcript": "log"}
MANY = {"heatmap": ("table", "points", "graph"), "diagram": ("dynamics", "control", "process")}
# C19, the datasheet (decided 2026-12-16): a table (S2) drawn as one thing's attributes. What it lists (``of``) and its
# grain (``per``) are words after it: the datasheet of the slice's focus (an item, a goal, a part), else per item
PANELS["datasheet"] = "table"
DATASHEET_OF = ("fields", "readings")
GRAINS = ("item",)
# the words after a rendering (the owner, 2026-12-16: one way to choose a rendering in a query's text): ``as KIND
# {WORD value}``, each word once, in any order, its value a word, a whole number (N) or a rendering of a part (``as
# schema``). ``of`` and ``per`` say what a datasheet lists and its grain; the others set one of the component's
# declared options (spec/dashboards.py DRAW), and a panel's ``draw:`` setting the same one is a check error
# (spec/dashboards.py), never an override. What changes the data is a step before ``as`` (``| first 5 | as
# datasheet``). The bracket after ``as`` (``as graph (nodes as schema)``) is gone: an error naming the words.
TAIL = {"datasheet": {"of": DATASHEET_OF, "per": GRAINS, "fields": "N"},
        "graph": {"nodes": ("as schema", "as datasheet")}}
TAIL_ABOUT = {"of": "what it lists", "per": "one a thing", "fields": "the fields drawn before \"N more fields\"",
              "nodes": "how each node is drawn: its kind's datasheet"}
TAIL_WORDS = {w for ws in TAIL.values() for w in ws}
MOST_SHEETS = 200          # fields N, at most
PANEL_WORDS = {"datasheet": "Datasheet", "stat": "Stat tiles", "bars": "Bars", "spans": "Spans", "decisions": "Decisions", "time-chart": "Time chart",
               "candlestick": "Candlestick", "xy": "XY", "frequency": "Frequency", "transcript": "Transcript",
               "heatmap": "Heatmap", "diagram": "Diagram"}
MOST_TEXT = 4000
MOST_STEPS = 40
MOST_WITHIN = 20
MOST_FIRST = 5000
_WORD_START = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
_WORD = _WORD_START | set(".-/*:@?[]")
_SYMBOLS = {"|", ",", "(", ")", "=", "~", "-", "<", ">", ";"}
MOST_DEPTH = 2          # groups and sub-queries nest at most so deep (9.10)
MOST_FORK = 8           # a fork's members, at most
MOST_VALUES = 200       # what a sub-query gives a step, at most (9.4)
ORDERED = ("<", ">", "<=", ">=")     # where: a number or a duration compared (select.test)


class QueryError(Exception):
    """A query that cannot be read or answered: ``at`` is (start, end) in its text, ``reason`` what is wrong."""

    def __init__(self, reason: str, at: tuple[int, int] | None = None):
        super().__init__(reason)
        self.reason = reason
        self.at = at


@dataclass(frozen=True)
class Tok:
    kind: str          # word, var, string, sym, end
    text: str
    at: int
    end: int
    nl: bool = False   # a line break came before it (a group's members are told apart by them: SEP, 9.2)


@dataclass(frozen=True)
class Val:
    """A value as written: a word, a quoted text or a variable (``var``: its name, bound later)."""
    kind: str          # word, string, var
    text: str
    at: tuple[int, int]


@dataclass
class Cond:
    op: str            # and, or, not, test, cmp, in
    args: list = field(default_factory=list)
    prop: str | None = None
    value: object = None
    at: tuple[int, int] = (0, 0)


@dataclass
class Step:
    name: str
    at: tuple[int, int]
    args: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Group:
    """A group at a query's start (9.1): the union of its members, each a whole query answering a slice. It stands
    where a start's ``Val`` does (``kind`` "group"), so code reading a start's kind sees it is no system."""
    members: tuple
    at: tuple[int, int]
    kind: str = "group"
    text: str = "("


@dataclass(frozen=True)
class Quality:
    """A word after a plural noun (7.3): ``values`` of one property (either holds), ``neg`` with ``not``; or ``in S``
    (``system``: S contains it)."""
    values: tuple
    at: tuple[int, int]
    neg: bool = False
    system: Val | None = None


@dataclass
class Query:
    start: Val | Group
    steps: list[Step]
    text: str


def tokens(text: str) -> list[Tok]:
    out, i, n = [], 0, len(text)
    nl = False
    while i < n:
        c = text[i]
        if c.isspace():
            nl = nl or c == "\n"
            i += 1
            continue
        if c == "#":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "$":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "_-"):
                j += 1
            if j == i + 1:
                raise QueryError("a variable is $ and a name, like $system", (i, i + 1))
            out.append(Tok("var", oldwords.word(text[i + 1:j]), i, j, nl))
            i = j
        elif c in "'\"":
            j = text.find(c, i + 1)
            if j < 0:
                raise QueryError("this quoted text is never closed", (i, n))
            out.append(Tok("string", text[i + 1:j], i, j + 1, nl))
            i = j + 1
        elif c in "!<>" and text[i + 1:i + 2] == "=":
            out.append(Tok("sym", c + "=", i, i + 2, nl))
            i += 2
        elif c in _SYMBOLS:
            out.append(Tok("sym", c, i, i + 1, nl))
            i += 1
        elif c in _WORD_START:
            j = i
            while j < n and text[j] in _WORD:
                j += 1
            # (a name follows a singular noun: never a word of the language)
            named = out and out[-1].kind == "word" and oldwords.word(out[-1].text) in SINGULAR
            out.append(Tok("word", text[i:j] if named else oldwords.word(text[i:j]), i, j, nl))
            i = j
        else:
            raise QueryError(f"{c!r} is not part of a model query", (i, i + 1))
        nl = False
    out.append(Tok("end", "", n, n, nl))
    return out


DURATION = "a duration (30s, 5m, 1h, 1d, 1w) or a variable ($window)"
MOMENT = "a moment: a date or a time (2026-12-02, 2026-12-02T09:00), or a variable"


class _Parser:
    def __init__(self, text: str):
        self.text = text
        self.toks = tokens(text)
        self.i = 0
        self.depth = 0            # groups (and sub-queries) open: a line break there may separate members
        self.steps = 0            # every step of the whole text, members and sub-queries included (MOST_STEPS)

    @property
    def tok(self) -> Tok:
        return self.toks[self.i]

    def peek(self, k: int = 1) -> Tok:
        return self.toks[min(self.i + k, len(self.toks) - 1)]

    def next(self) -> Tok:
        t = self.toks[self.i]
        self.i = min(self.i + 1, len(self.toks) - 1)
        return t

    def word(self, w: str) -> bool:
        if self.tok.kind == "word" and self.tok.text == w and not self.member_ends():
            self.next()
            return True
        return False

    def sym(self, s: str) -> bool:
        if self.tok.kind == "sym" and self.tok.text == s:
            self.next()
            return True
        return False

    def member_ends(self) -> bool:
        """Whether a group's member ends before this token (9.2): ``;`` or ``)``, or a line break at the group's depth,
        unless this line begins with ``|`` or ``)`` or the last one ended with ``|``, ``,`` or ``(``."""
        if self.groups == 0:
            return False
        t = self.tok
        if t.kind == "sym" and t.text in (";", ")"):
            return True
        if not t.nl or t.kind == "end" or (t.kind == "sym" and t.text in ("|", ")")):
            return False
        prev = self.toks[self.i - 1] if self.i else None
        return not (prev is not None and prev.kind == "sym" and prev.text in ("|", ",", "("))

    groups = 0                # (the groups whose members are being read: a line break there is SEP)

    def fail(self, why: str, t: Tok | None = None):
        t = t or self.tok
        said = "the end of the query" if t.kind == "end" else repr(t.text if t.kind != "var" else "$" + t.text)
        raise QueryError(f"{why}, not {said}", (t.at, max(t.end, t.at + 1)))

    def value(self, what: str) -> Val:
        t = self.tok
        if t.kind in ("word", "string", "var") and not self.member_ends():
            self.next()
            return Val(t.kind, t.text, (t.at, t.end))
        self.fail(f"{what} goes here")

    def part(self) -> Val:
        t = self.tok
        if t.kind == "var":
            self.next()
            return Val("var", t.text, (t.at, t.end))
        if t.kind != "word" or "." not in t.text or t.text.split(".", 1)[0] not in NODE_KINDS or not t.text.split(".", 1)[1]:
            self.fail(f"a part goes here, its kind and its name ({', '.join(k + '.NAME' for k in NODE_KINDS[:3])}, ...)")
        self.next()
        return Val("word", t.text, (t.at, t.end))

    def parts(self) -> list[Val]:
        got = [self.part()]
        while self.sym(","):
            got.append(self.part())
        return got

    def names(self, what: str, all_: bool = False) -> list[Val] | str:
        if all_ and self.word("all"):
            return "all"
        got = [self.value(what)]
        while self.sym(","):
            got.append(self.value(what))
        return got

    def kinds(self) -> list[str]:
        got = []
        while True:
            t = self.tok
            if t.kind != "word" or t.text not in EDGE_KINDS:
                self.fail(f"an edge kind goes here ({', '.join(EDGE_KINDS)})")
            got.append(self.next().text)
            if not self.sym(","):
                return got

    def along(self) -> list[str] | None:
        return self.kinds() if self.word("along") else None

    def whole(self, what: str, most: int) -> int:
        t = self.tok
        if t.kind != "word" or not t.text.isdigit():
            self.fail(f"{what} goes here, a whole number")
        self.next()
        v = int(t.text)
        if not 0 <= v <= most:
            raise QueryError(f"{what} is at most {most}", (t.at, t.end))
        return v

    def column(self) -> tuple[str, tuple[int, int]]:
        t0 = self.tok
        if t0.kind == "var":                         # (a column the page names: $with, bound when answered; none
            self.next()                              #  chosen, no column)
            return "$" + t0.text, (t0.at, t0.end)
        words = []
        while self.tok.kind == "word" and not (words and self.member_ends()):
            words.append(self.next().text)
        if not words:
            self.fail("a column goes here")
        return " ".join(words), (t0.at, self.toks[self.i - 1].end)

    # ---- conditions
    def cond(self) -> Cond:
        left = self.conj()
        while self.word("or"):
            left = Cond("or", [left, self.conj()], at=(left.at[0], self.toks[self.i - 1].end))
        return left

    def conj(self) -> Cond:
        left = self.term()
        while self.word("and"):
            left = Cond("and", [left, self.term()], at=(left.at[0], self.toks[self.i - 1].end))
        return left

    def term(self) -> Cond:
        t = self.tok
        if self.word("not"):
            inner = self.term()
            return Cond("not", [inner], at=(t.at, inner.at[1]))
        if self.sym("("):
            was, self.groups = self.groups, 0       # (a condition's bracket: its own rules, no members)
            inner = self.cond()
            self.groups = was
            if not self.sym(")"):
                self.fail("a ) closes the (")
            return inner
        if t.kind not in ("word", "var") or t.text in ("and", "or") and t.kind == "word":
            self.fail("a property goes here (kind, name, in, internal, rung, inferred, state, or a column)")
        self.next()
        prop = t.text if t.kind == "word" else "$" + t.text   # (a column the page names: where $field = $value, bound
        #                                                         when answered; none chosen, no test: select.unfiltered)
        if self.tok.kind == "sym" and self.tok.text in ("=", "!=", "~", *ORDERED):
            op = self.next().text
            v = self.value("a value")
            return Cond("cmp", prop=prop, value=(op, v), at=(t.at, v.at[1]))
        if self.word("in"):
            if prop == "in":
                self.fail("in takes a system: in NAME, or in (A, B)")
            if not self.sym("("):
                self.fail("a ( opens the values")
            was, self.groups = self.groups, 0
            vals = [self.value("a value")]
            while self.sym(","):
                vals.append(self.value("a value"))
            self.groups = was
            if not self.sym(")"):
                self.fail("a ) closes the values")
            return Cond("in", prop=prop, value=vals, at=(t.at, self.toks[self.i - 1].end))
        if prop == "in":                              # in SYSTEM: the part is in it or in a system inside it
            v = self.value("a system")
            return Cond("cmp", prop="in", value=("=", v), at=(t.at, v.at[1]))
        return Cond("test", prop=prop, at=(t.at, t.end))

    # ---- sub-queries, groups, nouns and their words
    def sub(self, what: str) -> Query:
        """``( query )``: a query as a step's argument (9.3, 9.4), read on its own; its newlines are spaces."""
        t = self.tok
        if not self.sym("("):
            self.fail(f"a ( opens {what}")
        if self.depth >= MOST_DEPTH:
            raise QueryError(f"sub-queries and groups nest at most {MOST_DEPTH} deep", (t.at, t.end))
        self.depth += 1
        was, self.groups = self.groups, 0
        q = self.query_(t.at)
        self.groups = was
        self.depth -= 1
        if not self.sym(")"):
            self.fail(f"a ) closes {what}")
        q.text = self.text[t.at + 1:self.toks[self.i - 1].at]
        return q

    def sub_or_steps(self, what: str) -> Query:
        """``( query )`` as a value or a test (21.3, 21.4): a query of its own when it begins with a start, else steps
        applied to the input slice, as a group's member is (``count (stocks)``: the input's stocks). The input is the
        start ``Val("input")``."""
        t = self.tok
        n = self.peek()
        if not (t.kind == "sym" and t.text == "(" and n.kind == "word" and (n.text in STEPS or n.text in NOUN_KIND)
                and n.text not in ("as",)):
            return self.sub(what)
        if self.depth >= MOST_DEPTH:
            raise QueryError(f"sub-queries and groups nest at most {MOST_DEPTH} deep", (t.at, t.end))
        self.next()
        self.depth += 1
        was, self.groups = self.groups, 0
        steps = [self.step()]
        while self.sym("|"):
            steps.append(self.step())
        self.groups = was
        self.depth -= 1
        if not self.sym(")"):
            self.fail(f"a ) closes {what}")
        for i, x in enumerate(steps):
            if x.name == "as":
                raise QueryError("a sub-query gives a slice or rows: no as inside the brackets", x.at)
        return Query(Val("input", "", (n.at, n.at)), steps, self.text[t.at + 1:self.toks[self.i - 1].at])

    def agg_column(self, what: str) -> tuple[str, tuple[int, int]]:
        """A column an aggregation names: words up to ``by``, a comma or the step's end (``sum cost by block``)."""
        t0 = self.tok
        if t0.kind == "var":
            self.next()
            return "$" + t0.text, (t0.at, t0.end)
        words = []
        while self.tok.kind == "word" and self.tok.text != "by" and not (words and self.member_ends()):
            words.append(self.next().text)
        if not words:
            self.fail(f"{what} goes here")
        return " ".join(words), (t0.at, self.toks[self.i - 1].end)

    def aggregate(self, first: Tok) -> dict:
        """21.2: measures joined by commas, then ``by`` and the groups (a column, or ``time`` and a bucket)."""
        measures = []
        t = first
        while True:
            fn = t.text
            if fn == "count":
                measures.append({"fn": "count", "column": None, "at": (t.at, t.end), "name": "count"})
            elif fn == "rate":
                per = "second"
                if self.word("per"):
                    p = self.tok
                    if p.kind != "word" or p.text not in RATE_PER:
                        self.fail("rate per second, per minute or per hour: one of those goes here")
                    per = self.next().text
                measures.append({"fn": "rate", "column": None, "per": per, "at": (t.at, self.toks[self.i - 1].end),
                                 "name": "rate"})
            else:
                c, at = self.agg_column(f"{fn} of a column ({fn} cost)")
                measures.append({"fn": fn, "column": c, "at": (t.at, at[1]), "name": f"{fn} {c}"})
            if not (self.tok.kind == "sym" and self.tok.text == "," and self.peek().kind == "word"
                    and self.peek().text in MEASURES):
                break
            self.next()
            t = self.next()
        groups = []
        if self.word("by"):
            while True:
                g = self.tok
                if g.kind == "word" and g.text == "time" and not self.member_ends():
                    self.next()
                    bucket = None
                    b = self.tok
                    if (b.kind == "var" or b.kind == "word" and b.text[:1].isdigit()) and not self.member_ends():
                        bucket = self.value(DURATION)
                    groups.append({"column": "time", "time": True, "bucket": bucket, "at": (g.at, self.toks[self.i - 1].end)})
                else:
                    c, at = self.agg_column("a column to group by (by outcome, by time 5m)")
                    groups.append({"column": c, "time": False, "bucket": None, "at": at})
                if not self.sym(","):
                    break
        return {"measures": measures, "by": groups}

    def said(self) -> dict:
        """21.3: ``say C = V, …``: each column's name (words, or a quoted text) and its value."""
        out = []
        while True:
            t0 = self.tok
            if t0.kind == "string":
                self.next()
                name, at = t0.text, (t0.at, t0.end)
            else:
                name, at = self.column()
            if not self.sym("="):
                self.fail("say C = V: an = goes after the column's name")
            v = self.tok
            if v.kind == "word" and v.text == "count" and self.peek().kind == "sym" and self.peek().text == "(":
                self.next()
                val = {"count": self.sub_or_steps("count (…)")}
            elif v.kind == "sym" and v.text == "(":
                val = {"of": self.sub_or_steps("(…), a value")}
            else:
                val = {"value": self.value("a value (a word, a number, a quoted text, a variable, count (Q) or (Q))")}
            out.append({"name": name, "at": (at[0], self.toks[self.i - 1].end), **val})
            if not self.sym(","):
                return {"said": out}

    def quality_word(self) -> bool:
        t = self.tok
        return t.kind in ("word", "var") and not self.member_ends() and not (t.kind == "word" and t.text in ("as", "and"))

    def qualities(self) -> list[Quality]:
        """Words after a noun (7.3): ``not`` before one; a comma joins values of one property; ``in S``."""
        out: list[Quality] = []
        while self.quality_word():
            t0 = self.tok
            neg = self.word("not")
            if self.tok.kind == "word" and self.tok.text == "in" and not self.member_ends():
                self.next()
                v = self.value("a system (in S: the system that contains them)")
                out.append(Quality((), (t0.at, v.at[1]), neg, v))
                continue
            if self.tok.kind != "word" or self.member_ends():
                self.fail("a word goes here (a state, a rung, or a yes-or-no reading)")
            vals = [self.next().text]
            while self.tok.kind == "sym" and self.tok.text == "," and self.peek().kind == "word" \
                    and self.peek().text not in NOUN_KIND:
                self.next()
                vals.append(self.next().text)
            out.append(Quality(tuple(vals), (t0.at, self.toks[self.i - 1].end), neg))
        return out

    def nouns(self, t: Tok) -> dict:
        kinds = [NOUN_KIND[self.next().text]]
        while self.tok.kind == "sym" and self.tok.text == "," and self.peek().kind == "word" \
                and self.peek().text in NOUN_KIND:
            self.next()
            kinds.append(NOUN_KIND[self.next().text])
        return {"kinds": kinds, "quals": self.qualities()}

    def moment(self, what: str = MOMENT) -> Val:
        t = self.tok
        if t.kind == "var" or (t.kind == "word" and t.text[:1].isdigit()):
            return self.value(what)
        self.fail(f"{what} goes here")

    def members(self, one, what: str) -> list:
        """A group's members, each read by ``one``, separated by SEP, up to its ``)``."""
        t = self.tok
        if self.depth >= MOST_DEPTH:
            raise QueryError(f"groups and sub-queries nest at most {MOST_DEPTH} deep", (t.at, t.end))
        self.next()                                   # (the "(")
        self.depth += 1
        was, self.groups = self.groups, 1
        got = []
        while True:
            while self.sym(";"):                     # (an empty member: none)
                pass
            if self.tok.kind == "sym" and self.tok.text == ")":
                break
            if self.tok.kind == "end":
                self.fail(f"a ) closes {what}")
            got.append(one())
            if self.sym(";") or (self.tok.nl and self.member_ends()):
                continue
            if self.tok.kind == "sym" and self.tok.text == ")":
                break
            self.fail(f"a new line or ; goes between {what}'s members")
        self.groups = was
        self.depth -= 1
        self.next()                                   # (the ")")
        if not got:
            raise QueryError(f"{what} is empty: one member a line, or ; between them", (t.at, self.toks[self.i - 1].end))
        return got

    def member_steps(self) -> list[Step]:
        """A member of a group after a pipe: steps, the first of which may be qualities alone (``goals | (stuck; met)``)."""
        out = [self.step(member=True)]
        while self.sym("|"):
            out.append(self.step())
        return out

    def rendering(self) -> dict:
        """A fork's member (9.8): steps, then a shape or a kind of panel, written with no ``as``."""
        t0 = self.tok
        steps: list[Step] = []
        while True:
            t = self.tok
            last = self.peek()
            ends = last.kind == "end" or (last.kind == "sym" and last.text in (";", ")", "(")) or (
                last.nl and not (last.kind == "sym" and last.text in ("|", ")"))) or (
                last.kind == "word" and last.text in TAIL_WORDS and not last.nl)
            if t.kind == "word" and (t.text in SHAPES or t.text in PANELS) and ends:
                self.next()
                shape, panel = (PANELS[t.text], t.text) if t.text in PANELS else (t.text, None)
                got = {"steps": steps, "shape": shape, "panel": panel}
                self.tail(got, t)
                end = self.toks[self.i - 1].end
                return {**got, "at": (t0.at, end), "text": self.text[t0.at:end], "said": self.text[t.at:end]}
            if t.kind == "word" and t.text == "as":
                self.fail("a fork's member names its rendering with no as: as (control; items | table)")
            steps.append(self.step())
            if not self.sym("|"):
                self.fail(f"a | and a rendering go here ({', '.join(SHAPES)})")

    # ---- the steps
    def step(self, member: bool = False) -> Step:
        t = self.tok
        self.steps += 1
        if self.steps > MOST_STEPS:
            raise QueryError(f"a query has at most {MOST_STEPS} steps", (t.at, t.end))
        if t.kind == "sym" and t.text == "(":        # a group after a pipe (9.7): x | (a; b) = (x | a; x | b)
            ms = self.members(self.member_steps, "a group")
            return Step("group", (t.at, self.toks[self.i - 1].end), {"members": ms})
        if t.kind == "word" and t.text in NOUN_KIND:
            a = self.nouns(t)
            return Step("nouns", (t.at, self.toks[self.i - 1].end), a)
        if member and (t.kind == "word" and t.text not in STEPS or t.kind == "word" and t.text == "not"):
            qs = self.qualities()                     # (a member of qualities alone: of the kinds the input holds)
            return Step("quals", (t.at, self.toks[self.i - 1].end), {"quals": qs})
        if t.kind != "word" or t.text not in STEPS:
            self.fail(f"a step goes here ({', '.join(STEPS)})")
        name = self.next().text
        a: dict = {}
        if name in MEASURES:                          # an aggregation (21.2)
            a = self.aggregate(t)
            return Step("aggregate", (t.at, self.toks[self.i - 1].end), a)
        if name == "say":                             # a row of words (21.3)
            a = self.said()
            return Step("say", (t.at, self.toks[self.i - 1].end), a)
        if name in TESTS:                             # is a part there (21.4)
            if self.tok.kind == "sym" and self.tok.text == "(":
                a["sub"] = self.sub_or_steps(f"{name} (…)")
            else:
                a["parts"] = self.parts()
            return Step(name, (t.at, self.toks[self.i - 1].end), a)
        if name == "connecting":
            a["parts"] = self.parts()
            a["along"] = self.along()
        elif name == "path":
            a["parts"] = [self.part()]
            if not self.word("to"):
                self.fail("path A to B: to goes here")
            a["parts"].append(self.part())
            a["along"] = self.along()
        elif name == "around":
            a["parts"] = [self.part()]
            a["within"] = self.whole("within", MOST_WITHIN) if self.word("within") else 1
            a["along"] = self.along()
        elif name in SINGULAR:
            if self.tok.kind == "word" and self.tok.text == "in" and self.peek().kind == "sym" and self.peek().text == "(":
                self.next()
                a["sub"] = self.sub(f"{name} in (…)")
            else:
                a["names"] = [self.value(f"the {name}'s name")]
                while self.sym(","):
                    a["names"].append(self.value(f"the {name}'s name"))
                a["name"] = a["names"][0]
        elif name == "about":
            a["name"] = self.value("the Inbox entry (about $item)")
        elif name == "follow":
            a["name"] = self.value("the relation's field (follow change)")
        elif name == "with":
            a["names"] = [self.value("a relation's name, either way (with runs, sessions)")]
            while self.sym(","):
                a["names"].append(self.value("a relation's name"))
        elif name == "field":
            a["path"] = self.value("the field, and its part (field review.findings)")
        elif name == "focus":                         # focus on (Q), focus on A, B: what matters around them
            if not self.word("on"):
                self.fail("focus on (QUERY), or focus on A, B: on goes here")
            if self.tok.kind == "sym" and self.tok.text == "(":
                a["sub"] = self.sub("focus on (…)")
            else:
                a["parts"] = self.parts()
        elif name == "keep":
            if self.tok.kind == "word" and self.tok.text == "where":
                self.fail("keep names parts; a filter is its own step, where (revision 4)")
            a["parts"] = self.parts()
        elif name == "loops" and self.tok.kind == "word" and self.tok.text == "through":
            self.next()                               # loops through X: the input ∩ every loop through X (6.2)
            if self.tok.kind == "sym" and self.tok.text == "(":
                a["sub"] = self.sub("loops through (…)")
            else:
                a["parts"] = self.parts()
            name = "loops through"
        elif name == "in":
            a["sub"] = self.sub("in (…)")
        elif name == "drop":
            if self.word("where"):
                a["where"] = self.cond()
            elif self.word("edges"):
                a["edges"] = self.kinds()
            elif self.tok.kind == "sym" and self.tok.text == "(":
                a["sub"] = self.sub("drop (…)")
            elif self.tok.kind == "word" and self.tok.text in NOUN_KIND:
                a["nouns"] = self.nouns(self.tok)
            elif self.quality_word():
                a["quals"] = self.qualities()
            else:
                self.fail("drop where COND, drop (QUERY), drop a noun or its words (drop internal, drop goals met), "
                          "or drop edges KINDS")
        elif name in ("fold", "open"):
            a["systems"] = self.names("a system", all_=True)
        elif name == "where":
            a["where"] = self.cond()
        elif name == "show":
            a["columns"] = [self.column()]
            while self.sym(","):
                a["columns"].append(self.column())
        elif name == "sort":
            a["columns"] = []
            while True:
                down = self.sym("-")
                c, at = self.column()
                a["columns"].append((c, down, at))
                if not self.sym(","):
                    break
        elif name == "first":
            a["n"] = self.whole("first", MOST_FIRST)
        elif name == "against":                       # against 1d ago (9.9); against (Q): two slices, later
            if self.tok.kind == "sym" and self.tok.text == "(":
                a["sub"] = self.sub("against (…)")
            else:
                t2 = self.tok
                if not (t2.kind == "var" or t2.kind == "word" and t2.text[:1].isdigit()):
                    self.fail(f"against: {DURATION}, then ago (against 1d ago), goes here")
                a["span"] = self.value(DURATION)
                if not self.word("ago"):
                    self.fail("against 1d ago: ago goes here")
        elif name == "during":
            t2 = self.tok
            if t2.kind == "var" or t2.kind == "word" and t2.text[:1].isdigit():
                a["span"] = self.value(DURATION)
            else:
                self.fail(f"{DURATION} goes here")
        elif name == "since":
            if self.word("start"):
                a["start"] = True
            else:
                a["moment"] = self.moment()
        elif name == "between":
            a["from"] = self.moment()
            if not self.word("and"):
                self.fail("between T1 and T2: and goes here")
            a["to"] = self.moment()
        elif name == "as":
            s = self.tok
            if s.kind == "word" and s.text == "of":          # as of TIME: a time step, never a shape (D7)
                self.next()
                a["moment"] = self.moment("a time goes here: " + MOMENT)
                return Step("as of", (t.at, self.toks[self.i - 1].end), a)
            if s.kind == "sym" and s.text == "(":             # the fork (9.8)
                ms = self.members(self.rendering, "a fork")
                if len(ms) > MOST_FORK:
                    raise QueryError(f"a fork has at most {MOST_FORK} members", (s.at, self.toks[self.i - 1].end))
                a["fork"] = ms
                return Step(name, (t.at, self.toks[self.i - 1].end), a)
            if s.kind == "word" and s.text in RENAMED:
                raise QueryError(f"as {s.text} is as {RENAMED[s.text]} now: as names a data shape", (s.at, s.end))
            if s.kind == "word" and s.text in MANY:
                *some, last = MANY[s.text]
                raise QueryError(f"{s.text} is a kind of panel that draws several shapes: write the one you want, "
                                 f"{', '.join(f'as {x}' for x in some)} or as {last}, and choose {PANEL_WORDS[s.text]} "
                                 "to draw it", (s.at, s.end))
            if s.kind == "word" and s.text in PANELS:          # (as stat: a table, Stat tiles chosen to draw it)
                a["shape"], a["panel"] = PANELS[s.text], self.next().text
            elif s.kind != "word" or s.text not in SHAPES:
                self.fail(f"a data shape goes here ({', '.join(SHAPES)}), or a kind of panel that draws one "
                          f"({', '.join(PANELS)}), or of and a time (as of 2026-12-02)")
            else:
                a["shape"] = self.next().text
            self.tail(a, s)
        return Step(name, (t.at, self.toks[self.i - 1].end), a)

    def tail(self, a: dict, shape: Tok) -> None:
        """The words after a rendering's word (TAIL): ``of fields`` or ``of readings`` and ``per item`` (a datasheet's:
        what it lists, and one a thing), kept as ``of`` and ``per``; the others the component's options in words
        (``fields 8``, ``nodes as schema``), kept as ``draw`` (the options they set), ``options`` (each as said) and
        ``draw_at`` (where they are). A bracket after them is the old spelling: an error naming the words."""
        word = shape.text
        kind = a.get("panel") or a.get("shape") or word
        offered = TAIL.get(kind) or TAIL.get(word) or {}
        draw: dict = {}
        said: list[str] = []
        seen: set[str] = set()
        at0 = None
        while self.tok.kind == "word" and self.tok.text in TAIL_WORDS and not self.member_ends():
            t = self.tok
            if t.text not in offered:
                takes = [k for k, ws in TAIL.items() if t.text in ws]
                if t.text == "of":
                    raise QueryError(f"of fields or of readings follows as datasheet, not as {word}", (t.at, t.end))
                if t.text == "per":
                    raise QueryError(f"per item follows as datasheet (one a thing), not as {word}", (t.at, t.end))
                raise QueryError(f"{t.text} follows as {' or as '.join(takes)}, not as {word}"
                                 + (f" (as {word} takes {', '.join(offered)})" if offered else ""), (t.at, t.end))
            if t.text in seen:
                raise QueryError(f"{t.text} is said once after as {word}", (t.at, t.end))
            seen.add(t.text)
            self.next()
            at0 = t.at if at0 is None else at0
            if t.text == "of":
                w = self.tok
                if w.kind != "word" or w.text not in DATASHEET_OF:
                    self.fail("of fields or of readings goes here: what a datasheet lists")
                a["of"] = self.next().text
            elif t.text == "per":
                w = self.tok
                if w.kind != "word" or w.text not in GRAINS:
                    self.fail(f"per {' or per '.join(GRAINS)} goes here: one datasheet a thing")
                a["per"] = self.next().text
            elif t.text == "fields":
                draw["fields"] = self.whole("fields", MOST_SHEETS)
                said.append(f"fields {draw['fields']}")
            elif t.text == "nodes":
                if not (self.tok.kind == "word" and self.tok.text == "as"):
                    self.fail("as schema goes here (nodes as schema): how each node is drawn")
                self.next()
                n = self.tok
                if n.kind != "word" or n.text not in ("schema", "datasheet"):
                    self.fail("a node is drawn as schema or as datasheet (its fields)")
                self.next()
                if n.text == "datasheet" and self.tok.kind == "word" and self.tok.text == "of":
                    self.next()
                    if not (self.tok.kind == "word" and self.tok.text == "fields"):
                        self.fail("a node's datasheet lists its fields: of fields goes here")
                    self.next()
                draw["node"] = {"datasheet": {"of": "fields"}}
                said.append(f"nodes as {n.text}")
        if self.tok.kind == "sym" and self.tok.text == "(" and not self.tok.nl:
            self.bracket(a, shape)
        if said:
            a["draw"], a["draw_at"], a["options"] = draw, (at0, self.toks[self.i - 1].end), said

    def bracket(self, a: dict, shape: Tok) -> None:
        """The old bracket after a rendering (``as graph (nodes as schema)``, 2026-12-16): an error naming the words
        that say it now (migrate.py ``unbracket``, the same rewrite ``check --migrate-queries`` writes)."""
        from .migrate import unbracket
        b, depth, j = self.tok, 0, self.i
        while j < len(self.toks) and self.toks[j].kind != "end":
            t = self.toks[j]
            depth += t.kind == "sym" and t.text == "("
            depth -= t.kind == "sym" and t.text == ")"
            if depth == 0:
                break
            j += 1
        end = self.toks[j].end if j < len(self.toks) and self.toks[j].kind != "end" else len(self.text)
        head = self.text[shape.at:b.at].strip()
        got = unbracket(head, self.text[b.end:end - 1] if end > b.end else "")
        if got is None:
            raise QueryError(f"as {shape.text} takes no bracket: its choices are words after it (as KIND WORD VALUE)",
                             (b.at, end))
        steps, words = got
        k = next(i for i, t in enumerate(self.toks) if t.at == shape.at)
        as_ = "as " if k and self.toks[k - 1].kind == "word" and self.toks[k - 1].text == "as" else ""
        raise QueryError(f"the bracket after as is gone: write `{''.join(x + ' | ' for x in steps)}{as_}{words}`"
                         + (" (what changes the data is a step before as)" if steps else ""), (b.at, end))

    def source(self) -> Val | Group:
        t = self.tok
        if t.kind == "sym" and t.text == "(":       # a group at the start (9.1): the union of its members
            ms = self.members(lambda: self.query_(self.tok.at), "a group")
            return Group(tuple(ms), (t.at, self.toks[self.i - 1].end))
        if t.kind == "end":
            raise QueryError("the query is empty: write a system, or all, and its steps", (0, 0))
        if self.groups and t.kind == "word" and (t.text in NOUN_KIND or t.text in SINGULAR):
            return None                               # (a group's member that begins with a step: from all, 9.7)
        if t.kind not in ("word", "var", "string") or t.text in STEPS and t.kind == "word":
            self.fail("a query starts with a system, all, a variable like $system, or a group in brackets")
        self.next()
        return Val(t.kind, t.text, (t.at, t.end))

    def query_(self, at0: int) -> Query:
        start = self.source()
        steps = []
        if start is None:                             # (( tasks ⏎ goals ): goals is all | goals)
            start = Val("word", "all", (self.tok.at, self.tok.at))
            steps.append(self.step())
        while not self.member_ends() and self.sym("|"):
            steps.append(self.step())
        for i, s in enumerate(steps):
            if s.name == "as" and i != len(steps) - 1:
                raise QueryError("as comes last", s.at)
        end = self.toks[self.i - 1].end if self.i else at0
        return Query(start, steps, self.text[at0:end])

    def query(self) -> Query:
        q = self.query_(0)
        if self.tok.kind != "end":
            self.fail("a | goes before the next step")
        q.text = self.text
        return q


def parse(text: str) -> Query:
    if not isinstance(text, str):
        raise QueryError("a model query is text", (0, 0))
    if len(text) > MOST_TEXT:
        raise QueryError(f"a model query is at most {MOST_TEXT} characters", (MOST_TEXT, len(text)))
    return _Parser(text).query()


def walk(q: Query):
    """Every step of ``q`` and of the queries inside it (a group's members, sub-queries, a fork's renderings), as
    (step, depth): for whoever reads the whole tree (the analyser, the editor)."""
    def steps(ss, d):
        for s in ss:
            yield s, d
            for m in s.args.get("members") or ():
                yield from steps(m, d + 1)
            if isinstance(s.args.get("sub"), Query):
                yield from walk_(s.args["sub"], d + 1)
            for x in s.args.get("said") or ():
                q_ = x.get("count") or x.get("of")
                if isinstance(q_, Query):
                    yield from walk_(q_, d + 1)
            for m in s.args.get("fork") or ():
                yield from steps(m["steps"], d + 1)

    def walk_(q_, d):
        if isinstance(q_.start, Group):
            for m in q_.start.members:
                yield from walk_(m, d + 1)
        yield from steps(q_.steps, d)
    yield from walk_(q, 0)
