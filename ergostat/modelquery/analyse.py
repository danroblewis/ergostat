"""The model query's one analyser (docs/proposals/model-algebra.md 20.2; docs/research/kusto-and-the-model-query.md
4.7): the parse, typed step by step, with the model as its symbol table. ``check``, the editor (complete.py
``problem``) and the server (answer.py, before it reads anything) all ask it, so a query is judged one way.

Each finding is a ``Diagnostic`` with a severity, as Kusto's are: ``error`` (the query cannot be answered as written),
``warning`` (it can, and the reader should know: a widening step, today's model over past data) or ``info`` (a
better spelling: ``where kind = goal`` is ``goals``). A query's type is its last step's: ``slice``, rows of a kind
(``items``, ``runs`` ...), ``answer`` (an ``as``) or ``fork`` (``as (…)``). Only the structural errors (a group's
member that is not a slice, a time step in the wrong place, a fork in a panel) stop ``answer`` here; a step that
follows the wrong rows is said by the step itself when it is answered, in its own words, as it always was."""

from __future__ import annotations

from dataclasses import dataclass, field

from .parse import (EXPAND, NOUN_KIND, SELECT, SINGULAR, TIME, Group, Query, QueryError, Step, parse, walk)

ERROR, WARNING, INFO = "error", "warning", "info"
# the errors that stop an answer before anything is read: the shape of the query itself (9.6, 9.7, 9.8, 11, 12.5)
STRUCTURAL = ("member", "time", "fork-in-panel", "panel-needs-as", "data", "against")


@dataclass
class Diagnostic:
    severity: str
    reason: str
    at: tuple[int, int]
    code: str = ""

    def as_dict(self) -> dict:
        return {"severity": self.severity, "reason": self.reason, "at": list(self.at), "code": self.code}


@dataclass
class Analysis:
    query: Query | None
    type: str | None                     # slice, rows:KIND, answer, fork; None when it cannot be read
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == ERROR]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity == WARNING]

    def first_error(self, structural: bool = False) -> Diagnostic | None:
        return next((d for d in self.errors if not structural or d.code in STRUCTURAL), None)

    def raise_first(self) -> None:
        """The first structural error as the QueryError ``answer`` raises."""
        d = self.first_error(structural=True)
        if d is not None:
            raise QueryError(d.reason, d.at)


def analyse(model, text: str, panel: bool = False) -> Analysis:
    """``text`` read and typed against ``model`` (None: the words alone). ``panel``: written in a dashboard's panel,
    which draws one rendering (D6): no ``as (…)``, and an ``as`` at the end."""
    try:
        q = parse(text)
    except QueryError as e:
        return Analysis(None, None, [Diagnostic(ERROR, e.reason, tuple(e.at or (0, 0)), "parse")])
    return analyse_parsed(model, q, panel)


def analyse_parsed(model, q: Query, panel: bool = False) -> Analysis:
    out = Analysis(q, None)
    _Typer(model, out.diagnostics).query(q, top=True, panel=panel, out=out)
    return out


# the rows each conversion follows (None: a slice) and the kind it makes: complete.py's table, the one list
def _expands():
    from .complete import EXPANDS
    return {**EXPANDS, "feedback": EXPANDS["loops"], "overlap": (frozenset({None}), "overlap")}


MEMBER_AS = "a group is a union of slices; for several renderings write as (…): as (control ⏎ dynamics)"
MEMBER_ROWS = ("a group's members are slices: end each before a conversion; to see items and runs together, write "
               "as (items | table ⏎ runs | table) on the Query page, or a dashboard")
MEMBER_TIME = ("a time step goes outside a group's members: a group is read over one window (to compare two times, "
               "against is a later phase)")


class _Typer:
    def __init__(self, model, diags: list[Diagnostic]):
        self.model = model
        self.diags = diags
        self.g = None
        self.systems: set[str] = set()
        if model is not None:
            try:
                from .complete import systems_of
                from .graph import graph_of
                self.g = graph_of(model)
                self.systems = set(systems_of(model))
            except Exception:                       # (a model the graph cannot be made of: the words alone)
                self.g = None

    def say(self, severity: str, reason: str, at, code: str = "") -> None:
        self.diags.append(Diagnostic(severity, reason, tuple(at), code))

    # ---- names: the model is the symbol table
    def names(self, s: Step) -> None:
        if self.g is None:
            return
        nodes = self.g.nodes
        for v in (s.args.get("parts") if s.name not in ("has", "lacks") else None) or ():   # (absence is has's point)
            if v.kind == "word" and v.text not in nodes:
                self.say(ERROR, f"{v.text} is not a part of the model", v.at, "name")
        kind = s.name if s.name in SINGULAR and s.name != "item" else "goal" if s.name == "loop" else None
        if s.name in ("loop", "scope"):          # (a scope is named in its start's scope graph: checked when answered)
            kind = None
        for v in s.args.get("names") or ([s.args["name"]] if "name" in s.args and s.name in SINGULAR else []):
            if v.kind == "word" and kind and f"{kind}.{v.text}" not in nodes and not (kind == "system" and v.text in
                                                                                     self.systems):
                self.say(ERROR, f"{v.text} is not a {kind} of the model", v.at, "name")
        named = s.args.get("systems")
        if isinstance(named, list):
            for v in named:
                if v.kind == "word" and v.text not in self.systems:
                    self.say(ERROR, f"{v.text} is not a system of the model", v.at, "name")

    # ---- a query, typed
    def query(self, q: Query, top: bool = False, member: bool = False, panel: bool = False,
              out: Analysis | None = None, rows: bool = False) -> str:
        rows_of = None
        if isinstance(q.start, Group):
            ts = [self.query(m, member=True, rows=True) for m in q.start.members]
            mixed = len({x for x in ts if x.startswith("rows")}) > 1 or ("slice" in ts and any(
                x.startswith("rows") for x in ts))
            for m, t in zip(q.start.members, ts, strict=True):
                if t != "slice" and not (t.startswith("rows") and len(set(ts)) == 1):
                    from .algebra import MEMBER_KINDS
                    self.say(ERROR, MEMBER_KINDS if t.startswith("rows") and mixed and "slice" not in ts
                             else MEMBER_ROWS if t.startswith("rows") else MEMBER_AS,
                             m.steps[-1].at if m.steps else q.start.at, "member")
            if ts and ts[0].startswith("rows") and len(set(ts)) == 1:
                rows_of = ts[0]                        # (a union of rows of one kind: 21.10)
            self.say(INFO, "a group at the start is the union of its members (a widening, listed: 6.1)", q.start.at,
                     "widening")
        elif q.start.kind == "input":
            pass                                       # (a say's or a test's steps on the input slice: 21.3)
        elif q.start.kind == "word" and self.g is not None and q.start.text not in ("all", "ergostat") and \
                q.start.text not in self.systems:
            self.say(ERROR, f"{q.start.text} is not a system of the model (its systems: "
                     f"{', '.join(sorted(self.systems)) or 'none'}; or all)", q.start.at, "name")
        t = self.steps(q.steps, rows_of or "slice", member=member and not rows, rows_ok=rows)
        if top and panel:
            last = q.steps[-1] if q.steps else None
            if last is not None and last.name == "as" and last.args.get("fork"):
                self.say(ERROR, "a panel draws one rendering; make a panel each, or a dashboard from $slice",
                         last.at, "fork-in-panel")
            elif last is None or last.name != "as":
                self.say(ERROR, "a panel draws one rendering: end with as and a shape or a kind (as dynamics, "
                         "as control, as process, as table ...)", last.at if last else q.start.at, "panel-needs-as")
        if out is not None:
            out.type = t
        return t

    def sub(self, q: Query) -> None:
        t = self.query(q)
        if t in ("answer", "fork"):
            self.say(ERROR, "a sub-query gives a slice or rows: no as inside the brackets", q.steps[-1].at, "data")

    def steps(self, steps: list[Step], t: str, member: bool = False, rows_ok: bool = False) -> str:
        expands = _expands()
        for s in steps:
            self.names(s)
            if isinstance(s.args.get("sub"), Query):
                self.sub(s.args["sub"])
            for x in s.args.get("said") or ():
                if isinstance(x.get("count") or x.get("of"), Query):
                    self.sub(x.get("count") or x.get("of"))
            if rows_ok and s.name == "as":
                self.say(ERROR, MEMBER_AS, s.at, "member")
                return "answer"
            if rows_ok and (s.name in TIME or s.name == "as of"):
                self.say(ERROR, MEMBER_TIME, s.at, "member")
                continue
            if s.name in ("has", "lacks"):            # (21.4: a slice whole, or nothing)
                if t != "slice":
                    self.say(ERROR, f"{s.name} tests a slice: it comes before the rows are expanded", s.at, "follows")
                continue
            if s.name == "aggregate":                 # (21.2: rows, or a slice's parts, summarised)
                t = "rows:aggregate"
                continue
            if s.name == "say":                       # (21.3: one row from a slice, each row re-said from rows)
                t = "rows:said"
                continue
            if member and s.name == "as":
                self.say(ERROR, MEMBER_AS, s.at, "member")
                return "answer"
            if s.name in TIME or s.name == "as of":
                if member:
                    self.say(ERROR, MEMBER_TIME, s.at, "member")
                elif t != "slice" and t != "rows:events":    # (after events: its window, read before it)
                    self.say(ERROR, f"{s.name}: a time step comes before any conversion (items, events, runs ...): it "
                             "sets the slice's window", s.at, "time")
                if s.name == "as of":
                    self.say(WARNING, "as of: today's model over the data as it was then", s.at, "as-of")
                continue
            if s.name == "group":
                if t != "slice":
                    self.say(ERROR, "a group after a pipe narrows parts: it comes before the rows are expanded", s.at,
                             "member")
                for m in s.args["members"]:
                    mt = self.steps(m, "slice", member=True)
                    if mt.startswith("rows"):
                        self.say(ERROR, MEMBER_ROWS, m[-1].at, "member")
                    if any(x.name == "with" for x in m):
                        self.say(WARNING, "this group widens: a member holds with (6.1)", s.at, "widening")
                continue
            if s.name == "against":                   # (9.9: the same type it is given, read at two times)
                if s.args.get("sub") is not None:
                    self.say(ERROR, "against (Q), two slices at one time, is a later phase (after overlap's count "
                             "table, 9.9); against 1d ago compares this slice with itself", s.at, "against")
                if any(x.name == "against" for x in steps[:steps.index(s)]):
                    self.say(ERROR, "one against a query", s.at, "against")
                continue
            if s.name in ("nouns", "quals"):
                continue                               # (on a slice, its parts; on rows, those of the kinds named)
            if s.name in SELECT or s.name in ("loops through", "in", "unexplained", "shared"):
                if t != "slice":
                    if s.name in SELECT and s.name not in ("fold", "open"):
                        self.say(ERROR, f"{s.name} selects parts: it comes before the rows are expanded", s.at,
                                 "follows")
                    elif s.name not in ("fold", "open"):
                        self.say(ERROR, f"{s.name} narrows a slice: it comes before the rows are expanded", s.at,
                                 "data")
                if s.name == "where" and t == "slice":
                    self._alias(s)
                continue
            if s.name in ("where", "show", "sort", "first"):
                if s.name == "where" and t == "slice":
                    self._alias(s)
                continue
            if s.name == "as":
                if s.args.get("fork"):
                    for m in s.args["fork"]:
                        self.steps(m["steps"], t)
                    return "fork"
                return "answer"
            if s.name in EXPAND:
                if s.name == "with":
                    self.say(WARNING, "with widens: the related items (at most 200) are added beside the rows, each "
                             "with its via (6.2)", s.at, "widening")
                if s.name == "loops" and t == "slice":
                    self.say(INFO, "loops (a listing) is feedback now (D2); before a drawing, loops through X", s.at,
                             "alias")
                follows, makes = expands.get(s.name, (None, s.name))
                prev = None if t == "slice" else t[5:]
                if follows is not None and prev not in follows and not (prev == "parts"):
                    self.say(ERROR, f"{s.name} follows "
                             f"{' or '.join(sorted('a slice' if x is None else x for x in follows))}, not "
                             f"{'a slice' if prev is None else 'rows of ' + prev}", s.at, "follows")
                t = f"rows:{makes}"
        return t

    def _alias(self, s: Step) -> None:
        c = s.args.get("where")
        if c is not None and c.op == "cmp" and c.prop == "kind" and c.value[0] == "=" and c.value[1].kind == "word":
            k = c.value[1].text
            noun = next((n for n, kk in NOUN_KIND.items() if kk == k), None)
            if noun:
                self.say(INFO, f"where kind = {k} is written {noun} (D13: the old form stays an alias)", s.at, "alias")


# a panel's kind from its model query's ``as`` (docs/proposals/model-algebra.md 13.1, D16): a kind named after ``as``
# (as stat, as spans ...), else the shape's first component in the Bible's matrix (DESIGN-BIBLE 2.15, lib/forms.ts); a
# materialization's schema is drawn as a datasheet of its fields (C19, 2026-12-16), a Table only when a panel names it
FIRST_KIND = {"table": "table", "series": "time-chart", "log": "log", "document": "document", "dynamics": "diagram",
              "control": "diagram", "process": "diagram", "graph": "graph", "points": "xy",
              "distribution": "distribution", "response": "frequency", "pivot": "table", "schema": "datasheet"}


def panel_kind(text: str) -> str | None:
    """The kind of panel a model query draws by its last ``as`` (13.1): None when it cannot be read, ends in no ``as``,
    or in a fork. A parse, never an ask."""
    try:
        q = parse(text)
    except QueryError:
        return None
    last = q.steps[-1] if q.steps else None
    if last is None or last.name != "as" or last.args.get("fork"):
        return None
    return last.args.get("panel") or FIRST_KIND.get(last.args.get("shape"))


def problem(model, text: str) -> dict | None:
    """The first error in ``text`` and where it is, as the editor underlines it (complete.py ``problem``)."""
    got = analyse(model, text)
    d = got.first_error()
    return None if d is None else {"reason": d.reason, "at": list(d.at)}


def diagnostics(model, text: str, panel: bool = False) -> list[dict]:
    """Every finding, each with its severity: for the editor and the API."""
    return [d.as_dict() for d in analyse(model, text, panel).diagnostics]


__all__ = ["Analysis", "Diagnostic", "analyse", "analyse_parsed", "problem", "diagnostics", "panel_kind", "walk"]
