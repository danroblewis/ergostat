"""The model algebra's steps (docs/proposals/model-algebra.md, revision 4): what grew the model query into a language
about one type, the slice. answer.py's ``evaluate`` calls these for the steps it did not have:

- the plural nouns and their words (7.1, 7.3), on a slice or, after a conversion, on rows (``readers | goals``);
- the singulars that name several or take a sub-query (``goal X, Y``, ``goal in (Q)``), and the new ``block B`` and
  ``system S`` (7.2);
- ``loops through`` (6.2), ``in (Q)`` and ``drop (Q)`` (9.3, 9.4);
- groups at the start (9.1) and after a pipe (9.7), each the union of its members' slices, with ``via`` saying which
  member holds a part (Kusto's ``union withsource=``);
- the time steps (11), and ``unexplained`` (10.2);
- the union of two selections, and what a slice covers of the record for ``events`` (4.2, 4.5).

Every step here narrows, except a group at the start and a group after a pipe with a widening member (parse.WIDENING).
A name the model does not have is an error; a part the steps before left out answers empty, with a note (5.4 item 3)."""

from __future__ import annotations

import copy
import time
from datetime import datetime, timezone

from .parse import (MOST_VALUES, NOUN_KIND, TIME, Cond, Group, Query, QueryError, Quality, Step, Val)
from .select import GOAL_STATES, Selection, goal_loop, loops_through, number_of, prop_of, start_parts, stuck_of, test

RUNGS = ("person", "ai", "narrow-ai", "decision", "program", "rule")
MEMBER_ROWS = ("a group's members are slices: end each before a conversion; to see items and runs together, write "
               "as (items | table ⏎ runs | table) on the Query page, or a dashboard")
MEMBER_AS = "a group is a union of slices; for several renderings write as (…): as (control ⏎ dynamics)"
MEMBER_TIME = ("a time step goes outside a group's members: a group is read over one window (to compare two times, "
               "against is a later phase)")


# ---- nouns and their words
def _word(text: str, at) -> Val:
    return Val("word", text, at)


def _and(cs: list[Cond]) -> Cond:
    out = cs[0]
    for c in cs[1:]:
        out = Cond("and", [out, c], at=(out.at[0], c.at[1]))
    return out


def quality_cond(q: Quality) -> Cond:
    """One word after a noun as a test of a part: a goal's state, a block's rung, ``in S`` (S contains it), or a
    yes-or-no reading (``failing``, ``internal`` ...)."""
    if q.system is not None:
        c = Cond("cmp", prop="scope", value=("=", q.system), at=q.at)
    else:
        vals = list(q.values)
        prop = "state" if all(v in GOAL_STATES for v in vals) else "rung" if all(v in RUNGS for v in vals) else None
        if prop is not None:
            c = Cond("cmp", prop=prop, value=("=", _word(vals[0], q.at)), at=q.at) if len(vals) == 1 else \
                Cond("in", prop=prop, value=[_word(v, q.at) for v in vals], at=q.at)
        else:
            tests = [Cond("test", prop=v, at=q.at) for v in vals]
            c = tests[0]
            for x in tests[1:]:
                c = Cond("or", [c, x], at=q.at)
    return Cond("not", [c], at=q.at) if q.neg else c


def noun_cond(kinds: list[str], quals: list[Quality], at) -> Cond:
    """``goals stuck, correcting`` as the condition ``where`` answers: ``kind = goal and state in (stuck, correcting)``."""
    head = Cond("cmp", prop="kind", value=("=", _word(kinds[0], at)), at=at) if len(kinds) == 1 else \
        Cond("in", prop="kind", value=[_word(k, at) for k in kinds], at=at)
    return _and([head, *(quality_cond(q) for q in quals)])


def quals_cond(quals: list[Quality], at) -> Cond:
    return _and([quality_cond(q) for q in quals]) if quals else Cond("true", at=at)


# ---- the parts a sub-query gives
def sub_answer(st, q: Query):
    """A sub-query answered first, on its own (9.4): its State. It shares the outer query's asker (its deadline, its
    notes) and leaves the outer's start and window as they were."""
    from .answer import evaluate
    a = st.a
    if q.steps and q.steps[-1].name == "as":
        raise QueryError("a sub-query gives a slice or rows: no as inside the brackets", q.steps[-1].at)
    kept = (a.start, a.top, a.since, a.until, a.past, a._snap)
    try:
        return evaluate(a, q, st.b.values)
    finally:
        a.start, a.top, a.since, a.until, a.past, a._snap = kept


def sub_ids(st, q: Query, at) -> tuple[set[str], list[str], bool]:
    """What a sub-query names: (the model's parts, items' ids, whether it answered rows), at most ``MOST_VALUES``."""
    inner = sub_answer(st, q)
    g = st.g
    if inner.rows is None:
        return set(inner.sel.parts), sorted(inner.sel.restriction or ()), False
    rows = inner.rows
    parts, items = set(), []
    for r in rows.rows:
        i = str(r.get("id") if r.get("id") is not None else "")
        if i in g.nodes:
            parts.add(i)
        elif r.get("kind") and r.get("name") and f"{r['kind']}.{r['name']}" in g.nodes:
            parts.add(f"{r['kind']}.{r['name']}")
        elif rows.kind in ("items", "made", "readers", "writers", "neighbours", "sessions", "runs", "episodes") and i:
            items.append(i)
    items = list(dict.fromkeys(items))
    if len(parts) > MOST_VALUES or len(items) > MOST_VALUES:
        raise QueryError(f"a sub-query gives a step at most {MOST_VALUES} values; this one gives "
                         f"{max(len(parts), len(items))}: narrow it first", at)
    return parts, items, True


def names_of(st, s: Step, kind: str) -> list[str]:
    """The names a singular takes: those written (``goal X, Y``) or, from ``in (Q)``, the parts of its kind Q holds (the
    rest ignored, and said)."""
    if "sub" not in s.args:
        return [st.b.text(v) for v in s.args["names"]]
    parts, _items, _ = sub_ids(st, s.args["sub"], s.at)
    got = sorted(p.split(".", 1)[1] for p in parts if p.split(".", 1)[0] == kind)
    other = len(parts) - len(got)
    if other:
        st.sel.notes.append(f"{s.name} in (…): {other} of what it gave {'is' if other == 1 else 'are'} not a {kind}, "
                            "left out")
    if not got:
        st.sel.notes.append(f"{s.name} in (…) gave no {kind}: none is left")
    return got


# ---- the singulars
def block_parts(g, name: str, at) -> set[str]:
    """``block B`` (7.2, D14): the block and the roles it fills (its ``fills`` edges), not the loops of the goals it acts
    for."""
    nid = f"block.{name}"
    if nid not in g.nodes:
        known = sorted(n.name for n in g.nodes.values() if n.kind == "block")
        raise QueryError(f"{name} is not a block of the model ({', '.join(known[:12]) or 'none'})", at)
    return {nid, *(t for t, _e in g.neighbours(nid, ("fills",), "out"))}


def system_parts(st, name: str, at) -> set[str]:
    """``system S`` (7.2, D5): everything in S and in the systems inside it, today's ``where in S``."""
    from .answer import _system
    s = _system(st.a, st.b, _word(name, at))
    return {i for i in st.g.nodes if s in st.g.chains.get(i, ())}


def goals_parts(st, names: list[str], at) -> set[str]:
    g = st.g
    out: set[str] = set()
    for name in names:
        if name.startswith("goal.") and name in g.nodes and f"goal.{name}" not in g.nodes:
            name = name[5:]
        if f"goal.{name}" not in g.nodes:
            raise QueryError(f"{name} is not a goal of the model", at)
        out |= goal_loop(g, st.a.model, name)
        if name not in st.sel.goals:
            st.sel.goals.append(name)
    return out


# ---- loops through
def loops_of(st, named: set[str]) -> set[str]:
    """Every loop through the parts named (a goal's control loop, a feedback loop), with the parts themselves: a set the
    model fixes, so ``loops through`` is an intersection with it (6.2)."""
    return loops_through(st.g, st.a.model, named, set(st.g.nodes))


# ---- the union of selections
def union(sels: list[Selection], start: str | None, top: bool, labels: list[str] | None = None,
          base: Selection | None = None) -> Selection:
    """The union of selections (9.1, 9.6): their parts, restrictions and goals; a system opened if any member opened it;
    the focus their shared one. ``base``: the input of a group after a pipe (its start, its lens), else none (``all``)."""
    parts = set().union(*(s.parts for s in sels)) if sels else set()
    out = Selection(start, parts, top=top)
    out.narrowed = (base.narrowed if base is not None else False) or any(s.narrowed for s in sels) \
        or (base is not None and parts != base.parts) or base is None
    if base is None and sels and all(not s.narrowed and s.start is None and not s.top and not s.removed for s in sels):
        out.narrowed = False                  # ((all; all) is all)
    out.cut = any(s.cut for s in sels)
    out.removed = set().union(*(s.removed for s in sels)) - parts if sels else set()
    out.internal = bool(sels) and all(s.internal for s in sels)
    out.own = bool(sels) and all(s.own for s in sels)
    out.dropped_edges = set.intersection(*(set(s.dropped_edges) for s in sels)) if sels else set()
    opened = [s.open_ for s in sels if s.open_ is not None]
    out.open_ = set().union(*opened) if opened else None
    out.open_all = any(s.open_all for s in sels)
    out.folded = set.intersection(*(set(s.folded) for s in sels)) if sels else set()
    out.goals = list(dict.fromkeys(g for s in sels for g in s.goals))
    out.materializations = list(dict.fromkeys(k for s in sels for k in s.materializations))
    out.materialization = sels[0].materialization if sels and all(s.materialization == sels[0].materialization for s in sels) else None
    out.item = sels[0].item if sels and all(s.item == sels[0].item for s in sels) else None
    out.focus = sels[0].focus if sels and all(s.focus == sels[0].focus for s in sels) else None
    rs = [s.restriction for s in sels]
    out.restriction = None if any(r is None for r in rs) else set().union(*rs)
    out.unexplained = bool(sels) and all(s.unexplained for s in sels)
    out.notes = [n for s in sels for n in s.notes]
    out.widened = any(s.widened for s in sels)
    if labels is not None:
        out.members = [(label, set(x.parts)) for x, label in zip(sels, labels, strict=True)]
        via: dict[str, list[str]] = {}
        for s, label in zip(sels, labels, strict=True):
            for p in s.parts:
                via.setdefault(p, []).append(label)
        out.via = via
    if base is not None:
        out.dropped_edges |= base.dropped_edges
        out.folded |= base.folded
    return out


def _label(text: str) -> str:
    return " ".join(text.split())


MEMBER_KINDS = ("a group's members give one kind of thing: all slices, or rows of one kind (items, inbox ...); "
                "to see different rows together, write as (items | table ⏎ runs | table) on the Query page, or a "
                "dashboard")


def group_start(a, g, b, grp: Group, values: dict):
    """A group at the start (9.1): each member answered as a whole query, and their union: of slices, a slice; of
    members that each end in a conversion to the same kind of rows, those rows, each member's in turn, each row with
    its ``via`` (21.10)."""
    from .answer import State, evaluate
    sts, labels = [], []
    for m in grp.members:
        check_member(m.steps, rows=True)
        st = evaluate(a, m, values)
        sts.append(st)
        labels.append(_label(m.text))
    kinds = {None if st.rows is None else st.rows.kind for st in sts}
    if len(kinds) > 1:
        at = next((m.steps[-1].at for m, st in zip(grp.members, sts, strict=True) if st.rows is not None and m.steps),
                  grp.at)
        raise QueryError(MEMBER_KINDS if None not in kinds else MEMBER_ROWS, at)
    a.start, a.top = None, False
    out = State(a, g, b, union([st.sel for st in sts], None, False, labels))
    if all(_plain(st.sel, g, a.spec) for st in sts) and out.sel.parts == set(g.nodes):
        out.sel.narrowed = False             # ((all; ergostat) is every part: the user's systems and ergostat's own)
    if kinds != {None}:
        out.rows = union_rows([st.rows for st in sts], labels)
    return out


def _plain(sel, g, spec) -> bool:
    """A member that is a start as it stands: ``all``, or ``ergostat`` (ergostat's own, nothing narrowed in it)."""
    from .select import own_parts
    if sel.start is not None or sel.top or sel.removed or sel.restriction is not None:
        return False
    return not sel.narrowed or (sel.own and sel.parts == own_parts(g, spec))


def union_rows(rs: list, labels: list[str]):
    """Rows of one kind from a group's members (21.10): each member's in turn, each row with its ``via`` (a column
    only when the query names it), its columns those of the first with any the others add."""
    from . import rows as R
    cols = list(rs[0].columns)
    for r in rs[1:]:
        cols += [c for c in r.columns if c["name"] not in {x["name"] for x in cols}]
    rows = [{**x, "via": label} for r, label in zip(rs, labels, strict=True) for x in r.rows]
    totals = [(r.doc or {}).get("total") if isinstance(r.doc, dict) else None for r in rs]
    doc = {"total": sum(t if isinstance(t, int) else len(r.rows) for t, r in zip(totals, rs, strict=True))}
    if rs[0].log is not None:
        doc["how"] = "a union of its members' events"
    return R.Rows(rs[0].kind, cols, rows, materialization=rs[0].materialization if all(
        r.materialization == rs[0].materialization for r in rs) else None,
        log=[e for r in rs for e in (r.log or [])] if rs[0].log is not None else None, doc=doc)


def check_member(steps: list[Step], rows: bool = False) -> None:
    """A group's member is a slice (9.6, 9.7): no ``as``, no time step, no conversion (``rows``: a group at the start,
    whose members may each end in rows of one kind, 21.10)."""
    from .parse import EXPAND
    for s in steps:
        if s.name == "as":
            raise QueryError(MEMBER_AS, s.at)
        if s.name in TIME or s.name == "as of":
            raise QueryError(MEMBER_TIME, s.at)
        if s.name in EXPAND and not (s.name == "loops") and not rows:
            raise QueryError(MEMBER_ROWS, s.at)


def group_step(st, s: Step, run) -> None:
    """A group after a pipe (9.7): ``x | (a ⏎ b) = (x | a ⏎ x | b)``, the input copied for each member, the union of
    what they leave."""
    from .answer import State, _unfiltered_steps
    if st.rows is not None:
        raise QueryError("a group after a pipe narrows parts: it comes before the rows are expanded", s.at)
    outs, labels = [], []
    for m in s.args["members"]:
        check_member(m)
        sub = State(st.a, st.g, st.b, copy.deepcopy(st.sel))
        sub.order, sub.named, sub.sub = st.order, list(st.named), st.sub
        run(sub, _unfiltered_steps(list(m), st.b))
        if sub.rows is not None:
            raise QueryError(MEMBER_ROWS, m[-1].at)
        outs.append(sub)
        text = getattr(st, "text", "") or ""
        labels.append(_label(text[m[0].at[0]:m[-1].at[1]]) if text else str(len(labels) + 1))
    base = st.sel
    st.sel = union([o.sel for o in outs], base.start, base.top, None, base)   # (OR filters: no via)
    if base.via is not None:                  # (a group's own via, kept for the parts still there)
        st.sel.via = {p: v for p, v in base.via.items() if p in st.sel.parts}
    st.sel.item, st.sel.restriction = base.item, base.restriction if all(
        o.sel.restriction == base.restriction for o in outs) else st.sel.restriction
    subs = [o.sub for o in outs]
    st.sub = subs[0] if all(x is subs[0] for x in subs) else None
    if st.order is not None:
        st.order = [x for x in st.order if x in st.sel.parts]


# ---- time (section 11)
def moment_of(text: str, at) -> float:
    """A moment written in a query: an ISO date or time (UTC when it says no zone), or seconds since 1970."""
    t = text.strip()
    try:
        return float(t)
    except ValueError:
        pass
    try:
        d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        raise QueryError(f"{t!r} is not a moment: a date or a time, like 2026-12-02 or 2026-12-02T09:00", at) from None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


DURATION_UNITS = ("s", "m", "h", "d", "w")


def since_of(text: str, at, until: float) -> float:
    """What ``since`` starts from: a duration back from the window's end (``since 15m``: the last fifteen minutes; the
    perspective *since I last looked*, docs/stories/16), else a moment (``since 2026-12-05T09:00``)."""
    t = text.strip()
    if t[-1:] in DURATION_UNITS and t[:-1].replace(".", "", 1).isdigit():
        return until - number_of(t, at)
    return moment_of(t, at)


def time_step(st, s: Step) -> None:
    """``during``, ``since``, ``between``, ``as of``: the first replaces the page's window, each later one narrows it
    (clipped, never grown: L1)."""
    if st.rows is not None:
        raise QueryError(f"{s.name}: a time step comes before any conversion (items, events, runs ...): it sets the "
                         "slice's window", s.at)
    a, b = st.a, st.b
    since, until, past = a.since, a.until, a.past
    if s.name == "between" and b.any(s.args["from"]) and b.any(s.args["to"]):
        return                                # (neither end chosen: it narrows nothing, as where PROP = $NAME)
    if s.name == "since" and not s.args.get("start") and b.any(s.args["moment"]):
        return
    if s.name == "during":
        v = s.args["span"]
        if v.kind == "var" and v.text == "window" and "window" not in b.values:
            new = (a.since, a.until)
        else:
            span = number_of(b.text(v), v.at)
            new = (until - span, until)
    elif s.name == "since":
        new = (0.0 if s.args.get("start") else since_of(b.text(s.args["moment"]), s.args["moment"].at, until), until)
    elif s.name == "between":
        # (an end not chosen, $NAME with no value: the window's own end there)
        t1 = since if b.any(s.args["from"]) else moment_of(b.text(s.args["from"]), s.args["from"].at)
        t2 = until if b.any(s.args["to"]) else moment_of(b.text(s.args["to"]), s.args["to"].at)
        if t2 < t1:
            raise QueryError("between T1 and T2: T1 comes first", s.at)
        new = (t1, t2)
    else:                                     # as of: the window ending then, today's model over the data as it was
        t = moment_of(b.text(s.args["moment"]), s.args["moment"].at)
        new = (t - (until - since), t)
        past = past or t < time.time() - 1
        if "as of" not in " ".join(a.notes):
            a.note("as of: today's model over the data as it was then (the model's own past is not kept)")
    if st.sel.windowed:                       # (a later time step: clipped to the window before it)
        new = (max(new[0], since), min(new[1], until))
        if new[0] > new[1]:
            new = (new[1], new[1])
    a.since, a.until, a.past = new[0], new[1], past
    a._snap = None
    a._map = None
    st.sel.windowed = True
    if st.sel.item is not None:               # (an item selected before: only what it touched in the window: story 20)
        from .itemx import parts_in
        st.sel.parts &= parts_in(a, st.g, st.sel.item, True)


# ---- what a slice covers of the record (4.2), for events
def whole(st) -> bool:
    """The slice is ``all`` itself: no part left out, so it covers every event and series, even those no part
    covers (4.5)."""
    sel = st.sel
    if sel.start is not None or sel.top or sel.narrowed or sel.removed or sel.own or sel.restriction is not None:
        return False
    from .select import own_parts       # (all is the user's systems: ergostat's own are a scope of their own, left out)
    return sel.parts >= set(st.g.nodes) - own_parts(st.g, st.a.spec)


def _inside(g, nid: str) -> set[str]:
    """What a system's box covers: everything inside it (4.4)."""
    s = nid.split(".", 1)[1]
    return {i for i, ch in g.chains.items() if s in ch}


def covered(st) -> set[str]:
    """The slice's parts, each box opened to what is inside it (4.4)."""
    g = st.g
    out = set(st.sel.parts)
    for p in st.sel.parts:
        if p.startswith("system.") and p in g.nodes and not st.sel.narrowed:
            out |= _inside(g, p)
    return out


def materializations_covered(g, parts: set[str]) -> list[str]:
    """The materializations a set of parts covers (4.2): those among them, and those counting a stock or a flow among them
    (a stock's items, a flow's moves): a union over the parts, so it never grows as parts are left out."""
    out = {g.nodes[i].name for i in parts if i in g.nodes and g.nodes[i].kind == "materialization"}
    for i in parts:
        if i in g.nodes and g.nodes[i].kind in ("stock", "flow"):
            out |= {g.nodes[x].name for x, _e in g.neighbours(i, ("counts",), "in")}
    return sorted(out)


def materialization_events(spec, k: str) -> str | None:
    """The events-language test of the events materialization ``k`` takes: its ``query:``, else its id glob's prefix."""
    kind = (getattr(spec, "items", None) or {}).get(k)
    if kind is None:
        return None
    q = getattr(kind, "query", None)
    if q is not None and getattr(q, "text", None):
        return f"({q.text})"
    prefix = (kind.id or "").split("*", 1)[0].split("?", 1)[0]
    return f"key.startswith({prefix!r})" if prefix else None


def record_events(a, seqs: list[int], total: int, offset: int, how: str):
    """Events read by their seqs from the record's index, as rows of a log."""
    from ..eventquery import _LOCK, index_for
    from . import rows as R
    with _LOCK:
        ix = index_for(a.p.events)
        evs = ix.events_of(seqs)
    evs.sort(key=lambda e: e["seq"])
    keys = ("seq", "id", "time", "type", "item", "source", "causedby", "data")
    evs = [{k: e.get(k) for k in keys} for e in evs]
    cols = [R.col("time", "time"), R.col("type", role="dim"), R.col("item"), R.col("source"), R.col("data", "json")]
    return R.Rows("events", cols, [{**e, "unexplained": None} for e in evs], log=evs,
                  doc={"total": total, "offset": offset, "how": how})


def whole_events(a, n: int, offset: int, unexplained: bool):
    """``all | events`` (4.5): every event of the window, the newest ``n``; ``all | unexplained | events`` (10.2): those
    the unexplained events' tally found no materialization takes. Read through the index by time, the total counted there."""
    from ..eventquery import _LOCK, index_for
    if a.p is None or a.dry:
        return None
    with _LOCK:
        ix = index_for(a.p.events)
        ix.catch_up()
        if unexplained:
            q = ("from ev e join unexplained u on u.seq = e.seq where e.time >= ? and e.time <= ?")
            total = ix.db.execute(f"select count(*) {q}", (a.since, a.until)).fetchone()[0]
            seqs = [r[0] for r in ix.db.execute(f"select e.seq {q} order by e.seq desc limit ? offset ?",
                                                (a.since, a.until, n, offset))]
        else:
            total = ix.db.execute("select count(*) from ev where time >= ? and time <= ?",
                                  (a.since, a.until)).fetchone()[0]
            seqs = [r[0] for r in ix.db.execute("select seq from ev where time >= ? and time <= ? order by seq desc "
                                                "limit ? offset ?", (a.since, a.until, n, offset))]
    return record_events(a, seqs, total, offset,
                         "the record's unexplained events" if unexplained else "every event of the window")


# ---- coverage as an algebra (section 10): overlap and shared, read by coupling.py
def _member_cover(st, parts: set[str]) -> set[str]:
    """A member's parts as the coupling reads them: each box opened (4.4), with the materializations its stocks and flows
    count (a stock covers its materialization's items: 4.2)."""
    g = st.g
    out = set(parts)
    for p in parts:
        if p.startswith("system.") and p in g.nodes:
            out |= _inside(g, p)
    return out | {f"materialization.{k}" for k in materializations_covered(g, out)}


def _pairs(st, s: Step):
    members = getattr(st.sel, "members", None)
    if not members or len(members) < 2:
        raise QueryError(f"{s.name} follows a group of two or more slices: (A ⏎ B) | {s.name}", s.at)
    from .coupling import Coupling
    c = Coupling(st.a.model, st.a.p.events if st.a.p is not None else None)
    covers = [(label, _member_cover(st, parts)) for label, parts in members]
    for i in range(len(covers)):
        for j in range(i + 1, len(covers)):
            yield c, covers[i], covers[j]


def overlap(st, s: Step):
    """``(a ⏎ b) | overlap`` (10.3, D15): a row for each pair of members and each of the five signs, with counts and
    shares; the events' from the item index's shared_events, never the record."""
    from . import rows as R
    out = []
    for c, (la, a), (lb, b) in _pairs(st, s):
        for sg in c.overlap(a, b, st.a.since, st.a.until):
            out.append(sg.row(la, lb))
    cols = [R.col("a", role="dim", cls=R.COMPUTED), R.col("b", role="dim", cls=R.COMPUTED),
            R.col("sign", role="dim", cls=R.COMPUTED), R.col("a's", "number", "measure", R.COMPUTED),
            R.col("b's", "number", "measure", R.COMPUTED), R.col("shared", "number", "measure", R.COMPUTED),
            R.col("share", "number", "measure", R.COMPUTED), R.col("parts", "json", cls=R.COMPUTED)]
    return R.Rows("overlap", cols, out)


def _ids_in(x, nodes) -> set[str]:
    if isinstance(x, str):
        return {x} if x in nodes else set()
    if isinstance(x, dict):
        return set().union(*(_ids_in(v, nodes) for v in x.values())) if x else set()
    if isinstance(x, (list, tuple, set, frozenset)):
        return set().union(*(_ids_in(v, nodes) for v in x)) if x else set()
    return set()


def shared(st, s: Step) -> None:
    """``(a ⏎ b) | shared`` (10.3): the group narrowed to what more than one member covers: the parts two members
    hold, and the parts through which they share data (the materializations folding the same events, the sensors reading
    the same series, the flows and stocks across)."""
    if st.rows is not None:
        raise QueryError("shared narrows a group's slice: it comes before the rows are expanded", s.at)
    sel = st.sel
    keep = {p for p, v in (sel.via or {}).items() if len(v) > 1}
    for c, (_la, a), (_lb, b) in _pairs(st, s):
        for sg in c.overlap(a, b, st.a.since, st.a.until):
            if sg.shared:
                keep |= _ids_in(sg.parts, st.g.nodes)
    sel.parts &= keep
    sel.narrowed = True
