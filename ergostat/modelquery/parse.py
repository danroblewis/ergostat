"""The model query's text, read (docs/bible/proposals/model-query.md 5.3, with revision 4's section 12, which wins):
a start and a pipeline of steps, ``|`` between them; line breaks are spaces, ``#`` starts a comment.

    query      = start { "|" step } ;
    start      = system | "all" | variable ;
    step       = select | expand | shape | as ;
    select     = connecting | path | around | goal | loop | item | about | projection | budget | keep | drop | fold | open ;
    connecting = "connecting" part { "," part } [ along ] ;
    path       = "path" part "to" part [ along ] ;
    around     = "around" part [ "within" int ] [ along ] ;
    goal | loop | item | about | projection | budget = KEYWORD name ;   (* about: what an Inbox entry is about *)
    keep       = "keep" part { "," part } ;
    drop       = "drop" ( "where" cond | "edges" kinds ) ;
    fold, open = KEYWORD ( "all" | system { "," system } ) ;   (* open: the page's address's open=, section 7 *)
    expand     = "states" | "stays" | "fields" | "items" | "moves" | "kinds" | "runs" | "sessions" | "events"
               | "definition" | "inbox" | "steps" | "funnel" | "loops" | "follow" field | "field" path
               | "with" field { "," field }   (* the rows kept, and what each relation names from each, either way *)
               | "attention" | "refused" | "spans" | "relations" | "parts" | "decisions" | "crossings" | "alarms" | "compare" | "placed" | "proposals"
               | "numbers" | "buckets" | "counted" | "costs"
               | "made"   (* what blocks' runs made: the items their events landed on *)
               | "compared"   (* a role's comparisons on its move down the ladder: incumbent and candidate, run by run *)
               | "next" | "lineage" | "causes" | "caused" | "neighbours"   (* one item as a node: docs/stories/07 *)
               | "writers" | "readers"   (* who writes and who reads an item, or a projection's items *)
               | "associations"   (* the projections kept as entities, the links between them: docs/stories/09 *)
               | "assist" | "questions"   (* an Inbox entry's: its role's candidate's help (item $item | assist) *) ;
    path       = field { "." key | "[" int "]" } ;    (* a list or map field's part: review.findings *)
    shape      = "where" cond | "show" column { "," column } | "sort" [ "-" ] column { "," [ "-" ] column }
               | "first" int ;
    as         = "as" ( shape-name | panel-name ) ;   (* as stat: as table, drawn by Stat tiles (PANELS) *)
    along      = "along" kinds ;   kinds = edgekind { "," edgekind } ;
    cond       = conj { "or" conj } ;   conj = term { "and" term } ;
    term       = "not" term | "(" cond ")" | prop [ ( "=" | "!=" | "~" | "<" | ">" | "<=" | ">=" ) value
               | "in" "(" value { "," value } ")" ] ;   (* < > <= >=: a number or a duration, 5, 1.5, 30s, 5m, 2h, 1d *)
    part       = nodekind "." name | variable ;   column = word { word } | variable ;   variable = "$" word ;

A variable is a token of the parse, bound from the request's values when the query is answered, never spliced into
the text: no value can change what a query means. Every error carries where it is (``at``: the first character and
the one after the last, counted from 0) and a reason the editor underlines."""

from __future__ import annotations

from dataclasses import dataclass, field

from .graph import EDGE_KINDS, NODE_KINDS

SELECT = ("connecting", "path", "around", "goal", "loop", "item", "about", "projection", "budget", "keep", "drop", "fold",
          "open")
EXPAND = ("states", "stays", "fields", "items", "moves", "kinds", "runs", "sessions", "events", "definition", "inbox",
          "steps", "funnel", "loops", "follow", "field", "attention", "refused", "spans", "relations", "parts", "decisions", "crossings", "alarms",
          "compare", "placed", "proposals", "numbers", "buckets", "counted", "costs", "with", "assist", "questions", "made", "compared",
          "next", "lineage", "writers", "readers", "causes", "caused", "neighbours", "associations")
SHAPE_STEPS = ("where", "show", "sort", "first")
SHAPES = ("series", "table", "pivot", "distribution", "graph", "dynamics", "control", "process", "schema", "log",
          "document", "points", "response")
STEPS = (*SELECT, *EXPAND, *SHAPE_STEPS, "as")
RENAMED = {"blocks": "control", "parts": "table"}      # revision 3's words, revision 4's shapes
# a kind of panel's name after as, where it draws one shape plainly: that shape, the kind to draw it with (the panel
# follows it); a kind that draws several (MANY) is an error naming the shapes to write
PANELS = {"stat": "table", "bars": "table", "spans": "table", "decisions": "table", "time-chart": "series",
          "candlestick": "series", "xy": "points", "frequency": "response", "transcript": "log"}
MANY = {"heatmap": ("table", "points", "graph"), "diagram": ("dynamics", "control", "process")}
PANEL_WORDS = {"stat": "Stat tiles", "bars": "Bars", "spans": "Spans", "decisions": "Decisions", "time-chart": "Time chart",
               "candlestick": "Candlestick", "xy": "XY", "frequency": "Frequency", "transcript": "Transcript",
               "heatmap": "Heatmap", "diagram": "Diagram"}
MOST_TEXT = 4000
MOST_STEPS = 40
MOST_WITHIN = 20
MOST_FIRST = 5000
_WORD_START = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")
_WORD = _WORD_START | set(".-/*:@?[]")
_SYMBOLS = {"|", ",", "(", ")", "=", "~", "-", "<", ">"}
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


@dataclass
class Query:
    start: Val
    steps: list[Step]
    text: str


def tokens(text: str) -> list[Tok]:
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c == "#":
            while i < n and text[i] != "\n":
                i += 1
        elif c == "$":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "_-"):
                j += 1
            if j == i + 1:
                raise QueryError("a variable is $ and a name, like $system", (i, i + 1))
            out.append(Tok("var", text[i + 1:j], i, j))
            i = j
        elif c in "'\"":
            j = text.find(c, i + 1)
            if j < 0:
                raise QueryError("this quoted text is never closed", (i, n))
            out.append(Tok("string", text[i + 1:j], i, j + 1))
            i = j + 1
        elif c in "!<>" and text[i + 1:i + 2] == "=":
            out.append(Tok("sym", c + "=", i, i + 2))
            i += 2
        elif c in _SYMBOLS:
            out.append(Tok("sym", c, i, i + 1))
            i += 1
        elif c in _WORD_START:
            j = i
            while j < n and text[j] in _WORD:
                j += 1
            out.append(Tok("word", text[i:j], i, j))
            i = j
        else:
            raise QueryError(f"{c!r} is not part of a model query", (i, i + 1))
    out.append(Tok("end", "", n, n))
    return out


class _Parser:
    def __init__(self, text: str):
        self.text = text
        self.toks = tokens(text)
        self.i = 0

    @property
    def tok(self) -> Tok:
        return self.toks[self.i]

    def next(self) -> Tok:
        t = self.toks[self.i]
        self.i = min(self.i + 1, len(self.toks) - 1)
        return t

    def word(self, w: str) -> bool:
        if self.tok.kind == "word" and self.tok.text == w:
            self.next()
            return True
        return False

    def sym(self, s: str) -> bool:
        if self.tok.kind == "sym" and self.tok.text == s:
            self.next()
            return True
        return False

    def fail(self, why: str, t: Tok | None = None):
        t = t or self.tok
        said = "the end of the query" if t.kind == "end" else repr(t.text if t.kind != "var" else "$" + t.text)
        raise QueryError(f"{why}, not {said}", (t.at, max(t.end, t.at + 1)))

    def value(self, what: str) -> Val:
        t = self.tok
        if t.kind in ("word", "string", "var"):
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
        while self.tok.kind == "word":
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
            inner = self.cond()
            if not self.sym(")"):
                self.fail("a ) closes the (")
            return inner
        if t.kind != "word" or t.text in ("and", "or"):
            self.fail("a property goes here (kind, name, in, internal, rung, inferred, state, or a column)")
        self.next()
        prop = t.text
        if self.tok.kind == "sym" and self.tok.text in ("=", "!=", "~", *ORDERED):
            op = self.next().text
            v = self.value("a value")
            return Cond("cmp", prop=prop, value=(op, v), at=(t.at, v.at[1]))
        if self.word("in"):
            if prop == "in":
                self.fail("in takes a system: in NAME, or in (A, B)")
            if not self.sym("("):
                self.fail("a ( opens the values")
            vals = [self.value("a value")]
            while self.sym(","):
                vals.append(self.value("a value"))
            if not self.sym(")"):
                self.fail("a ) closes the values")
            return Cond("in", prop=prop, value=vals, at=(t.at, self.toks[self.i - 1].end))
        if prop == "in":                              # in SYSTEM: the part is in it or in a system inside it
            v = self.value("a system")
            return Cond("cmp", prop="in", value=("=", v), at=(t.at, v.at[1]))
        return Cond("test", prop=prop, at=(t.at, t.end))

    # ---- the steps
    def step(self) -> Step:
        t = self.tok
        if t.kind != "word" or t.text not in STEPS:
            self.fail(f"a step goes here ({', '.join(STEPS)})")
        name = self.next().text
        a: dict = {}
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
        elif name in ("goal", "loop", "item", "projection", "budget"):
            a["name"] = self.value(f"the {name}'s name")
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
        elif name == "keep":
            if self.tok.kind == "word" and self.tok.text == "where":
                self.fail("keep names parts; a filter is its own step, where (revision 4)")
            a["parts"] = self.parts()
        elif name == "drop":
            if self.word("where"):
                a["where"] = self.cond()
            elif self.word("edges"):
                a["edges"] = self.kinds()
            else:
                self.fail("drop where COND, or drop edges KINDS")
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
        elif name == "as":
            s = self.tok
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
                          f"({', '.join(PANELS)})")
            else:
                a["shape"] = self.next().text
        return Step(name, (t.at, self.toks[self.i - 1].end), a)

    def query(self) -> Query:
        t = self.tok
        if t.kind == "end":
            raise QueryError("the query is empty: write a system, or all, and its steps", (0, 0))
        if t.kind not in ("word", "var", "string") or t.text in STEPS and t.kind == "word":
            self.fail("a query starts with a system, all, or a variable like $system")
        start = self.value("a system")
        steps = []
        while self.sym("|"):
            steps.append(self.step())
            if len(steps) > MOST_STEPS:
                raise QueryError(f"a query has at most {MOST_STEPS} steps", steps[-1].at)
        if self.tok.kind != "end":
            self.fail("a | goes before the next step")
        for i, s in enumerate(steps):
            if s.name == "as" and i != len(steps) - 1:
                raise QueryError("as comes last", s.at)
        return Query(start, steps, self.text)


def parse(text: str) -> Query:
    if not isinstance(text, str):
        raise QueryError("a model query is text", (0, 0))
    if len(text) > MOST_TEXT:
        raise QueryError(f"a model query is at most {MOST_TEXT} characters", (MOST_TEXT, len(text)))
    return _Parser(text).query()
