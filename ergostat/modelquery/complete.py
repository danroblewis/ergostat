"""What the model query's editor completes and checks as it is typed (docs/bible/proposals/model-query.md 5.8): the
model's words, from its graph (graph.py), as SQL's editor is given its views and their columns (query/fields.py).

- ``vocabulary(model)``: the systems a query starts from; the steps, grouped as the grammar groups them (select,
  expand, shape, as); the model's parts by kind, each with a few words beside it; what ``where`` tests and the values
  each property takes; the edge kinds ``along`` and ``drop edges`` take; and the data shapes ``as`` names.
- ``problem(model, text)``: why the text cannot be read, or names what the model does not have, with where it is
  (``at``: the first character and the one after the last), the reason the editor underlines; None when it can.
  Variables are not looked up (their values come with each request); a property a kind does not hold is said by the
  answer itself (``error_span`` from /api/query), as it depends on the parts the steps leave.
- ``follows(model, text, values)``: what may follow the text so far (GET /api/query/follows), so the editor offers
  only the steps and shapes that take the rows it gives: known from the steps alone (the kind of rows), or, where
  validity depends on the answer (``as document``: one row), from a count of the parts on the graph; otherwise the
  shape is offered with what it needs, and the step that narrows to it.

None reads the record or a store: the graph is built once a model load, so typing costs the same on a long run."""

from __future__ import annotations

from .graph import EDGE_KINDS, NODE_KINDS, graph_of
from .parse import (EXPAND, MEASURES, PANELS, SAID, SELECT, SHAPE_STEPS, SHAPES, TAIL, TAIL_ABOUT, TESTS, QueryError,
                    parse)
from .select import GOAL_STATES, PROPS

MOST_PARTS = 400               # a kind's parts offered, at most (a model of thousands still completes the first)
RUNGS = ("person", "ai", "narrow-ai", "decision", "program", "rule")
NAMED = {"goal": "goal", "materialization": "materialization", "budget": "budget", "loop": None, "item": None, "about": None,
         "scope": None}


def _detail(n) -> str:
    """The words beside a part in the completion list: what it is, in a few words."""
    p = n.props
    said = {"stock": p.get("unit"), "auxiliary": p.get("unit"), "parameter": p.get("unit"),
            "flow": "disturbance" if p.get("disturbance") else None, "block": p.get("rung"), "goal": p.get("hold"),
            "sensor": p.get("measures") and f"measures {p['measures']}", "valve": p.get("flow") and f"moves {p['flow']}",
            "controller": p.get("holds") and f"holds {p['holds']}"}.get(n.kind)
    return " · ".join(x for x in (n.kind, n.system, said) if x)


def systems_of(model) -> list[str]:
    spec = getattr(model, "spec", None)
    return sorted(set(getattr(spec, "systems", None) or ()) | set(model.system_names()))


def vocabulary(model) -> dict:
    g = graph_of(model)
    parts: dict[str, list[dict]] = {k: [] for k in NODE_KINDS}
    for n in sorted(g.nodes.values(), key=lambda x: x.name):
        if len(parts[n.kind]) < MOST_PARTS:
            parts[n.kind].append({"name": n.name, "detail": _detail(n)})
    systems = systems_of(model)
    values = {"kind": list(NODE_KINDS), "rung": list(RUNGS), "state": list(GOAL_STATES), "internal": [],
              "inferred": [], "in": systems, "scope": systems, "system": systems, "name": [], "id": []}
    return {"systems": systems, "steps": {"select": [*SELECT, *TESTS], "expand": list(EXPAND),
                                          "shape": [*SHAPE_STEPS, *MEASURES, *SAID],
                                          "as": ["as"]},
            "shapes": list(SHAPES), "panels": dict(PANELS), "edges": list(EDGE_KINDS), "kinds": list(NODE_KINDS),
            "props": {p: values.get(p, []) for p in PROPS}, "parts": {k: v for k, v in parts.items() if v}}


def problem(model, text: str) -> dict | None:
    """``{"reason", "at"}``: the first thing wrong with the text, where it is; None when the model has all it names.
    The one analyser's (analyse.py): what cannot be read, a name the model does not have, a query the algebra's
    structure refuses (a group's member that is not a slice, a time step after a conversion ...)."""
    from .analyse import STRUCTURAL, analyse
    got = analyse(model, text)
    d = next((x for x in got.errors if x.code in ("parse", "name", *STRUCTURAL)), None)
    return None if d is None else {"reason": d.reason, "at": list(d.at)}


# ---- what may follow the text so far (the owner's 2026-11-30: "would not suggest things that are invalid")
# Each expand step: the rows it follows (None: the parts, before any rows) and the kind of rows it makes, as
# answer._expand reads them.
_PARTS = frozenset({None})
_ITEMS = frozenset({"items"})
EXPANDS: dict[str, tuple[frozenset, str]] = {
    **{s: (_PARTS, s) for s in ("states", "moves", "items", "kinds", "counted", "funnel", "parts", "decisions",
                                "crossings", "alarms", "proposals", "costs", "loops", "runs", "episodes", "made", "compared", "definition", "attention",
                                "inbox", "queue", "turns", "scopes",
                                "assist", "questions", "happened", "forecast", "progress", "assumptions")},   # (assist, questions: an Inbox entry's, item $item)
    "fields": (frozenset({None, "items"}), "fields"), "steps": (frozenset({None, "items"}), "steps"),
    "sessions": (frozenset({None, "items"}), "sessions"),
    "events": (frozenset({None, "items", "sessions", "runs", "episodes", "made"}), "events"),
    "follow": (_ITEMS, "items"), "with": (_ITEMS, "items"), "field": (_ITEMS, "field"), "stays": (_ITEMS, "stays"),
    **{s: (_ITEMS, s) for s in ("refused", "spans", "relations", "compare", "placed", "numbers", "buckets", "next",
                                "causes", "caused", "neighbours", "blocking")},
    "writers": (frozenset({None, "items"}), "writers"), "lineage": (frozenset({None, "items"}), "lineage"),
    "readers": (frozenset({None, "items"}), "readers"),
    "associations": (frozenset({None, "items"}), "associations"),
    "feedback": (_PARTS, "loops"),                          # (the listing's word now: loops, D2)
    "overlap": (_PARTS, "overlap"),                         # (a group's coupling: section 10)
    "moved": (frozenset({None, "items"}), "moved"),         # (each move as a row: 21.5)
    "changes": (frozenset({None, "items"}), "changes"),     # (one item explored: docs/stories/20)
    "through": (frozenset({None, "items"}), "through"),
}
# Each expand step that takes parts: the kinds of part it reads among them, as answer._expand reads them (its "no goal
# among these parts", "follows blocks" ...); a step not named reads any part. ``materialization`` is a materialization or a part
# one counts (answer._covered_materializations); ``item`` is one item (``item ID``). Read by the candidate generator
# (layout/candidates_gen.py), so a step added here is offered wherever its parts are, with no change there.
READS: dict[str, tuple[str, ...]] = {
    **{s: ("materialization",) for s in ("states", "fields", "moves", "kinds", "counted", "moved", "writers",
                                    "readers", "associations", "lineage")},
    "items": ("materialization", "item"),                     # (item I | items: the item's own row, in its materialization)
    **{s: ("goal",) for s in ("steps", "funnel", "parts", "decisions", "crossings", "alarms", "proposals")},
    **{s: ("block",) for s in ("runs", "made", "compared", "turns", "queue")},
    "sessions": ("block", "item"), "episodes": ("block", "daemon"), "definition": ("materialization", "block", "goal"),
    "assumptions": ("materialization", "block"), "changes": ("item",), "through": ("item",), "assist": ("item",),
    "questions": ("item",),
}
# the expand steps that follow ONE item's row (item I | items | STEP), as their errors say; and those that need words
# after them (follow FIELD, field PATH, with REL), which no part's structure gives
ONE_ITEM = ("refused", "spans", "relations", "compare", "placed", "numbers", "buckets", "next", "causes",
            "caused", "neighbours", "blocking")
NEEDS_WORDS = ("follow", "field", "with")
WORDS_ALL = {"with": "relations"}       # (with relations: every relation of it, either way: the words that need none)
ONE_MATERIALIZATION = ("fields", "moves", "kinds")   # (of parts: "follows one materialization; these parts hold N")
GROUP_ONLY = ("overlap",)                                  # (follows a group of two or more slices: (A ⏎ B) | overlap)
# each data shape: the rows it draws (None: the parts; ANY: whatever rows), as answer.py's handlers take them
ANY = "*"
SHAPE_FOLLOWS: dict[str, frozenset] = {
    # (`loops` before a drawing widens the parts to every loop through them: docs/QUERYING.md, *Narrowing and widening*)
    "dynamics": frozenset({None, "loops"}), "control": frozenset({None, "loops"}), "process": frozenset({None, "loops"}),
    "response": _PARTS,
    "graph": frozenset({None, "moves", "neighbours", "associations", "through", "writers", "lineage"}), "schema": frozenset({None, "fields"}), "log": frozenset({"events"}),
    "series": frozenset({None, "states", "events", "numbers", "buckets", "costs", "aggregate"}), "distribution": frozenset({ANY}),
    "table": frozenset({None, ANY}), "pivot": frozenset({None, ANY}), "points": frozenset({None, ANY}),
    "document": frozenset({None, ANY}),
}
ONE_ROW = ("definition", "fields")      # rows that are one row (or a definition) whatever the model holds


def _takes(follows_: frozenset, rows: str | None) -> bool:
    return rows in follows_ or (rows is not None and ANY in follows_)


def narrow(rows: str | None) -> str:
    """The step that narrows these rows to one, as a fix says it: parts by their name, rows by their id."""
    return "| where name = '…'" if rows in (None, "parts") else "| where id = '…'"


class _Unread(Exception):
    """A count that needs more than the model's graph (the snapshot, a store): not counted here."""


class _GraphOnly:
    """An asker holding the model and nothing else: whatever a step would ask of a store or the snapshot stops it."""

    def __init__(self, model):
        self.model = model
        self.spec = getattr(model, "spec", None)

    def __getattr__(self, name):
        raise _Unread(name)


def _count_parts(model, q, values: dict, own: list | None = None) -> int | None:
    """How many parts the selecting steps (and the ``where`` steps on parts) leave, on the model's graph alone: never a
    store, the snapshot or the record. None when a step would need one (``item``, ``materialization``, a ``where`` on a
    reading or a goal's state), or a variable has no value here."""
    from .answer import State, _goal_itself, _select, _unfiltered_steps, _where
    from .select import Binding
    try:
        g = graph_of(model)
        a = _GraphOnly(model)
        b = Binding(values)
        from .answer import begin
        st = State(a, g, b, begin(q, g, a, b))
        n = None
        for s in _unfiltered_steps(list(q.steps), b):
            if s.name in SELECT and n is None:
                _select(st, s)
            elif s.name == "where" and n is None:
                _where(st, s)
            elif s.name == "first":
                n = s.args["n"] if n is None else min(n, s.args["n"])
            elif s.name not in ("show", "sort"):
                return None
        if own is not None and n is None and _goal_itself(st) is not None:     # (goal NAME | as document: the goal's row)
            own.append(_goal_itself(st))
        return len(st.sel.parts) if n is None else min(n, len(st.sel.parts))
    except (_Unread, QueryError, KeyError, AttributeError, TypeError):
        return None


def follows(model, text: str, values: dict | None = None) -> dict | None:
    """What may follow ``text`` (the query up to a ``|`` still to be written), for the editor to offer only what is
    valid there: the rows it gives (``rows``: None for the model's parts, else their kind), the steps that take them,
    the data shapes ``as`` may name for them (each ``ok``: True; False, said in its ``hint`` with the fix; None when only
    the answer can say, its hint what it needs), how many rows there are when the model alone says (``count``: parts
    counted on the graph; one item's row), and the step that narrows them to one (``narrow``). None when the text
    cannot be read or ends in ``as``. Takes the model only: it never reads the record, a store or the snapshot."""
    try:
        q = parse(text)
    except QueryError:
        return None
    rows: str | None = None
    one = item = False
    for s in q.steps:
        if s.name == "as":
            return None
        if s.name in SELECT or s.name in ("loops through", "in", "group", "unexplained", "shared", "during", "since",
                                          "between", "as of") or (s.name in ("nouns", "quals") and rows is None):
            if rows is not None:
                return None
            item = item or s.name == "item"
        elif s.name in ("nouns", "quals"):
            pass
        elif s.name in TESTS:                       # (has, lacks: a slice whole or nothing, 21.4)
            if rows is not None:
                return None
        elif s.name == "aggregate":                 # (21.2: rows of the groups and measures)
            one = not s.args["by"]
            rows = "aggregate"
        elif s.name == "say":                       # (21.3: one row from a slice)
            one = rows is None
            rows = "said"
        elif s.name in EXPANDS:
            after, makes = EXPANDS[s.name]
            if rows not in after:
                return None
            one = makes in ONE_ROW or (s.name == "items" and item and rows is None)
            rows = makes
        elif s.name in ("sort", "first"):
            # (on a slice they order and cut its parts: still a slice, the drawings still offered; 5.4 item 2)
            one = one or (s.name == "first" and s.args["n"] <= 1)
        elif s.name == "where" and rows is not None:
            c = s.args["where"]
            one = one or (c.op == "cmp" and c.prop == "id" and c.value[0] == "=")
    count = 1 if one and rows != "definition" else None
    own: list[str] = []
    if count is None and rows in (None, "parts"):
        count = _count_parts(model, q, values or {}, own if rows is None else None)
    steps = [*(SELECT if rows is None else ()), *(TESTS if rows is None else ()),
             *(x for x in EXPAND if rows in EXPANDS[x][0]), *SHAPE_STEPS, *MEASURES, *SAID, "as"]
    shapes = []
    for sh in SHAPES:
        if not _takes(SHAPE_FOLLOWS[sh], rows):
            continue
        ok, hint = True, ""
        if sh == "document" and own:
            hint = f"the goal's own row ({own[0]}; its loop is drawn as control)"
        elif sh == "document" and rows not in ONE_ROW:
            if count is None:
                ok, hint = None, f"one row: narrow it first ({narrow(rows)})"
            elif count > 1:
                ok, hint = False, f"one row; these are {count}: narrow them first ({narrow(rows)})"
        shapes.append({"name": sh, "ok": ok, **({"hint": hint} if hint else {})})
    # a kind of panel's name, where it draws one shape plainly (as stat: a table, Stat tiles chosen): as its shape is
    ok_ = {x["name"]: x for x in shapes}
    shapes += [{"name": pn, "ok": ok_[sh]["ok"], "panel": True,
                "hint": ok_[sh].get("hint") or f"as {sh}, drawn by this kind of panel"}
               for pn, sh in PANELS.items() if sh in ok_]
    return {"rows": rows, "steps": steps, "shapes": shapes, "count": count, "narrow": narrow(rows)}


# ---- type-directed completion at the cursor (the owner, 2026-12-03: "based on the current query (whatever valid
# part there is), without even evaluating the full query, ... predict what possible options there are for the next
# symbol, restricted to only those that would be valid")
# An error-recovering read of the text before the cursor: the step being written (the words after the last |, ( or ;)
# and the type held there (20.2: a slice, rows of a kind, a log), typed from the steps before it by the one analyser.
# What is offered is what may come next there. Names after a singular are those of the slice the steps before have
# left, worked out on the model's graph alone (its structure: no event, reading or store is read).
TYPED = __import__("re").compile(r"[$A-Za-z0-9_.\-/:@*?\[\]]*\Z")
UNWIRED = (("unwired", "wired to nothing in the model"), ("wired", "wired to another part"))   # (select.wired)
NOUN_WORDS: dict[str, tuple[tuple[str, str], ...]] = {
    "goal": (*((s, "a goal's state") for s in GOAL_STATES), ("internal", "ergostat's own"), ("inferred", "inferred from data"),
             ("alarm", "with an alarm raised"), *UNWIRED),
    "block": (*((r, "a rung") for r in RUNGS), ("failing", "its last run failed"), ("ran", "ran in the window"),
              ("daemon", "served by a daemon"), ("internal", "ergostat's own"), *UNWIRED),
    "system": (("quiet", "nothing measured in it"), ("internal", "ergostat's own")),
}
PART_WORDS = (("internal", "ergostat's own"), ("inferred", "inferred from data"), ("drawn", "drawn in its diagram"),
              *UNWIRED)
# The yes-or-no words whose parts are worth a list of their own, one row each, and the columns it shows (those the
# parts' kinds hold; ``id`` first, a link to the part's page, where its log and chat are): ``BASE | where WORD | show
# ... | as table``. Read by the candidate generator (layout/candidates_gen.py), so a word added here is offered on every
# page whose slice holds such parts. ``unwired``: the parts a drawing of one alone would say nothing about but that they
# are there unwired (NOTES.md, *A lonely block is not structure*): all of them in one list instead.
LISTED: dict[str, tuple[str, ...]] = {"unwired": ("name", "kind", "rung", "state", "last run")}
DURATIONS = (("5m", "five minutes"), ("1h", "an hour"), ("6h", "six hours"), ("1d", "a day"), ("1w", "a week"))


def _opt(label: str, detail: str = "", section: str = "", type_: str = "keyword") -> dict:
    return {"label": label, "detail": detail, **({"section": section} if section else {}), "type": type_}


def _held(model, head: str) -> str | None:
    """The type the text so far holds (20.2): slice, rows:KIND, answer, fork; None when it cannot be read."""
    from .analyse import analyse
    got = analyse(None, head)
    return got.type if got.query is not None else None


def slice_parts(model, text: str, values: dict) -> set | None:
    """The parts a slice's text leaves, on the model's graph alone (its selecting, narrowing and noun steps); None
    when a step needs more than the graph (a materialization's submodel, a reading) or the text is not a slice."""
    from .answer import State, _select, _unfiltered_steps, _where
    from .select import Binding
    try:
        q = parse(text)
        g = graph_of(model)
        a = _GraphOnly(model)
        b = Binding(values)
        from .answer import begin
        st = State(a, g, b, begin(q, g, a, b))
        from .answer import _nouns
        for s in _unfiltered_steps(list(q.steps), b):
            if s.name in SELECT:
                _select(st, s)
            elif s.name == "where":
                _where(st, s)
            elif s.name in ("nouns", "quals"):
                _nouns(st, s)
            elif s.name not in ("show", "sort", "first", "during", "since", "between", "as of"):
                return None
        return set(st.sel.parts)
    except (_Unread, QueryError, KeyError, AttributeError, TypeError, ImportError):
        return None


def _steps_for(held: str | None, model) -> list[dict]:
    """The steps that take what is held (20.2), each with a few words."""
    from .parse import DATA, NOUN_KIND, SINGULAR, TIME
    out: list[dict] = []
    rows = None if held in (None, "slice") else held[5:] if held.startswith("rows:") else "-"
    if rows == "-":
        return []
    if rows is None:
        out += [_opt(n, f"the {k} parts", "parts") for n, k in NOUN_KIND.items()]
        out += [_opt(s, f"one {s} and its submodel", "parts") for s in SINGULAR]
        out += [_opt(s, "select parts", "select") for s in ("keep", "around", "connecting", "path", "about", "drop",
                                                           "fold", "open")]
        out += [_opt("focus on", "what matters around (a sub-query): its loops, what feeds it, its goals", "select")]
        out += [_opt("loops through", "every loop through these parts", "select"), _opt("in", "in (a sub-query)",
                                                                                         "select")]
        out += [_opt(s, "the slice's window", "time") for s in TIME] + [_opt("as of", "read as it was then", "time")]
        out += [_opt(s, "narrow the data", "data") for s in DATA]
    if rows == "events":
        conv = []
    else:
        conv = [x for x in EXPAND if x != "loops" and rows in EXPANDS.get(x, (frozenset({None}),))[0]]
    out += [_opt(x, f"rows of {EXPANDS.get(x, (None, x))[1]}", "expand") for x in conv]
    out += [_opt(x, "shape", "shape") for x in SHAPE_STEPS]
    out += [_opt("against", "this against itself at another time (against 1d ago)", "compare"),
            _opt("as", "the answer's rendering", "as")]
    return out


def _renderings(model, head: str, values: dict, held: str | None) -> list[dict]:
    got = follows(model, head, values) if model is not None else None
    out = []
    if got is not None:
        for s in got["shapes"]:
            if s["ok"] is False:
                continue
            out.append(_opt(s["name"], s.get("hint") or ("a kind of panel" if s.get("panel") else "a data shape"),
                            "kind" if s.get("panel") else "shape"))
    else:
        out = [_opt(s, "a data shape", "shape") for s in SHAPES] + [_opt(p, f"a kind of panel: as {s}", "kind")
                                                                     for p, s in PANELS.items()]
    if held in (None, "slice"):
        out.append(_opt("of", "as of a moment: read as it was then", "time"))
    return out


def _tail(kind: str, said: list[str]) -> list[dict]:
    """The words after ``as KIND`` (parse.py TAIL: ``as KIND {WORD value}``): a word's values after it, else the words
    not yet said."""
    words = TAIL[kind]
    seen: list[str] = []
    want = None                                   # (the word whose value comes next)
    for w in said:
        if want == "nodes":
            want = "nodes as" if w == "as" else None
        elif want == "nodes as":
            want = None
        elif want is not None:
            want = None
        elif w in words and w not in seen:
            seen.append(w)
            want = w
    if want == "nodes":
        return [_opt("as", "how each node is drawn", "words")]
    if want == "nodes as":
        return [_opt("schema", "each node its kind's fields", "words"),
                _opt("datasheet", "each node its kind's datasheet", "words")]
    if want is not None:
        v = words[want]
        return [_opt(x, TAIL_ABOUT[want], "words") for x in (("4", "6", "8", "12") if v == "N" else v)]
    return [_opt(w, TAIL_ABOUT.get(w, ""), "words") for w in words if w not in seen]


def _columns(model, head: str, held: str | None) -> list[dict]:
    """The columns the rows held really have (rows.py's own lists; a materialization's items its declared fields too), or
    a slice's properties."""
    from .rows import NO_ROWS
    from .select import PROPS
    if held in (None, "slice"):
        return [_opt(p, "a property of the parts", type_="property") for p in PROPS]
    if not held.startswith("rows:"):
        return []
    kind = held[5:]
    cols = list(NO_ROWS.get(kind, ()))
    if kind == "items":
        spec = getattr(model, "spec", None)
        import re as _re
        m = _re.search(r"\bmaterialization\s+([A-Za-z0-9_.\-]+)", head)
        names = [m.group(1)] if m else []
        from .rows import ITEM_MORE, item_fields
        for k in names:
            try:
                fields = item_fields(spec, k)[0] if spec is not None and k in (spec.items or {}) else {}
            except (KeyError, AttributeError):
                fields = {}
            for f in [*fields, *ITEM_MORE]:
                if f not in cols:
                    cols.append(f)
    return [_opt(c, f"a column of {kind}", type_="property") for c in cols]


def _names(model, kind: str, parts: set | None) -> list[dict]:
    g = graph_of(model)
    out = []
    for n in sorted(g.nodes.values(), key=lambda x: x.name):
        if n.kind == kind and (parts is None or n.id in parts):
            out.append(_opt(n.name, _detail(n), type_="variable"))
        if len(out) >= MOST_PARTS:
            break
    return out


def _enclosing(toks: list, i: int) -> int:
    """The ( that holds token i's position, by bracket depth, or -1."""
    depth = 0
    for j in range(i, -1, -1):
        t = toks[j]
        if t.kind == "sym" and t.text == ")":
            depth += 1
        elif t.kind == "sym" and t.text == "(":
            if depth == 0:
                return j
            depth -= 1
    return -1


def suggest(model, before: str, values: dict | None = None) -> dict:
    """What may be written at the cursor, ``before`` the text before it: ``{"from", "options", "held"}``, each option
    ``{label, detail, section, type}``, ``from`` where the word being typed begins. Reads the model's graph only."""
    from .parse import NOUN_KIND, SINGULAR, tokens
    values = values or {}
    typed = TYPED.search(before).group(0)
    at = len(before) - len(typed)
    head = before[:at]
    try:
        toks = [t for t in tokens(head) if t.kind != "end"]
    except QueryError:
        return {"from": at, "options": [], "held": None}
    variables = [_opt(f"${k}", "a word of the page", type_="variable") for k in sorted(values)]
    starts = [*(_opt(s, "a system") for s in (systems_of(model) if model is not None else ())),
              _opt("all", "your systems, all the data"), _opt("ergostat", "ergostat's own bookkeeping"), *variables]
    i = max((j for j, t in enumerate(toks) if t.kind == "sym" and t.text in ("|", "(", ";")), default=-1)
    if i < 0:
        return {"from": at, "options": starts, "held": None}
    sep = toks[i]
    seg = toks[i + 1:]
    held: str | None = "slice"
    member = False
    if sep.text in ("(", ";"):
        o = i if sep.text == "(" else _enclosing(toks, i - 1)
        before_o = toks[o - 1] if o > 0 else None
        if before_o is None or before_o.kind == "word" and before_o.text in ("in", "drop", "through", "against"):
            if not seg:
                return {"from": at, "options": starts, "held": None}
        elif before_o.kind == "word" and before_o.text == "as":
            if not seg:
                return {"from": at, "options": _renderings(model, head[:before_o.at].rstrip().rstrip("|"), values,
                                                           "slice") + _steps_for("slice", model), "held": "slice"}
        elif before_o.kind == "sym" and before_o.text == "|":
            member = True
            if not seg:
                return {"from": at, "options": [x for x in _steps_for("slice", model) if x["label"] not in
                                                ("as", "against", "during", "since", "between", "as of")],
                        "held": "slice"}
        else:                                         # (a condition's bracket)
            return {"from": at, "options": _columns(model, head, "slice"), "held": "slice"}
    else:
        depth_open = _enclosing(toks, i - 1)
        if depth_open < 0:
            held = _held(model, head[:sep.at])
        member = depth_open >= 0
        if not seg:
            got = _steps_for(held, model)
            return {"from": at, "options": got, "held": held}
    first = seg[0].text if seg[0].kind == "word" else ""
    last = seg[-1]
    pipe_text = head[:sep.at] if sep.text == "|" else ""
    if first in NOUN_KIND:
        kind = NOUN_KIND[first]
        if last.kind == "word" and last.text == "in":
            return {"from": at, "options": [_opt(s, "a system") for s in systems_of(model)] + variables, "held": held}
        if last.kind == "sym" and last.text == "," and len(seg) >= 2 and seg[-2].text in NOUN_KIND:
            return {"from": at, "options": [_opt(n, f"the {k} parts", "parts") for n, k in NOUN_KIND.items()],
                    "held": held}
        words = NOUN_WORDS.get(kind, PART_WORDS)
        return {"from": at, "options": [_opt(w, d, "words") for w, d in words] + [_opt("in", "in a system", "words"),
                                                                                  _opt("not", "not the word after")],
                "held": held}
    if first in SINGULAR and (len(seg) == 1 or last.kind == "sym" and last.text == ","):
        if first == "item":
            return {"from": at, "options": variables, "held": held}
        parts = slice_parts(model, pipe_text, values) if pipe_text and not member else None
        if first == "system":
            names = [x for x in _names(model, "system", parts)] or [_opt(s, "a system") for s in systems_of(model)]
        elif first == "scope":
            from . import graph as G_
            from .scopes import scopes_of
            g_ = G_.graph_of(model)
            sg = scopes_of(g_, model, set(parts) if parts is not None else set(g_.nodes))
            names = [_opt(x.id, f"{x.view}: {len(x.elements)} parts", "parts") for x in sg.scopes]
        else:
            names = _names(model, "block" if first == "block" else "goal" if first == "loop" else first, parts)
        return {"from": at, "options": names + variables + ([_opt("in", "in (a sub-query)")] if len(seg) == 1 else []),
                "held": held}
    if first == "as" and len(seg) == 1:
        return {"from": at, "options": _renderings(model, pipe_text, values, held), "held": held}
    if first == "as" and len(seg) >= 2 and seg[1].kind == "word" and seg[1].text in TAIL:
        return {"from": at, "options": _tail(seg[1].text, [t.text for t in seg[2:]]), "held": held}
    if first == "as" and len(seg) == 2 and seg[1].text == "of" or first in ("since", "between") and len(seg) == 1:
        from datetime import date
        return {"from": at, "options": ([_opt("start", "the record's first event")] if first == "since" else [])
                + [_opt(date.today().isoformat(), "a date"), _opt("$window", "the page's window", type_="variable")],
                "held": held}
    if first in ("during", "against") and len(seg) == 1:
        return {"from": at, "options": [_opt(d, w) for d, w in DURATIONS]
                + ([_opt("$window", "the page's window", type_="variable")] if first == "during" else []), "held": held}
    if first == "against" and len(seg) == 2:
        return {"from": at, "options": [_opt("ago", "that long before the window")], "held": held}
    if first == "loops" and len(seg) == 1 and held in (None, "slice"):
        return {"from": at, "options": [_opt("through", "every loop through these parts")], "held": held}
    if first in ("show", "sort") and (len(seg) == 1 or last.kind == "sym" and last.text in (",", "-")):
        return {"from": at, "options": _columns(model, pipe_text, held), "held": held}
    if first in ("where", "drop") and len(seg) >= 1:
        if first == "drop" and len(seg) == 1:
            return {"from": at, "options": [_opt("where", "remove the parts that match"), _opt("edges", "edge kinds"),
                                            *(_opt(n, f"the {k} parts", "parts") for n, k in NOUN_KIND.items()),
                                            *(_opt(w, d, "words") for w, d in PART_WORDS)], "held": held}
        if last.kind == "word" and last.text in ("where", "and", "or", "not") or last.kind == "sym" and last.text == "(":
            return {"from": at, "options": _columns(model, pipe_text, held), "held": held}
        if last.kind == "sym" and last.text in ("=", "!=", "~") and len(seg) >= 2:
            prop = seg[-2].text
            v = vocabulary(model)["props"].get(prop, []) if model is not None else []
            if prop in ("name", "id") and held in (None, "slice"):
                parts = slice_parts(model, pipe_text, values) if pipe_text else None
                g = graph_of(model)
                v = [g.nodes[x].name if prop == "name" else x for x in sorted(parts or g.nodes)][:MOST_PARTS]
            return {"from": at, "options": [_opt(x, prop) for x in v] + variables, "held": held}
        return {"from": at, "options": [_opt("and"), _opt("or")], "held": held}
    if first in ("fold", "open") and (len(seg) == 1 or last.kind == "sym" and last.text == ","):
        return {"from": at, "options": ([_opt("all", "every system")] if len(seg) == 1 else [])
                + [_opt(s, "a system") for s in systems_of(model)], "held": held}
    if last.kind == "word" and last.text in ("along", "edges") or (last.kind == "sym" and last.text == "," and any(
            t.text in ("along", "edges") for t in seg)):
        return {"from": at, "options": [_opt(e, "an edge kind") for e in EDGE_KINDS], "held": held}
    if first == "focus" and len(seg) == 1:
        return {"from": at, "options": [_opt("on", "focus on (a sub-query), or on parts")], "held": held}
    if first in ("keep", "around", "connecting", "path", "focus") and (
            len(seg) == 1 or last.kind == "sym" and last.text == "," or last.kind == "word" and last.text in ("to", "on")):
        parts = slice_parts(model, pipe_text, values) if pipe_text and not member else None
        g = graph_of(model)
        return {"from": at, "options": [_opt(x, _detail(g.nodes[x]), type_="variable") for x in
                                        sorted(parts if parts is not None else g.nodes)
                                        if x in g.nodes and g.nodes[x].kind != "system"][:MOST_PARTS] + variables,
                "held": held}
    return {"from": at, "options": [], "held": held}
