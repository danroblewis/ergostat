"""A model query answered (docs/bible/proposals/model-query.md, revision 4): its parts selected on the model's graph,
expanded to rows, shaped, and answered in one of the Design Bible's data shapes by that shape's handler. A query reads:
select parts, expand to rows, shape, ``as`` a shape. ``as`` is optional where one shape fits (parts draw as dynamics;
a log's rows as a log; a definition as a document; other rows as a table).

The drawings (``as dynamics``, ``as control``, ``as process``) are drawn by the code that draws GET /api/graph
(web/server.py ``drawn``: graph.control, dynamics, fold, blockdiagram.diagram, process), fed the parts selected, so
a query that names what an address named draws what it drew."""

from __future__ import annotations

import json
import re
import time
from types import SimpleNamespace

from ..query.spread import box as spread_box
from . import rows as R
from .ask import Asker, label, selector, text
from .graph import EDGE_KINDS, NODE_KINDS, ModelGraph, graph_of
from . import aggregate as AG
from . import algebra as A
from .parse import EXPAND, NOUN_KIND, ORDERED, SELECT, TIME, Group, Query, QueryError, Step, parse
from .select import (ALL, Binding, Selection, around, connecting, feedback_loop, goal_loop, loops_through, number_of, part_of, path,
                     prop_of, start_parts, stubs, stuck_of, test, unbound, unfiltered)

ANSWERED = ("series", "table", "pivot", "distribution", "graph", "dynamics", "control", "process", "schema", "log",
            "document", "points", "response")
SESSION_EVENTS = 1000              # a session's events read at most (its newest), for its transcript
VIEWS = {"dynamics": "dynamics", "control": "blocks", "process": "process"}
FLAT = ("stock", "auxiliary", "flow", "sensor", "controller", "valve")
SPEC_PARTS = ("stock", "auxiliary", "flow", "block")


class State:
    """A query being answered: what it selected, the rows it made, and what is asked of the sources."""

    def __init__(self, a: Asker, g: ModelGraph, b: Binding, sel: Selection):
        self.a, self.g, self.b, self.sel = a, g, b, sel
        self.rows: R.Rows | None = None
        self.shown: list[str] | None = None
        self.shown_at: dict = {}
        self.sub: dict | None = None
        self.order: list[str] | None = None
        self.named: list[str] = []          # the parts a step named, in the order it named them (as points: X first)
        self.numbers = False                 # a show named ``its numbers``: as points pairs the first two of them
        self.followed: str | None = None     # the materialization a ``follow`` came from: its content's other ends
        self.text: str = ""                  # the query's text (a group's members are labelled by theirs: via)


def _start(q: Query, g: ModelGraph, a: Asker, b: Binding) -> str | None:
    if q.start.kind == "var" and b.values.get(q.start.text) is None:      # (a word the page has not: never all)
        raise unbound(q.start.text, q.start.at)
    # ($system "": the top level's, all of it)
    t = ("" if b.values[q.start.text] == "" else b.text(q.start)) if q.start.kind == "var" else q.start.text
    if t in ("", "all"):
        return None
    known = set(getattr(a.spec, "systems", None) or ()) | set(a.model.system_names())
    if t not in known:
        raise QueryError(f"{t} is not a system of the model (its systems: {', '.join(sorted(known)) or 'none'}; or all)",
                         q.start.at)
    return t


def own_start(q: Query, a: Asker, b: Binding) -> bool:
    """The query starts at ``ergostat``: ergostat's own bookkeeping, a system of its own (select.OWN), unless the user
    named a system of theirs so."""
    from .select import OWN
    if q.start.kind != "word" or q.start.text != OWN:
        return False
    return OWN not in (set(getattr(a.spec, "systems", None) or ()) | set(a.model.system_names()) - {OWN})


def begin(q: Query, g: ModelGraph, a: Asker, b: Binding) -> Selection:
    """What a query's start selects, as a selection: ``all``, ``$system`` and a user's system with ergostat's own left
    out (drawn so: ``internal``, as ``drop internal`` draws it); ``ergostat`` ergostat's own alone."""
    from .select import inside_own
    own = own_start(q, a, b)
    start = None if own else _start(q, g, a, b)
    top = _top(q, b, start)
    sel = Selection(start, start_parts(g, a.spec, start, top, stuck_of(a), own=own), top=top)
    if own:
        sel.own = sel.narrowed = True
    elif not inside_own(a.spec, start):
        sel.internal = True
    return sel


def _top(q: Query, b: Binding, start: str | None) -> bool:
    """The query starts at the top level (``$system`` there, ""), not at ``all``: its view, not everything."""
    return start is None and q.start.kind == "var" and b.values.get(q.start.text) == ""


def _kinds(s: Step, default) -> tuple:
    return tuple(s.args.get("along") or default)


def _materialization_parts(st: State, name: str, at) -> set[str]:
    """What ``materialization P`` keeps (7.2): P, what counts it, the blocks that take its items and the flows they move."""
    g, a = st.g, st.a
    if f"materialization.{name}" not in g.nodes:
        raise QueryError(f"{name} is not a materialization of the model", at)
    from ..web.server import _subset
    sub = _subset(a.p, a.spec, a.snap, None, name)
    touched = {x for x in sub["parts"] if x in g.nodes}
    if name not in st.sel.materializations:
        st.sel.materializations.append(name)
    return touched | {f"materialization.{name}"}


def _own_note(st: State, ids) -> None:
    """A part named that is ergostat's own, left out because the start was not (``all``, ``$system`` or a user's
    system: select.OWN), said, with how to reach it: never a silent nothing."""
    from .select import OWN, own_parts
    sel = st.sel
    if sel.own:
        return
    own = own_parts(st.g, st.a.spec)
    gone = [i for i in dict.fromkeys(ids) if i in own and i not in sel.parts]
    if gone:
        sel.notes.append(f"{', '.join(gone)} {'is' if len(gone) == 1 else 'are'} ergostat's own: start from {OWN} "
                         f"({OWN} | …), or from ({'all'}; {OWN}) for both")


def _select(st: State, s: Step) -> None:
    before = len(st.sel.parts)
    _select1(st, s)
    if s.name in ("keep", "connecting", "path", "around", "goal", "block", "materialization") and "sub" not in s.args \
            and len(st.sel.parts) < before:
        named = [st.b.text(v) for v in (s.args.get("parts") or s.args.get("names")
                                        or ([s.args["name"]] if "name" in s.args else []))]
        kind = s.name if s.name in ("goal", "block", "materialization") else None
        _own_note(st, [x if kind is None or x.startswith(f"{kind}.") else f"{kind}.{x}" for x in named])


def _select1(st: State, s: Step) -> None:
    g, sel, b, a = st.g, st.sel, st.b, st.a
    if st.rows is not None:
        raise QueryError(f"{s.name} selects parts: it comes before the rows are expanded", s.at)
    live = [k for k in EDGE_KINDS if k not in sel.dropped_edges]
    if s.name == "focus":                            # focus on (Q): what matters around Q (perspectives.py)
        from .perspectives import focus_on
        focus_on(st, s)
        return
    if s.name in ("connecting", "path", "around", "keep"):
        named = [part_of(g, b, v) for v in s.args["parts"]]
        gone = [nid for nid in named if nid not in sel.parts]
        if gone and s.name != "keep":                 # (a walk from a part the steps before left out: none, 5.4 item 3)
            sel.notes.append(f"{s.name}: {', '.join(gone)} is not among the parts the steps before left: none is left")
            sel.parts = set()
            sel.narrowed = sel.cut = True
            return
        if gone:                                     # (keep: the input ∩ the parts named; those left out, said)
            sel.notes.append(f"keep: {', '.join(gone)} is not among the parts the steps before left")
            named = [nid for nid in named if nid in sel.parts]
        if s.name == "connecting":
            got = connecting(g, named, [k for k in _kinds(s, ("flow",)) if k in live], sel.parts)
        elif s.name == "path":
            got = set(path(g, named[0], named[1], [k for k in _kinds(s, ("flow", "information")) if k in live], sel.parts))
            if not got:
                sel.notes.append(f"no path from {named[0]} to {named[1]} along {', '.join(_kinds(s, ('flow', 'information')))}")
        elif s.name == "around":
            got = around(g, named[0], s.args["within"], [k for k in _kinds(s, EDGE_KINDS) if k in live], sel.parts)
        else:
            got = set(named) & sel.parts
        st.named = list(dict.fromkeys(named))
        sel.parts = got
        sel.narrowed = sel.cut = True
    elif s.name == "goal":
        names = A.names_of(st, s, "goal")
        at = s.args["name"].at if "name" in s.args else s.at
        sel.parts &= A.goals_parts(st, names, at)
        one = names[0] if len(names) == 1 else None
        if one is not None and one.startswith("goal.") and f"goal.{one}" not in g.nodes:
            one = one[5:]
        sel.focus = f"goal.{one}" if one is not None else None
        sel.narrowed = True
    elif s.name == "block":                          # the block and the roles it fills (7.2, D14)
        names = A.names_of(st, s, "block")
        at = s.args["name"].at if "name" in s.args else s.at
        sel.parts &= set().union(*(A.block_parts(g, n, at) for n in names)) if names else set()
        sel.focus = f"block.{names[0]}" if len(names) == 1 else None
        sel.narrowed = True
    elif s.name == "system":                         # everything in S and in the systems inside it (7.2, D5)
        names = A.names_of(st, s, "system")
        at = s.args["name"].at if "name" in s.args else s.at
        sel.parts &= set().union(*(A.system_parts(st, n, at) for n in names)) if names else set()
        sel.narrowed = True
    elif s.name == "scope":                          # one part of a view, as the scope graph of the start cuts it
        sg = scope_graph(st)
        got = set()
        for v in s.args.get("names") or [s.args["name"]]:
            one = find_scope(sg, b.text(v))
            if one is None:
                known = [x.id for x in sg.scopes]
                raise QueryError(f"{b.text(v)} is not a scope of this slice (its scopes: "
                                 f"{', '.join(known[:12]) or 'none'}{', …' if len(known) > 12 else ''}; "
                                 f"see | scopes)", v.at)
            got |= one.elements
        sel.parts &= got
        sel.narrowed = sel.cut = True
    elif s.name == "loop":
        name = b.text(s.args["name"])
        got = feedback_loop(g, a.model, name)
        if got is None:
            raise QueryError(f"{name} is not a feedback loop of the model (its name, or its label: R1, B2)", s.args["name"].at)
        sel.parts &= got
        sel.narrowed = sel.cut = True
    elif s.name == "about":
        got, goals = about(a, g, b.text(s.args["name"]))
        sel.parts &= got
        sel.goals += [x for x in goals if x not in sel.goals]
        sel.narrowed = True
    elif s.name == "budget":
        names = A.names_of(st, s, "budget")
        for name in names:
            if f"budget.{name}" not in g.nodes:
                known = sorted(n.name for n in g.nodes.values() if n.kind == "budget")
                raise QueryError(f"{name} is not a budget the model declares ({', '.join(known) or 'none'})",
                                 s.args["name"].at)
        sel.parts &= {f"budget.{n}" for n in names}
        sel.focus = f"budget.{names[0]}" if len(names) == 1 else None
        sel.narrowed = True
    elif s.name == "item" and "sub" in s.args:       # item in (Q): the restriction narrowed to Q's items (9.4)
        _parts, items, _rows = A.sub_ids(st, s.args["sub"], s.at)
        sel.restriction = set(items) if sel.restriction is None else sel.restriction & set(items)
        if not items:
            sel.notes.append("item in (…) gave no items: none is left")
        sel.narrowed = True
    elif s.name == "materialization" and ("sub" in s.args or len(s.args.get("names") or ()) > 1):
        names = A.names_of(st, s, "materialization")
        got: set[str] = set()
        for name in names:
            got |= _materialization_parts(st, name, s.args["name"].at if "name" in s.args else s.at)
        sel.parts &= got
        sel.narrowed = True
    elif s.name in ("item", "materialization"):
        name = b.text(s.args["name"])
        if s.name == "materialization" and f"materialization.{name}" not in g.nodes:
            raise QueryError(f"{name} is not a materialization of the model", s.args["name"].at)
        from ..web.server import _subset
        sub = _subset(a.p, a.spec, a.snap, name if s.name == "item" else None, name if s.name == "materialization" else None)
        st.sub = sub
        touched = set()
        for x in sub["parts"]:
            if x in g.nodes:
                touched.add(x)
            elif x.startswith("auxiliary.") and f"auxiliary.{x.split('.', 1)[1]}" in g.nodes:
                touched.add(x)
        if s.name == "materialization":
            touched.add(f"materialization.{name}")
            sel.materializations.append(name)
            sel.materialization = name
            sel.focus = f"materialization.{name}"
        else:
            sel.item = name
            sel.restriction = {name} if sel.restriction is None else sel.restriction & {name}
            k = (sub.get("about") or {}).get("materialization")
            if not k:                  # (an item a materialization keys by its data, not its id: the item index knows it)
                got = a.sql("select materialization from item_list where id = :id order by last desc limit 1", {"id": name})
                k = got[1][0][0] if got and got[1] else None
            if k:
                sel.materializations.append(k)
            if sel.windowed:                 # (after a time step: only what it touched in its window: story 20)
                from .itemx import parts_in
                touched &= parts_in(a, g, name, True)
        sel.parts &= touched
        sel.narrowed = True
    elif s.name == "drop":
        if "edges" in s.args:
            sel.dropped_edges |= set(s.args["edges"])
            return
        if "sub" in s.args:                          # drop (Q): what Q holds left out, with stubs (9.3)
            parts, _items, _rows = A.sub_ids(st, s.args["sub"], s.at)
            gone = sel.parts & parts
            sel.removed |= gone
            sel.cut = True
            sel.parts -= gone
            return
        if "nouns" in s.args:
            cond = A.noun_cond(s.args["nouns"]["kinds"], s.args["nouns"]["quals"], s.at)
        elif "quals" in s.args:
            cond = A.quals_cond(s.args["quals"], s.at)
        else:
            cond = s.args["where"]
        loops = st.a.snap.get("loops") if _needs_state(cond) else None
        gone = {i for i in sel.parts if test(cond, lambda p_, at, i=i: prop_of(g, a.spec, loops, i, p_, at), b,
                                             lambda i=i: g.chains.get(i, []))}
        if _only_internal(cond):
            sel.internal = True
        else:
            sel.removed |= gone
            sel.cut = True
        sel.parts -= gone
    elif s.name == "fold":
        systems = s.args["systems"]
        if systems == "all":
            sel.folded = set(getattr(a.spec, "systems", None) or ())
        else:
            sel.folded |= {_system(a, b, v) for v in systems}
    elif s.name == "open":
        systems = s.args["systems"]
        if systems == "all":
            sel.open_all = True
        else:
            sel.open_ = (sel.open_ or set()) | {_system(a, b, v) for v in systems}


ABOUT = ("subject", "goal", "block", "about")       # an Inbox entry's fields that name the parts it is about


def about_parts(a: Asker, g: ModelGraph, entry: str) -> list[str]:
    """The parts an Inbox entry names (its ``subject``, else its ``goal``, ``block`` or ``about``), as part ids of the
    graph, in the order it names them: read from its fields by its id (``item_fields``: one indexed lookup), never the
    record. A bare name is the goal, block or materialization of that name; a name the model has not (a goal it suggests,
    not yet written) is passed over."""
    from ..spec.ir import INBOX
    eid = entry if entry.startswith(f"{INBOX}/") else f"{INBOX}/{entry}"
    got = a.sql("select field, value from item_fields where materialization = :k and id = :id and field in "
                "('subject', 'goal', 'block', 'about')", {"k": INBOX, "id": eid})
    return _named(g, {r[0]: r[1] for r in (got[1] if got else [])})


def _named(g: ModelGraph, fields: dict) -> list[str]:
    """The parts an Inbox entry's fields name (about_parts), from its fields as read."""
    out: list[str] = []
    for f in ABOUT:
        v = fields.get(f)
        if isinstance(v, str) and v.startswith("["):
            try:
                v = json.loads(v)
            except ValueError:
                pass
        names = v if isinstance(v, list) else str(v or "").replace(";", ",").split(",")
        for x in (str(n).strip() for n in names):
            if not x:
                continue
            ids = [x] if "." in x and x.split(".", 1)[0] in NODE_KINDS else \
                [f"{k}.{x}" for k in ("goal", "block", "materialization", "stock")]
            hit = next((i for i in ids if i in g.nodes), None)
            if hit and hit not in out:
                out.append(hit)
        if out:
            break
    return out


def about(a: Asker, g: ModelGraph, entry: str) -> tuple[set[str], list[str]]:
    """``about ENTRY``: the parts an Inbox entry is about, and the loops of the goals they are on: a goal named is its
    loop; a part on a goal's loop (the stock it holds, a block that fills a role of it) brings that goal's loop; any
    other part itself. Returns (the parts, the goals). The model graph only, after one lookup of the entry's fields."""
    named = about_parts(a, g, entry)
    parts: set[str] = set()
    goals: list[str] = []
    loops = {n.name: goal_loop(g, a.model, n.name) for n in g.nodes.values() if n.kind == "goal"} if named else {}
    for x in named:
        parts.add(x)
        for gname, lp in loops.items():
            if x == f"goal.{gname}" or x in lp:
                parts |= lp
                if gname not in goals:
                    goals.append(gname)
    return parts, goals


def _inbox_within(st: State, rows: R.Rows) -> None:
    """``inbox`` after a selection (``$system | inbox``, ``goal X | inbox``): the entries about a part the selection
    kept, each entry's parts as ``about`` reads them (what it names, and the loop of a goal among them); an entry about
    nothing in the model is about no selection. The whole model selected: the whole Inbox. The entries' fields read in
    one ask of the item index (``item_fields``, the Inbox's own), never the record."""
    a, g, sel = st.a, st.g, st.sel
    if sel.parts == set(g.nodes) or A.whole(st) or not rows.rows:     # (all: the owner's whole Inbox, ergostat's own
        return                                                       # asks too: decisions are theirs, 2026-12-16)
    from ..spec.ir import INBOX
    ids = [str(r["id"]) for r in rows.rows]
    got = a.sql("select id, field, value from item_fields where materialization = :k and field in "
                "('subject', 'goal', 'block', 'about') and id in (" + ", ".join(f":e{i}" for i in range(len(ids))) + ")",
                {"k": INBOX, **{f"e{i}": x for i, x in enumerate(ids)}})
    fields: dict[str, dict] = {}
    for i, f, v in (got[1] if got else []):
        fields.setdefault(str(i), {})[f] = v
    loops: dict | None = None
    keep = []
    for r in rows.rows:
        named = _named(g, fields.get(str(r["id"]), {}))
        about_ = set(named)
        if named and not about_ & sel.parts:
            if loops is None:
                loops = {n.name: goal_loop(g, a.model, n.name) for n in g.nodes.values() if n.kind == "goal"}
            for gname, lp in loops.items():
                if any(x == f"goal.{gname}" or x in lp for x in named):
                    about_ |= lp
        if about_ & sel.parts:
            keep.append(r)
    rows.rows = keep


MOST_ROOTS = 24                    # waiting entries given their goal's root (the Inbox list's why line), at most


def _inbox_roots(st: State, rows: R.Rows) -> None:
    """Each waiting entry's ``root``: what holds the goal it is about (``about``, then the goal's root reading), so the
    Inbox list says why it is asked in a line (the owner, 2026-11-30); none for an entry about no goal, or one not off.
    One lookup of each entry's fields and the kept held-up answer (why/held.py ``kept``), never the record."""
    a, g = st.a, st.g
    for n, r in enumerate(rows.rows):
        r["root"] = None
        if r.get("state") != "waiting" or n >= MOST_ROOTS or a.past:
            continue
        _, goals = about(a, g, str(r["id"]))
        for name in goals:
            node = g.nodes.get(f"goal.{name}")
            got = R._root_words(a, node) if node is not None else None
            if got:
                r["root"] = got
                break
    rows.columns.append(R.col("root", cls=R.COMPUTED))


def _system(a: Asker, b: Binding, v) -> str:
    t = b.text(v)
    if t not in (getattr(a.spec, "systems", None) or {}):
        raise QueryError(f"{t} is not a system of the model", v.at)
    return t


def _only_internal(cond) -> bool:
    return cond.op == "test" and cond.prop == "internal"


def _needs_state(cond) -> bool:
    if cond.op in ("and", "or", "not"):
        return any(_needs_state(c) for c in cond.args)
    return cond.prop == "state"


def _ids_of(rows: R.Rows) -> list[str]:
    return [str(r["id"]) for r in rows.rows if r.get("id") is not None]


def _pushed_id(steps: list[Step], i: int, b: Binding) -> list[str] | None:
    """A ``where id = X`` right after an expand step, asked of the source itself (its ids bound)."""
    if i + 1 < len(steps) and steps[i + 1].name == "where":
        c = steps[i + 1].args["where"]
        if c.op == "cmp" and c.prop == "id" and c.value[0] == "=":
            return [b.text(c.value[1])]
    return None


def _cond_props(c) -> list[tuple[str, tuple[int, int]]]:
    if c.op in ("and", "or", "not"):
        return [x for a in c.args for x in _cond_props(a)]
    return [(c.prop, c.at)]


ITS_FIELDS = "its fields"      # (a show's column after items: the fields its materialization's show: lists, in its order)
ITS_OTHER = "its other fields"  # (a show's column after an item's fields: every field but those)
ITS_NUMBERS = "its numbers"     # (a show's column after items: its fields that are numbers, declared, else as its values
#                                  are: a points panel's two axes, chosen by no name of one model's: items-drill-down G2)
MOST_NUMBERS = 12
ITS_CONTENT = "its content"     # (a show's column after items, or an item's fields: what it says or is about, its
#                                  process left out: modelquery/content.py; docs/solver/proposals/content-emphasis.md)


def _its_content(a: Asker, k: str, s: Step, came: str | None = None) -> Step:
    """A ``show`` after ``items`` with ``its content`` in its place: the materialization's content fields
    (content.content_fields: declared ``about: content``, else inferred and said so), none named elsewhere in the
    show; one whose every row holds the item's own id is left out once read (``its``). Reached by ``follow`` from
    ``came``'s items: the other items each row names (an association's other ends, content.ends_shown) first, each by
    its words (``of_paper.title``), in place of the ids that name them."""
    from .content import content_fields, ends_shown
    cols = s.args["columns"]
    named = {c for c, _ in cols if c != ITS_CONTENT}
    got, inferred = content_fields(a.spec, k)
    if came:                                         # (a list of linked items: what its show: says is worth a
        ends, gone = ends_shown(a.spec, k, came)     #  column, when it says)
        said = [str(f) for f in (getattr((getattr(a.spec, "items", None) or {}).get(k), "show", None) or ()) if str(f) in got]
        got = [*ends, *(f for f in (said or got) if f not in gone)]
    if inferred and got:
        a.note("its content: what each field is about inferred from the model (a field's about: says it)")
    out: list = []
    for c, at in cols:
        if c != ITS_CONTENT:
            out.append((c, at))
            continue
        out += [(f, at) for f in got if f not in named and all(f != x for x, _ in out)]
    # (its id says no more than its row: every part of its key a linked item's, or a column shown)
    bare = False
    if came:
        from .content import relation_feeds
        kind = (getattr(a.spec, "items", None) or {}).get(k)
        key = list(getattr(kind, "key", None) or ())
        said_by = gone | relation_feeds(a.spec, k) | {c for c, _ in out} | {came}
        bare = bool(key) and bool(ends) and all(p in said_by for p in key)
    return Step(s.name, s.at, {**s.args, "columns": out, "its": [c for c, _ in out if c not in named],
                               "inferred": inferred, "ends": ends if came else [], "bare": bare})


def _its_numbers(a: Asker, k: str, s: Step) -> Step:
    """A ``show`` after ``items`` with ``its numbers`` in its place: the fields its materialization declares a number
    (or a duration), in its order; with none declared, the fields every item holding them holds a number in (inferred
    from its values, said so in the answer's notes: invariant 11); none named elsewhere in the show, at most
    MOST_NUMBERS."""
    cols = s.args["columns"]
    named = {c for c, _ in cols if c != ITS_NUMBERS}
    types, _open = R.item_fields(a.spec, k)
    nums = [f for f, t in types.items() if t in ("number", "duration")]
    if not nums:
        got = a.sql("select field from item_fields where materialization = :materialization group by field "
                    "having sum(typeof(value) in ('integer', 'real')) = count(*) and count(*) > 0 order by field",
                    {"materialization": k})
        nums = [str(r[0]) for r in (got[1] if got else []) if str(r[0]) not in ("state", "lease")]
        if nums:
            a.note("its numbers: inferred from its values (no field is declared a number)")
    out: list = []
    for c, at in cols:
        if c != ITS_NUMBERS:
            out.append((c, at))
            continue
        out += [(f, at) for f in nums[:MOST_NUMBERS] if f not in named and all(f != x for x, _ in out)]
    return Step(s.name, s.at, {**s.args, "columns": out, "numbers": True})


def _its_fields(a: Asker, k: str, s: Step) -> Step:
    """A ``show`` after ``items`` with ``its fields`` in its place: its representative fields (its ``show:``, as its
    list page drew them; with none, inferred from its newest items: node.representative, story 6's G1, and said so in
    the answer's notes), each once, none named elsewhere in the same show, never its state or a lease; one whose every
    row holds the item's own id is left out once read (``its``: _show)."""
    from .node import INFERRED_WORDS, representative
    cols = s.args["columns"]
    named = {c for c, _ in cols if c != ITS_FIELDS}
    rep, inferred = representative(a, k)
    if inferred:
        types, open_ = R.item_fields(a.spec, k)
        rep = [f for f in rep if open_ or f in types]
        if rep:
            a.note(f"its fields: {INFERRED_WORDS}")
    if "name" in named:                              # (its name shown: the one field its name is, not again)
        kind = (getattr(a.spec, "items", None) or {}).get(k)
        said = str(getattr(getattr(kind, "display", None), "text", "") or "").strip()
        rep = [f for f in rep if f != said]
    out: list = []
    for c, at in cols:
        if c != ITS_FIELDS:
            out.append((c, at))
            continue
        out += [(str(f), at) for f in rep
                if str(f) not in named and str(f) not in ("state", "lease") and all(str(f) != x for x, _ in out)]
    return Step(s.name, s.at, {**s.args, "columns": out, "its": [c for c, _ in out if c not in named],
                               "inferred": inferred})


MOST_OWN_COLUMNS = 40       # an items table's columns of its own fields when no show names them, at most


def _all_fields_wanted(steps: list[Step], i: int) -> bool:
    """Whether ``items`` at ``i`` is drawn with every field of its own (owner, 2026-12-16: "items | as table should show
    all fields without show"): it ends in ``as table`` (or ``as datasheet per item``) with only where, sort and first
    between, no show."""
    last = steps[-1] if steps else None
    if last is None or last.name != "as" or last.args.get("fork"):
        return False
    a = last.args
    if not ((a.get("shape") == "table" and not a.get("panel")) or (a.get("panel") == "datasheet" and a.get("per") == "item")):
        return False
    return all(x.name in ("where", "sort", "first") for x in steps[i + 1:-1])


def _own_fields_of(a: Asker, k: str) -> list[str]:
    """The fields of its own a materialization's items hold: those it declares, in its order, then those its items hold
    that it does not declare, by name (from the item index's fields), never its state or a lease; at most
    MOST_OWN_COLUMNS."""
    types, open_ = R.item_fields(a.spec, k)
    got = a.sql("select distinct field from item_fields where materialization = :materialization "
                f"order by field limit {4 * MOST_OWN_COLUMNS}", {"materialization": k})
    held = [str(r[0]) for r in (got[1] if got else [])]
    # (a field its items hold that a materialization declaring its fields does not declare is not one a query may
    # name: left out, never an error of a query that named none)
    out = [f for f in types if f in held] + [f for f in held if f not in types and (open_ or _field_path(f, types, open_))]
    return [f for f in out if f not in ("state", "lease", "id")][:MOST_OWN_COLUMNS]


def _items(st: State, k: str, steps: list[Step], i: int, item: str | None = None,
           within: tuple[str, dict] | None = None) -> tuple[R.Rows, int]:
    """``items`` with what the shaping steps after it name of its items (section 12; the designs' item tables): each
    field named by a ``show``, ``sort`` or ``where`` read with them, and the ``where`` steps right after it and the first
    ``sort`` asked of the source itself (compiled to SQL, their words bound), so a filter or an order is never cut short
    by the rows' limit. A field that a materialization declaring its fields does not have is an error at its place. Returns
    the rows, and how many of the steps after it the source took."""
    a, b = st.a, st.b
    types, open_ = R.item_fields(a.spec, k)
    stepped = R.step_names(a.spec, k)                # (its steps, as the model names them: a step column)
    known = {*R.ITEM_COLUMNS, *R.ITEM_MORE, *R.ITEM_COMPUTED, *types, "step", "counted", "took"}
    # a field of its own called latest or name (declared or shown) is that field; name, else its materialization's name:
    fielded = {n for n in R.OWN_OR_FIELD if n in types} | (set() if R.names_by(a.spec, k) else {"name"})
    named: list[str] = []
    shown: list[str] = []
    later = []
    j = i + 1
    if _all_fields_wanted(steps, i):                 # (items | as table: every field of its own, 2026-12-16)
        # (after its where, sort and first, just before the as: a where right after items is still asked of the source)
        steps.insert(len(steps) - 1, Step("show", steps[i].at, {"columns": [(c, steps[i].at) for c in
                                                                    ["id", "state", *_own_fields_of(a, k), "first", "last"]]}))
    while j < len(steps) and steps[j].name in ("where", "show", "sort", "first"):
        if steps[j].name == "show" and any(c == ITS_FIELDS for c, _ in steps[j].args["columns"]):
            steps[j] = _its_fields(a, k, steps[j])
        if steps[j].name == "show" and any(c == ITS_NUMBERS for c, _ in steps[j].args["columns"]):
            steps[j] = _its_numbers(a, k, steps[j])
        if steps[j].name == "show" and any(c == ITS_CONTENT for c, _ in steps[j].args["columns"]):
            steps[j] = _its_content(a, k, steps[j], st.followed if within else None)
        later.append(steps[j])
        j += 1
    nxt = steps[j] if j < len(steps) and steps[j].name in ("aggregate", "say") else None
    for c, at in (AG.columns_named(nxt) if nxt is not None else ()):   # (what an aggregation or a say names: read)
        if c in known or open_ or _field_path(c, types, open_):
            named.append(c)
        elif nxt.name == "aggregate":
            raise QueryError(f"{c} is not a field of {k}'s items (id, state, first, last, entered, events, took, step"
                             + "".join(f", {f}" for f in types) + ")", at)
    for x in later:
        if x.name == "show":
            got = list(x.args["columns"])
            shown += [c for c, _ in got]
        elif x.name == "sort":
            got = [(c, at) for c, _down, at in x.args["columns"]]
        elif x.name == "where":
            got = _cond_props(x.args["where"])
        else:
            continue
        for c, at in got:
            if c in known or open_ or _field_path(c, types, open_):
                named.append(c)
            elif x.name != "where":
                raise QueryError(f"{c} is not a field of {k}'s items (id, state, first, last, entered, events, took, step"
                                 + "".join(f", {f}" for f in types) + ")", at)
    computed = list(dict.fromkeys(n for n in named if n in R.ITEM_COMPUTED and n not in fielded))
    fields = list(dict.fromkeys(n for n in named if n not in R.ITEM_COLUMNS and n not in computed))
    own = dict(types)                                # (its own fields, before the columns named are added)
    for n in fields:
        types.setdefault(n, None)
    expr: dict[str, str | None] = {n: e for n, (e, _) in {**R.ITEM_COLUMNS, **R.ITEM_MORE}.items() if n not in fielded}
    params: dict = dict(within[1]) if within else {}
    related = set(getattr((getattr(a.spec, "items", None) or {}).get(k), "relations", None) or {}) \
        - set(R.made_from_events(a.spec, k))
    for f in fields:
        if f == "step" and "step" not in R.item_fields(a.spec, k)[0]:   # (its step: its state's, bound; none: null)
            expr[f] = "(case l.state " + " ".join(
                f"when :{_bound(params, 'stp', s)} then :{_bound(params, 'stp', n)}" for s, n in stepped.items()) + " end)" \
                if stepped else "null"
            types["step"] = "text"
        elif f == "counted" and "counted" not in R.item_fields(a.spec, k)[0]:
            # (whether its goal's stock counts it now: in the states its sensor counts, bound; Story 3's gap 8)
            states = _counted_states(st, k)
            expr[f] = ("(case when l.state in (" + ", ".join(f":{_bound(params, 'cnt', x)}" for x in states)
                       + ") then 1 else 0 end)") if states else "0"
            types["counted"] = "bool"
        elif f == "took" and "took" not in R.item_fields(a.spec, k)[0]:
            # (how long it took: from its arrival to when it entered the finished state it is in, or to the page's
            #  moment while it is open; the item index's own columns, kept as it folds, its finished states bound)
            done = sorted(R.finished_of(a, k))
            end = ("(case when l.state in (" + ", ".join(f":{_bound(params, 'fin', x)}" for x in done)
                   + f") then l.entered else :{_bound(params, 'now', a.until)} end)") if done \
                else f":{_bound(params, 'now', a.until)}"
            expr[f] = f"({end} - l.arrived)"
            types["took"] = "duration"
        elif f not in expr and f in R.made_from_events(a.spec, k):   # (its links that events make: counted)
            expr[f] = ("(select count(*) from item_links x where x.materialization = :materialization and x.id = l.id "
                       f"and x.relation = :{_bound(params, 'rel', f)})")
            types[f] = "number"
        elif f not in expr and f not in own and (rp := _relation_path(st, k, f, _named_at(later, nxt, f))) is not None:
            # (a related item's field, through a to-one relation the materialization declares: paper.published; the
            #  relation wins over a path into a map field of that name; its names bound)
            expr[f], types[f] = rp(params)
        elif f not in expr and f not in own and (fp := _field_path(f, own, open_)) is not None:
            # (a key inside a JSON field, as a column: review.round, 21.7; its path bound; a path no item's field holds
            #  is an error, never a column of nulls)
            _path_held(st, k, f, fp, _named_at(later, nxt, f))
            v = R.field_sql(_bound(params, 'n', fp[0]))     # (a value that is no JSON: none, never the query's error)
            expr[f] = f"(case when json_valid({v}) then json_extract({v}, :{_bound(params, 'jp', fp[1])}) end)"
            types[f] = None
        elif f not in expr and f in related:         # (a relation's ids, kept as a set: one id is that id, so a
            v = R.field_sql(_bound(params, "n", f))  #  where, a sort and a count by it read the id, not the set)
            expr[f] = (f"(select case when json_valid(v) and json_type(v) = 'array' and json_array_length(v) = 1 "
                       f"then json_extract(v, '$[0]') else v end from (select {v} as v))")
        elif f not in expr:                          # (a field: its subquery, its name bound)
            expr[f] = R.field_sql(_bound(params, "n", f))
    wheres: list[str] = [f"l.id = :{_bound(params, 'item', item)}"] if item is not None else []
    if within:                                       # (the items a relation of other rows names: follow)
        wheres.append(within[0])
    took = 0
    for x in later:                                  # the where steps right after it, while each compiles
        if x.name != "where":
            break
        got = _sql_where(x.args["where"], b, expr, types, params)
        if got is None:
            break
        wheres.append(got)
        took += 1
    if nxt is not None and nxt.name == "aggregate" and not later[took:] and AG.pushable(nxt, set(expr)):
        # (an aggregation of the items the where steps keep: asked of the item index, every item, 21.2)
        base = "item_list l where l.materialization = :materialization" + "".join(f" and ({w})" for w in wheres)
        got = AG.sql_aggregate(st, nxt, expr, types, base, {"materialization": k, **params}, "l.first",
                               [R.col(n, "number" if types.get(n) in ("number", "integer") else types.get(n) or "text")
                                for n in expr], of=k)
        if got is not None:
            return got, took + 1
    order = None
    rest = [x for x in later[took:] if x.name in ("sort", "first")]
    if rest and rest[0].name == "sort":
        order = _sql_order(rest[0].args["columns"], expr, types, params)
    listed = None
    if item is None and (j == len(steps) or steps[j].name == "as") and not any(x.name == "where" for x in later[took:]):
        stated = any(p == "state" for x in later[:took] for p, _ in _cond_props(x.args["where"]))
        listed = _listed(st, k, expr, types, params, wheres, fields, stated)
        if listed["order"]:
            order = listed["order"]
    said_order = list(getattr((getattr(a.spec, "items", None) or {}).get(k), "order", None) or [])
    if order is None and within is not None and said_order:    # (linked items, listed as their materialization says,
        order = _sql_order([(o.lstrip("-"), o.startswith("-"), None) for o in said_order], expr, types, params)   # `order:`)
    if order is None and item is None and within is None:      # (a list filtered to one unfinished state: the oldest
        chosen = _state_chosen(later[:took], b)                #  still open first, story 6; else the newest first)
        if chosen is not None and chosen not in R.finished_of(a, k):
            order = "l.entered asc"
    its = [c for x in later if x.name == "show" for c in (x.args.get("its") or ())]
    ends_ = [c for x in later if x.name == "show" for c in (x.args.get("ends") or ())]
    # (as many as are needed: a first N the rest of the steps leave in the source's order reads N, else every item
    #  up to ITEMS_MOST, its count said when there are more: never a silent cut)
    left = later[took:]
    fi = next((j for j, x in enumerate(left) if x.name == "first"), None)
    most = R.ITEMS_MOST
    if fi is not None and not ends_ and not (listed and listed["order"]) and all(
            x.name == "show" or x.name == "sort" and rest and x is rest[0] and order is not None for x in left[:fi]):
        most = left[fi].args["n"]
    got = R.items(a, k, {f: expr[f] for f in fields}, shown, " and ".join(wheres) or None, params, order, types,
                  computed, listed["cut"] if listed else None, linked=its, most=most)
    if item is None and not (listed and listed["cut"]) and most == R.ITEMS_MOST and len(got.rows) >= R.ITEMS_MOST:
        c = a.sql("select count(*) from item_list l where l.materialization = :materialization"
                  + "".join(f" and ({w})" for w in wheres), {"materialization": k, **params})
        n_all = int(c[1][0][0]) if c and c[1] else len(got.rows)
        if n_all > len(got.rows):
            a.note(f"items: read {len(got.rows):,} of {n_all:,} {k} items (the most one query reads"
                   + (", newest first" if order is None else "") + "); narrow them with where, or page the table")
            if not any(x.name == "where" for x in later[took:]):
                got.doc = {**(got.doc or {}), "total": n_all, "read": len(got.rows)}
    if any(x.args.get("inferred") for x in later if x.name == "show"):
        for c in got.columns:                        # (said as inferred: invariant 11)
            if c["name"] in its:
                c["inferred"] = True
    ends = [c for x in later if x.name == "show" for c in (x.args.get("ends") or ())]
    if ends and not any(x.name == "sort" for x in later) and got.rows:
        # (linked items shown by the other items each names: grouped by them, in the order of their words; first in
        # the order its materialization says its items are listed in, `order:`, by the columns of it shown)
        got.rows.sort(key=lambda r: tuple((r.get(c) is None, str(r.get(c) or "")) for c in ends))
        said = [o for o in (getattr((getattr(a.spec, "items", None) or {}).get(k), "order", None) or [])
                if o.lstrip("-") in got.rows[0]]
        for o in reversed(said):                     # (stable: the last said first)
            f, down = o.lstrip("-"), o.startswith("-")
            have = [r for r in got.rows if r.get(f) is not None]
            have.sort(key=lambda r: (r[f] if isinstance(r[f], (int, float)) else str(r[f])), reverse=down)
            got.rows[:] = have + [r for r in got.rows if r.get(f) is None]
    if ends and len(got.rows) > 1:                   # (an end the same on every row says nothing of each: left out)
        same = [c for c in ends if len({json.dumps(r.get(c), sort_keys=True, default=str) for r in got.rows}) == 1]
        if same:
            got.columns = [c for c in got.columns if c["name"] not in same]
            for r in got.rows:
                for c in same:
                    r.pop(c, None)
            ends = [c for c in ends if c not in same]
            for x in later:
                if x.name == "show":
                    x.args["columns"] = [(c, at) for c, at in x.args["columns"] if c not in same]
    if ends and got.rows:                            # (each named item's words a link to it)
        _ends_linked(st, k, got.rows, ends)
        if not any(x.args.get("bare") for x in later if x.name == "show") and _ids_said(st, k, got.rows):
            for x in later:                          # (an id made only of the ids of the items it links: said by them)
                if x.name == "show":
                    x.args["bare"] = True
    if listed and listed["doc"]:
        got.doc = {**(got.doc or {}), **listed["doc"]}
    if item is None and any(x.name == "first" for x in later) and (got.doc or {}).get("total") is None:
        # (first N of them: the table says how many there were before the cut, from the item index's count, never by
        #  reading the rows: story 11's "first 20 of 59")
        c = a.sql("select count(*) from item_list l where l.materialization = :materialization"
                  + "".join(f" and ({w})" for w in wheres), {"materialization": k, **params})
        if c and c[1]:
            got.doc = {**(got.doc or {}), "total": int(c[1][0][0])}
    return got, took


def _ends_linked(st: State, k: str, rows: list[dict], ends: list[str]) -> None:
    """Each end column (``of_paper.title``, its words; ``rates``, its id) a link pair to the item the row names by
    that relation, read from the item index's links (one query a relation, for the rows read)."""
    ids = [str(r["id"]) for r in rows if r.get("id") is not None]
    if not ids:
        return
    ps = {f"e{j}": x for j, x in enumerate(ids)}
    inside = ", ".join(f":e{j}" for j in range(len(ids)))
    for c in ends:
        rel = c.split(".", 1)[0]
        from .content import relations_of
        tos = {x["to"] for x in relations_of(st.a.spec, k) if x["name"] == rel}   # (its target, when one: its address)
        at = next(iter(tos)) if len(tos) == 1 else None
        got = st.a.sql(f"select id, target from item_links where materialization = :k and relation = :r and id in ({inside})",
                       {"k": k, "r": rel, **ps})
        to = {str(i): str(t) for i, t in (got[1] if got else [])}
        for r in rows:
            t = to.get(str(r.get("id")))
            if t is not None and not isinstance(r.get(c), dict):
                r[c] = {"text": r.get(c) if r.get(c) not in (None, "") else t, "to": R.item_at(t, at)}


def _ids_said(st: State, k: str, rows: list[dict]) -> bool:
    """Whether every row's id is made only of the ids of the items it links to (``doc/QUESTION/PAPER``: its question's
    and its paper's), its materialization's word before them aside: such an id says nothing its links do not."""
    ids = [str(r["id"]) for r in rows if r.get("id") is not None]
    if not ids or len(ids) != len(rows):
        return False
    ps = {f"e{j}": x for j, x in enumerate(ids)}
    inside = ", ".join(f":e{j}" for j in range(len(ids)))
    got = st.a.sql(f"select id, target from item_links where materialization = :k and id in ({inside})", {"k": k, **ps})
    to: dict[str, set[str]] = {}
    for i, t in (got[1] if got else []):
        to.setdefault(str(i), set()).add(str(t))
    for i in ids:
        parts = i.split("/")
        if parts and parts[0] == k:
            parts = parts[1:]
        targets = to.get(i, set())
        if not parts or not targets:
            return False
        rest = "/".join(parts)
        for t in sorted(targets, key=len, reverse=True):
            rest = "/".join(x for x in rest.split("/") if x) if t not in rest else rest.replace(t, "", 1)
        if rest.strip("/"):
            return False
    return True


def _named_at(later: list[Step], nxt: Step | None, c: str):
    """Where a column is named in the steps after ``items`` (its place in the query, for an error)."""
    for x in later:
        got = (list(x.args["columns"]) if x.name == "show" else
               [(n, at) for n, _d, at in x.args["columns"]] if x.name == "sort" else
               _cond_props(x.args["where"]) if x.name == "where" else [])
        for n, at in got:
            if n == c:
                return at
    for n, at in (AG.columns_named(nxt) if nxt is not None else ()):
        if n == c:
            return at
    return None


TO_ONE = ("1:1", "N:1")         # a relation's cardinality naming one item from this end (SPEC section 5a; itemrefs)


def _relation_path(st: State, k: str, c: str, at):
    """``REL.FIELD`` (``paper.published``) when ``REL`` is a relation materialization ``k`` declares: a function binding
    its words into the params and giving the column's SQL (the field of the one item it names, by the links the item
    index keeps: ``item_links``) and its type. To one item only: ``cardinality: 1:1`` or ``N:1``, or none written and no
    item holding more than one link (as a computed field reads a relation, SPEC section 5a); to many is an error saying
    ``with`` or ``follow``; a remote's, or a field the related materialization does not have, an error. None when ``c``
    is no such path."""
    if not isinstance(c, str) or "." not in c:
        return None
    m = re.match(r"([^.\[\s]+)\.([A-Za-z0-9_\-]+)((?:\.[A-Za-z0-9_\-]+|\[\d+\])*)$", c)
    if m is None:
        return None
    a = st.a
    kind = (getattr(a.spec, "items", None) or {}).get(k)
    r = (getattr(kind, "relations", None) or {}).get(m.group(1))
    if r is None:
        return None
    rel, field, rest = m.group(1), m.group(2), m.group(3)
    if r.remote:
        raise QueryError(f"{c}: {rel} names a remote's items; a column reads a local item's field (follow {rel})", at)
    card = str(getattr(r, "cardinality", "") or "")
    many = card and card not in TO_ONE
    if not card:                                     # (none written: to one while no item holds more than one link)
        got = a.sql("select 1 from item_links where materialization = :materialization and relation = :rel "
                    "group by id having count(*) > 1 limit 1", {"materialization": k, "rel": rel})
        many = bool(got and got[1])
    if many:
        why = f"cardinality {card}" if card else "an item holds more than one"
        raise QueryError(f"{c}: {rel} names many items ({why}); a column reads one: with {rel} (each beside its item) "
                         f"or follow {rel} (them as rows) | show {field}", at)
    kinds = list(r.kinds)
    ftypes = {}
    for t in kinds:
        ft, open_ = R.item_fields(a.spec, t)
        if not open_ and field not in ft and field not in (*R.ITEM_COLUMNS, "state", "id"):
            raise QueryError(f"{c}: {field} is not a field of {t}'s items (" + ", ".join(["id", "state", *ft]) + ")", at)
        ftypes.update(ft)
    jp = R._json_path(rest, at) if rest else None
    related = {n for t in kinds for n in (getattr((getattr(a.spec, "items", None) or {}).get(t), "relations", None) or {})}

    def sql(params: dict) -> tuple[str, str | None]:
        rk = _bound(params, "rel", rel)
        ks = ", ".join(":" + _bound(params, "relk", t) for t in kinds)
        link = f"where x.materialization = :materialization and x.id = l.id and x.relation = :{rk}"
        if field in ("state", "first", "last") and not rest:     # (its state and times: the item index's own)
            return (f"(select t.{field} from item_links x join item_list t on t.id = x.target and t.materialization in "
                    f"({ks}) {link} limit 1)", "text" if field == "state" else "time")
        if field == "id" and not rest:
            return f"(select x.target from item_links x {link} limit 1)", "text"
        fk = _bound(params, "relf", field)
        v = (f"(select f.value from item_links x join item_fields f on f.id = x.target and f.materialization in ({ks}) "
             f"{link} and f.field = :{fk} limit 1)")
        if jp is not None:
            return f"(case when json_valid({v}) then json_extract({v}, :{_bound(params, 'jp', jp)}) end)", None
        if field in related:                         # (a relation of the related item's: one id is that id, as items')
            return (f"(select case when json_valid(w) and json_type(w) = 'array' and json_array_length(w) = 1 "
                    f"then json_extract(w, '$[0]') else w end from (select {v} as w))"), None
        return v, ftypes.get(field)
    return sql


def _path_held(st: State, k: str, c: str, fp: tuple[str, str], at) -> None:
    """A path into a field (``review.round``) that no item's field holds, while some item holds the field: an error
    saying what the field holds (a bare id is no map: a related item's field is read through a relation the
    materialization declares), never a column of nulls. A field no item holds yet is no error (nothing to read it by)."""
    a = st.a
    got = a.sql("select f.value, (case when json_valid(f.value) then json_type(f.value, :p) is not null else 0 end) from item_fields f "
                "where f.materialization = :materialization and f.field = :n order by 2 desc limit 1",
                {"materialization": k, "n": fp[0], "p": fp[1]})
    rows = got[1] if got else []
    if not rows or rows[0][1]:
        return
    held = str(rows[0][0])
    held = held if len(held) <= 40 else held[:37] + "..."
    hint = (f"; a related item's field is read through a relation {k} declares (relations: {fp[0]}: "
            "{materialization: ...})") if not held.lstrip().startswith(("{", "[")) else ""
    raise QueryError(f"{c}: no item of {k} holds {c[len(fp[0]):].lstrip('.')} in its {fp[0]} ({fp[0]} holds "
                     f"{held!r}){hint}", at)


def _field_path(c: str, types: dict, open_: bool) -> tuple[str, str] | None:
    """A column that is a path into a JSON field (``review.round``, ``edit.lines[0]``: 21.7): the field and SQLite's
    path, or None when it is not one (a field of that whole name is that field)."""
    if c in types or not isinstance(c, str):
        return None
    m = re.match(r"([^.\[\s]+)((?:\.[A-Za-z0-9_\-]+|\[\d+\])+)$", c)
    if m is None or not (m.group(1) in types or open_):
        return None
    try:
        return m.group(1), R._json_path(m.group(2), None)
    except QueryError:
        return None


def _state_chosen(wheres: list[Step], b: Binding) -> str | None:
    """The one state a list's ``where state = X`` (taken by the source) chooses, its variable bound; None for none, or
    a variable with no value."""
    for x in wheres:
        c = x.args["where"]
        if c.op == "cmp" and c.prop == "state" and c.value[0] == "=":
            try:
                v = b.text(c.value[1])
            except Exception:                       # (a variable with no value: no state chosen)
                return None
            return v if isinstance(v, str) and v else None
    return None


def _with_stocks(st: State, parts: set[str]) -> set[str]:
    """The parts, with the stock (or auxiliary) each goal among them keeps, when no stock was kept beside it (a ``where
    kind = goal``): so a goal's ``items`` are those its stock counts. The model alone."""
    g, spec = st.g, st.a.spec
    if spec is None or any(g.nodes[x].kind in ("materialization", "stock") for x in parts if x in g.nodes):
        return parts
    more = set()
    for x in parts:
        n = g.nodes.get(x)
        gl = (spec.goals or {}).get(n.name) if n is not None and n.kind == "goal" else None
        if gl is not None and f"{gl.of.kind}.{gl.of.name}" in g.nodes:
            more.add(f"{gl.of.kind}.{gl.of.name}")
    return parts | more


def _counted_states(st: State, k: str) -> list[str]:
    """The states of materialization ``k`` the goals selected count now: each goal's stock's (or auxiliary's) sensor's
    states over ``k``'s items (spec/item_sets ``_stock_set``), from the model alone; with no goal selected, each stock
    selected's own. A sensor's ``where:`` on fields is
    not compiled: its states bound it (said in the notes)."""
    from ..spec.item_sets import _stock_set
    spec, g = st.a.spec, st.g
    goals = list(st.sel.goals) or [g.nodes[x].name for x in st.sel.parts if x in g.nodes and g.nodes[x].kind == "goal"]
    # (no goal selected: the stocks selected count it, each its sensor's states; a stock's own detail, where kind = stock)
    held = [("stock", g.nodes[x].name) for x in sorted(st.sel.parts) if not goals and x in g.nodes and g.nodes[x].kind == "stock"]
    out: list[str] = []
    for name, of in [*((n, None) for n in goals), *((n, k) for k, n in held)]:
        gl = (spec.goals or {}).get(name) if spec is not None and of is None else None
        stock = name if of is not None else gl.of.name if gl is not None and gl.of.kind in ("stock", "auxiliary") else None
        got = _stock_set(spec, stock) if stock is not None else None
        if got is None or got[1] != k:
            continue
        out += [x for x in got[2] if x not in out]
        if got[3]:
            st.a.note(f"counted: {stock}'s sensor counts only items whose fields match its where:, and counted "
                      "says its states alone")
    return out


def _listed(st: State, k: str, expr: dict, types: dict, params: dict, wheres: list[str], fields: list[str],
            stated: bool = False) -> dict:
    """A table's own words (B8: ``q``, ``sort``, ``n``, ``offset``; and ``finished: hide`` while its finished items are
    not shown, never while they are searched or a state is chosen: ``stated``, a ``where state`` the source answers, as
    the list page did), when the request carries them and these items are the table's rows: each asked of the source, so a
    search, an order and a page are of all of them, never of the rows read. ``wheres`` gets the search and the finished
    left out; returns the order, the page (``cut``) and what the table says (``doc``: ``total``, the rows before the
    page; ``hidden``, the finished left out and their states)."""
    a, v = st.a, st.b.values
    word = lambda n: v.get(n) if isinstance(v.get(n), str) and v.get(n) != "" else None   # noqa: E731
    out: dict = {"order": None, "cut": None, "doc": None}
    if not any(word(n) for n in ("q", "sort", "n", "offset", "finished")):
        return out
    if (q := word("q")) is not None and q.strip():      # (each word in its id or one of its fields, as the list searched)
        for w in q.lower().split()[:8]:
            key = _bound(params, "q", w)
            wheres.append(f"(instr(lower(l.id), :{key}) > 0 or exists (select 1 from item_fields f where f.materialization = "
                          f"l.materialization and f.id = l.id and instr(lower(cast(f.value as text)), :{key}) > 0))")
    if (sort := word("sort")) is not None:
        name, down = sort.lstrip("-"), sort.startswith("-")
        if name not in expr:                         # (a field shown: its subquery, its name bound)
            open_ = R.item_fields(a.spec, k)[1]
            if name in R.item_fields(a.spec, k)[0] or open_:
                expr[name] = R.field_sql(_bound(params, "n", name))
        if name in expr:
            out["order"] = _sql_order([(name, down, None)], expr, types, params)
    doc: dict = {}
    done: list[str] = []
    hide = word("finished") == "hide" and not stated and not (word("q") or "").strip()
    if hide and a.spec is not None and a.p is not None:                         # (as the items list leaves them out:
        from ..spec.items import finishes, hidden_states                         #  its finished states, as the index
        done = sorted(hidden_states(finishes(a.p.events, a.spec, k)))            #  knows them, and dead)
    if hide and done:
        names = ", ".join(":" + _bound(params, "fin", s_) for s_ in done)
        base = " and ".join(wheres) or "1"
        got = a.sql(f"select l.state, count(*) from item_list l where l.materialization = :materialization and ({base}) and "
                    f"l.state in ({names}) group by l.state order by l.state", {"materialization": k, **params})
        rows = got[1] if got else []
        doc["hidden"] = {"n": sum(c for _, c in rows), "states": [s_ for s_, c in rows if c]}
        wheres.append(f"coalesce(l.state, '') not in ({names})")
    try:
        n = int(word("n")) if word("n") is not None else None
        off = int(word("offset")) if word("offset") is not None else 0
    except ValueError:
        n, off = None, 0
    if n is not None and n > 0:
        out["cut"] = (n, max(0, off))
    if n is not None or word("q") is not None or "hidden" in doc:
        got = a.sql(f"select count(*) from item_list l where l.materialization = :materialization"
                    + "".join(f" and ({w})" for w in wheres), {"materialization": k, **params})
        doc["total"] = got[1][0][0] if got and got[1] else None
    out["doc"] = doc or None
    return out


def _bound(params: dict, prefix: str, v) -> str:
    """A value bound as ``:PREFIXn``."""
    key = f"{prefix}{sum(1 for k in params if k.startswith(prefix))}"
    params[key] = v
    return key


def _as_text(n: str, expr: dict, types: dict, params: dict) -> str:
    """A column as the ``where`` test reads it: a text (none: empty; a boolean field true or false)."""
    e = expr[n]
    if n == "id":                                    # (an item's id: a text, never none; asked as itself, its index's)
        return e
    if n == "state":
        return f"coalesce({e}, '')"
    if types.get(n) == "bool":
        return f"(case {e} when 1 then 'true' when 0 then 'false' else coalesce(cast({e} as text), '') end)"
    return f"coalesce(cast({e} as text), '')"


def _sql_where(c, b: Binding, expr: dict, types: dict, params: dict) -> str | None:
    """A ``where`` over items as SQL, its values bound (``:wN``), testing as ``select.test`` does; None when it holds a
    test SQL is not asked (a bare property: it is held against the rows read)."""
    if c.op in ("and", "or"):
        parts = [_sql_where(x, b, expr, types, params) for x in c.args]
        return None if None in parts else "(" + f" {c.op} ".join(parts) + ")"
    if c.op == "not":
        inner = _sql_where(c.args[0], b, expr, types, params)
        return None if inner is None else f"not ({inner})"
    if c.op == "test" and c.prop in expr and types.get(c.prop) == "bool":     # (a bare true-or-false: where counted)
        return f"coalesce({expr[c.prop]}, 0) = 1"
    if c.prop not in expr or c.op not in ("in", "cmp"):
        return None
    if c.op == "in":
        names = [":" + _bound(params, "w", b.text(v)) for v in c.value]
        return f"{_as_text(c.prop, expr, types, params)} in ({', '.join(names)})"
    op, v = c.value
    if op in ORDERED:                                # (a number or a duration: a number's value alone, else no pass;
        if types.get(c.prop) not in (None, "number", "duration", "time") or c.prop in ("id", "state", "latest"):
            return None                              #  a text: held against the rows, where it is said)
        key = _bound(params, "w", number_of(b.text(v), v.at))
        e = expr[c.prop]
        return f"(typeof({e}) in ('integer', 'real') and {e} {op} :{key})"
    key = _bound(params, "w", b.text(v))
    return f"{_as_text(c.prop, expr, types, params)} {dict((('=', '='), ('!=', '!='), ('~', 'glob')))[op]} :{key}"


def _sql_order(columns, expr: dict, types: dict, params: dict) -> str | None:
    """A ``sort`` over items as SQL's order (nulls last, either way), as the rows are sorted after."""
    out = []
    for c, down, _at in columns:
        if c not in expr:
            return None
        e = expr[c]
        out.append(f"{e} is null, {e}{' desc' if down else ''}")
    return ", ".join(out)


def _covered_materializations(st: State) -> list[str]:
    """The materializations the slice covers (4.2): those among its parts, those counting a stock or a flow among them, the
    one counting each goal's stock, and what each box holds (4.4). A union over the parts, so it never grows as parts
    are left out (L1)."""
    g, spec = st.g, st.a.spec
    f = st.sel.focus
    if f is not None and f.startswith("materialization.") and f in st.sel.parts:   # (materialization P: its focus, 7.2)
        return [f.split(".", 1)[1]]
    return materializations_of_parts(g, spec, A.covered(st))


def materializations_of_parts(g, spec, parts: set[str]) -> list[str]:
    """The materializations a set of parts covers: algebra.materializations_covered's, and the one counting each goal's stock."""
    more = set()
    for x in parts:
        n = g.nodes.get(x)
        gl = (getattr(spec, "goals", None) or {}).get(n.name) if n is not None and n.kind == "goal" else None
        if gl is not None and f"{gl.of.kind}.{gl.of.name}" in g.nodes:
            more.add(f"{gl.of.kind}.{gl.of.name}")
    return A.materializations_covered(g, set(parts) | more)


def _items_many(st: State, ks: list[str], steps: list[Step], i: int) -> tuple[R.Rows, int]:
    """``items`` on a slice covering several materializations (20.2, items(*)): each materialization's items, read as one
    materialization's are, merged newest first, at most ``ITEMS_MOST``; each row says its materialization."""
    got, took = [], None
    for k in ks:
        rows, t = _items(st, k, list(steps), i)
        for r in rows.rows:
            r.setdefault("materialization", k)
        got.append(rows)
        took = t if took is None else min(took, t)
    merged = _aggregates_merged(got)
    if merged is not None:
        return merged, took or 0
    cols: list[dict] = []
    for rows in got:
        cols += [c for c in rows.columns if c["name"] not in {x["name"] for x in cols}]
    if "materialization" not in {c["name"] for c in cols}:
        cols.insert(1, R.col("materialization", role="dim"))
    every = [r for rows in got for r in rows.rows]
    every.sort(key=lambda r: (r.get("last") is None, -(r.get("last") or 0) if isinstance(r.get("last"), (int, float))
                              else 0))
    totals = [(rows.doc or {}).get("total") if isinstance(rows.doc, dict) else None for rows in got]
    total = sum(t if isinstance(t, int) else len(rows.rows) for t, rows in zip(totals, got, strict=True))
    if len(every) > R.ITEMS_MOST:
        st.a.note(f"items: the newest {R.ITEMS_MOST:,} of {len(every):,} read (the most one query reads)")
    out = R.Rows("items", cols, every[:R.ITEMS_MOST], materialization=None, doc={"total": total})
    return out, took or 0


def _aggregates_merged(got: list) -> R.Rows | None:
    """Each materialization's items counted alike (``items | count by time``, asked of the item index a materialization at a
    time): one count of them all, each group's counts added; as rows they interleaved, two counts a bucket read as one
    line named ``count``. None when they are not all such counts (a mean or a bound does not add up)."""
    if not got or any(r.kind != "aggregate" or not isinstance(r.doc, dict) for r in got):
        return None
    doc = got[0].doc
    if any((r.doc.get("groups"), r.doc.get("measures")) != (doc.get("groups"), doc.get("measures")) for r in got):
        return None
    adds = all(m == "count" or m.startswith(("rate", "sum ", "count ")) for m in doc.get("measures") or [])
    if not adds:
        return None
    groups, measures = doc.get("groups") or [], doc.get("measures") or []
    by: dict = {}
    for rows in got:
        for r in rows.rows:
            k = tuple(r.get(g) for g in groups)
            if k not in by:
                by[k] = {**{g: r.get(g) for g in groups}, **{m: 0 for m in measures}}
            for m in measures:
                by[k][m] = (by[k][m] or 0) + (r.get(m) or 0)
    out = list(by.values())
    if doc.get("time"):
        out.sort(key=lambda r: r.get("time") or 0)
    return R.Rows("aggregate", got[0].columns, out, doc={**doc, "of": "items"})


def _slice_blocks(st: State, daemons: bool = False) -> list[str]:
    """The blocks a slice covers, each box opened (4.4): what runs, sessions, made and compared read (``daemons``:
    and its daemons, whose history is episodes too)."""
    g = st.g
    kinds = ("block", "daemon") if daemons else ("block",)
    return sorted({g.nodes[x].name for x in A.covered(st) if x in g.nodes and g.nodes[x].kind in kinds})


def _costs_within(st: State) -> None:
    """``costs`` reads the blocks and daemons the slice covers, boxes included (5.4 item 4). ``all``, and the top level
    as it starts (``$system`` there), cover all the data, so they keep a consumer the model no longer has: a block (or
    daemon) that is gone, its runs still on the record, is a row of its own by its name, its ``line`` none (no
    subsystem holds it) and its ``link`` its agent's page. A narrowed slice holds no part that is gone, so it keeps
    only the consumers it covers."""
    if st.rows is None or (A.whole(st) and not st.sel.internal):     # ((all; ergostat): every consumer)
        return
    g, sel = st.g, st.sel
    every = sel.start is None and not sel.narrowed and not sel.removed \
        and sel.restriction is None                  # (all, or the top level, unnarrowed: gone ones too)
    cov = A.covered(st)
    if (sel.top or sel.start is not None) and sel.internal and not sel.narrowed and not sel.removed \
            and st.a.spec is not None:
        # (a system's costs count everything inside it: its ergostat's own subsystems too, modelling's, left out of
        # its view since 2026-12-16 but drawn as their own line beside its own, as costs/overview.py draws them;
        # all, the user's systems, counts theirs alone)
        from ..fold import internal_below
        inner = internal_below(st.a.spec, sel.start)
        cov = cov | {x for x, ch in g.chains.items() if set(ch) & inner}
    blocks = {g.nodes[x].name for x in cov if x in g.nodes and g.nodes[x].kind == "block"}
    daemons = {g.nodes[x].name for x in cov if x in g.nodes and g.nodes[x].kind == "daemon"}

    def gone(r) -> bool:
        return every and f"{r.get('kind')}.{r.get('name')}" not in g.nodes
    st.rows.rows = [r for r in st.rows.rows if (r.get("kind") == "block" and r.get("name") in blocks)
                    or (r.get("kind") == "daemon" and r.get("name") in daemons) or gone(r)]


def _slice_cover(st: State, steps: list[Step], i: int) -> tuple[list[tuple[str, str]], int, bool]:
    """What a slice covers of the record, for ``events`` (4.2): its items' own events when it is narrowed to items
    (4.7); every event for ``all`` itself (4.5); else its blocks' (as sources) and the events of the materializations it
    covers (D3: a goal's include its stock's items'). A ``where via = block`` (or ``materialization``) right after keeps
    those of that kind (taken here: its count). Returns (what to read, the steps taken, whether it is every event)."""
    sel, g, b = st.sel, st.g, st.b
    via, took = None, 0
    if i + 1 < len(steps) and steps[i + 1].name == "where" and (v := _via(steps[i + 1].args["where"], b)) is not None:
        via, took = set(v), 1
    if sel.restriction is not None:                  # (item X: its own events, not its blocks', 4.7)
        return [("item", x) for x in sorted(sel.restriction)[:R.MOST_IDS]], took, False
    if A.whole(st) and via is None:
        return [], took, True
    cov = A.covered(st)
    blocks = [("block", g.nodes[x].name) for x in sorted(cov) if x in g.nodes and g.nodes[x].kind == "block"]
    if via is not None and not via & {"block", "materialization"}:
        raise QueryError("where via = block (its blocks' own events) or via = materialization (its materializations' "
                         "events) after events on parts", steps[i + 1].at)
    if via is not None and "block" not in via:
        blocks = []
    ks = [] if via is not None and "materialization" not in via else _covered_materializations(st)
    exprs = [("expr", e) for k in ks if (e := A.materialization_events(st.a.spec, k)) is not None]
    return blocks + exprs, took, False


# (the steps after one item's row that read it in its materialization: none for an id no materialization reads)
NEEDS_MATERIALIZATION = ("steps", "field", "stays", "follow", "numbers", "buckets", "refused", "spans", "relations",
                    "compare", "placed")


def _expand(st: State, s: Step, steps: list[Step], i: int) -> int:
    """The rows an expand step makes; how many of the steps after it it took in (a ``where`` the source answered)."""
    a, g, sel, b = st.a, st.g, st.sel, st.b
    prev = st.rows
    took = 0
    if prev is not None and prev.kind == "items" and prev.materialization is None and s.name in NEEDS_MATERIALIZATION and not (
            s.name == "spans" and any(r.get("materialization") for r in prev.rows)):   # (with's rows: each its own)
        st.rows = R.no_rows(s.name, steps[i + 1:])  # (an id no materialization reads: nothing folds it, so none)
        return 0
    if s.name == "fields" and prev is not None and prev.kind == "items":     # (one item's own fields, as one row)
        st.rows = R.own_fields(a, prev.materialization, _ids_of(prev))
        return 0
    if s.name in ("writers", "readers"):            # (an item's, after its row; a materialization's, after it: story 7)
        from . import node
        if prev is not None and prev.kind != "items":
            raise QueryError(f"{s.name} follows items (item I | items | {s.name}) or a materialization, not rows of {prev.kind}",
                             s.at)
        if prev is None and sel.item is not None:
            raise QueryError(f"{s.name} of one item follows its row: item I | items | {s.name}; of its materialization's "
                             f"items: materialization P | {s.name}", s.at)
        if prev is None:
            if not sel.parts:
                st.rows = R.no_rows(s.name, steps[i + 1:])
                return 0
            ks = _covered_materializations(st)
            if not ks:
                st.rows = R.no_rows(s.name, steps[i + 1:])
                return 0
            if s.name == "writers":                 # (several: the production chain, a row per writer and kind)
                st.rows = node.writers(a, None, ks[0], s.at) if len(ks) == 1 else node.writers_slice(a, ks, None, s.at)
            else:
                st.rows = node.readers(a, g, None, ks, s.at)
        elif s.name == "writers":
            several = len({str(r["id"]) for r in prev.rows if r.get("id") is not None}) > 1
            st.rows = node.writers_slice(a, None, prev, s.at) if several else node.writers(a, prev, prev.materialization,
                                                                                            s.at)
        elif len(prev.rows) > 1:                    # (several items: each one's readers, as one set, 5.4 item 7)
            if len(prev.rows) > R.MOST_IDS:
                raise QueryError(f"readers follows at most {R.MOST_IDS} items; these are {len(prev.rows)}: narrow "
                                 "them first (| where …, | first N)", s.at)
            merged, seen = None, set()
            for r in prev.rows:
                one = R.Rows(prev.kind, prev.columns, [r], materialization=r.get("materialization") or prev.materialization)
                got = node.readers(a, g, one, [], s.at)
                if merged is None:
                    merged = R.Rows("readers", got.columns, [], materialization=prev.materialization)
                for x in got.rows:
                    key = (x.get("id"), x.get("kind"), x.get("name"))
                    if key not in seen:
                        seen.add(key)
                        merged.rows.append(x)
            st.rows = merged
        else:
            st.rows = node.readers(a, g, prev, [], s.at)
        return 0
    if s.name == "associations":                    # (the materializations as entities and their links: story 9)
        from . import associations as AS
        if prev is not None and prev.kind == "items":
            st.rows = AS.item_associations(a, prev, s.at)
        elif prev is not None:
            raise QueryError(f"associations follows materializations ($system | where kind = materialization | associations) or "
                             f"one item's row (item I | items | associations), not rows of {prev.kind}", s.at)
        else:
            st.rows = AS.associations(a, g, sel.parts, s.at)
            st.rows.doc = {"start": sel.start}
        return 0
    if s.name in ("changes", "through"):            # (one item explored: its changes, the parts it passed through)
        from . import itemx
        from .node import _one
        if prev is not None and prev.kind != "items":
            raise QueryError(f"{s.name} follows one item: item I | {s.name}, or item I | items | {s.name}", s.at)
        item = _one(a, prev, s.name, s.at) if prev is not None else sel.item
        if prev is None and item is None:
            raise QueryError(f"{s.name} follows one item: item I | {s.name}", s.at)
        st.rows = (itemx.changes if s.name == "changes" else itemx.through)(a, g, item, sel.windowed)
        return 0
    if s.name == "lineage":                         # (one item's fields; several items', or kinds of thing's, summed)
        from . import node
        if prev is not None and prev.kind != "items":
            raise QueryError(f"lineage follows items (… | items | lineage) or kinds of thing (… | materializations | "
                             f"lineage), not rows of {prev.kind}", s.at)
        if prev is None and sel.item is not None:
            raise QueryError("lineage of one item follows its row: item I | items | lineage; of its materialization's "
                             "items: materialization P | lineage", s.at)
        if prev is None:
            ks = _covered_materializations(st) if sel.parts else []
            if not ks:
                st.rows = R.no_rows(s.name, steps[i + 1:])
                return 0
            st.rows = node.lineage_sum(a, None, ks, s.at)
        elif len({str(r["id"]) for r in prev.rows if r.get("id") is not None}) > 1:
            st.rows = node.lineage_sum(a, prev, None, s.at)
        else:
            st.rows = node.lineage(a, prev, s.at)
        return 0
    if s.name in ("next", "causes", "caused", "neighbours", "blocking"):   # (one item as a node: story 7)
        from . import node
        if prev is None or prev.kind != "items":
            raise QueryError(f"{s.name} follows one item's row: item I | items | {s.name}", s.at)
        st.rows = {"next": node.next_states, "causes": node.causes, "caused": node.caused,
                   "neighbours": node.neighbours, "blocking": node.blocking}[s.name](a, prev, s.at)
        return 0
    if s.name in ("states", "fields", "moves", "items", "kinds", "counted"):
        if prev is not None:
            raise QueryError(f"{s.name} follows a materialization, not rows of {prev.kind}", s.at)
        if s.name == "items" and sel.item is not None:     # item X | items: the item's own row, in its materialization
            if not sel.materializations:                  # (an item no materialization reads: its row, its readings said)
                st.rows = R.unmodelled(a, sel.item, steps[i + 1:])
                return 0
            st.rows, took = _items(st, sel.materializations[0], steps, i, sel.item)
            return took
        if not sel.parts:                            # none selected (a materialization the model has not yet): no rows,
            st.rows = R.no_rows(s.name, steps[i + 1:])   # the panel's empty words say why, never an error
            return 0
        ks = _covered_materializations(st)
        if not ks:                                   # (a slice no materialization is covered by: no rows, said, 5.4 item 3)
            st.rows = R.no_rows(s.name, steps[i + 1:])
            a.note(f"{s.name}: no materialization is covered by these parts (materialization NAME selects one)")
            return 0
        if s.name == "states":
            st.rows = R.states(a, ks)
        elif s.name == "counted":                    # (what in the model counts it, each with why: spec/footprint)
            st.rows = R.counted(a, g, ks)
        elif s.name == "items" and len(ks) > 1:      # items(*): the items of each materialization it covers (20.2)
            st.rows, took = _items_many(st, ks, steps, i)
        elif len(ks) > 1:
            raise QueryError(f"{s.name} follows one materialization; these parts hold {len(ks)} ({', '.join(ks)}): "
                             "narrow them first (materialization NAME)", s.at)
        elif s.name == "fields":
            st.rows = R.fields(a, ks[0])
        elif s.name == "moves":
            st.rows = R.moves(a, ks[0])
        elif s.name == "kinds":
            st.rows = R.kinds(a, ks[0])
        else:
            st.rows, took = _items(st, ks[0], steps, i)
    elif s.name == "steps" and prev is not None and prev.kind == "items":     # (an item's steps, as the model declares)
        st.rows = R.item_steps(a, prev.materialization, _ids_of(prev))
    elif s.name in ("steps", "funnel", "parts", "decisions", "crossings", "alarms", "proposals"):
        if prev is not None:
            raise QueryError(f"{s.name} follows a goal, not rows of {prev.kind}", s.at)
        if not sel.parts:
            st.rows = R.no_rows(s.name, steps[i + 1:])
            return 0
        gs = [x for x in sel.goals if f"goal.{x}" in sel.parts] or sorted(
            g.nodes[x].name for x in sel.parts if g.nodes[x].kind == "goal")
        if not gs:                                   # (no goal among these parts: none, said, never an error)
            st.rows = R.no_rows(s.name, steps[i + 1:])
            a.note(f"{s.name}: no goal among these parts (goal NAME selects one)")
            return 0
        st.rows = {"steps": R.steps, "funnel": R.funnel, "parts": R.loop_parts, "decisions": R.decisions,
                   "crossings": R.crossings, "alarms": R.alarms, "proposals": R.proposals}[s.name](a, gs)
    elif s.name == "costs":                          # (what the start system's work consumed, each consumer's)
        if prev is not None:
            raise QueryError(f"costs follows a system (its blocks' and daemons'), not rows of {prev.kind}", s.at)
        st.rows = R.costs(a, sel.start)
        _costs_within(st)
    elif s.name == "overlap":                        # how coupled a group's members are: a row a pair and sign
        if prev is not None:
            raise QueryError(f"overlap follows a group of slices, not rows of {prev.kind}", s.at)
        st.rows = A.overlap(st, s)
    elif s.name == "scopes":                         # the scope graph's parts that hold something selected
        if prev is not None:
            raise QueryError(f"scopes follows parts (the parts of each view they fall in), not rows of {prev.kind}", s.at)
        st.rows = R.scopes(a, g, scope_graph(st), sel.parts)
    elif s.name in ("loops", "feedback"):
        if prev is not None:
            raise QueryError(f"{s.name} follows parts (the feedback loops through them), not rows of {prev.kind}", s.at)
        st.rows = R.loops(a, g, sel.parts)
    elif s.name == "follow":
        if prev is None or prev.kind != "items":
            raise QueryError("follow follows items' relation: materialization NAME | items | follow FIELD", s.at)
        name = b.text(s.args["name"])
        if " " in name.strip():                      # (a relation as the relations step says it, its _ a space:
            from .related import ways                #  "pull requests", the relation pull_requests)
            under = "_".join(name.split())
            if not ways(a.spec, prev.materialization, name) and ways(a.spec, prev.materialization, under):
                name = under
        ids = _ids_of(prev)
        if len(ids) > R.MOST_ROWS:
            a.note(f"follow: from the first {R.MOST_ROWS:,} of {len(ids):,} items")
            ids = ids[:R.MOST_ROWS]
        plain = R.relation_of(a.spec, prev.materialization, name, s.args["name"].at)
        if plain is not None:                        # (a relation it declares, of one materialization: the links it holds)
            to, rel = plain
            st.followed = prev.materialization
            params = {"rel_materialization": prev.materialization, "rel_name": rel, **{f"rel_id{j}": x for j, x in enumerate(ids)}}
            inside = ", ".join(f":rel_id{j}" for j in range(len(ids))) or "null"
            within = ("l.id in (select k.target from item_links k where k.materialization = :rel_materialization "
                      f"and k.relation = :rel_name and k.id in ({inside}))", params)
            st.rows, took = _items(st, to, steps, i, within=within)
            return took
        # by its inverse (a session's task from the task's side: sessions), or naming several materializations: the items
        # it reaches, one lookup each (related.follow), of one materialization
        from .related import follow
        rows = [(x, r.get("materialization") or prev.materialization) for x, r in zip(ids, prev.rows, strict=False)]
        got, cut = follow(a, rows, name)
        ks = sorted({k for _, _, k in got if k})
        if len(ks) > 1:
            raise QueryError(f"follow {name} reaches items of {', '.join(ks)}: follow reads one materialization; "
                             f"with {name} keeps them all", s.args["name"].at)
        if cut:
            a.note(f"follow {name}: the first {len(got)} items it reaches")
        if not ks:
            st.rows = R.no_rows("items", steps[i + 1:])
            return 0
        params = {f"fol_id{j}": x for j, (_, x, _) in enumerate(got)}
        within = (f"l.id in ({', '.join(f':fol_id{j}' for j in range(len(got)))})", params)
        st.followed = prev.materialization
        st.rows, took = _items(st, ks[0], steps, i, within=within)
    elif s.name == "with":
        if prev is None or prev.kind != "items":
            raise QueryError("with follows items: item I | items | with runs, sessions", s.at)
        st.rows = R.with_related(a, prev, [b.text(v) for v in s.args["names"]], s.args["names"][0].at)
    elif s.name == "field":
        if prev is None or prev.kind != "items":
            raise QueryError("field turns items' list or map field into rows: materialization NAME | items | field FIELD "
                             "(a part of it: field review.findings)", s.at)
        st.rows = R.field_rows(a, prev.materialization, _ids_of(prev), b.text(s.args["path"]), s.args["path"].at)
    elif s.name == "stays":
        if prev is None or prev.kind != "items":
            raise QueryError("stays follows items: materialization NAME | items | stays", s.at)
        st.rows = R.stays(a, prev.materialization, _ids_of(prev))
    elif s.name == "sessions" and (prev.kind == "items" if prev is not None else sel.item is not None):
        # an item's AI sessions (item I | sessions; or its row's, items | sessions): a session itself, a run's
        # sessions, an agent's latest run's that started any (sessionlog.sessions_of: read by the run's id and the
        # agent's item, indexed, never the record through)
        # agent's item, indexed, never the record through); and the sessions that name it, by the relation a session
        # declares to it (a session's task: its inverse sessions, item_links), as items | follow sessions reaches them
        from ..sessionlog import sessions_of
        from ..spec.ir import SESSION
        from .related import follow
        whose = _ids_of(prev)[:R.MOST_IDS] if prev is not None else [sel.item]
        named = [(x, r.get("materialization") or prev.materialization) for x, r in zip(whose, prev.rows, strict=False)] \
            if prev is not None else [(sel.item, sel.materializations[0] if sel.materializations else None)]
        related = [x for _, x, k in follow(a, [(x, k) for x, k in named if k], "sessions")[0] if k == SESSION]
        ids = list(dict.fromkeys([*(x for i in whose for x in sessions_of(a.p.events, i)), *related]))
        st.rows = R.sessions(a, None, ids)
    elif s.name == "made":                           # (what the blocks' runs made: the items their events landed on)
        if prev is not None:
            raise QueryError(f"made follows blocks (where kind = block and name = NAME), not rows of {prev.kind}", s.at)
        st.rows = R.made(a, _slice_blocks(st))
    elif s.name == "compared":                       # (a role's comparisons on its move down the ladder, newest first)
        if prev is not None:
            raise QueryError(f"compared follows blocks (where kind = block and name = NAME), not rows of {prev.kind}", s.at)
        st.rows = R.compared(a, _slice_blocks(st))
    elif s.name == "episodes":                       # (a continuous block's history: spec/episodeitems.py)
        if prev is not None:
            raise QueryError(f"episodes follows blocks or daemons, not rows of {prev.kind}", s.at)
        st.rows = R.episodes(a, _slice_blocks(st, daemons=True), _pushed_id(steps, i, b))
        took = int(_pushed_id(steps, i, b) is not None)
    elif s.name == "runs" and prev is not None and prev.kind == "items":
        # the runs that touched these items (docs/proposals/items-drill-down.md, G6): the item index's run_links, each
        # run with its block (a lane), agent and rung; never the slice's runs
        if len(prev.rows) > R.MOST_IDS:
            raise QueryError(f"runs follows at most {R.MOST_IDS} items; these are {len(prev.rows)}: narrow them first "
                             "(| where ..., | first N)", s.at)
        from .related import runs_of
        got = runs_of(a, _ids_of(prev))
        st.rows = R.runs(a, None, list(dict.fromkeys(r for _, r in got))[:R.MOST_ROWS])
        took_ = {}
        for x, r in got:
            took_.setdefault(r, []).append(x)
        for r in st.rows.rows:                       # (the item it touched among these: its row's own)
            if r.get("item") is None and took_.get(r["id"]):
                r["item"] = took_[r["id"]][0]
    elif s.name in ("runs", "sessions"):
        if prev is not None:
            raise QueryError(f"{s.name} follows blocks{' or items' if s.name == 'sessions' else ''}, not rows of {prev.kind}", s.at)
        whole = s.name == "sessions" and A.whole(st)      # all | sessions: every session (the cover of all, 4.5)
        # a selection that kept no block (where kind = block, and nothing acts for a goal): none, never an error
        bs = None if whole else _slice_blocks(st)
        ids = _pushed_id(steps, i, b)
        st.rows = (R.runs if s.name == "runs" else R.sessions)(a, bs, ids)
        took = int(ids is not None)
    elif s.name == "moved":                          # each move as a row (21.5)
        if prev is not None and prev.kind != "items":
            raise QueryError(f"moved follows a materialization or items, not rows of {prev.kind}", s.at)
        if prev is not None:
            if len(prev.rows) > R.MOST_IDS:
                raise QueryError(f"moved follows at most {R.MOST_IDS} items; these are {len(prev.rows)}: narrow them "
                                 "first (| where …, | first N)", s.at)
            ks = sorted({str(r.get("materialization") or prev.materialization) for r in prev.rows if r.get("materialization") or
                         prev.materialization})
            st.rows, took = AG.moved(st, s, steps, i, ks, _ids_of(prev))
        else:
            ks = [sel.materialization] if sel.materialization else _covered_materializations(st)
            if not sel.parts or not ks:
                st.rows = R.no_rows("moved", steps[i + 1:])
                return 0
            st.rows, took = AG.moved(st, s, steps, i, ks, [sel.item] if sel.item else None)
    elif s.name == "events" and prev is None and i + 1 < len(steps) and AG.pushable(steps[i + 1], {"kind"}) and \
            all(m["fn"] in ("count", "rate") for m in steps[i + 1].args["measures"]) and \
            any(not g["time"] for g in steps[i + 1].args["by"]):
        # (a materialization's events counted by the kind of event that took them: its count table, 21.2)
        ks = [sel.materialization] if sel.materialization else _covered_materializations(st)
        st.rows = AG.events_counted(st, steps[i + 1], ks)
        took = 1
    elif s.name == "events":
        kept = 0                                     # (a where via = X right after events on a slice: taken here)
        whole_ = False
        if prev is None:
            about, kept, whole_ = _slice_cover(st, steps, i)
            if not about and not whole_:             # a selection that covers no event (5.4 item 3): none, said
                st.rows = R.Rows("events", [], [], log=[], doc={"total": 0, "how": "these parts cover no event"})
                return kept
        elif prev.kind in ("items", "sessions", "runs", "episodes", "made"):
            about = [("item", x) for x in (_ids_of(prev) if prev.kind != "made" else
                                           list(dict.fromkeys(str(r["item"]) for r in prev.rows)))]
            if not about:                            # none: no events, never every event
                st.rows = R.Rows("events", [], [], log=[], doc={"total": 0, "how": f"no {prev.kind} to read the events of"})
                return 0
        else:
            raise QueryError(f"events follows blocks, items or sessions, not rows of {prev.kind}", s.at)
        sessions = prev is not None and prev.kind == "sessions"      # a session's conversation: read whole
        # several items (or an item with what is related to it: with): each one's history, merged (its work log)
        worked = prev is not None and prev.kind == "items" and (len(about) > 1 or any(r.get("via") for r in prev.rows))
        terms, n, via = [], SESSION_EVENTS if sessions else 200, None
        j = i + 1 + kept
        while j < len(steps) and steps[j].name == "where":
            if worked and (v := _via(steps[j].args["where"], b)) is not None:
                via = v if via is None else [x for x in via if x in v]
            elif (t := R.event_terms(steps[j].args["where"])) is not None:
                terms.append(t)
            else:
                break
            j += 1
        took = j - i - 1
        rest = [x.name for x in steps[j:]]
        if "first" in rest and set(rest[:rest.index("first")]) <= {"sort"}:
            k = rest.index("first")
            sorts = [c for x in steps[j:j + k] for c in x.args["columns"]]
            if all(c[0] == "time" for c in sorts):
                n = max(1, steps[j + k].args["n"])
        n, offset = _paged(a, n)
        if worked:
            st.rows = R.work_log(a, prev.rows, prev.materialization, terms, min(n, 500), offset, via)
            st.rows.doc = {**(st.rows.doc or {}), "terms": terms}
            return took
        if whole_ and not terms and (got := A.whole_events(a, n, offset, sel.unexplained)) is not None:
            st.rows = got                            # (all | events: every event of the window, 4.5)
        else:
            if whole_:
                about = [("expr", "unexplained()" if sel.unexplained else "time >= 0")]
            elif sel.unexplained:
                terms = [*terms, "unexplained()"]
            st.rows = R.events(a, about or [], terms, n, whole=sessions, offset=offset)
        st.rows.doc = {**(st.rows.doc or {}), "about": [x for x in about or [] if x[0] != "expr"], "terms": terms}
    elif s.name in ("refused", "spans", "relations"):
        if prev is None or prev.kind != "items":
            raise QueryError(f"{s.name} follows one item's row: item I | items | {s.name}", s.at)
        if s.name == "spans":                        # (an item and, after with, its related items: a lane each)
            st.rows = R.item_spans(a, _ids_of(prev), s.at, {str(r["id"]): r["via"] for r in prev.rows if r.get("via")})
        else:
            st.rows = {"refused": R.refused, "relations": R.relations}[s.name](a, _ids_of(prev), s.at)
    elif s.name in ("compare", "placed"):
        if prev is None or prev.kind != "items":
            raise QueryError(f"{s.name} follows one item's row: item I | items | {s.name}", s.at)
        st.rows = (R.compare if s.name == "compare" else R.placed)(a, prev.materialization, _ids_of(prev), s.at)
    elif s.name in ("numbers", "buckets"):
        if prev is None or prev.kind != "items":
            raise QueryError(f"{s.name} follows one item's row: item I | items | {s.name}", s.at)
        named = None                                 # (numbers | where field = F: that field, from its first reading)
        if s.name == "numbers" and i + 1 < len(steps) and steps[i + 1].name == "where":
            c = steps[i + 1].args["where"]
            if c.op == "cmp" and c.prop == "field" and c.value[0] == "=" and not b.any(c.value[1]):
                named, took = b.text(c.value[1]), 1
        st.rows = R.numbers(a, prev.materialization, _ids_of(prev), s.at, named) if s.name == "numbers" else \
            R.buckets(a, prev.materialization, _ids_of(prev), s.at)
    elif s.name == "definition":
        if prev is not None:
            raise QueryError("definition follows a materialization, a block or a goal, not rows", s.at)
        # (materialization NAME, goal NAME: that one's own definition, never the blocks and parts its selection brings)
        named = {*([f"materialization.{sel.materialization}"] if sel.materialization else ()), *(f"goal.{x}" for x in sel.goals)}
        st.rows = R.definition(a, g, (named & sel.parts) or sel.parts)
    elif s.name == "attention":
        if prev is not None:
            raise QueryError("attention follows parts, not rows", s.at)
        st.rows = R.attention(a, g, sel)
    elif s.name == "assumptions":                   # what modelling assumed of them (docs/stories/21)
        if prev is not None:
            raise QueryError("assumptions follows parts (a materialization, a block), not rows", s.at)
        st.rows = R.assumptions(a, sel)
    elif s.name in ("assist", "questions"):         # an Inbox entry's role in assist: its candidate's help (assist.py)
        if prev is not None or sel.item is None:
            raise QueryError(f"{s.name} follows an Inbox entry: all | item $item | {s.name}", s.at)
        st.rows = (R.assist_rows if s.name == "assist" else R.question_rows)(a, sel.item)
    elif s.name == "turns":                         # each turn of a resident's sessions (resident/rounds.py)
        if prev is not None:
            raise QueryError("turns follows parts (a resident block), not rows", s.at)
        st.rows = R.turns(a, [x.split(".", 1)[1] for x in sorted(sel.parts) if x.startswith("block.")])
    elif s.name == "queue":                         # what waits for a resident's next turn (resident/batch.py)
        if prev is not None:
            raise QueryError("queue follows parts (a resident block), not rows", s.at)
        st.rows = R.queue(a, [x.split(".", 1)[1] for x in sorted(sel.parts) if x.startswith("block.")])
    elif s.name in ("happened", "forecast", "progress"):    # the perspectives (docs/stories/16 to 19)
        from . import perspectives as P
        st.rows = getattr(P, s.name)(st, s)
    elif s.name == "inbox":
        if prev is not None:
            raise QueryError("inbox follows parts, not rows", s.at)
        state, ids = None, None
        if i + 1 < len(steps) and steps[i + 1].name == "where":
            c = steps[i + 1].args["where"]
            if c.op == "cmp" and c.prop == "state" and c.value[0] == "=":
                state, took = b.text(c.value[1]), 1
            elif c.op == "cmp" and c.prop == "id" and c.value[0] == "=" and not b.any(c.value[1]):
                ids, took = [b.text(c.value[1])], 1
        st.rows = R.inbox(a, state, ids)
        _inbox_within(st, st.rows)
        _inbox_roots(st, st.rows)
    return took


def _via(c, b) -> list[str] | None:
    """The relations a ``where via = X`` (or ``via in (X, Y)``) after a work log's ``events`` keeps, asked of the items
    before they are read (so a page is of those rows alone); None for any other test."""
    if c.op == "cmp" and c.prop == "via" and c.value[0] == "=":
        return [b.text(c.value[1])]
    if c.op == "in" and c.prop == "via":
        return [b.text(v) for v in c.value]
    return None


OVER = (" over the window", " over window")      # a reading over the window, in a table's row: a series cell


def _over(c: str) -> str | None:
    """The reading a ``show R over window`` column names, or None."""
    return next((c[:-len(w)] for w in OVER if c.endswith(w) and len(c) > len(w)), None)


def _parts_rows(st: State) -> R.Rows:
    ids = st.order if st.order is not None else sorted(st.sel.parts)
    ids = [i for i in ids if i in st.sel.parts]
    named = st.sel.via is not None and "via" in (st.shown or ())
    if named:                                        # (via is the group's word, no reading of a part)
        was, st.shown = st.shown, [c for c in st.shown if c != "via"] or None
        try:
            got = _parts_rows_of(st, ids)
        finally:
            st.shown = was
    else:
        got = _parts_rows_of(st, ids)
    if named:
        # (a group at the start: which member holds each part, 9.1; Kusto's union withsource=; a column only when
        #  named, 21.10: a stat or a document of a union never draws a via it did not ask for)
        for r in got.rows:
            r["via"] = ", ".join(st.sel.via.get(r["id"]) or ())
        got.columns.append(R.col("via", role="dim", cls=R.LITERAL))
    return got


def _parts_rows_of(st: State, ids: list[str]) -> R.Rows:
    over = [c for c in st.shown or [] if _over(c) is not None]
    if not over:
        return R.part_rows(st.a, st.g, ids, st.shown, st.shown_at)
    got = R.part_rows(st.a, st.g, ids, [c for c in st.shown if c not in over], st.shown_at)
    for c in over:
        _series_column(st, got, c)
    order = ["id", *[c if c in over else R.ALIASES.get(c, c) for c in st.shown]]
    got.columns.sort(key=lambda x: order.index(x["name"]) if x["name"] in order else len(order))
    return got


def _series_column(st: State, rows: R.Rows, c: str) -> None:
    """``show R over window``: each part's reading R over the window in its row, a series cell (``{step, since,
    values}``: a sparkline), asked as ``as series`` asks it; a block's ``recorded`` (or ``a minute``) its events a
    step, from the record's index, all the blocks in one ask. A part with no series of R has none (null)."""
    from ..query.buckets import grid
    a, g = st.a, st.g
    reading = R.ALIASES.get(_over(c), _over(c))
    gr = grid(a.since, a.until, a.points)
    cell = lambda vs: None if vs is None else {"step": gr.step, "since": gr.times[0] if gr.times else a.since,  # noqa: E731
                                              "values": vs}
    nodes = [g.nodes[r["id"]] for r in rows.rows if r["id"] in g.nodes]
    if not any(reading in R.READINGS.get(n.kind, {}) or (n.kind == "goal" and reading == "u") for n in nodes) \
            and nodes and reading not in ("recorded", "a minute"):
        held = sorted({x for n in nodes for x in R.READINGS.get(n.kind, {})})
        raise QueryError(f"{reading} is not a reading of these parts over the window ({', '.join(held) or 'none'})",
                         st.shown_at.get(c))
    counted = {}
    blocks = [n.name for n in nodes if n.kind == "block"] if reading in ("recorded", "a minute") else []
    if blocks:
        end = a.until
        counted = a.counted(blocks, end - gr.step * gr.n, gr.step, gr.n, end) or {}
    for r in rows.rows:
        n = g.nodes.get(r["id"])
        if n is None:
            r[c] = None
        elif n.kind == "block" and reading in ("recorded", "a minute"):
            r[c] = cell((counted.get(n.name) or {}).get("points"))
        elif reading in R.READINGS.get(n.kind, {}) or (n.kind == "goal" and reading == "u"):
            got, _ = a.reading(n.id, f"{reading} over the window", _one_series, a, g, n, reading, gr)
            r[c] = cell(got)
        else:
            r[c] = None
    rows.columns.append(R.col(c, "series", "measure", R.COMPILED))


def _where(st: State, s: Step) -> None:
    cond = s.args["where"]
    if st.rows is None:
        g, a, b = st.g, st.a, st.b
        loops = a.snap.get("loops") if _needs_state(cond) else None
        reads: dict = {}

        def value(i, p_, at):
            try:
                return prop_of(g, a.spec, loops, i, p_, at)
            except QueryError:
                how = R.READINGS.get(g.nodes[i].kind, {}).get(R.ALIASES.get(p_, p_))
                if how is None:
                    if any(R.ALIASES.get(p_, p_) in rd for rd in R.READINGS.values()):
                        return None              # (a reading of another kind of part: not held by this one)
                    raise
                if (i, p_) not in reads:
                    reads[(i, p_)] = how[2](a, g.nodes[i])
                return reads[(i, p_)]
        kept = {i for i in st.sel.parts if test(cond, lambda p_, at, i=i: value(i, p_, at), b,
                                                lambda i=i: g.chains.get(i, []))}
        if kept != st.sel.parts:       # (a narrowing step: what it left is what is drawn, never the whole again)
            st.sel.narrowed = True
        st.sel.parts = kept
        return
    if st.rows.kind == "field" and not st.rows.rows:   # (a field no item holds yet: nothing to test)
        return
    names = set(st.rows.names()) | {k for r in st.rows.rows for k in r}

    def held(r):
        def value(p_, at):
            if p_ not in names:
                raise QueryError(f"{p_} is not a column of these rows ({', '.join(st.rows.names())})", at)
            return r.get(p_)
        return value
    doc = st.rows.doc if isinstance(st.rows.doc, dict) else {}
    if st.rows.kind == "neighbours" and doc.get("every") is not None:   # (all of them, kept beside the first rows:
        from .node import NEIGHBOURS                                     #  filtered too, so a where finds any of them)
        every = [r for r in doc["every"] if test(cond, held(r), st.b)]
        st.rows.doc = {**doc, "every": every, "total": len(every)}
        st.rows.rows = every[:NEIGHBOURS]
        st.a.notes[:] = [x for x in st.a.notes if not x.startswith("neighbours: the first ")]
        if len(every) > NEIGHBOURS:
            st.a.note(f"neighbours: the first {NEIGHBOURS} of {len(every)}")
        return
    st.rows.rows = [r for r in st.rows.rows if test(cond, held(r), st.b)]
    if st.rows.log is not None:
        keep = {r.get("seq") for r in st.rows.rows}
        st.rows.log = [e for e in st.rows.log if e.get("seq") in keep]


def _show(st: State, s: Step) -> None:
    cols = [c for c, _ in s.args["columns"]]
    at = {c: x for c, x in s.args["columns"]}
    if st.rows is None:
        st.shown, st.shown_at = cols, at
        return
    if st.rows.kind == "states" and cols in (["items"], ["stage", "items"]):   # its states over time (summed by
        st.shown = cols                                                         # stage): as series
        return
    if st.rows.kind == "field" and not st.rows.rows:   # (a field no item holds yet: its columns as shown, no rows)
        st.rows.columns = [R.col(c) for c in cols]
        st.shown = cols
        return
    if st.rows.kind == "fields" and any(c in (ITS_FIELDS, ITS_OTHER, ITS_CONTENT) for c in cols):
        _own_fields_shown(st, cols)                  # (an item's fields: its representative ones, or the others)
        return
    if s.args.get("bare") and st.rows.kind == "items":   # (linked items shown by what each names: their own
        cols = [c for c in cols if c != "id"]                #  id says no more)
    if s.args.get("its") and st.rows.kind == "items" and st.rows.rows:    # (its fields: one repeating its id left out)
        cols = [c for c in cols if c not in s.args["its"]
                or not all(r.get(c) is not None and str(r.get(c)) == str(r.get("id")) for r in st.rows.rows)]
    if s.args.get("numbers"):
        st.numbers = True
    _more_readings(st, cols, at, True)
    if "via" in cols and "via" not in st.rows.names() and any("via" in r for r in st.rows.rows):
        st.rows.columns.append(R.col("via", role="dim", cls=R.LITERAL))     # (a union's member, when named: 21.10)
    names = st.rows.names()
    # the row's own name (its category, its id) kept first; a field's rows are its elements: as shown
    keep_first = [n for n in names[:1] if n not in cols] if st.rows.kind != "field" and not s.args.get("bare") else []
    for c in cols:
        c2 = R.ALIASES.get(c, c) if c not in names else c
        if c2 not in names:
            raise QueryError(f"{c} is not a column of these rows ({', '.join(names)})", at[c])
    want = keep_first + [c if c in names else R.ALIASES[c] for c in cols]
    st.rows.columns = [next(x for x in st.rows.columns if x["name"] == n) for n in want]
    st.shown = cols


def _own_fields_shown(st: State, cols: list[str]) -> None:
    """``item I | items | fields | show its fields`` (its representative fields, node.representative) or ``show its
    other fields`` (every field it holds but those: story 6's G5, so a page's second box does not repeat its first),
    with any field named beside them; a field it does not hold is left out, never an error."""
    from .node import representative
    from .content import content_fields
    if not st.rows.rows:                             # (an item holding no field yet: nothing to show, said by its
        st.rows.columns, st.shown = [], []           #  panel's empty words)
        return
    rep, _inferred = representative(st.a, st.rows.materialization)
    names = st.rows.names()
    out: list[str] = []
    for c in cols:
        if c == ITS_FIELDS:
            out += [n for n in rep if n in names]
        elif c == ITS_CONTENT:
            got, inferred = content_fields(st.a.spec, st.rows.materialization)
            if inferred and got:
                st.a.note("its content: what each field is about inferred from the model (a field's about: says it)")
            out += [n for n in got if n in names]
        elif c == ITS_OTHER:
            out += [n for n in names if n not in rep and n not in cols]
        elif c in names:
            out.append(c)
    out = list(dict.fromkeys(out))
    st.rows.columns = [next(x for x in st.rows.columns if x["name"] == n) for n in out]
    st.rows.rows = [{n: r.get(n) for n in out} for r in st.rows.rows] if out else []
    st.shown = out


def _more_readings(st: State, cols: list[str], at: dict, columns: bool) -> None:
    """Readings the parts' rows do not carry yet, read for them (a ``sort`` or a ``show`` after the rows were made: any
    reading of the parts, never only the columns shown); with ``columns``, each a column too. One no part here holds is
    an error at its place, as a ``show`` says it."""
    rows = st.rows
    have = set(rows.names()) | (set() if columns else {k for r in rows.rows for k in r})
    want = [c for c in cols if c not in have and R.ALIASES.get(c, c) not in have and _over(c) is None]
    if rows.kind != "parts" or not want:
        return
    got = R.part_rows(st.a, st.g, [str(r["id"]) for r in rows.rows], want, at)
    by = {r["id"]: r for r in got.rows}
    for r in rows.rows:
        for c in want:
            r[R.ALIASES.get(c, c)] = by.get(r["id"], {}).get(R.ALIASES.get(c, c))
    if columns:
        rows.columns += [x for x in got.columns if x["name"] in {R.ALIASES.get(c, c) for c in want}]


def _sort(st: State, s: Step) -> None:
    if st.rows is None:                             # (on a slice: its parts ordered, still a slice, 5.4 item 2)
        st.rows = _parts_rows(st)
        try:
            _sort(st, s)
            st.order = [str(r["id"]) for r in st.rows.rows]
        finally:
            st.rows = None
        return
    if not st.rows.rows:                            # (nothing to sort: none there yet)
        return
    _more_readings(st, [c for c, _d, _at in s.args["columns"]], {c: at for c, _d, at in s.args["columns"]}, False)
    names = set(st.rows.names()) | {k for r in st.rows.rows for k in r}
    for c, down, at in reversed(s.args["columns"]):
        c = c if c in names else R.ALIASES.get(c, c)
        if c not in names:
            raise QueryError(f"{c} is not a column of these rows ({', '.join(st.rows.names())})", at)
        st.rows.rows.sort(key=lambda r, c=c: (r.get(c) is None, r.get(c) if not isinstance(r.get(c), list) else str(r.get(c))),
                          reverse=down)
        if down:                                    # (nulls last, either way)
            st.rows.rows.sort(key=lambda r, c=c: r.get(c) is None)
    if st.rows.log is not None:
        order = {r.get("seq"): k for k, r in enumerate(st.rows.rows)}
        st.rows.log.sort(key=lambda e: order.get(e.get("seq"), 0))


def _first(st: State, s: Step) -> None:
    if st.rows is None:                             # (on a slice: its first n parts, still a slice, 5.4 item 2)
        sel = st.sel
        ids = [x for x in (st.order if st.order is not None else sorted(sel.parts)) if x in sel.parts]
        if sel.first_of is None:
            sel.first_of = len(sel.parts)
        keep = ids[:s.args["n"]]
        if len(keep) < len(sel.parts):
            sel.narrowed = True
        sel.parts = set(keep)
        st.order = keep
        return
    doc = st.rows.doc if isinstance(st.rows.doc, dict) else {}
    if doc.get("total") is None and st.rows.log is None:
        st.rows.doc = {**doc, "total": len(st.rows.rows)}   # (first N of these: how many there were before the cut)
    st.rows.rows = st.rows.rows[:s.args["n"]]
    if st.rows.log is not None:
        st.rows.log = st.rows.log[:s.args["n"]]


def _unfiltered_steps(steps: list[Step], b) -> list[Step]:
    """The steps as answered: a ``where`` testing a variable that is all (or has none chosen) tests nothing of it, and a
    ``where`` left with nothing to test is no step (select.unfiltered)."""
    out = []
    for s in steps:
        if s.name == "show" and any(c.startswith("$") for c, _ in s.args["columns"]):
            # (a column a variable names: its value, the page's; none chosen, all or empty, no column)
            cols = []
            for c, at in s.args["columns"]:
                if c.startswith("$"):
                    v = b.values.get(c[1:])
                    if v is None or v is ALL or v == "":
                        continue
                    c = str(v)
                cols.append((c, at))
            if not cols:
                continue
            s = Step(s.name, s.at, {**s.args, "columns": cols})
        if s.name == "where":
            c = unfiltered(s.args["where"], b)
            if c.op == "true":
                continue
            if c is not s.args["where"]:
                s = Step(s.name, s.at, {**s.args, "where": c})
        out.append(s)
    return out


def _widens(steps: list[Step], i: int) -> bool:
    """``loops`` before a drawing (as dynamics, control, process) or a select step: today's widening, now the alias of
    ``loops through`` the parts so far, which narrows (6.2); before anything else it lists the feedback loops through
    them, a row each (rows.loops), the listing now called ``feedback`` (D2)."""
    nxt = steps[i + 1] if i + 1 < len(steps) else None
    if nxt is None:
        return False
    if nxt.name == "as":                         # (as table, a pivot ...: the listing; a drawing, a series: the slice)
        return nxt.args.get("shape") not in ROWS_SHAPES or bool(nxt.args.get("fork"))
    # (before a conversion: a listing could not be converted, so it is the narrowing loops through, never an error)
    return nxt.name in SELECT or nxt.name in A_SLICE or nxt.name == "loops" or nxt.name in EXPAND


ROWS_SHAPES = ("table", "pivot", "document", "distribution", "points", "graph", "schema")
A_SLICE = ("nouns", "quals", "loops through", "in", "group", *TIME, "as of", "unexplained")


def _loops_through(st: State, s: Step) -> None:
    """``loops through X``: the input ∩ every loop through X (6.2), X parts named or a sub-query's parts; ``loops``
    before a drawing (the old widening) is ``loops through`` the parts so far, which leaves them as they are."""
    sel = st.sel
    if st.rows is not None:
        raise QueryError("loops through narrows parts: it comes before the rows are expanded", s.at)
    if s.name == "loops":                         # (the old widening, kept one release as the alias of the rewrite
        # migrate.py writes, Q | loops -> start | loops through (Q): every loop through the parts, within the start)
        scope = (set(st.g.nodes) if sel.members is not None else           # (a group's start: what its members widened to)
                 start_parts(st.g, st.a.spec, sel.start, sel.top, stuck_of(st.a), own=sel.own)) - sel.removed
        sel.parts = A.loops_of(st, set(sel.parts)) & scope
        sel.widened = sel.narrowed = True
        sel.notes.append("loops before a drawing widens: it is written loops through X now (6.2)")
        return
    if "sub" in s.args:
        named, _items, _rows = A.sub_ids(st, s.args["sub"], s.at)
    else:
        named = {part_of(st.g, st.b, v) for v in s.args["parts"]}
    sel.parts &= A.loops_of(st, named)
    sel.narrowed = True


def _nouns(st: State, s: Step) -> None:
    """A plural noun and its words (7.1, 7.3): on a slice, the parts of those kinds for which the words hold; after a
    conversion, the rows of those kinds (``readers | goals``)."""
    if s.name == "nouns":
        cond = A.noun_cond(s.args["kinds"], s.args["quals"], s.at)
    else:
        cond = A.quals_cond(s.args["quals"], s.at)
    if st.rows is None and s.name == "quals":       # (words alone, in a group's member: false of a kind they do not fit)
        g, a, b = st.g, st.a, st.b
        loops = a.snap.get("loops") if _needs_state(cond) else None

        def holds(i):
            try:
                return test(cond, lambda p_, at, i=i: _value(st, i, p_, at, loops), b, lambda i=i: g.chains.get(i, []))
            except QueryError:
                return False
        st.sel.parts = {i for i in st.sel.parts if holds(i)}
        st.sel.narrowed = True
        return
    _where(st, Step("where", s.at, {"where": cond}))
    if st.rows is None:
        st.sel.narrowed = True


def _value(st: State, i: str, p_: str, at, loops):
    try:
        return prop_of(st.g, st.a.spec, loops, i, p_, at)
    except QueryError:
        how = R.READINGS.get(st.g.nodes[i].kind, {}).get(R.ALIASES.get(p_, p_))
        if how is None:
            raise
        return how[2](st.a, st.g.nodes[i])


def _in(st: State, s: Step) -> None:
    """``in (Q)``: the input ∩ what Q holds (9.3): its parts, or the parts its rows name."""
    if st.rows is not None:
        raise QueryError("in (…) narrows parts: it comes before the rows are expanded", s.at)
    parts, _items, _rows = A.sub_ids(st, s.args["sub"], s.at)
    st.sel.parts &= parts
    st.sel.narrowed = True


def _hoisted(steps: list[Step]) -> list[Step]:
    """A time step written after ``events`` (``all | events | during 5m``) narrows the window the events are read in:
    it is moved before the conversion, which reads within the slice's window (section 11)."""
    out = list(steps)
    for i, s in enumerate(steps):
        if s.name in TIME or s.name == "as of":
            j = i - 1
            while j >= 0 and (out[j].name in TIME or out[j].name in ("as of", "where")):
                j -= 1
            if j >= 0 and out[j].name == "events" and out.index(s) > j:
                out.remove(s)
                out.insert(j, s)
    return out


from .migrate import FOCUS_SHAPES, FOCUS_STEPS   # noqa: E402   (the focus rule, one list: doc section 16)


def _focus_kind(st: State) -> str | None:
    f = st.sel.focus
    return f.split(".", 1)[0] if f is not None and f in st.sel.parts else None


def _to_focus(st: State) -> None:
    """The slice narrowed to its focus: what a one-row answer, a reading or a focus-reading step after a singular reads
    (``goal X | crossings``, ``block B | runs``, ``goal X | show r, y | as series``)."""
    if st.sel.focus_of is None:                     # (the answer's part count stays the submodel's, as before)
        st.sel.focus_of = len(st.sel.parts)
    st.sel.parts = {st.sel.focus}
    st.order = [st.sel.focus]
    st.sel.narrowed = True


def _run(st: State, steps: list[Step]) -> None:
    """The steps, left to right, over one State (a slice, then rows)."""
    steps = _hoisted(steps)
    i = 0
    while i < len(steps):
        s = steps[i]
        before = len(st.sel.parts)
        if s.name in SELECT:
            _select(st, s)
        elif s.name in ("nouns", "quals"):
            _nouns(st, s)
        elif s.name == "loops through" or (s.name == "loops" and st.rows is None and _widens(steps, i)):
            _loops_through(st, s)
        elif s.name == "in":
            _in(st, s)
        elif s.name == "group":
            A.group_step(st, s, _run)
        elif s.name in TIME or s.name == "as of":
            A.time_step(st, s)
        elif s.name == "unexplained":
            if st.rows is not None:
                raise QueryError("unexplained narrows a slice's data: it comes before the rows are expanded", s.at)
            st.sel.unexplained = True
        elif s.name == "shared":
            A.shared(st, s)
        elif s.name in ("has", "lacks"):             # is a part there (21.4): the slice whole, or nothing
            AG.test_step(st, s)
        elif s.name == "aggregate":                  # count, sum … by … (21.2), over the rows read
            st.rows = AG.over_rows(st, s)
            st.shown = None
        elif s.name == "say":                        # a row of words (21.3)
            AG.say(st, s)
        elif s.name in EXPAND:
            if st.rows is None and s.name in FOCUS_STEPS.get(_focus_kind(st) or "", ()):
                _to_focus(st)                        # (a step that reads the singular's own: its focus, 7.2, 16)
            i += _expand(st, s, steps, i)
        elif s.name == "where":
            _where(st, s)
        elif s.name == "show":
            _show(st, s)
        elif s.name == "sort":
            _sort(st, s)
        elif s.name == "first":
            _first(st, s)
        if s.name != "first" and st.rows is None and len(st.sel.parts) != before:
            st.sel.first_of = None
        i += 1


def _page_slice(a: Asker, q: Query, values: dict) -> State:
    """``$slice``: the page's query (docs/proposals/model-algebra.md 12.6), its value the page's address
    (``/tasks/goals/X``, resolved by spec/routes.py) or a query's text; parsed on its own and evaluated first, never
    spliced into the panel's text, so what follows it reads the slice it is."""
    v = values.get("slice")
    if not isinstance(v, str) or not v.strip():
        raise unbound("slice", q.start.at)
    text = v
    if v.startswith("/"):
        from .slices import slice_of_address
        text = slice_of_address(a.spec, v)
        if text is None:
            raise QueryError(f"$slice: the page's address {v} names nothing here", q.start.at)
    try:
        inner = parse(text)
    except QueryError as e:
        raise QueryError(f"$slice ({text}) cannot be read: {e.reason}", q.start.at)
    if not isinstance(inner.start, Group) and inner.start.kind == "var" and inner.start.text == "slice" or any(
            s.name == "as" or s.name in EXPAND for s in inner.steps):
        raise QueryError(f"$slice is a page's slice ({text}): a system or all and the steps that narrow it, no "
                         "conversion and no as", q.start.at)
    return evaluate(a, inner, {**values, "slice": None, **({"system": values.get("system") or ""}
                                                             if "$system" in text else {})})


def evaluate(a: Asker, q: Query, values: dict) -> State:
    g = graph_of(a.model)
    b = Binding(values)
    if not isinstance(q.start, Group) and q.start.kind == "var" and q.start.text == "slice":
        st = _page_slice(a, q, values)               # (the page's query, evaluated first: 12.6)
        st.b = b                                     # ($slice bound in its sub-queries and members too: 21.10)
        st.text = q.text
        _run(st, _unfiltered_steps(q.steps, Binding(values)))
        return st
    if isinstance(q.start, Group):                   # a group at the start: the union of its members (9.1)
        st = A.group_start(a, g, b, q.start, values)
    else:
        sel = begin(q, g, a, b)
        a.start = sel.start
        a.top = sel.top         # (the start is the top level's view: a part from elsewhere says where, rows.elsewhere)
        st = State(a, g, b, sel)
    st.text = q.text
    _run(st, _unfiltered_steps(q.steps, b))
    return st


def _shape(q: Query, st: State) -> tuple[str, tuple[int, int] | None]:
    last = q.steps[-1] if q.steps else None
    if last is not None and last.name == "as":
        return last.args["shape"], last.at
    if st.rows is None:                  # (a slice its sort or first ordered: its parts as a table, as they always were)
        return ("table" if st.order is not None and any(x.name in ("sort", "first") for x in q.steps)
                else "dynamics"), None
    if st.rows.kind == "events":
        return "log", None
    if st.rows.kind == "definition":
        return "document", None
    return "table", None


# ---- one handler a shape
def as_table(st: State, at) -> dict:
    rows = st.rows if st.rows is not None else _parts_rows(st)
    names = rows.names()
    listed = rows.doc if isinstance(rows.doc, dict) else {}
    every = rows.rows
    if listed.get("total") is None:      # (a table's page, n from offset, its source did not cut: cut here, of them all)
        v = st.b.values
        try:
            n = int(v["n"]) if isinstance(v.get("n"), str) and v["n"] else None
            off = max(0, int(v["offset"])) if isinstance(v.get("offset"), str) and v["offset"] else 0
        except ValueError:
            n, off = None, 0
        if n is not None and n > 0:
            listed, every = {**listed, "total": len(rows.rows)}, rows.rows[off:off + n]
    return {"shape": "table", "columns": rows.columns, "rows": [[r.get(n) for n in names] for r in every],
            "total": listed["total"] if listed.get("total") is not None else len(rows.rows), "of": rows.kind,
            **({"hidden": listed["hidden"]} if listed.get("hidden") else {})}


def _goal_itself(st: State) -> str | None:
    """The goal a ``goal NAME`` chose, when its loop's parts (no rows) are asked as one row: a document is one row, and
    the one row of a goal's loop is the goal's own (the loop is kept wherever a loop is drawn or listed: as control, as
    dynamics, as table, as series, and the expand steps). None otherwise: one goal, its part still among those kept."""
    if st.rows is not None or len(st.sel.parts) <= 1:
        return None
    own = st.sel.focus if st.sel.focus is not None else f"goal.{st.sel.goals[0]}" if len(st.sel.goals) == 1 else None
    return own if own in st.sel.parts else None


def as_document(st: State, at) -> dict:
    own = _goal_itself(st)
    if own is not None:                   # (goal NAME | as document: the goal's own row, not its loop's)
        st.sel.parts, st.order = {own}, [own]
    rows = st.rows if st.rows is not None else _parts_rows(st)
    if rows.kind == "definition":
        d = rows.doc
        return {"shape": "document", "format": d["format"], "text": d["text"],
                "columns": [R.col("text", cls=R.LITERAL)], "rows": [[d["text"]]]}
    if not rows.rows:       # no part or item there (yet): no fields, the panel's empty words say why
        return {"shape": "document", "format": "fields", "value": {}, "columns": rows.columns, "rows": []}
    if len(rows.rows) != 1:
        fix = "| where name = '…'" if st.rows is None or rows.kind == "parts" else "| where id = '…'"
        raise QueryError(f"as document draws one row (a part's fields, a definition); these are {len(rows.rows)}: "
                         f"narrow them first ({fix})", at)
    names = rows.names()
    if (st.rows is None or st.shown is not None) and "id" not in (st.shown or []):
        names = [n for n in names if n != "id"]       # a part's or an item's id is the query's word, never its fields'
    value = {k: rows.rows[0].get(k) for k in names}
    return {"shape": "document", "format": "fields", "value": value,
            "columns": [c for c in rows.columns if c["name"] in names], "rows": [[value.get(n) for n in names]]}


def _paged(a: Asker, n: int) -> tuple[int, int]:
    """A log's page (its ``page``: asked with the page's words ``n`` and ``offset``): ``n`` events past the newest
    ``offset``; none asked, the step's own ``n`` from the newest."""
    def whole(k: str) -> int | None:
        v = (a.page or {}).get(k)
        return int(v) if isinstance(v, str) and v.isdigit() else None
    asked = whole("n")
    return (min(asked, 500) if asked else n), min(whole("offset") or 0, 100_000)


def as_log(st: State, at) -> dict:
    if st.rows is None or st.rows.log is None:
        raise QueryError("as log draws the record's events: expand to them first (| events)", at)
    doc = st.rows.doc or {}
    out = {"shape": "log", "events": st.rows.log, "total": doc.get("total"), "offset": doc.get("offset") or 0,
           "how": doc.get("how"), "profile": None,
           **{k: doc[k] for k in ("transcript_events", "rollup") if doc.get(k)}}
    if doc.get("work"):                              # (a work log: its sessions' rows, each one folded; via each)
        out.update({"profile": "work", "order": doc.get("order") or "newest", "cut": doc.get("cut")})
    elif any(str(e.get("item") or "").startswith("session/") or str(e.get("type") or "").startswith("claude.")
             for e in st.rows.log):
        out.update(transcript(st.rows.log, st.a.p))
    return out


def transcript(evs: list[dict], p=None) -> dict:
    """The *transcript* profile of a log (the Design Bible C18): a session's events oldest first, each ``claude.*`` one
    given its ``turn``, and each turn's tokens in and out (of them read from the cache), its model and its cost at that
    model's price (costs/prices.py: ``estimated``; none when the model is not priced). A turn starts at what the user
    said (a tool's result is not that) or at the next model call that carries its tokens; the events between are its
    thinking, text, calls and their results. ``session``: its model, and whether it still runs (no ``session.ran`` or
    ``session.failed`` among its events), and the block it ran for (``agent``); a session ergostat only watched
    (``observed_as``: Claude Code's own, ergostat/claude_watch.py, whose transcript is never copied) says so, with its
    turns, what it was asked and its last words, so the page never says it said nothing; a resident's session says so
    (``resident``: a message to it takes it up again when it ended). A resident's reply (an assistant's
    text ending in its protocol's JSON lines) is read as the wrapper reads it (``resident/protocol.py``): the message
    gets its ``reply`` (its words and its lines), each status line that became a claim its verdict (``_verdicts``)."""
    from ..costs.prices import estimate
    evs = [_replied(e) for e in sorted(evs, key=lambda e: e.get("seq") or 0)]
    model = state = agent = None
    resident = False
    seen: dict = {}
    for e in evs:
        d = e.get("data") if isinstance(e.get("data"), dict) else {}
        if e.get("type") == "session.started":
            model, state, agent = d.get("model") or model, "running", d.get("block") or agent
            resident = resident or bool(d.get("resident"))
        elif e.get("type") in ("session.ran", "session.failed", "session.lost"):
            state = str(e["type"]).split(".", 1)[1]
            model = d.get("model") or model
        if str(e.get("type") or "").startswith("session."):
            seen.update({k: d[k] for k in ("observed_as", "turns", "prompt", "said", "model") if d.get(k) not in (None, "")})
    model = model or seen.get("model")
    observed = {"observed": {k: seen[k] for k in ("observed_as", "turns", "prompt", "said") if k in seen}} \
        if seen.get("observed_as") else {}
    turns: list[dict] = []
    cur: dict | None = None
    for e in evs:
        t = str(e.get("type") or "")
        if not t.startswith("claude.") or t == "claude.other":
            continue
        d = e.get("data") if isinstance(e.get("data"), dict) else {}
        said = t == "claude.message" and any(m.get("role") == "user" and not m.get("meta")
                                             for m in d.get("messages") or () if isinstance(m, dict))
        tokens = isinstance(d.get("tokens_in"), (int, float))
        if cur is None or said or (tokens and cur["tokens_in"] is not None):
            cur = {"turn": len(turns) + 1, "seq": e.get("seq"), "time": e.get("time"), "tokens_in": None,
                   "tokens_out": None, "cache_read": None, "model": model, "cost": None}
            turns.append(cur)
        e["turn"] = cur["turn"]
        if tokens:
            u = d.get("usage") if isinstance(d.get("usage"), dict) else {}
            cur["tokens_in"], cur["tokens_out"] = int(d["tokens_in"]), int(d.get("tokens_out") or 0)
            read, wrote = int(u.get("cache_read") or 0), int(u.get("cache_write") or 0)
            cur["model"] = u.get("model") or model
            cur["cache_read"] = read if "cache_read" in u else None
            cur["cost"] = estimate(cur["model"], {"input": max(0, cur["tokens_in"] - read - wrote), "cache_read": read,
                                                  "cache_write": wrote, "output": cur["tokens_out"]})
            if cur["cost"] is not None:
                cur["cost"] = round(cur["cost"], 6)
    if p is not None:
        _verdicts(p, evs)
        from .. import chatnotes
        evs = chatnotes.annotate(p, evs)               # the notes in its margin (chatnotes.py)
        chatnotes.frames(p, evs, turns)                # what it held, a frame over its turns
    return {"profile": "transcript", "order": "oldest", "events": evs, "turns": turns,
            "session": {"model": model, "state": state, "running": state == "running",
                        **({"agent": agent} if agent else {}), **({"resident": True} if resident else {}), **observed}}


def _replied(e: dict) -> dict:
    """An event whose assistant's words end in a resident's protocol lines, each such message given its ``reply``
    (a copy: the record's own event is not changed)."""
    d = e.get("data")
    if not str(e.get("type") or "").startswith("claude.") or not isinstance(d, dict) or not d.get("messages"):
        return e
    from ..resident import protocol
    msgs, changed = [], False
    for m in d["messages"]:
        r = protocol.reply(str(m.get("text") or "")) if isinstance(m, dict) and m.get("role") == "assistant" else None
        msgs.append({**m, "reply": r} if r else m)
        changed = changed or bool(r)
    return {**e, "data": {**d, "messages": msgs}} if changed else e


def _verdicts(p, evs: list[dict]) -> None:
    """Each status line that named a state (so became a claim, ``resident/wrapper.py`` ``translate``) given the claim
    and its verdict: verified, contradicted, unchecked, or made (not checked yet). A claim is known by the message that
    made it (its ``said_in``, the message's id, which the line's message keeps: ``mid``) and the item it is about; a
    claim made before claims kept it, by its session's same words about the same item, the first not yet taken."""
    from ..claims.record import stored
    from ..resident import protocol
    wanted = [(m, ln) for e in evs for m in (e.get("data") or {}).get("messages") or () if isinstance(m, dict)
              for ln in ((m.get("reply") or {}).get("lines") or ()) if ln.get("kind") == "status" and ln.get("state")]
    if not wanted:
        return
    sessions = {str(e.get("item")) for e in evs if str(e.get("item") or "").startswith("session/")}
    times = [e.get("time") for e in evs if isinstance(e.get("time"), (int, float))]
    since = min(times, default=None)
    byid: dict[tuple, dict] = {}
    byk: dict[tuple, list[dict]] = {}
    for c in sorted(stored(p, since=since - 5 if since else None).values(), key=lambda c: c.get("time") or 0):
        if c.get("session") in sessions:
            about = (c.get("about") or {}).get("item") or (c.get("about") or {}).get("text")
            if c.get("said_in"):
                byid[(c["said_in"], about)] = c
            else:
                byk.setdefault((about, c.get("says")), []).append(c)
    for m, ln in wanted:
        c = byid.get((m.get("mid"), ln["item"])) if m.get("mid") else None
        if c is None:
            got = byk.get((ln["item"], protocol.words(ln["item"], ln)))
            c = got.pop(0) if got else None
        if c is not None:
            ln.update(claim=c["id"], verdict=c.get("state") or "made", **({"run": c["run"]} if c.get("run") else {}))


def as_distribution(st: State, at) -> dict:
    if st.rows is None:
        raise QueryError("as distribution spreads one number of rows: expand to rows and show it (| runs | show cost)", at)
    nums = [c["name"] for c in st.rows.columns if c.get("type") in ("number", "duration")]
    want = [c for c in (st.shown or []) if c in nums] or nums
    if not want:
        raise QueryError(f"as distribution spreads a number, and these rows hold none ({', '.join(st.rows.names())})", at)
    c = want[0]
    vals = [float(r[c]) for r in st.rows.rows if isinstance(r.get(c), int | float)]
    nulls = sum(1 for r in st.rows.rows if r.get(c) is None)
    unit = next((x.get("unit") or "" for x in st.rows.columns if x["name"] == c), "")
    # (its buckets for the Bars and a table's cell; its values, a bounded sample of at most the rows read, for the
    #  Distribution's histogram and box plot: the form ``samples``, as query/shaped.py's category spread answers it)
    out = {"shape": "distribution", "kind": "buckets", "form": "samples", "of": c, "n": len(vals), "nulls": nulls,
           "distinct": len(set(vals)), "rows": [], "unit": unit,
           "x": {"type": "category", "label": c, "unit": "", "scale": "category", "distribution": True},
           "series": [{"name": c, "xs": [c] * len(vals), "values": sorted(vals), "ids": None,
                       **({"box": spread_box(vals)} if vals else {})}]}
    if vals:
        lo, hi = min(vals), max(vals)
        k = 10 if hi > lo else 1
        w = (hi - lo) / k or 1.0
        counts = [0] * k
        for v in vals:
            counts[min(k - 1, int((v - lo) / w))] += 1
        out["rows"] = [[lo + i * w, lo + (i + 1) * w, counts[i]] for i in range(k)]
        s = sorted(vals)
        out["stats"] = {"min": s[0], "median": s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2,
                        "max": s[-1]}
    return out


def _series_of(a: Asker, text_: str) -> list[list]:
    got = a.promql(text_)
    return [[s.get("name"), s.get("values")] for s in (got or {}).get("series") or []] if got else []


def as_series(st: State, at) -> dict:
    a, g = st.a, st.g
    from ..query.buckets import grid
    gr = grid(a.since, a.until, a.points)
    out: list[dict] = []
    empty = [None] * gr.n
    if st.rows is not None:
        if st.rows.kind == "states" and (st.shown or ["items"]) in (["items"], ["stage", "items"]):
            return _states_series(st, gr, at)
        if st.rows.kind == "events":
            return _counted_series(st, gr, at)
        if st.rows.kind in ("numbers", "buckets"):
            return _own_series(st)
        if st.rows.kind == "costs":
            return _costs_series(st, at)
        if (got := AG.rows_series(st, at)) is not None:      # (rows with a time and numbers: 21.6)
            return got
        raise QueryError(f"as series: rows of {st.rows.kind} have no series (a part's readings over the window do)", at)
    shown = st.shown
    for i in sorted(st.sel.parts):
        n = g.nodes[i]
        cols = [R.ALIASES.get(c, c) for c in shown] if shown else [R.SERIES_OF.get(n.kind)] if n.kind in R.SERIES_OF else []
        if n.kind == "goal" and any(c in RESPONSE for c in cols):
            out += _response(a, g, n, [c for c in cols if c in RESPONSE], gr)
            continue
        for c in cols:
            if c not in R.READINGS.get(n.kind, {}) and not (n.kind == "goal" and c == "u"):
                continue
            got, role = a.reading(n.id, f"{c} over the window", _one_series, a, g, n, c, gr)
            how = None
            if got is None and n.kind == "flow" and c == "rate":   # no sensor's series: how the chart knew it
                got, how = _flow_rate(a, n.name, gr)
            out.append({"name": f"{n.name} {c}" if len(cols) > 1 or shown else n.name, "part": n.id,   # (words, not its id)
                        "reading": c, **({"how": how} if how else {}),
                        "values": got if got is not None else empty, "role": role, "kind": role,
                        # (a level's unit as the model declares it: what split: unit panes it by, each headed with it)
                        **({"unit": n.props["unit"]} if role == "level" and n.props.get("unit") else {}),
                        **({"unit": "objects"} if n.kind == "materialization" else {}),
                        **({"unit": _flow_unit(a, n.name)} if n.kind == "flow" and _flow_unit(a, n.name) else {}),
                        **({} if got is not None else {"note": "no series"})})
    if not out and not st.sel.parts:              # none of what it asks for is in the model yet: not measurable yet
        return {"shape": "series", "times": gr.times, "step": gr.step, "series": [], "unit": "",
                "empty": "not measurable yet: the model has none of the parts it asks for"}
    if not out and not shown:                     # (a slice whose parts read nothing over time: none, never an error)
        return {"shape": "series", "times": gr.times, "step": gr.step, "series": [], "unit": "",
                "empty": "none of these parts has a reading over the window"}
    if not out:
        raise QueryError("as series: none of these parts has a reading over the window (stocks, flows, sensors, "
                         "valves, goals' r, y and u, blocks' spend and agreement share, budgets)", at)
    if a.candles:
        return {"shape": "series", "times": gr.times, "step": gr.step, "series": _candled(st, out, gr), "unit": "",
                "roles": list(CANDLE)}
    return {"shape": "series", "times": gr.times, "step": gr.step, "series": out, "unit": ""}


COST_SERIES = {"spend": ("usd", "per_hour", "$/h", "rate"), "cpu": ("cpu", "cores", "cores", "rate"),
               "memory": ("memory", "peak_mb", "MB", "level")}


def _costs_series(st: State, at) -> dict:
    """What a system's work consumed over the window, a series a line (its own, and each internal subsystem's beside
    it): ``show spend`` its AI spend an hour, ``show cpu`` the cores its runs and daemons used, ``show memory`` the
    largest peak resident memory of any one (costs/overview.py, as the costs panel read it)."""
    got = st.rows.doc or {}
    shown = [c for c in (st.shown or ["spend"]) if c in COST_SERIES]
    if len(shown) != 1:
        raise QueryError("as series of costs draws one of spend, cpu or memory: | costs | show cpu | as series", at)
    res, key, unit, kind = COST_SERIES[shown[0]]
    times, step = got.get("times") or [], got.get("size")
    r = got.get(res) or {}
    if res != "usd" and not r.get("measured", True):
        return {"shape": "series", "times": times, "step": step, "series": [], "unit": unit, "empty": r.get("why")}
    own = got.get("system") or "its own"
    out = [{"name": g or own, "part": None, "reading": shown[0], "values": vals, "role": kind, "kind": kind, "unit": unit}
           for g, vals in (r.get(key) or {}).items()]
    return {"shape": "series", "times": times, "step": step, "series": out, "unit": unit}


def _own_series(st: State) -> dict:
    """One item's numbers (a level series a field, each over its own changes, in its unit) or its events' buckets (a
    count series a kind, over the buckets): series over their own times, not the window's grid (a Time chart draws
    them with ``range: series``)."""
    rows, by = st.rows.rows, {}
    numbers = st.rows.kind == "numbers"
    for r in rows:
        by.setdefault(r["field" if numbers else "kind"], []).append(r)
    times = sorted({r["time"] for r in rows})
    out = [{"name": name, "times": [r["time"] for r in rs], "values": [r["value"] for r in rs], "role": "level",
            "kind": "level", "unit": rs[0].get("unit") or ""} for name, rs in by.items()] if numbers else \
        [{"name": name, "times": times, "values": [{r["time"]: r["events"] for r in rs}.get(t, 0) for t in times],
          "role": "count", "kind": "count", "unit": "events"} for name, rs in by.items()]
    step = rows[0]["size"] if rows and not numbers else None
    return {"shape": "series", "times": times, "step": step, "series": out, "unit": "" if numbers else "events",
            **({} if out else {"empty": "no numeric field has changed twice" if numbers else "no events"})}


CANDLE = {"open": "first_over_time", "high": "max_over_time", "low": "min_over_time", "close": "last_over_time",
          "count": "count_over_time"}


def _candled(st: State, out: list[dict], gr) -> list[dict]:
    """Each series a compiled PromQL one reads (a stock's, a flow's, a sensor's, a valve's, a goal's y, a block's
    spend, a budget's spent) as candles: each bucket's open, high, low and close and how many readings it held, worked
    out by VictoriaMetrics (``first_over_time`` and the rest over the bucket's step: one query each, kept in
    ``compiled``), as query/sources.py ``series_candles`` reads a series'. A goal's r (literal), e and u (from the
    record) have none, and are left as they are."""
    a, g = st.a, st.g
    for s in out:
        n = g.nodes.get(s.get("part") or "")
        c = R.ALIASES.get(s.get("reading") or "", s.get("reading") or "")
        if n is None or (n.kind == "goal" and c != "y") or n.kind not in ("stock", "auxiliary", "flow", "goal", "sensor",
                                                                         "valve", "block", "budget"):
            continue
        got: dict = {}
        for role, fn in CANDLE.items():
            a.rollup = fn
            try:
                got[role], _ = a.reading(n.id, f"{c} {role} each bucket", _one_series, a, g, n, c, gr)
            finally:
                a.rollup = None
        if got["close"] is not None:
            s.update({k: v or [None] * gr.n for k, v in got.items()})
    return out


def _states_series(st: State, gr, at) -> dict:
    """A materialization's items in each of its states (the rows ``where`` left) over the window, a level a state in the
    states' order (role ``level``: a Time chart stacks them as it is told), from the materialization's spans in the item
    index (rows.states_series: bound, the window's moves only, never the record)."""
    a = st.a
    if not st.rows.rows:                             # (no materialization selected, or none of its states left)
        return {"shape": "series", "times": gr.times, "step": gr.step, "series": [], "unit": "items",
                "empty": _no_states(a, st.rows.materialization)}
    ks = list(dict.fromkeys(r.get("materialization") or st.rows.materialization for r in st.rows.rows))
    if len(ks) > 1:
        raise QueryError("as series draws one materialization's states over time; these rows hold "
                         f"{len(ks)} ({', '.join(ks)})", at)
    wanted = [r["state"] for r in st.rows.rows]
    got = a.reading(f"materialization.{ks[0]}", "items in each state over the window", R.states_series, a, ks[0], wanted,
                    gr.times)
    empty = [None] * gr.n
    names, of = wanted, {s: [s] for s in wanted}
    if st.shown == ["stage", "items"]:               # summed by stage (waiting, working, stopped, done), in that order
        by = {r["state"]: r.get("stage") or "working" for r in st.rows.rows}
        names = [g for g in R.STAGES if g in by.values()]
        of = {g: [s for s in wanted if by[s] == g] for g in names}

    def values(name: str) -> list:
        if got is None:
            return empty
        return [float(sum(v)) for v in zip(*(got.get(s) or [0.0] * gr.n for s in of[name]), strict=True)]
    out = [{"name": x, "part": f"materialization.{ks[0]}", "reading": "items", "role": "level", "kind": "level",
            "values": values(x), **({} if got is not None else {"note": "no series"})} for x in names]
    held = [x for x in out if any(v for v in x["values"] if v is not None)]    # (a state none was in: not drawn)
    if got is not None and not held:                 # none of its items in these states: said why, never a flat 0
        return {"shape": "series", "times": gr.times, "step": gr.step, "series": [], "unit": "items",
                "empty": f"none of {ks[0]}'s items was in {'these states' if len(wanted) > 1 else wanted[0]} in "
                         "the window"}
    return {"shape": "series", "times": gr.times, "step": gr.step, "series": held if got is not None else out,
            "unit": "items"}


def _no_states(a, k: str | None) -> str:
    """Why a materialization's states over time have nothing to draw: none selected, its state field undeclared (text with
    no values: which band is which is not known), or no states."""
    if not k:
        return "not measurable yet: no state of a materialization to count"
    kind = (getattr(a.spec, "items", None) or {}).get(k)
    if kind is not None and not getattr(kind, "states", None) and "state" in (getattr(kind, "declared", None) or ()):
        return (f"not measurable yet: {k}'s states are not declared (its state field is text, with no values), so they "
                "are not drawn over time; give the state field its values, its first where an item starts")
    if kind is not None and getattr(kind, "states", None):
        return f"none of {k}'s states is left to count"
    return f"not measurable yet: {k} has no states"


def _counted_series(st: State, gr, at) -> dict:
    """A block's events (as a source) as a series: how many it recorded a step, a series a block (kind count), from
    the record's index (eventquery.by_source), never the record."""
    doc = st.rows.doc or {}
    if doc.get("how") in ("no block selected here", "these parts cover no event"):   # (none: no series, no error)
        return {"shape": "series", "times": gr.times, "step": gr.step, "series": [], "unit": "events"}
    blocks = [name for kind, name in doc.get("about") or [] if kind == "block"]
    if not blocks or len(blocks) != len(doc.get("about") or []):
        raise QueryError("as series counts blocks' events (as sources): | where kind = block | events | as series", at)
    if doc.get("terms"):
        raise QueryError("as series counts each block's events whole: a where on them is not counted yet", at)
    end = st.a.until                      # (the last point holds the newest events: those of the step to now)
    got = st.a.counted(blocks, end - gr.step * gr.n, gr.step, gr.n, end)
    out = []
    for b in blocks:                      # (a block with no event recorded by the window's end: no series, no dashes)
        bs = (got or {}).get(b, {}).get("points")
        if bs and any(v is not None for v in bs):
            out.append({"name": b, "part": f"block.{b}", "reading": "recorded", "values": bs, "role": "count",
                        "kind": "count"})
    return {"shape": "series", "times": gr.times, "step": gr.step, "series": out, "unit": "events"}


RESPONSE = ("r", "y", "e", "u")           # a goal's time response: setpoint, measurement, error, the controller's output


def _response(a: Asker, g: ModelGraph, n, cols: list[str], gr) -> list[dict]:
    """A goal's time response, each reading asked a series of its own role (``r``, ``y``, ``e``, ``u``: the Time
    chart's response mode, the component sheets' C3). ``r`` carries the band where the goal is met (``lo``/``hi``,
    null unbounded: its setpoint and tolerance, as Goal.status reads them); ``e`` is r − y as the goal's setpoint
    reads it (one-sided: 0 on a limit's met side, Setpoint.error); ``u`` is the changes its controller made in each
    bucket (valve openings) with ``effort``, the runs of the blocks that act for it (when the controller ran)."""
    from ..spec.ir import Setpoint
    m = a.model
    sp = Setpoint.parse(n.props.get("hold") or "")
    tol = float(n.props.get("tolerance") or 0.0)
    holds = m.controllers[n.name].holds if n.name in m.controllers else None
    unit = ((g.nodes.get(f"stock.{holds}") or g.nodes.get(f"auxiliary.{holds}")
             or SimpleNamespace(props={})).props.get("unit") or "") if holds else ""
    empty = [None] * gr.n
    r, _ = _one_series(a, g, n, "r", gr)
    y, _ = _one_series(a, g, n, "y", gr) if {"y", "e"} & set(cols) else (None, "level")
    out = []
    for c in cols:
        row: dict = {"name": f"{n.id} {c}", "part": n.id, "reading": c, "role": c,
                     "kind": "count" if c == "u" else "level", "unit": "" if c == "u" else unit}
        if c == "r":
            row["values"] = r if r is not None else empty
            if sp is not None:
                v = sp.value
                lo, hi = {"<=": (None, v + tol), "<": (None, v + tol), ">=": (v - tol, None),
                          ">": (v - tol, None)}.get(sp.op, (v - tol, v + tol))
                row["band"] = {"lo": lo, "hi": hi, "hold": n.props.get("hold")}
        elif c == "y":
            row["values"] = y if y is not None else empty
        elif c == "e":
            rs = r or empty
            row["values"] = [None if yv is None or sp is None else sp.error(float(yv), rs[k] if k < len(rs) else None)
                             for k, yv in enumerate(y or empty)]
        else:
            got, _ = _one_series(a, g, n, "u", gr)
            row["values"] = got if got is not None else empty
            row["effort"] = _effort(a, g, n)
        if all(v is None for v in row["values"]) and c != "u":
            row["note"] = "no series"
        out.append(row)
    return out


def _effort(a: Asker, g: ModelGraph, n) -> list[dict]:
    """When the goal's controller ran: the runs (``ergostat.run`` items, by their id range) in the window of the
    blocks that fill its controller or its valves, each ``start``, ``end`` (null: still running), ``block``,
    ``outcome`` and ``id``."""
    m = a.model
    roles = [f"controller.{n.name}", *(f"valve.{v}" for v in (m.controllers[n.name].drives if n.name in m.controllers
                                                                 else ()))]
    blocks = sorted({g.nodes[s].name for x in roles for s, _e in g.neighbours(x, ("fills",), "in")})
    if not blocks:
        return []
    got = R.runs(a, blocks)
    return [{"start": r["started"], "end": r["ended"], "block": r["block"], "outcome": r.get("outcome"), "id": r["id"]}
            for r in got.rows if r.get("started") is not None and (r["ended"] is None or r["ended"] >= a.since)
            and r["started"] <= a.until]


def _flow_unit(a: Asker, flow: str) -> str:
    """A flow's rate's unit, as the chart said it: its own unit (else its stock's) an hour, ``tasks/h``."""
    f = a.model.flows.get(flow)
    if f is None:
        return ""
    stock = a.model.stocks.get(f.target or f.source or "")
    unit = f.unit or (stock.unit if stock else "")
    return f"{unit}/h" if unit and unit != "1" else ""


def _flow_rate(a: Asker, flow: str, gr) -> tuple[list | None, str | None]:
    """A flow no sensor's series reads, as the chart read it (series.rate): its items moving (the item index's moves
    over the window), its valves' openings (the window's), its declared rate, else its stock's changes; per hour on
    the query's grid, and how it was known. Bounded by the window: never a scan of the record."""
    if getattr(a, "dry", False) or flow not in a.model.flows:
        return None, None
    from .. import series as S
    end = min(a.until, gr.start + gr.n * gr.step)  # (the grid's steps, its last ending now: never a rate of the future)
    got = S.rate(a.p, flow, end - gr.n * gr.step, end, gr.n)
    if got is None:
        return None, None
    return [None if v is None else round(v, 6) for v in got[0]], got[1]


def _one_series(a: Asker, g: ModelGraph, n, c: str, gr) -> tuple[list | None, str]:
    """A part's reading over the window: a compiled PromQL series (each sensor's), a goal's r (literal), its u (valve
    openings in each bucket, compiled events); None: computed only, no series."""
    m = a.model
    if n.kind in ("stock", "auxiliary", "flow") or (n.kind == "goal" and c == "y"):
        part = n.name if n.kind != "goal" else (m.controllers[n.name].holds if n.name in m.controllers else None)
        sensors = sorted(s for s, x in m.sensors.items() if x.measures == part)
        if not sensors:
            return None, "rate" if n.kind == "flow" else "level"
        vals = None
        for s in sensors:
            got = _series_of(a, selector(a.spec, f"sensor/{s}"))
            if got:
                vals = vals or got[0][1]
        return vals, "rate" if n.kind == "flow" else "level"
    if n.kind == "sensor":
        got = _series_of(a, selector(a.spec, f"sensor/{n.name}"))
        return (got[0][1] if got else None), "level"
    if n.kind == "valve":
        got = _series_of(a, f"ergostat_valve_position{{valve={label(n.name)}}}")
        return (got[0][1] if got else None), "level"
    if n.kind == "block" and c == "spend today":
        got = _series_of(a, f"sum(ergostat_run_cost_usd{{block={label(n.name)}}})")
        return (got[0][1] if got else None), "count"
    if n.kind == "block" and c == "agreement share":   # agreement over the last N compared, at each bucket's end
        from ..ladder import readings as lrd
        return lrd.agreement_series(a.p, n.name, gr), "level"
    if n.kind == "budget" and c == "spent":
        got = _series_of(a, R._spend(n.props.get("covers") or ["-"]))
        return (got[0][1] if got else None), "level"
    if n.kind == "materialization" and c == "arrivals":   # its objects arriving a bucket (their first move)
        return R.arrivals_series(a, n.name, gr), "count"
    if n.kind == "goal" and c == "r":
        hold = n.props.get("hold") or ""
        try:
            v = float(hold.split(" ", 1)[1])
        except (IndexError, ValueError):
            return None, "level"
        return [v] * gr.n, "level"
    if n.kind == "goal" and c == "u":
        valves = m.controllers[n.name].drives if n.name in m.controllers else []
        if not valves:
            return None, "count"
        got = a.events("type == 'valve.opened' and (" + " or ".join(f"key == {text(v)}" for v in valves) + ")", 5000)
        if got is None:
            return None, "count"
        vals = [0.0] * gr.n
        for e in got["events"]:
            t = e.get("time")
            if t is not None and gr.since < t <= gr.until:
                vals[gr.at(t)] += float(((e.get("data") or {}).get("amount")) or 1)
        return vals, "count"
    return None, "level"


def as_graph(st: State, at) -> dict:
    if st.rows is None and _sheets_asked(st) and any(st.g.nodes[i].kind == "materialization" for i in st.sel.parts):
        from . import associations as AS            # (as graph (nodes as schema) of kinds of thing: the ER diagram,
        st.rows = AS.associations(st.a, st.g, st.sel.parts, at)   # its edges their associations: 2026-12-16)
        st.rows.doc = {"start": st.sel.start}
    if st.rows is not None and st.rows.kind == "moves":
        return _moves_graph(st)
    if st.rows is not None and st.rows.kind == "neighbours":     # (an item's neighbours, it in the middle: story 7)
        from .node import neighbours_graph
        st.a.notes[:] = [x for x in st.a.notes if not x.startswith("neighbours: the first ")]   # (the graph draws them all)
        return neighbours_graph(st.rows)
    if st.rows is not None and st.rows.kind == "writers":       # (the production chain: program → kind → program)
        from .node import writers_graph
        return writers_graph(st.rows)
    if st.rows is not None and st.rows.kind == "lineage":       # (fields ← what set them ← what that read)
        from .node import lineage_graph
        return lineage_graph(st.a, st.rows)
    if st.rows is not None and st.rows.kind == "through":       # (the parts one item passed through: story 20)
        ids = sorted({str(r["id"]) for r in st.rows.rows if str(r["id"]) in st.g.nodes})
        return _parts_graph(st, set(ids))
    if st.rows is not None and st.rows.kind == "scopes":          # (the scope graph: a node a scope, an edge an overlap)
        return _scopes_graph(st.rows)
    if st.rows is not None and st.rows.kind == "associations" and not st.rows.materialization:   # (story 9: the ER diagram)
        from . import associations as AS
        return AS.graph(st.a, st.g, st.rows, (st.rows.doc or {}).get("start"))
    if st.rows is not None:
        raise QueryError("as graph draws parts, a materialization's moves (materialization P | moves | as graph), an item's "
                         "neighbours (item I | items | neighbours | as graph), writers or lineage: it comes before other "
                         "rows are expanded", at)
    return {**_parts_graph(st, st.sel.parts), "stubs": stubs(st.g, st.sel)}


def _sheets_asked(st: State) -> bool:
    """Whether the query's bracket draws each node as its datasheet (``as graph (nodes as schema)``)."""
    asked = getattr(st, "asked", None) or {}
    return bool(((asked.get("draw") or {}).get("node") or {}).get("datasheet"))


def _parts_graph(st: State, parts: set[str]) -> dict:
    """The S5 graph of some parts: a node each, an edge each of the model's edges between two of them."""
    g, sel = st.g, st.sel
    ids = sorted(parts)
    edges = [e for e in g.edges if e.source in parts and e.target in parts and e.kind not in sel.dropped_edges]
    full = {"kind": "model", "nodes": {"id": ids, "label": [g.nodes[i].name for i in ids],
                                       "type": [g.nodes[i].kind for i in ids],
                                       "group": [g.nodes[i].system for i in ids], "fields": []},
            "edges": {"id": [f"{e.kind}:{e.source}->{e.target}" for e in edges], "source": [e.source for e in edges],
                      "target": [e.target for e in edges], "relation": [e.kind for e in edges],
                      "evidence": ["declared"] * len(edges), "fields": []},
            "semantics": {"paths_real": True}, "time": {"mode": "snapshot"},
            "omitted": {"nodes": 0, "edges": 0, "weight_share": 0, "how": ""}}
    from ..datasources._frames import _graph
    from ..query.graphs import panel
    return panel(_graph(full), {})


def _scopes_graph(rows: R.Rows) -> dict:
    """The scope graph (S5, kind model): a node a scope the rows kept, its view its group and its size a field; an edge
    an overlap between two of them, its shared parts ``n`` and its Jaccard index a field; ``contains`` its relation
    when one holds the other."""
    from ..datasources._frames import _graph
    from ..query.graphs import panel
    ids = [r["scope"] for r in rows.rows]
    kept = set(ids)
    es = [e for e in (rows.doc or {}).get("edges") or [] if e["a"] in kept and e["b"] in kept]
    full = {"kind": "model",
            "nodes": {"id": ids, "label": [r["name"] for r in rows.rows], "type": [r["view"] for r in rows.rows],
                      "group": [r["view"] for r in rows.rows],
                      "fields": [{"name": "elements", "values": [r["elements"] for r in rows.rows]}]},
            "edges": {"id": [f"overlap:{e['a']}->{e['b']}" for e in es], "source": [e["a"] for e in es],
                      "target": [e["b"] for e in es], "relation": [e.get("contains") and "contains" or "overlaps"
                                                                   for e in es],
                      "evidence": ["inferred"] * len(es), "confidence": [1.0] * len(es), "n": [e["shared"] for e in es],
                      "fields": [{"name": "jaccard", "values": [e["jaccard"] for e in es]}]},
            "semantics": {"paths_real": False}, "time": {"mode": "snapshot"},
            "omitted": {"nodes": 0, "edges": 0, "weight_share": 0, "how": ""}}
    return panel(_graph(full), {})


def _moves_graph(st: State) -> dict:
    """A materialization's state graph (S5, kind process): a node a state (its declared ones in order, then any a move
    names), with the items in it now, whether it finishes, how many times any item entered it and how many arrived in
    it from nowhere; an edge a move between two states the rows kept, its count ``n`` and the median time in the state
    before it. The states' readings are process_states' (compiled SQL, bound), the moves the rows' own."""
    from ..datasources._frames import _graph
    from ..query.graphs import panel
    k = st.rows.materialization
    declared = st.a.reading(f"materialization.{k}", "states", R.process_states, st.a, k) if k else []
    by = {s["state"]: s for s in declared}
    order = [s["state"] for s in declared]
    moves = [r for r in st.rows.rows if r.get("to") is not None]
    for r in moves:
        for x in (r.get("from"), r["to"]):
            if x is not None and x not in by:
                by[x] = {"state": x, "now": 0, "entered": 0, "finished": False}
                order.append(x)
    arrivals = dict.fromkeys(order, 0)
    edges = []
    for r in moves:
        if r.get("from") is None:
            arrivals[r["to"]] += int(r.get("count") or 0)
        else:
            edges.append(r)
    full = {"kind": "process",
            "nodes": {"id": order, "label": order, "type": ["state"] * len(order), "fields": [
                {"name": "items", "unit": "items", "values": [by[s].get("now") or 0 for s in order]},
                {"name": "finished", "values": [int(bool(by[s].get("finished"))) for s in order]},
                {"name": "entered", "values": [by[s].get("entered") or 0 for s in order]},
                {"name": "arrivals", "values": [arrivals[s] for s in order]}]},
            "edges": {"id": [f"move:{r['from']}->{r['to']}" for r in edges], "source": [r["from"] for r in edges],
                      "target": [r["to"] for r in edges], "relation": ["move"] * len(edges),
                      "evidence": ["observed"] * len(edges), "n": [r.get("count") for r in edges],
                      "fields": [{"name": "median time", "unit": "s", "values": [r.get("median time") for r in edges]}]},
            "semantics": {"paths_real": False}, "time": {"mode": "window"},
            "omitted": {"nodes": 0, "edges": 0, "weight_share": 0, "how": ""}}
    return {**panel(_graph(full), {}), "materialization": k}


def _flat(g: ModelGraph, ids) -> set[str]:
    return {g.nodes[i].name for i in ids if g.nodes[i].kind in FLAT}


def as_drawing(st: State, shape: str, at, values: dict) -> dict:
    """The selected parts drawn by the code that draws GET /api/graph (web/server.py ``drawn``)."""
    if st.rows is not None:
        raise QueryError(f"as {shape} draws parts: it comes before the rows are expanded", at)
    from ..fold import default_open, internal_below
    from ..web.server import drawn
    a, g, sel = st.a, st.g, st.sel
    view = VIEWS[shape]
    spec = a.spec
    system = sel.start
    if view == "process":
        ks = list(dict.fromkeys(sel.materializations))
        if not ks and sel.narrowed:              # a materialization kept, or a selected stock or flow: the one counting it
            ks = sorted({g.nodes[i].name for i in sel.parts if g.nodes[i].kind == "materialization"}
                        | {g.nodes[s].name for i in sel.parts for s, e in g.neighbours(i, ("counts",), "in")})
        if not ks and system is None and not sel.top and not sel.internal:     # ((all; ergostat): every one)
            ks = sorted(g.nodes[i].name for i in sel.parts if g.nodes[i].kind == "materialization")
        if not ks and system is None and not sel.top and spec is not None:
            # (all: every materialization but ergostat's own, whether or not the model declares systems; a system: its view's)
            from ..process import kinds_of
            ks = kinds_of(spec, None)
        of_ks = len(ks)
        if getattr(st, "bounded", False) and len(ks) > BARE["materializations"]:   # (a bare slice's: the most items first)
            n = _item_counts(st)
            ks = sorted(ks, key=lambda k: (-n.get(k, 0), k))[:BARE["materializations"]]
        one = lambda k: (values.get(k) or None)   # noqa: E731   (the Process view's own choices: by, paths)
        got = drawn(a.live, a.p, a.snap, a.until if a.past else None, "process", system=system,
                    process={"materializations": ",".join(ks) or None, "by": one("by"), "paths": one("paths")})
        if sel.internal and spec is not None:     # (drop where internal: ergostat's own materializations left out)
            got = _internal_dropped(got, spec)
        path = _item_path(a, sel.item, at) if sel.item is not None else None
        return _segmented(st, {**_corresponded(got, a.model), **_process_readings(a, g, got, values), "shape": "process",
                **({"path": path} if path else {}), **({"of_materializations": of_ks} if of_ks > len(ks) else {})})
    hide = (internal_below(spec, system) or None) if sel.internal and spec is not None else None
    want = None
    if sel.open_all:
        want = {"*"}
    elif sel.open_ is not None:
        want = set(sel.open_)
    every = view in ("blocks", "dynamics") and system is None and not sel.top and spec is not None
    if want is None and every and not sel.folded:
        want = {"*"}                      # all | as control, as dynamics: its systems open (5.4 item 9)
    if sel.folded and spec is not None:
        base = want if want is not None else set(spec.systems) if every else default_open(spec, system)
        base = set(spec.systems) if "*" in base else base
        want = base - sel.folded
    if hide and want is not None and spec is not None:    # (ergostat's own left out: never opened as an empty box)
        want = (set(spec.systems) if "*" in want else set(want)) - hide
    whole = not sel.narrowed
    parts = None
    if whole and sel.removed:      # (the drawing folds what is below into boxes: what was dropped, from every depth)
        deep = set(g.nodes) if system is None else {n for n, ch in g.chains.items() if system in ch}
        parts = _flat(g, deep - sel.removed)
    elif not whole:
        parts = _flat(g, sel.parts)
    goals_in = [n for n in dict.fromkeys([*sel.goals, *(spec.goals if spec is not None else ())])
                if f"goal.{n}" in sel.parts]            # the goals the steps left, those a goal step named first
    only = None                                         # (Blocks: what a narrowing step left, and nothing else)
    if view == "blocks" and (not whole or sel.removed):
        cut_from = sel.parts if not whole else (set(g.nodes) if system is None else
                                                {n for n, ch in g.chains.items() if system in ch}) - sel.removed
        only = (cut_from, {n for n in (spec.goals if spec is not None else ()) if f"goal.{n}" in cut_from},
                set(g.nodes), whole)
    got = drawn(a.live, a.p, a.snap, a.until if a.past else None, view, system=system, parts=parts, sub=st.sub,
                want=want, hide=hide, whole=whole, only=only)
    cut = stubs(g, sel) if sel.narrowed or sel.dropped_edges else []
    if view == "dynamics":
        got = _dropped_edges(got, sel.dropped_edges)
        if sel.cut and sel.narrowed:      # (the addresses' own selections drawn as they drew them)
            got = _stubbed(got, g, cut)
        got = _readable(got, g, sel, spec, a)
    if view == "blocks" and spec is not None:     # each goal's loop as one textbook row (the drawing's layout: row)
        from .control import loop_rows
        if sel.narrowed:                           # (the goals the steps left: never one they did not)
            rows = loop_rows(a, g, goals_in, system, top=sel.top) if goals_in else []
            got = {**got, "loops": {k: v for k, v in (got.get("loops") or {}).items() if k in goals_in}}
        else:
            rows = loop_rows(a, g, None, system, top=sel.top)
            if sel.removed or sel.internal:
                rows = [r for r in rows if f"goal.{r.get('goal')}" in sel.parts]
        got = {**got, "rows": rows}
        if sel.goals and sel.narrowed and not sel.widened and rows:
            got["layout"] = "row"                  # (centred on goals: drawn as their rows unless the panel says)
    if hide and not got.get("nodes") and not got.get("subset"):    # (never "the model is empty": modelling's is left out)
        got = {**got, "subset": {"says": "No part of your own model here yet: modelling's own upkeep is left out "
                                         "(Diagrams draws it, as a box of its own)"}}
    if sel.narrowed and not got.get("nodes") and not got.get("subset"):   # (never "the model is empty": what it chose has none)
        got = {**got, "subset": {"says": f"None of the parts this query selects is drawn in the {view} view"}}
    return _segmented(st, {**_corresponded(got, a.model), "shape": shape, "stubs": cut})


def scope_graph(st: State):
    """The scope graph of the query's start (what it selects, less what drop where removed): the slice a ``scope``
    step names its scopes in and a drawing's segments are said in (scopes.py), the same whatever narrows it after."""
    from .scopes import scopes_of
    g, a, sel = st.g, st.a, st.sel
    start = set(g.nodes) if sel.members is not None else \
        start_parts(g, a.spec, sel.start, sel.top, stuck_of(a), own=sel.own)      # (a group's start: what it widened to)
    return scopes_of(g, a.model, start - sel.removed, sel.start)


def find_scope(sg, name: str):
    """A scope by its id (``control:latency``), or by its name alone when one scope has it (the truly separable part
    first, then dynamics, control, process, a loop, a lifecycle)."""
    hit = sg.by_id(name)
    if hit is not None:
        return hit
    for view in ("model", "dynamics", "control", "process", "loop", "lifecycle"):
        xs = [x for x in sg.scopes if x.view == view and x.name == name]
        if len(xs) == 1:
            return xs[0]
    return None


def _segmented(st: State, got: dict) -> dict:
    """A drawing with its segments (the parts it draws apart, each said in the model's scopes) and the scope graph of
    the query's start (scopes.py): docs/bible/proposals/diagram-segments.md, a prototype ahead of approval."""
    from .scopes import drawing_items
    sg = scope_graph(st)
    cut = drawing_items(got, st.g, sg, got.get("shape") or "")
    return {**got, "segments": cut["items"], "segments_loose": cut["loose"], "scope_graph": sg.said(st.g)}


def _item_path(a: Asker, item: str, at) -> dict | None:
    """One item's own path on its materialization's process map (``item I | as process``; docs/stories/05, G1): the states
    it entered in order (``states``), the moves it made (``moves``, ``[from, to]``, the first from ``^``: it arrived),
    where it is now (``now``) and whether that is a finished state. Data in the answer: the Process map draws it in
    ink and the rest lighter. From its fold (``item_spans``: its own events, never the record's); None when nothing
    is recorded about it."""
    got = R.item_spans(a, [item], at)
    if not got.rows:
        return None
    states = [str(r["state"]) for r in got.rows]
    moves = [["^", states[0]]] + [[x, y] for x, y in zip(states, states[1:], strict=False) if x != y]
    last = got.rows[-1]
    return {"materialization": got.materialization, "item": item, "states": list(dict.fromkeys(states)),
            "moves": [list(m) for m in dict.fromkeys(tuple(m) for m in moves)], "now": states[-1],
            "finished": last.get("end") is not None, "since": last.get("start")}


def _process_readings(a: Asker, g: ModelGraph, got: dict, values: dict) -> dict:
    """What the process map reads of each materialization drawn by its states (5.6: compiled SQL, ``:materialization`` bound):
    ``states``, each declared state in order with the items in it now (and the first of them), its median and p90 stay
    and its oldest wait; ``ladder``, the stays of the items its lead-time ladder is drawn for (``$item`` when it is one
    of the materialization's, else the one finished last and the one open longest); and ``blocks``, each block's rung and
    model (literal), for the value stream's steps to say who fills them."""
    import fnmatch
    states: dict[str, list[dict]] = {}
    ladder: list[dict] = []
    item = values.get("item") if isinstance(values.get("item"), str) else None
    for k in got.get("materializations") or []:
        name = k.get("name")
        kind = (a.spec.items or {}).get(name) if a.spec is not None else None
        if kind is None or not kind.states or k.get("remote") or k.get("schedule"):
            continue
        states[name] = R.process_states(a, name)
        mine = item if item and fnmatch.fnmatchcase(item, kind.id) else None
        ladder += R.ladder(a, name, [mine] if mine else R.ladder_ids(a, name))
    blocks = {n.name: {"rung": n.props.get("rung"), "model": n.props.get("model")}
              for n in g.nodes.values() if n.kind == "block"}
    from ..spec.steps import as_answer
    steps = {k: got_ for k in states if (got_ := as_answer((a.spec.items or {}).get(k)))}   # (the model's step names)
    out = {"states": states, "ladder": ladder, "blocks": blocks, "steps": steps}
    drawn_ = [str(k.get("name") or "") for k in got.get("materializations") or []]
    if drawn_ and a.spec is not None and not any(own_materialization(a.spec, k) for k in drawn_):
        out.update(_stream_ends(a, g))
    return out


def _stream_ends(a: Asker, g: ModelGraph) -> dict:
    """A map of ergostat's own work (its materializations alone: modelling's) reads what feeds it and what it made, for a
    value stream's two ends: ``sources``, each collector (a block whose daemon ergostat runs) with its rung and the
    events it recorded in the window and in its last minute (the index's counts by source, never the record); and
    ``written``, each of the model's own materializations with its objects now and the events it took in the window (the
    item index's per-minute counts)."""
    cs = sorted(n.name for n in g.nodes.values() if n.kind == "block" and n.props.get("daemon"))
    got = a.counted(cs, a.since) if cs else None
    last = a.counted(cs, a.until - 60.0) if cs else None
    sources = [{"name": b, "rung": g.nodes[f"block.{b}"].props.get("rung") or g.nodes[f"block.{b}"].props.get("type"),
                "recorded": (got or {}).get(b, {}).get("total"), "a minute": (last or {}).get(b, {}).get("total")}
               for b in cs if f"block.{b}" in g.nodes]
    written = []
    for k in sorted(getattr(a.spec, "items", None) or {}):
        if not own_materialization(a.spec, k):
            continue
        r = a.sql("select (select count(*) from item_list where materialization = :materialization) as objects, "
                  "(select coalesce(sum(n), 0) from materialization_events where materialization = :materialization "
                  "and at > :since - 60 and at <= :until) as taken", {"materialization": k})
        row = r[1][0] if r and r[1] else (None, None)
        written.append({"name": k, "objects": row[0], "taken": row[1]})
    return {"sources": sources, "written": written}


def _readable(got: dict, g: ModelGraph, sel: Selection, spec, a: Asker) -> dict:
    """What C9 Dynamics says beside its parts, from the model (the Design Bible C9; v1's proposal 9): each valve's block
    and its rung (its label's second line: ``program block ec2-feed``); each flow's reading by source (``by_source``:
    what its ``subscript: {flow, by: source}`` draws); and ``pending``, each materialization selected that counts no stock
    or flow yet (drawn, with ``draw: {pending: true}``, as a dashed frame with words: never failing). The model's own
    lookups, and the item index's moves for the window: no record read."""
    nodes = []
    for n in got.get("nodes", []):
        v = g.nodes.get(f"valve.{n.get('valve')}") if n.get("kind") == "valve" and n.get("valve") else None
        b = g.nodes.get(f"block.{v.props.get('agent')}") if v is not None and v.props.get("agent") else None
        if b is not None:
            sb = (getattr(spec, "blocks", None) or {}).get(b.name)
            free = sb is not None and "standin" in str(sb.params.get("run") or "").split()   # its free stand-in: no AI called
            n = {**n, "block": {"name": b.name, "rung": b.props.get("rung") or b.props.get("type"),
                                **({"stand_in": True} if free else {})}}
        if n.get("kind") in ("valve", "disturbance") and str(n.get("id", "")).startswith("flow:"):
            by = by_source(a, spec, n["id"].split(":", 1)[1])
            whole, tally = n.get("rate"), sum(x["rate"] for x in by or ())
            if by and isinstance(whole, int | float) and whole > 0 and tally > 0 and n.get("estimated"):
                # (an estimated flow, its whole the stock's unexplained rise over the time recorded: each source its
                # share of the whole, so the parts drawn add up to the whole drawn beside them, one window)
                by = [{**x, "rate": round(whole * x["rate"] / tally, 6)} for x in by]
            if by is not None:
                n = {**n, "by": {"source": by}}
        nodes.append(n)
    # (one that counts nothing and says no system has none yet, "other": drawn with the whole of any system, never with
    # a narrowed query)
    from ..spec.item_systems import OTHER

    def own(name: str) -> bool:
        return own_materialization(spec, name)
    ks = sel.parts | ({i for i, x in g.nodes.items() if x.kind == "materialization" and x.system in (None, OTHER)}
                      if not sel.narrowed else set())
    pending = [{"materialization": g.nodes[i].name, "system": g.nodes[i].system,
                "says": "no stock or flow counts it yet: its chain is not drafted"}
               for i in sorted(ks) if g.nodes[i].kind == "materialization" and own(g.nodes[i].name)
               and not g.neighbours(i, ("counts",), "out")]
    if not sel.narrowed:
        pending += drafting(a, g, sel)
    return {**got, "nodes": nodes, "pending": pending}


# what an ergostat.unexplained item still being drafted is doing, by its state: a pending frame's words (never failing)
DRAFTING_SAYS = {
    "unexplained": "waiting: its events wait for the drafter's next run",
    "judging": "with the judge: its draft is replayed on the record",
    "reviewing": "reviewing: its materialization is with the model-reviewer",
    "sent-back": "drafting{round}: sent back; the drafter is on it",
    "waiting": "waiting for you: its draft is in the Inbox",
    "held": "held{why}",
}
# (three small queries, each by the index's keys: one with the fields and the change's drafted as subqueries of every
#  item read 180 ms on Story 1, these 6 ms)
DRAFTING_SQL = ("select l.id, l.state from item_list l where l.materialization = :materialization and l.state in "
                "('unexplained', 'judging', 'reviewing', 'sent-back', 'waiting', 'held') order by l.id limit 24")
DRAFTING_FIELDS = ("select f.id, f.field, f.value from item_fields f where f.materialization = :materialization and f.field in "
                   "('source', 'type', 'round', 'why') and f.id in ({ids})")
DRAFTING_CHANGES = ("select k.id, (select d.value from item_fields d where d.materialization = 'ergostat.model-change' and "
                    "d.field = 'drafted' and d.id = k.target) from item_links k where k.materialization = :materialization and "
                    "k.relation = 'change' and k.id in ({ids})")


def _drafting_rows(a: Asker, k: str) -> list[tuple]:
    """Each item being drafted: its id, state, source, type, round, why and its change's drafted (DRAFTING_SQL)."""
    got = a.sql(DRAFTING_SQL, {"materialization": k})
    items = got[1] if got else []
    ids = [str(r[0]) for r in items] or [""]
    bound = {f"i{n}": x for n, x in enumerate(ids)}
    names = ", ".join(f":i{n}" for n in range(len(ids)))
    fields = a.sql(DRAFTING_FIELDS.format(ids=names), {"materialization": k, **bound}) if items or a.dry else None
    changes = a.sql(DRAFTING_CHANGES.format(ids=names), {"materialization": k, **bound}) if items or a.dry else None
    by: dict = {}
    for id_, f, v in (fields[1] if fields else []):
        by.setdefault(id_, {})[f] = v
    drafted = {id_: v for id_, v in (changes[1] if changes else [])}
    return [(id_, state, *(by.get(id_, {}).get(f) for f in ("source", "type", "round", "why")), drafted.get(id_))
            for id_, state in items]


def drafting(a: Asker, g: ModelGraph, sel: Selection) -> list[dict]:
    """The materializations still being drafted (v1's Diagrams: a dashed frame each, never failing): each
    ``ergostat.unexplained`` item not yet explained or ignored whose source is a block of the parts drawn (or one the
    model has not), with what it is doing in words and its item. From the item index (compiled SQL), never the record."""
    from ..spec.ir import UNEXPLAINED
    if a.spec is None or UNEXPLAINED not in (getattr(a.spec, "items", None) or {}):
        return []
    got = a.reading(f"materialization.{UNEXPLAINED}", "drafting", _drafting_rows, a, UNEXPLAINED)
    out = []
    for id_, state, source, type_, round_, why, drafted in got:
        b = f"block.{source}" if source else None
        if b and b in g.nodes and b not in sel.parts:
            continue
        says = DRAFTING_SAYS.get(state, state).format(
            round=f", round {round_}" if round_ not in (None, "", "1", 1) else "", why=f": {why}" if why else "")
        name = _drafted_name(drafted)
        # named by the materialization its change drafts, its source a line of its own; one not drafted yet by its source
        # (never by its item's hash)
        out.append({"materialization": name or (f"source: {source}" if source else str(id_)), "item": id_, "type": type_,
                    **({"source": f"source: {source}"} if name and source else {}),
                    "system": g.nodes[b].system if b and b in g.nodes else None, "says": says, "drafting": state})
    return out


def _drafted_name(drafted) -> str | None:
    """The materialization a model change drafts: the first name of its ``drafted`` (a JSON object of name to YAML)."""
    if not drafted:
        return None
    try:
        got = json.loads(drafted) if isinstance(drafted, str) else drafted
    except ValueError:
        return None
    return next(iter(got), None) if isinstance(got, dict) and got else None


def own_materialization(spec, name: str) -> bool:
    """The model's own materialization: not ergostat's (``ergostat.*``, the built-in ``session``), nor sealed, nor a
    template's. What ``drop where internal`` leaves of a system's process map, and what a Dynamics diagram's pending
    frames are drawn for."""
    from ..spec.ir import SESSION, template_made
    k = (getattr(spec, "items", None) or {}).get(name)
    return not (name.startswith("ergostat.") or name == SESSION or k is None or k.sealed or template_made(k))


def _internal_dropped(got: dict, spec) -> dict:
    """A process map with ergostat's own materializations left out (``drop where internal``): their rows, their nodes and
    every line touching one."""
    kinds = getattr(spec, "items", None) or {}

    def keep(k) -> bool:              # (a remote's materialization, not the model's own, is kept: it is no upkeep of ours)
        k = str(k or "")
        return own_materialization(spec, k) or (k not in kinds and not k.startswith("ergostat.") and k != "session")
    nodes = [n for n in got.get("nodes") or [] if keep(n.get("materialization"))]
    ids = {n.get("id") for n in nodes}
    edges = [e for e in got.get("edges") or [] if e.get("source") in ids and e.get("target") in ids]
    return {**got, "materializations": [k for k in got.get("materializations") or [] if keep(k.get("name"))],
            "nodes": nodes, "edges": edges, "known": [m for m in got.get("known") or [] if keep(m.get("materialization"))]}


NO_SOURCE = "(none)"       # the moves made by events that say no source


def by_source(a: Asker, spec, flow: str) -> list[dict] | None:
    """A flow's rate by source (per hour, over the window), when it counts the moves of a materialization's items: each move
    by the ``source`` of the event that made it (a collector's block, a block's run), the most first; from the item
    index's moves for the window (``ItemIndex.moved_by_source``: one count, never the record). None for a flow counted
    otherwise (a command, a query, its stock's changes) or by its items' fields (``where:``): it has no reading by
    source, and its subscript says so. The rises of a stock of the unexplained events (``unexplained-arrived``: its
    stock's ``items:`` the ergostat.unexplained groups) are those events arriving: by the source each event says, from
    the unexplained events' tally (eventquery.Index.unexplained_by_source: the window's events by their time index,
    never the record)."""
    f = spec.flows.get(flow) if spec is not None else None
    q = next((x.items for x in (f.sensors.values() if f else ()) if x.items), None)
    if q is None and _unexplained_rises(spec, f):
        a.computed_reading(f"flow.{flow}", "rate by source")
        if a.dry:
            return None
        try:
            from ..eventquery import index_for
            got = index_for(a.p.events).unexplained_by_source(a.since, a.until)
        except Exception as e:                   # (the index busy or damaged: said, never a wrong number)
            a.note(f"by source: could not be read ({type(e).__name__})")
            return None
    elif not q or q.get("where") or q.get("kind") not in spec.items:
        return None
    else:
        a.computed_reading(f"flow.{flow}", "rate by source")
        if a.dry:
            return None
        from ..spec import items as its
        key, state, came = its.move_of(q)
        try:
            got = its.moved_by_source(a.p.events, spec, q["kind"], key, state, a.since, a.until, came=its._arg(came))
        except Exception as e:                   # (the index busy or damaged: said, never a wrong number)
            a.note(f"by source: could not be read ({type(e).__name__})")
            return None
    hours = max(a.until - a.since, 60.0) / 3600.0
    return sorted(({"value": s if s else NO_SOURCE, "rate": round(m / hours, 6)} for s, m in got.items() if m),
                  key=lambda x: (-x["rate"], x["value"]))


def _unexplained_rises(spec, f) -> bool:
    """Whether a flow is the rises of a stock that holds the unexplained events (its ``items:`` ergostat.unexplained)."""
    from ..spec.ir import UNEXPLAINED
    if f is None or not f.target or f.target not in spec.stocks:
        return False
    held = (spec.stocks[f.target].items or {}).get("kind")
    return held == UNEXPLAINED and any((x.changes or {}).get("what", "rises") == "rises" for x in f.sensors.values()
                                       if x.changes is not None)


def _corresponded(got: dict, model) -> dict:
    """As GET /api/graph answers: which model parts each shape is (correspond.py), and the untrusted marked."""
    from ..correspond import table
    from ..web.untrusted import untrusted
    got = {**got, "corr": table(got, model)}
    untrusted(got, model)
    return got


def _dropped_edges(got: dict, kinds: set[str]) -> dict:
    """``drop edges information``: the Dynamics drawing's connectors (its information links) left out."""
    if "information" not in kinds:
        return got
    return {**got, "edges": [e for e in got.get("edges", []) if e.get("kind") not in ("connector", "influence")]}


def _drawn_id(g: ModelGraph, nid: str) -> str | None:
    n = g.nodes.get(nid)
    if n is None:
        return None
    return {"stock": f"stock:{n.name}", "auxiliary": f"stock:{n.name}", "flow": f"flow:{n.name}"}.get(n.kind)


def _stubbed(got: dict, g: ModelGraph, cut: list[dict]) -> dict:
    """The cut marked where it means something to the drawing, as shadows() marks what a fold hides (dynamics.py), so
    the cut is never read as disconnected: a kept stock's lost flows, one stub for its other inflows and one for its
    other outflows (one flow by its name, several by their count, each named on hover), and a kept flow's lost stock.
    An information link to or from a part left out is not drawn (the answer's ``stubs`` still lists it): the parts
    were chosen, and what they inform elsewhere is another drawing's."""
    ids = {n["id"] for n in got.get("nodes", [])}
    nodes, edges = list(got.get("nodes", [])), list(got.get("edges", []))
    groups: dict[tuple[str, str], list[str]] = {}
    for c in cut:
        if c["edge"] != "flow":
            continue
        src, other = _drawn_id(g, c["part"]), _drawn_id(g, c["neighbour"])
        if src not in ids or other is None or other in ids:
            continue
        groups.setdefault((src, c["direction"]), []).append(c["neighbour"])
    for (src, direction), lost in groups.items():
        lost = sorted(dict.fromkeys(lost))
        one = g.nodes[lost[0]]
        if len(lost) == 1:
            sid, label = f"stub:cut:{lost[0]}", one.name
        else:
            sid = f"stub:cut:{src}:{direction}"
            label = f"{len(lost)} more {'inflows' if direction == 'in' else 'outflows'}"
        if sid not in ids:
            nodes.append({"id": sid, "kind": "terminal", "role": "stub", "label": label, "of": one.kind, "systems": [],
                          "valueText": "", "sd": True, "cut": True, "names": [g.nodes[x].name for x in lost]})
            ids.add(sid)
        a_, b_ = (src, sid) if direction == "out" else (sid, src)
        edges.append({"id": f"connector:{a_}->{b_}~cut", "source": a_, "target": b_, "kind": "connector", "from": a_,
                      "to": b_, "loops": [], "causal": [], "cut": True})
    return {**got, "nodes": nodes, "edges": edges}


MEASURES = ("number", "duration")         # a pivot's measures, and the columns points pair


def as_pivot(st: State, at) -> dict:
    """S3: the rows (parts, or expanded rows) as a table whose leading dimensions form a hierarchy. The hierarchy is
    said by ``show``, without a ``by``: the columns it names before its first measure are the dimensions, outermost
    first, and the rest the measures (``show rung, name, runs today``: rung, then name, then runs today). The rows
    are the leaves, grouped by the dimensions in the order the rows first hold each (a ``sort`` before it orders the
    groups); a measure that is a count is summed at each level (``agg: sum``), a duration is not (``agg: none``)."""
    rows = st.rows if st.rows is not None else _parts_rows(st)
    if not st.shown:
        raise QueryError("as pivot reads its hierarchy from show: its dimensions outermost first, then its measures "
                         "(show rung, name, runs today)", at)
    have = rows.names()
    names = [c if c in have else R.ALIASES.get(c, c) for c in st.shown]
    by = {c["name"]: c for c in rows.columns}
    for c, n in zip(st.shown, names, strict=True):
        if n not in by:
            raise QueryError(f"{c} is not a column of these rows ({', '.join(have)})", st.shown_at.get(c) or at)
    k = next((i for i, n in enumerate(names) if by[n].get("type") in MEASURES), len(names))
    dims, measures = names[:k], names[k:]
    if not dims:
        raise QueryError("as pivot needs a dimension before its measures: show the words it groups by first", at)
    if not measures:
        raise QueryError("as pivot needs a measure after its dimensions: a number to add up at each level", at)
    for n in measures:
        if by[n].get("type") not in MEASURES:
            raise QueryError(f"as pivot: {n} is a {by[n].get('type')}, after the first measure; show the dimensions "
                             "first, then the measures", st.shown_at.get(n) or at)
    first: dict = {}
    for i, r in enumerate(rows.rows):
        for j in range(1, len(dims) + 1):
            first.setdefault(tuple(r.get(d) for d in dims[:j]), i)
    leaves = sorted(range(len(rows.rows)), key=lambda i: tuple(
        first[tuple(rows.rows[i].get(d) for d in dims[:j])] for j in range(1, len(dims) + 1)) + (i,))
    cols = [{**by[d], "role": "dim"} for d in dims] + [{**by[m], "role": "measure"} for m in measures]
    return {"shape": "pivot", "dims": [{"name": d, "type": by[d].get("type") or "text"} for d in dims],
            "measures": [{"name": m, "agg": "sum" if by[m].get("type") == "number" else "none",
                          "unit": by[m].get("unit") or ""} for m in measures],
            "rows": [[rows.rows[i].get(n) for n in (*dims, *measures)] for i in leaves], "totals": True,
            "columns": cols, "total": len(leaves), "of": rows.kind}


def _unit_of(g: ModelGraph, s: dict) -> str:
    n = g.nodes.get(s.get("part") or "")
    return s.get("unit") or (n.props.get("unit") if n is not None and s.get("reading") not in ("u", "rate") else "") or ""


def as_points(st: State, at) -> dict:
    """S12: one observation a row, X and Y both numbers. Of parts, two readings over the window, paired in time and
    time-ordered (a phase portrait: one stock against another, ``keep stock.a, stock.b | as points``, or two readings
    of one part, ``goal g | show y, u | as points``): X the first part named (then by id), or the first reading
    shown; a step where either has no value is left out. Of expanded rows, a dot a row: X and Y the two numbers
    ``show`` names (``items | show size, cost``), each row's id its link."""
    g = st.g
    if st.rows is not None:
        rows = st.rows
        by = {c["name"]: c for c in rows.columns}
        shown = [c if c in by else R.ALIASES.get(c, c) for c in (st.shown or [])]
        nums = [n for n in shown if by.get(n, {}).get("type") in MEASURES] if shown else \
            [c["name"] for c in rows.columns if c.get("type") in MEASURES]
        if len(nums) > 2 and st.numbers:             # (its numbers: X and Y its first two, a column chosen first)
            nums = nums[:2]
        if len(nums) < 2 and st.numbers:             # (fewer than two: nothing to draw, said, never an error)
            return {"shape": "points", "order": None, "x": {"type": "field", "label": nums[0] if nums else "",
                                                             "unit": "", "scale": "number"}, "unit": "", "of": rows.kind,
                    "series": [], "empty": f"fewer than two of its fields are numbers ({', '.join(nums) or 'none'})"}
        if len(nums) != 2:
            raise QueryError(f"as points pairs two numbers of each row, X then Y: show them (these rows' numbers: "
                             f"{', '.join(c['name'] for c in rows.columns if c.get('type') in MEASURES) or 'none'})", at)
        x, y = nums
        held = [r for r in rows.rows if isinstance(r.get(x), int | float) and isinstance(r.get(y), int | float)]
        return {"shape": "points", "order": None, "x": {"type": "field", "label": x, "unit": by[x].get("unit") or "",
                                                         "scale": "number"},
                "unit": by[y].get("unit") or "", "of": rows.kind,
                "series": [{"name": y, "xs": [r[x] for r in held], "values": [r[y] for r in held],
                            "ids": [r.get("id") for r in held] if "id" in by else None, "times": None}]}
    got = as_series(st, at)
    order = {p: i for i, p in enumerate(st.named)}
    series = sorted(got["series"], key=lambda s: order.get(s.get("part"), len(order)))   # (stable: then by id)
    if len(series) != 2:
        raise QueryError(f"as points pairs two readings over the window, X then Y; these parts have {len(series)} "
                         "(keep two parts, or show two readings of one)", at)
    sx, sy = series
    pairs = [(t, xv, yv) for t, xv, yv in zip(got["times"], sx["values"], sy["values"], strict=False)
             if xv is not None and yv is not None]
    return {"shape": "points", "order": "time", "step": got["step"],
            "x": {"type": "query", "label": sx["name"], "unit": _unit_of(g, sx), "scale": "number", "part": sx["part"],
                  "reading": sx.get("reading")},
            "unit": _unit_of(g, sy),
            "series": [{"name": sy["name"], "part": sy["part"], "reading": sy.get("reading"),
                        "xs": [p[1] for p in pairs], "values": [p[2] for p in pairs], "times": [p[0] for p in pairs],
                        "ids": None}],
            **({} if pairs else {"empty": "not measurable yet: the two readings share no moment in this window"})}


def as_schema(st: State, at) -> dict:
    """S9: a materialization's definition as the shape (``materialization P | as schema``): its states, its fields with their
    type, key, computed and fold, beside what its objects hold from the index (rows.schema); and its fields as a
    table's rows (field, type, key, computed, declared, values, filled, distinct, empty, spread, commonest), so a Table draws it too.
    Drawn by the Datasheet (C19, 2026-12-16) unless a panel names a Table: each field said in a few words (``type word``,
    ``held``: a range, its commonest values or "each once", ``fill`` where not full, ``inferred``), the head ``heads``."""
    if st.rows is not None and st.rows.kind != "fields":
        raise QueryError("as schema draws a materialization's definition: materialization NAME | as schema", at)
    g, sel = st.g, st.sel
    ks = list(dict.fromkeys(sel.materializations)) or sorted(g.nodes[i].name for i in sel.parts
                                                        if g.nodes[i].kind == "materialization")
    cols = [R.col("field", role="dim", cls=R.LITERAL), R.col("type", cls=R.LITERAL), R.col("key", "bool", cls=R.LITERAL),
            R.col("computed", "bool", cls=R.LITERAL), R.col("declared", "bool", cls=R.LITERAL),
            R.col("values", "list", cls=R.LITERAL), R.col("filled", "number", "measure"),
            R.col("distinct", "number", "measure"), R.col("empty", "number", "measure"),
            R.col("spread", "distribution"), R.col("commonest"), R.col("fold", cls=R.LITERAL),
            R.col("description", cls=R.LITERAL), R.col("from", cls=R.LITERAL), R.col("unit", cls=R.LITERAL),
            R.col("holds", cls=R.COMPUTED), R.col("not its type", "number", "measure", R.COMPUTED)]
    if not ks:
        if sel.parts:
            raise QueryError("as schema draws one materialization: select it first (materialization NAME | as schema)", at)
        return {"shape": "schema", "materialization": None, "states": [], "fields": [], "columns": cols, "rows": [],
                "empty": "not in the model yet: no materialization selected"}
    if len(ks) > 1:
        raise QueryError(f"as schema draws one materialization; these parts hold {len(ks)} ({', '.join(ks)})", at)
    got = dict(st.a.reading(f"materialization.{ks[0]}", "schema", R.schema, st.a, ks[0]))
    got["pattern"] = got.pop("id")       # (its id pattern: an answer's id is the query's, which a panel reads it by)
    held = R.field_holds(st.a, ks[0])
    from .datasheet import schema_sheet          # (each field in words, and the head: as C19 draws it, 2026-12-16)
    head = schema_sheet(got, (getattr(st.a.spec, "items", None) or {}).get(ks[0]))
    cols += [R.col("type word", cls=R.COMPUTED), R.col("held", cls=R.COMPUTED), R.col("fill", cls=R.COMPUTED),
             R.col("inferred", "bool", cls=R.LITERAL)]
    rows = [[f["name"], f["type"], f["key"], f["computed"], f["declared"], f["values"], f["filled"], f["distinct"],
             f["empty"], f["spread"], f["commonest"], f["fold"], f["description"], f["from"], f["unit"],
             *held.get(f["name"], (None, None)), f["type word"], f["held"], f["fill"], f["inferred"]]
            for f in got["fields"]]
    return {"shape": "schema", **got, "columns": cols, "rows": rows, "heads": [head]}


RESPONSE_POINTS = 256         # the grid a goal's empirical response is estimated on, at least (frequency.py)


def as_response(st: State, at) -> dict:
    """S13: a goal's frequency response (``goal g | as response``). From its process, when the model has one: the
    process it declares (``process:``), else the one control/loop.py identified from the record (``/api/loop-control``'s
    analysis, kept as that page keeps it) when its numbers are told apart; worked out exactly, with the poles and zeros
    of that model (query/shaped.py ``process_response``: ``has`` frequency and system). With neither, estimated from
    the loop's own signals over the window, its controller's output u against its measurement y (query/frequency.py,
    Welch's method: ``has`` frequency, no poles); a record that cannot support one is answered ``supported: false``
    with why, never a curve."""
    if st.rows is not None:
        raise QueryError("as response is a goal's, before rows are expanded: goal NAME | as response", at)
    g, sel = st.g, st.sel
    goals = list(dict.fromkeys(sel.goals)) or sorted(g.nodes[i].name for i in sel.parts if g.nodes[i].kind == "goal")
    if len(goals) != 1:
        raise QueryError(f"as response is one goal's: goal NAME | as response (these parts hold {len(goals)} goals)", at)
    return _goal_response(st, goals[0], at)


def _goal_response(st: State, name: str, at) -> dict:
    from ..control import loop as lp
    from ..query.shaped import process_response
    from ..query.sources import Unanswerable
    a, g = st.a, st.g
    gid = f"goal.{name}"
    proc, how, why = lp.model_process(a.spec, name), "declared", None
    if proc is None:
        an = None
        try:
            from ..web import control_api
            an = control_api.get(a.live, a.p, a.snap, name)
        except Exception as e:                          # (the analysis failing is its own: the record still answers)
            a.note(f"response: the loop's analysis could not be read ({type(e).__name__})")
        if an and an.get("process_from") == "identified" and an.get("process"):
            proc, how = an["process"], "identified"
        elif an:
            said = (an.get("identified") or {}).get("why")
            why = an.get("why") or ("; ".join(said) if isinstance(said, list) else said) or None
    if proc is not None:
        a.computed_reading(gid, f"response from its {how} process")
        try:
            got = process_response(a.spec, name, proc, how)
        except Unanswerable as e:
            raise QueryError(f"as response: {e}", at) from e
        return {**got, "goal": name}
    from ..query import frequency as fr
    from ..query.buckets import grid
    n = g.nodes[gid]
    was = a.points
    a.points = max(was, RESPONSE_POINTS)
    try:
        gr = grid(a.since, a.until, a.points)
        u, _ = a.reading(gid, "u over the window", _one_series, a, g, n, "u", gr)
        y, _ = a.reading(gid, "y over the window", _one_series, a, g, n, "y", gr)
    finally:
        a.points = was
    a.computed_reading(gid, "response estimated from u and y")
    out = {"shape": "response", "has": ["frequency"], "goal": name, "method": "empirical", "provenance": "derived",
           "unit": "", "capped": 0, **({"identified": why} if why else {})}
    empty = {k: [] for k in ("hz", "magnitude_db", "phase_deg", "re", "im", "coherence")}
    if u is None or y is None:
        return {**out, "frequency": empty, "supported": False,
                "refused": f"{'its controller output u' if u is None else 'its measurement y'} has no series in this "
                           "window, and the model declares no process for it"}
    try:
        xs, ys, dt = fr.resample(u, y, gr.step)
        got = fr.estimate(xs, ys, dt)
    except fr.Refused as e:
        return {**out, "frequency": empty, "supported": False, "refused": str(e)}
    return {**out, **got, "path": {"input": f"{gid} u", "output": f"{gid} y"}}


HANDLERS = {"table": as_table, "document": as_document, "log": as_log, "distribution": as_distribution,
            "series": as_series, "graph": as_graph, "pivot": as_pivot, "points": as_points, "schema": as_schema,
            "response": as_response}


MOST_DESCRIBED = 60         # a drawing's parts whose readings are written out for the editor, at most
OVER_THE_WINDOW = {"stock": "level", "auxiliary": "value", "flow": "rate"}


def describe(a: Asker, g: ModelGraph, ids) -> None:
    """The readings a drawing's parts carry (5.6), written, never asked: each compiled one's query kept in
    ``compiled`` with its part and reading, each computed one in ``computed``; the editor shows them (5.8). A drawing
    reads its numbers from the moment's snapshot, so nothing more is asked of a source for it."""
    gr = None
    was, a.dry = a.dry, True
    try:
        for i in sorted(ids)[:MOST_DESCRIBED]:
            n = g.nodes[i]
            for c, (cls, _, how) in R.READINGS.get(n.kind, {}).items():
                if cls == R.COMPUTED:
                    a.computed_reading(n.id, c)
                elif cls == R.COMPILED:
                    a.reading(n.id, c, how, a, n)
            if n.kind in OVER_THE_WINDOW:
                if gr is None:
                    from ..query.buckets import grid
                    gr = grid(a.since, a.until, a.points)
                c = OVER_THE_WINDOW[n.kind]
                a.reading(n.id, f"{c} over the window", _one_series, a, g, n, c, gr)
    finally:
        a.dry = was


def classes(answer: dict) -> dict:
    """Each reading's class, as the answer's columns say them (compiled, literal, computed)."""
    return {c["name"]: c["class"] for c in answer.get("columns") or [] if isinstance(c, dict) and "class" in c}


def answer(live, p, text_: str, values: dict, since: float, until: float, points: int, deadline: float,
           past: bool = False, agg: str | None = None, bare: bool | str = False) -> dict:
    """The answer of one model query (raises QueryError, with where, when it cannot be read or answered).

    ``bare``: a query that ends in a slice with no ``as`` is the bare slice (docs/proposals/model-algebra.md 12, D8):
    every rendering it has data for, each bounded, as the Query page will draw it; otherwise (a panel, and every
    caller until the Query page draws it) such a query is drawn as its dynamics, as before. ``as (…)``, the fork, is
    answered as one query per member (9.8).

    ``bare="plan"``: a bare slice's sections, the query of each and the steps that narrow it, none answered (story 11:
    the page asks the plan, then each section on its own, in parallel). ``bare=SECTION`` (one of SECTIONS, or
    ``member``, a fork's): this query as that section of a bare slice, under the exploring bounds of 12.3 (a drawing's
    systems folded past 120 parts, a table's first rows, 12 series, the newest 50 events), with what was cut said
    (``cut_line``). A query that is not a bare slice is answered as it always is, whatever ``bare`` says."""
    t0 = time.monotonic()
    q = parse(text_)
    from .analyse import analyse_parsed
    analyse_parsed(getattr(p, "model", None), q).raise_first()
    ag = next((s for s in q.steps if s.name == "against"), None)
    if ag is not None:                               # (against 1d ago: asked twice, compared: 9.9)
        from .against import compare
        return compare(lambda t, s0, u0, then: answer(live, p, t, values, s0, u0, points, deadline, past or then, agg),
                       text_, q, ag, values, since, until)
    last = q.steps[-1] if q.steps else None
    if last is not None and last.name == "as" and last.args.get("fork"):
        return _fork(live, p, text_, q, values, since, until, points, deadline, past, agg, t0, bare)
    a = Asker(live, p, since, until, points, deadline, past)
    given = {k: v for k, v in values.items() if isinstance(v, str) and v != ""}   # (not ALL: no one value)
    a.page = given
    a.candles = agg == "ohlc"
    st = evaluate(a, q, values)
    if st.rows is None and last is not None and last.name == "as" and last.args.get("shape") in FOCUS_SHAPES \
            and _focus_kind(st) is not None:
        _to_focus(st)                                # (as document, as series after a singular: its focus's)
        if last.args.get("shape") == "document":
            st.sel.focus_of = None                   # (one row: one part, as goal X | as document always said)
    general = bare == PLAN_GENERAL                  # (the plan, its candidates generated: layout/candidates_gen.py)
    if general:
        bare = "plan"
    if bare in (True, "plan") and st.rows is None and (last is None or last.name != "as"):
        if bare == "plan":
            return slice_plan(text_, st, t0, values, general=general)
        return slice_view(live, p, text_, st, values, since, until, points, deadline, past, t0)
    if bare == "plan" and st.rows is not None and (last is None or last.name != "as"):
        offered = offered_questions(a, text_, values)  # (a perspective's rows: its own questions, no slice's sections)
        if offered["kind"] in ("since", "progress", "forecast", "focus"):
            # (the generated candidates are not offered here yet: for `$system | progress` the generator gave one
            # candidate, which the page model left out, and the page drew nothing (2026-12-07); the perspective's own
            # questions stay until the generator follows a perspective's rows)
            return {"shape": "rows", "plan": True, "sections": [], "absent": [], **offered,
                    "took_ms": round((time.monotonic() - t0) * 1000, 1)}
    bounded = bare in SECTIONS or bare == "member"
    shape, at = _shape(q, st)
    st.asked = last.args if last is not None and last.name == "as" else {}   # (its rendering's words: of, per, the bracket)
    folded: list[str] = []
    if shape in VIEWS:
        if bounded:
            st.bounded = True                        # (as process: the materializations with the most items, 12.3)
            if shape in ("dynamics", "control"):
                folded = _fold_to_fit(st)
                if folded:
                    st.sel.folded = set(folded)
        got = as_drawing(st, shape, at, given)
        describe(a, st.g, st.sel.parts)
    elif last is not None and last.name == "as" and last.args.get("panel") == "datasheet":
        from . import datasheet                      # (C19: one thing's attributes; its grain the query's, 2026-12-16)
        got = datasheet.answer(st, last.args, at)
    elif shape in HANDLERS:
        got = HANDLERS[shape](st, at)
    else:
        raise QueryError(f"as {shape}: this shape is not answered by a model query yet "
                         f"(it answers {', '.join(ANSWERED)})", at)
    notes = list(dict.fromkeys([*st.sel.notes, *a.notes]))
    named = last.args.get("panel") if last is not None and last.name == "as" else None
    if named:                                        # (as stat: the kind of panel the query named, to draw it with)
        got = {**got, "panel": named}
    if last is not None and last.name == "as" and last.args.get("draw"):
        got = {**got, "draw": _merged_draw(got.get("draw") or {}, last.args["draw"])}   # (the bracket's options)
    parts = st.sel.focus_of if st.sel.focus_of is not None else \
        st.sel.first_of if st.sel.first_of is not None and st.rows is not None else len(st.sel.parts)
    out = {**got, "compiled": a.compiled, "computed": a.computed, "readings": classes(got), "parts": parts,
           "of_parts": len(start_parts(st.g, a.spec, st.sel.start, st.sel.top, stuck_of(a), own=st.sel.own)),
           **({"notes": notes} if notes else {})}
    if bounded:
        if folded:
            inside = set().union(*(_sizes(st.g, st.sel.parts).get(f, set()) for f in folded))
            out["folded"], out["drawn_parts"] = folded, len(st.sel.parts - inside) + len(folded)
        if st.rows is not None and getattr(st.rows, "materialization", None) and "materialization" not in out:
            out["materialization"] = st.rows.materialization
        out = _bounded(bare, out, st)
    if (said := slice_said(a.spec, text_, values)) is not None:
        out["slice"] = said                          # (its $slice as text: Open in Query writes it in its place)
    R.item_links_placed(a, out)                      # (each link to an item at its materialization's address)
    return {**out, "took_ms": round((time.monotonic() - t0) * 1000, 1)}


def _merged_draw(under: dict, over: dict) -> dict:
    """The options an answer carries (its drawing's defaults) with those its query's bracket set over them, a map's
    keys merged (``node``: the box's lines kept, its datasheet added)."""
    out = dict(under)
    for k, v in over.items():
        out[k] = _merged_draw(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def slice_said(spec, text_: str, values: dict) -> str | None:
    """The query a query's ``$slice`` read (its page's address resolved, 12.6), so the Query page can write it in
    ``$slice``'s place; None when the query reads no ``$slice``."""
    v = values.get("slice")
    if "$slice" not in text_ or not isinstance(v, str) or not v.strip():
        return None
    if not v.startswith("/"):
        return v
    from .slices import slice_of_address
    return slice_of_address(spec, v)


def _member_text(text_: str, last: Step, m: dict) -> str:
    """A fork's member as the query it is: what comes before ``as (…)``, its steps, and ``as`` its rendering (L10)."""
    head = text_[:last.at[0]]
    steps = text_[m["steps"][0].at[0]:m["steps"][-1].at[1]] + " | " if m["steps"] else ""
    return f"{head}{steps}as {m.get('said') or m['panel'] or m['shape']}"


def _member_label(text_: str, m: dict) -> str:
    """A fork's member as it was written inside ``as (…)``: its steps and its rendering (``runs | table``)."""
    steps = text_[m["steps"][0].at[0]:m["steps"][-1].at[1]] + " | " if m["steps"] else ""
    return f"{steps}{m.get('said') or m['panel'] or m['shape']}"


def _fork(live, p, text_, q, values, since, until, points, deadline, past, agg, t0, bare=False) -> dict:
    """``x | as (a ⏎ b)``: asked as ``x | as a`` and ``x | as b`` (9.8), in order; a member that cannot be answered says
    why in its place, the others are answered, each exactly as its own query (L10). ``bare="plan"``: the members as
    the Query page's sections, none answered; the page asks each with ``bare="member"``, under the exploring bounds of
    the bare slice (D10)."""
    last = q.steps[-1]
    if bare == "plan":
        secs = [{"section": _member_label(text_, m), "query": (t := _member_text(text_, last, m)), "heading": None,
                 "keep": t, "narrow": [], "ask": "member"} for m in last.args["fork"]]
        return {"shape": "fork", "plan": True, "sections": secs, "absent": [],
                "took_ms": round((time.monotonic() - t0) * 1000, 1)}
    members = []
    for m in last.args["fork"]:
        t = _member_text(text_, last, m)
        try:
            members.append({"query": t, **({"section": _member_label(text_, m)} if bare else {}),
                            **answer(live, p, t, values, since, until, points, deadline, past, agg)})
        except QueryError as e:
            members.append({"query": t, "shape": "error", "error": e.reason})
    return {"shape": "fork", "members": members, "took_ms": round((time.monotonic() - t0) * 1000, 1)}


# ---- the bare slice (12.2, 12.3; story 11): every rendering the slice has data for, each bounded
BARE = {"parts": 50, "items": 20, "materializations": 6, "series": 12, "events": 50, "runs": 20, "drawn": 120, "scoped": 12}
SECTIONS = ("dynamics", "control", "process", "parts", "items", "readings", "events", "runs")
# each section's own step: what its heading appends to keep it alone, at its own (deeper) bounds (12.3)
HEADING = {"dynamics": "| as dynamics", "control": "| as control", "process": "| as process", "parts": "| as table",
           "readings": "| as series", "events": "| events | as log", "runs": "| runs | as table"}
PLAN_GENERAL = "plan-general"   # the plan with the candidates generated from the model and the grammar (the page model's)
ASKED = (True, "plan", PLAN_GENERAL, "member", *SECTIONS)   # the bare words a request may say (query/parse.py)


def _then(q: str, step: str) -> str:
    """The query with a step appended, on its own line when its last line ends in a comment."""
    last = q.rsplit("\n", 1)[-1]
    return f"{q}\n{step}" if "#" in last else f"{q} {step}"


def _n(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _sizes(g: ModelGraph, parts: set[str]) -> dict[str, set[str]]:
    """The parts each system holds (at any depth)."""
    out: dict[str, set[str]] = {}
    for x in parts:
        for s in g.chains.get(x, ()):
            out.setdefault(s, set()).add(x)
    return out


def _fold_to_fit(st: State) -> list[str]:
    """The systems folded so a bare slice's drawing holds at most BARE["drawn"] parts (12.3, D17): the largest first,
    until it fits; none when the slice is narrowed or its text already opens or folds."""
    sel, g = st.sel, st.g
    if st.a.spec is None or sel.start is not None or sel.top or sel.narrowed or sel.folded or sel.open_ is not None \
            or sel.open_all or len(sel.parts) <= BARE["drawn"]:
        return []
    n, gone, folded = len(sel.parts), set(), []
    for s, inside in sorted(_sizes(g, sel.parts).items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if n <= BARE["drawn"]:
            break
        if inside & gone or len(inside) < 2:
            continue                                   # (one within a system folded already, or nothing to fold)
        folded.append(s)
        gone |= inside
        n -= len(inside) - 1
    return folded


def _item_counts(st: State) -> dict[str, int]:
    """Each materialization's items, from the item index's counts (never by reading them)."""
    got = st.a.sql("select materialization, count(*) from item_list group by materialization", {})
    return {str(k): int(c) for k, c in (got[1] if got else [])}


def _faults_open(st: State) -> list[str]:
    """The engine's own faults open now (faults.py, its state file: a small read, never the snapshot's), by part: what
    the page's header counts as engine faults."""
    from ..faults import read_state
    d = getattr(st.a.p, "dir", None)
    return sorted(read_state(d)) if d else []


def _plan(st: State, text_: str) -> dict:
    """The sections a bare slice has, in 12.2's order, each with its query, the step its heading appends (``heading``,
    and the query that keeps it alone, ``keep``), the steps that narrow it (``narrow``) and the bare word it is asked
    with (``ask``); and those it has not, each with why (``absent``). The structure only: no section is answered."""
    from .complete import problem
    g, sel, a = st.g, st.sel, st.a
    model = a.model
    q = text_.rstrip()
    kinds = {g.nodes[x].kind for x in sel.parts if x in g.nodes}
    names = lambda k: sorted(g.nodes[x].name for x in sel.parts if x in g.nodes and g.nodes[x].kind == k)  # noqa: E731
    counts = _item_counts(st)
    covered = _covered_materializations(st)
    own = [k for k in covered if not k.startswith("ergostat.")]          # (the slice's own first, then by items)
    ks = sorted(covered, key=lambda k: (k not in own, -counts.get(k, 0), k))
    with_items = [k for k in ks if counts.get(k, 0) > 0]
    sizes = sorted(_sizes(g, sel.parts).items(), key=lambda kv: (-len(kv[1]), kv[0]))
    try:
        stuck = set(stuck_of(a)()) & set(names("goal"))
    except Exception:                                  # (no snapshot to read: none said stuck)
        stuck = set()
    goals = sorted(stuck) + [x for x in names("goal") if x not in stuck]
    blocks = names("block")
    agents = getattr(model, "agents", {}) or {}
    ai = [b for b in blocks if getattr(agents.get(b), "kind", None) == "ai"]

    def fine(steps: list[str]) -> list[str]:
        out = []
        for s in dict.fromkeys(steps):
            if s and s.lstrip("| ") not in q and problem(model, _then(q, s)) is None:
                out.append(s)
        return out[:4]

    narrow = {
        "dynamics": [*(f"| system {s}" for s, _ in sizes[:2]), "| stocks"],
        "control": [*(["| goals stuck"] if stuck else []), *(f"| goal {x}" for x in goals[:1])],
        "process": [f"| materialization {k}" for k in ks[:2]],
        "parts": [f"| {n}" for n, k in NOUN_KIND.items() if k in kinds and k in ("goal", "block", "materialization", "stock")]
                 + (["| blocks ai"] if ai else []),
        "readings": ["| stocks", *(f"| goal {x}" for x in goals[:1])],
        "events": [*(f"| keep block.{b}" for b in blocks[:1]), "| during 1h", "| unexplained"],
        "runs": [*(f"| block {b}" for b in blocks[:1]), "| blocks failing"],
    }
    sections, absent = [], []

    def add(name: str, query: str, heading: str, steps: list[str], **more):
        keep = _then(q, heading)
        if name == "items" and problem(model, keep) is not None:
            keep = f"all {heading}"
        sections.append({"section": name, "query": query, "heading": heading, "keep": keep, "narrow": fine(steps),
                         "ask": name, **more})

    def none(name: str, why: str):
        absent.append({"section": name, "why": why})

    if kinds & {"stock", "flow", "auxiliary"}:
        add("dynamics", f"{q}\n| as dynamics", HEADING["dynamics"], narrow["dynamics"])
    else:
        none("dynamics", "no stock, flow or auxiliary in it")
    if kinds & {"goal", "sensor", "controller", "valve"}:
        add("control", f"{q}\n| as control", HEADING["control"], narrow["control"])
    else:
        none("control", "no goal or role in it")
    if ks and sel.restriction is None:
        add("process", f"{q}\n| as process", HEADING["process"], narrow["process"])
    else:
        none("process", "no materialization it covers" if not ks else "its items are narrowed: see Items")
    if sel.parts:
        add("parts", f"{q}\n| as table", HEADING["parts"], narrow["parts"])
    else:
        none("parts", "no part in it")
    # (the engine's own faults open now: the header counts them on every page, so every bare slice has them, the
    # faulting parts' objects and, after the events, their record; none when none is open. Not the model's own
    # materialization, never upkeep: a part of the engine's work not being done)
    from ..faults import FAULT
    opened = f"ergostat | materialization {FAULT} | items | where state = 'open'" \
        if sel.restriction is None and _faults_open(st) else None
    if opened:
        add("items", f"{opened} | first {BARE['items']} | as table", f"| materialization {FAULT} | items | as table",
            [], materialization=FAULT, materializations=1)
    if sel.restriction is not None and ks:
        add("items", f"{q}\n| items | first {BARE['items']} | as table", "| items | as table",
            [f"| materialization {k}" for k in ks[:1]], materialization=ks[0], materializations=len(ks))
    else:
        shown = [k for k in with_items if not (opened and k == FAULT)][:BARE["materializations"]]
        from .slices import start_for
        for k in shown:
            add("items", f"{start_for(a.spec, 'materialization.' + k)} | materialization {k} | items | first {BARE['items']} | as table",
                f"| materialization {k} | items | as table", [f"| materialization {k}"], materialization=k,
                materializations=len(with_items))
        if not shown:
            none("items", "no materialization it covers" if not ks else "no items in the materializations it covers")
    if sel.parts:
        add("readings", f"{q}\n| as series", HEADING["readings"], narrow["readings"])
    else:
        none("readings", "no part in it")
    add("events", f"{q}\n| events | first {BARE['events']} | as log", HEADING["events"], narrow["events"])
    if opened:
        add("events", f"{opened} | events | first {BARE['events']} | as log", f"| materialization {FAULT} | events | as log",
            [], materialization=FAULT, label="engine faults open")
    scoped = _scoped_sections(st, q, {x["section"] for x in sections})
    if "block" in kinds:
        add("runs", f"{q}\n| runs | first {BARE['runs']} | as table", HEADING["runs"], narrow["runs"])
    else:
        none("runs", "no block in it")
    return {"sections": sections, "absent": absent, **({"scoped": scoped} if scoped else {})}


def _scoped_sections(st: State, q: str, have: set[str]) -> list[dict]:
    """The drawing sections cut by the scope graph (scopes.py): for each drawing the slice has whose view cuts it into
    two or more parts, a section a part, its query the slice scoped to the part and drawn in that view, its ``scope``
    (id, view, element set, truly separable parts) a fact for the page's solver; at most BARE["scoped"]. Offered beside
    the sections, never one of them: the page's solver may draw them, the slice as written does not."""
    from .candidates import share_of
    sg = scope_graph(st)
    out = []
    for view in ("dynamics", "control", "process"):
        ss = [s for s in sg.scopes if s.view == view and not s.rest and s.elements & st.sel.parts]
        if view not in have or len(ss) < 2:
            continue
        for s in ss:
            step = f"| scope {s.id} | as {view}"
            out.append({"section": view, "query": f"{q}\n{step}", "heading": step, "keep": _then(q, step), "narrow": [],
                        "ask": view, "label": s.name,
                        "scope": {"id": s.id, "view": s.view, "elements": sorted(s.elements), "parts": list(s.parts),
                                  "share": share_of(s, ss)}})
    return out[:BARE["scoped"]]


def _bounded(name: str, got: dict, st: State | None) -> dict:
    """A section's answer under the exploring bounds of 12.3, with what was cut said in the counts' own words
    (``cut_line``): a table's first 50 rows, 12 series, the newest 50 events, a drawing's systems folded."""
    shape = got.get("shape")
    out = dict(got)
    if shape == "table":
        rows = got.get("rows") or []
        total = got.get("total") if isinstance(got.get("total"), int) else len(rows)
        most = BARE["items"] if name in ("items", "runs") else BARE["parts"]
        out["rows"] = rows[:most]
        out["total"] = total
        shown = len(out["rows"])
        of = got.get("of") or "rows"
        what = {"parts": ("part", "parts"), "runs": ("run", "runs")}.get(of)
        if name == "items" or of == "items":
            k = got.get("materialization") or ""
            what = (f"{k} item".strip(), f"{k} items".strip())
        what = what or (str(of), str(of))
        lead = "newest" if name == "runs" or of == "runs" else "first"
        out["cut_line"] = f"{lead} {shown:,} of {_n(total, *what)}" if shown < total else _n(total, *what)
    elif shape == "series":
        ss = got.get("series") or []
        out["series"], out["total"] = ss[:BARE["series"]], len(ss)
        out["cut_line"] = f"{len(out['series']):,} of {_n(len(ss), 'series', 'series')}" if len(ss) > BARE["series"] \
            else _n(len(ss), "series", "series")
    elif shape == "log":
        evs = got.get("events") or []
        out["events"] = evs[:BARE["events"]]
        total = got.get("total") if isinstance(got.get("total"), int) else len(evs)
        out["cut_line"] = f"newest {len(out['events']):,} of {_n(total, 'event')}" if len(out["events"]) < total \
            else _n(total, "event")
    elif shape in ("dynamics", "control"):
        parts = got.get("parts") if isinstance(got.get("parts"), int) else 0
        folded = got.get("folded") or []
        if folded:
            drawn = got.get("drawn_parts", parts)
            out["cut_line"] = f"{drawn:,} of {_n(parts, 'part')} drawn: {', '.join(folded)} folded to " \
                          + ("a box" if len(folded) == 1 else "boxes")
        else:
            out["cut_line"] = _n(parts, "part")
    elif shape == "process":
        ks = got.get("materializations") or []
        of = got.get("of_materializations")
        out["cut_line"] = f"{len(ks)} of {_n(of, 'materialization')}" if isinstance(of, int) and of > len(ks) \
            else _n(len(ks), "materialization")
    return out


def _empty(x: dict) -> str | None:
    """Why an answered section has nothing to draw (None: it has)."""
    shape = x.get("shape")
    if shape in ("dynamics", "control", "process"):
        return None if x.get("nodes") else "nothing of it is drawn"
    if shape == "series":
        return None if x.get("series") else "no reading in the window"
    if shape == "log":
        return None if x.get("events") else "no event in the window"
    if x.get("section") == "items" and not x.get("rows"):
        return "no items"
    return None


def offered_questions(a, text_: str, values: dict, st: State | None = None) -> dict:
    """The questions the base query's kind offers (candidates.py), each the analyser accepts."""
    from .candidates import candidates
    from .complete import problem
    from .candidates import purpose_materializations
    from .rows import finished_of
    model = a.model
    said = slice_said(a.spec, "$slice", values) if "$slice" in text_ else None
    # (the slice with what is inside it: at the top level ($system with no system named), all of the model; a system,
    # itself. Its work: its materializations that reach an end, read from the model)
    system = values.get("system") if isinstance(values.get("system"), str) else None
    top = (said or text_).strip() in ("$system", "all") and not system
    within = "all" if top else None
    sys_name = None if top else (system or (said.strip() if said and _plain_name(said) else None))
    try:
        work = purpose_materializations(a.spec, sys_name, lambda k: finished_of(a, k)) if a.spec is not None else []
    except Exception:                               # (no index to read: no purpose questions)
        work = []
    got = candidates(model, text_, said, ok=lambda t: problem(model, t) is None, within=within, work=work)
    if st is not None and got["kind"] == "system":   # (the scope graph's: each view's parts, and questions of each)
        from .candidates import scoped
        more, dropped = scoped(scope_graph(st), text_.strip(), ok=lambda t: problem(model, t) is None)
        got = {**got, "candidates": [*got["candidates"], *more], **({"scoped_dropped": dropped} if dropped else {})}
    return got


GENERAL_MOST = 80      # the sections and candidates the page model takes at most (web/layout_solve.py MOST_SECTIONS)


def general_questions(a, text_: str, values: dict, most: int = 60, given: list[str] = ()) -> dict:
    """The candidates of a base query generated from the model's structure and the query language's grammar
    (layout/candidates_gen.py), each asked once here for its characteristics: those that error or are empty left out,
    what was left out said (``dropped``), the counts (``generated``)."""
    from ..layout.candidates_gen import generate
    said = slice_said(a.spec, "$slice", values) if "$slice" in text_ else None
    base = text_.replace("$slice", said, 1) if said and text_.strip().startswith("$slice") else \
        text_.replace("$slice", f"({said})") if said and "$slice" in text_ else text_

    def probe(q: str) -> dict:
        return answer(a.live, a.p, q, values, a.since, a.until, a.points, time.monotonic() + 10, a.past)
    base, own = base.strip(), text_.strip()
    got = generate(a.model, base, values, probe=probe, most=most, given=list(given))
    # (each asked as the page will ask it: the base as it is written, $slice and all)
    mine = lambda q: own + q[len(base):] if q.startswith(base) else q  # noqa: E731
    cands = [{**{k: v for k, v in c.items() if k != "chars"}, "query": mine(c["query"])} for c in got["candidates"]]
    return {"kind": got["kind"], "candidates": cands, "generated": got["counts"],
            "candidates_dropped": got["dropped"][:200]}


def _plain_name(t: str) -> bool:
    """A slice that is a system's name alone (``tickets``), no steps after it."""
    import re
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", t.strip())) and t.strip() != "all"


_GENERAL_KEPT: dict = {}       # (text, values, the model) -> (when, the generated candidates): GENERAL_KEEP seconds
GENERAL_KEEP = 600.0           # (generating them asks hundreds of queries, about a minute on a live page; the model's
                               #  structure, which decides them, moves far slower than its data, which the page asks)


def slice_plan(text_: str, st: State, t0: float, values: dict | None = None, general: bool = False) -> dict:
    got = _plan(st, text_)
    if values is not None:
        # (generated: as many as the page model takes beside the plan's sections, web/layout_solve.MOST_SECTIONS)
        room = GENERAL_MOST - len(got["sections"]) - len(got.get("scoped") or [])
        given = [x["query"] for x in [*got["sections"], *(got.get("scoped") or [])]]
        if general:
            key = (text_, tuple(sorted((str(k), str(v)) for k, v in values.items())), id(st.a.spec), room, tuple(given))
            hit = _GENERAL_KEPT.get(key)
            if hit is not None and time.monotonic() - hit[0] < GENERAL_KEEP:
                extra = hit[1]
            else:
                extra = general_questions(st.a, text_, values, max(0, room), given)
                # (kept only when the probing finished: one cut short by its bound on a busy engine (the stocks page,
                # 8 of 67 asked in 69 s, none kept) says how busy it was, not the model's structure: asked again)
                if not (extra.get("generated") or {}).get("cut"):
                    _GENERAL_KEPT[key] = (time.monotonic(), extra)
                while len(_GENERAL_KEPT) > 32:
                    _GENERAL_KEPT.pop(next(iter(_GENERAL_KEPT)))
        else:
            extra = offered_questions(st.a, text_, values, st)
        got = {**got, **extra}
    return {"shape": "slice", "plan": True, **got, "parts": len(st.sel.parts),
            "of_parts": len(start_parts(st.g, st.a.spec, st.sel.start, st.sel.top, stuck_of(st.a), own=st.sel.own)),
            "took_ms": round((time.monotonic() - t0) * 1000, 1)}


def slice_view(live, p, text_: str, st: State, values, since, until, points, deadline, past, t0) -> dict:
    """A slice with no ``as``, rendered whole (12, D8): the fixed fork of 12.2's sections, each asked as an ordinary
    query under the exploring bounds of 12.3 (D17), each section left out when the slice has no data for it (said in
    ``absent``, with why). Asked one after another, the cheapest first (threads only contend for the interpreter
    here: measured slower); the page asks the plan and each section on its own, in parallel requests."""
    plan = _plan(st, text_)
    first_ms = None

    def ask(s: dict) -> dict | None:
        try:
            got = answer(live, p, s["query"], values, since, until, points, deadline, past, bare=s["ask"])
        except QueryError:
            return None
        extra = {k: v for k, v in s.items() if k not in ("query", "ask")}
        return {**extra, "query": s["query"], **got, "section": s["section"]}

    secs = plan["sections"]
    out: list[tuple[int, dict]] = []
    absent = list(plan["absent"])
    cheap = ("parts", "events", "control", "items", "runs", "readings", "process", "dynamics")
    for i in sorted(range(len(secs)), key=lambda i: cheap.index(secs[i]["section"])):
        x = ask(secs[i])
        if first_ms is None:
            first_ms = round((time.monotonic() - t0) * 1000, 1)
        if x is None:
            continue
        why = _empty(x)
        if why is not None and x["section"] != "runs":
            if not any(a["section"] == x["section"] for a in absent):
                absent.append({"section": x["section"], "why": why})
            continue
        out.append((i, x))
    out.sort(key=lambda ix: (SECTIONS.index(ix[1]["section"]), ix[0]))
    have = {x["section"] for _, x in out}
    absent = [a for a in absent if a["section"] not in have]
    return {"shape": "slice", "sections": [x for _, x in out], "absent": absent, "first_ms": first_ms,
            "parts": len(st.sel.parts), "took_ms": round((time.monotonic() - t0) * 1000, 1)}


def algebra(text_: str, world, values: dict) -> dict:
    """The model algebra's corpus (tests/model_algebra) asks through this: ``ALGEBRA_ENGINE=
    ergostat.modelquery.answer:algebra``. A query answered as the Query page will ask it (a bare slice rendered whole)."""
    return answer(world.live, world.p, text_, values, world.since, world.until, 60, time.monotonic() + 60, bare=True)
