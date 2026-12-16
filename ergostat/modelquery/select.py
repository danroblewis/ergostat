"""The selecting steps of a model query (docs/bible/proposals/model-query.md 5.4, 5.5): each takes the parts the last
left and leaves fewer, on the model's graph (graph.py).

- ``connecting a, b, ...``: the parts named and every part on a **walk** between two of them, ``along`` (flow, unless
  said): reachable from one and reaching the other, two breadth-first searches a pair (a simple path would be NP-hard).
  Along signals every goal's loop is a cycle, so two stocks of one loop connected along signals and flows are the
  whole loop.
- ``path a to b``: the fewest edges, ``along`` flow and information unless said; ties by the parts' names.
- ``around a within n``: the parts at most n **stocks** away (a stock-to-flow-to-stock step is one): the flows,
  auxiliaries and roles of a kept stock come with it, and the blocks, goals and materializations beside them (never walked
  through: a block that fills roles in many loops does not bring them all); along every edge kind unless said.
- ``goal g``: its control loop (its stock, sensors, controller, valves, every flow of the stock and its valve, the goal,
  and the blocks filling those roles); ``loop R1``: a feedback loop's parts; ``item``, ``materialization``: what one item
  passed through, what a materialization counts; ``budget b``: the budget part; ``keep``: the parts named.
- ``drop where``: the matching parts removed (each kept neighbour gets a stub); ``drop edges``: edges of those kinds.
- ``fold``, ``open``: systems drawn as one box, or opened (the page's address's ``open=``).

A cut is marked, never silent: ``stubs`` lists, for each kept part, each neighbour it lost (and, after ``drop edges``,
each dropped edge of a part left with no line)."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field

from .graph import EDGE_KINDS, ModelGraph
from .parse import ORDERED, Cond, QueryError, Val

PROPS = ("kind", "name", "in", "scope", "internal", "rung", "daemon", "inferred", "state", "system", "id", "wired",
         "unwired")
INFERRED_ON = ("stock", "flow", "auxiliary", "parameter")
GOAL_STATES = ("met", "correcting", "stuck", "unmeasured")
ENDS = ("block", "goal", "materialization", "budget")     # around: kept with the part beside them, never walked through


@dataclass
class Selection:
    """What the selecting steps leave: the parts, the edge kinds dropped, and what the drawing takes from them."""
    start: str | None                       # the system the query starts from (None: all)
    parts: set[str]
    narrowed: bool = False                  # a step other than drop, fold or open chose parts
    cut: bool = False                       # a step the addresses had no word for chose them: its stubs are drawn
    dropped_edges: set[str] = field(default_factory=set)
    removed: set[str] = field(default_factory=set)       # dropped by drop where
    internal: bool = False                  # drop where internal: ergostat's own systems left out (fold.internal_below)
    open_: set[str] | None = None
    folded: set[str] = field(default_factory=set)
    open_all: bool = False
    item: str | None = None                 # what an item passed through (server._subset)
    materialization: str | None = None
    materializations: list[str] = field(default_factory=list)
    goals: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    top: bool = False                       # started from the top level ($system there), not from all
    widened: bool = False                   # a widening step (loops) ran: what it draws is not one goal's alone
    # the model algebra's slice (docs/proposals/model-algebra.md 3.1): beside the parts (its structure) and the lens
    # above, the items it is narrowed to, whether a time step set its window, and its focus
    restriction: set[str] | None = None     # the items it is narrowed to (item X, item in (Q)); None: all of them
    windowed: bool = False                  # a time step set the window (the first replaces the page's: section 11)
    focus: str | None = None                # the part the last singular named (goal X): a one-row answer is its
    unexplained: bool = False               # unexplained: only the data no part of it explains (10.2)
    via: dict | None = None                 # a group's: each part, the members that hold it (union withsource=)
    first_of: int | None = None             # first on a slice: how many parts the steps before it left
    focus_of: int | None = None             # read as its focus (goal X | crossings): the parts the submodel held
    members: list | None = None             # a group's: (its text, its parts) a member, for overlap and shared
    own: bool = False                       # started from ``ergostat``: ergostat's own bookkeeping only (OWN)


class _All:
    """A dashboard variable that is ``all``, or has none chosen: ``where PROP = $NAME`` then filters nothing."""

    def __repr__(self) -> str:
        return "ALL"


ALL = _All()


def unbound(name: str, at) -> QueryError:
    """A ``$NAME`` the page has no word of that name for, and no dashboard variable either."""
    return QueryError(f"${name} has no value here: the page has no word {name} and the dashboard no variable {name} "
                      "(the page's words: system, materialization, item, agent, goal, session; or a variable)", at)


class Binding:
    """The request's values for the query's variables: each a text, never read as query text; ``ALL`` a dashboard
    variable that is all or has none chosen (``where PROP = $NAME`` filters nothing: ``unfiltered``)."""

    def __init__(self, values: dict):
        self.values = values

    def text(self, v: Val) -> str:
        if v.kind != "var":
            return v.text
        if v.text not in self.values or self.values[v.text] is None:
            raise unbound(v.text, v.at)
        if self.values[v.text] is ALL:
            raise QueryError(f"${v.text} is all, or none is chosen: it is one value only in where PROP = ${v.text} "
                             "(which then filters nothing); choose one", v.at)
        if self.values[v.text] == "":
            raise QueryError(f"${v.text} is empty here: the page gives it no value", v.at)
        return str(self.values[v.text])

    def any(self, v) -> bool:
        return isinstance(v, Val) and v.kind == "var" and self.values.get(v.text) is ALL


_TRUE = Cond("true")


def unfiltered(cond: Cond, b: Binding) -> Cond:
    """A ``where`` condition with each test of a variable that is all (``PROP = $NAME``, ``PROP ~ $NAME``, or one of
    ``in (...)``) held true, so "all or one" is one query; ``_TRUE`` when nothing is left to test. Any other use of such
    a variable (``!=``, under ``not``) is an error at it: it would say something other than "no filter"."""
    if cond.op in ("and", "or"):
        args = [unfiltered(c, b) for c in cond.args]
        if cond.op == "or" and any(a is _TRUE for a in args):
            return _TRUE
        args = [a for a in args if a is not _TRUE]
        return _TRUE if not args else args[0] if len(args) == 1 else Cond(cond.op, args, cond.prop, cond.value, cond.at)
    if cond.op == "not":
        inner = unfiltered(cond.args[0], b)
        if inner is not cond.args[0]:
            v = _any_var(cond.args[0], b)
            raise QueryError(f"${v.text} is all, or none is chosen: not (... = ${v.text}) would match nothing; "
                             "choose one", v.at)
        return cond
    if cond.op in ("cmp", "in", "test") and isinstance(cond.prop, str) and cond.prop.startswith("$"):
        # (a column a variable names: its value, the page's; none chosen, all or empty, no test, as show $with)
        v = b.values.get(cond.prop[1:])
        if v is None or v is ALL or v == "" or isinstance(v, list | tuple):
            return _TRUE
        cond = Cond(cond.op, cond.args, str(v), cond.value, cond.at)
        return unfiltered(cond, b)
    if cond.op == "in" and any(b.any(v) for v in cond.value):
        return _TRUE
    if cond.op == "cmp" and b.any(cond.value[1]):
        if cond.value[0] == "!=":
            raise QueryError(f"${cond.value[1].text} is all, or none is chosen: {cond.prop} != ${cond.value[1].text} "
                             "would match nothing; choose one", cond.value[1].at)
        return _TRUE
    return cond


def _any_var(cond: Cond, b: Binding) -> Val:
    if cond.op in ("and", "or", "not"):
        return next(v for c in cond.args if (v := _any_var(c, b)) is not None)
    vals = cond.value if cond.op == "in" else [cond.value[1]] if cond.op == "cmp" else []
    return next((v for v in vals if b.any(v)), None)


def part_of(g: ModelGraph, b: Binding, v: Val) -> str:
    """The part a value names: ``kind.name`` as written, or a variable holding a whole part or a bare name."""
    t = b.text(v)
    if t in g.nodes:
        return t
    kind, dot, name = t.partition(".")
    if v.kind == "var" and not (dot and f"{kind}.{name}" in g.nodes):
        got = g.find(t)
        if got:
            return got
    raise QueryError(f"{t} is not a part of the model" + ("" if dot else f" (a part is KIND.NAME: stock.{t}?)"), v.at)


# ergostat's own bookkeeping is a system of its own, named ``ergostat`` (owner, 2026-12-16): its built-in
# materializations (ergostat.*, the session), the systems of a template marked ``internal: true`` (modelling, upkeep) and
# their parts: what ``drop internal`` drops. ``all``, ``$system`` and a system of the user's leave it out; ``ergostat``
# selects it alone, and ``(all; ergostat)`` is every part. It is a separate scope of the one model (invariant 8), never
# removed from it: the steps that read runs as evidence (writers, lineage, causes, the work log ...) read them still.
OWN = "ergostat"


def own_parts(g: ModelGraph, spec) -> set[str]:
    """The parts of the ``ergostat`` system: those ``internal`` is true of (``drop internal`` drops them)."""
    if spec is None:
        return set()
    kept = spec.lookups().kept if hasattr(spec, "lookups") else {}
    key = ("own", id(g))
    got = kept.get(key)
    if got is not None and got[0] is g:
        return set(got[1])
    out = {nid for nid in g.nodes if prop_of(g, spec, None, nid, "internal", (0, 0))}
    kept[key] = (g, frozenset(out))
    return out


def inside_own(spec, start: str | None) -> bool:
    """The start is one of ergostat's own systems, or inside one (``modelling``): its view is drawn whole."""
    from ..fold import upkeep
    return bool(start) and spec is not None and hasattr(spec, "chain") and any(upkeep(spec, s) for s in spec.chain(start))


def start_parts(g: ModelGraph, spec, start: str | None, top: bool = False, stuck=None, own: bool = False) -> set[str]:
    """What a query's start selects (docs/proposals/hierarchical-views.md 3.1, phase 2): ``all`` every part of the
    user's systems (never ergostat's own: ``own_parts``); ``own`` (the start ``ergostat``) only ergostat's own; a system
    (``top``: the top level, ``$system`` there) its view: what it contains (spec/scope.py: defined there, or brought in
    by an edge, ancillary; through a system with nothing of its own to its lone child) and a ``system.C`` node for each
    direct child, never what stays inside a child, nor ergostat's own unless the system is one of them. "S and
    everything below it" is ``all | where in S``. A goal there only because the system needs it is in it only while
    stuck (``stuck``: a callable giving the stuck goals, asked only when there is one; None: none is)."""
    if own:
        return own_parts(g, spec)
    if start is None and not top:
        return set(g.nodes) - own_parts(g, spec)
    if spec is None or not hasattr(spec, "lookups"):
        return set(g.nodes)
    out = _view(g, spec, start or "")
    hide = needed_only(spec, start or "")
    if hide:
        hide = hide - (stuck() if stuck else set())
        out = {nid for nid in out if not (g.nodes[nid].kind in ("goal", "controller") and g.nodes[nid].name in hide)}
    if not inside_own(spec, start):
        out -= own_parts(g, spec)
    return out


def _view(g: ModelGraph, spec, system: str) -> set[str]:
    kept = spec.lookups().kept
    key = ("view", id(g), system)
    got = kept.get(key)
    if got is not None and got[0] is g:
        return set(got[1])
    from ..spec.scope import TOP, seen_through
    through = seen_through(spec, system or None)
    at = {system, *through}
    out: set[str] = set()
    for nid, n in g.nodes.items():
        if n.kind == "block" and getattr(spec.blocks.get(n.name), "implied", False):
            if (spec.blocks[n.name].system or TOP) in at:      # (a goal's own block: where its goal is written)
                out.add(nid)
        elif n.kind in SCOPED:
            if n.kind != "sensor" and system in scoped_in(spec, n.kind, n.name):
                out.add(nid)
        elif n.kind == "system":
            if (spec.within.get(n.name) or TOP) in at and n.name not in through:
                out.add(nid)
        elif n.kind == "budget":           # (a cap covers the blocks below it: spend adds up, as costs do)
            if system == TOP or system in spec.chain(n.system):
                out.add(nid)
        elif n.kind == "daemon":
            if (n.system or TOP) in at:
                out.add(nid)
    for nid, n in g.nodes.items():         # (the graph's own parts: with the goal, the flow or the part they belong to)
        if n.kind == "controller" and f"goal.{n.name}" in out:
            out.add(nid)
        elif n.kind == "valve" and f"flow.{n.props.get('flow') or n.name}" in out:
            out.add(nid)
        elif n.kind == "sensor" and (system in scoped_in(spec, "sensor", n.name) or any(
                g.nodes[y].kind in ("stock", "flow", "auxiliary") and y in out for y, _ in g.neighbours(nid, EDGE_KINDS))):
            out.add(nid)
    kept[key] = (g, frozenset(out))
    return out


def _reach(g: ModelGraph, a: str, kinds, within: set[str], direction: str) -> set[str]:
    seen, todo = {a}, [a]
    while todo:
        x = todo.pop()
        for y, _ in g.neighbours(x, kinds, direction):
            if y in within and y not in seen:
                seen.add(y)
                todo.append(y)
    return seen


def connecting(g: ModelGraph, named: list[str], kinds, within: set[str]) -> set[str]:
    """The named parts and every part on some walk from one to another (reach(a) ∩ coreach(b), each ordered pair)."""
    out = set(named)
    fwd = {a: _reach(g, a, kinds, within, "out") for a in named}
    back = {a: _reach(g, a, kinds, within, "in") for a in named}
    for a in named:
        for b in named:
            if a != b and b in fwd[a]:
                out |= fwd[a] & back[b]
    return out


def path(g: ModelGraph, a: str, b: str, kinds, within: set[str]) -> list[str]:
    """The fewest edges from a to b, ties broken by the parts' names: each step to the smallest name still on a
    shortest path (distances to b counted backwards first)."""
    dist, todo = {b: 0}, [b]
    while todo:
        nxt = []
        for x in todo:
            for y, _ in g.neighbours(x, kinds, "in"):
                if y in within and y not in dist:
                    dist[y] = dist[x] + 1
                    nxt.append(y)
        todo = nxt
    if a not in dist:
        return []
    out = [a]
    while out[-1] != b:
        here = out[-1]
        out.append(min(y for y, _ in g.neighbours(here, kinds, "out") if dist.get(y) == dist[here] - 1))
    return out


def around(g: ModelGraph, a: str, n: int, kinds, within: set[str]) -> set[str]:
    """The parts at most ``n`` stocks away from ``a``: a breadth-first search in which entering a stock costs one and
    any other part nothing (so a kept stock's flows, auxiliaries and roles come with it)."""
    dist = {a: 0}
    todo = [a]
    while todo:                                  # 0-1 BFS, by layers of cost
        x = todo.pop(0)
        if x != a and g.nodes[x].kind in ENDS:  # (a block, a goal, a materialization comes with its part, and ends there)
            continue
        for y, _ in g.neighbours(x, kinds, "both"):
            if y not in within:
                continue
            d = dist[x] + (1 if g.nodes[y].kind == "stock" else 0)
            if d <= n and d < dist.get(y, n + 1):
                dist[y] = d
                (todo.insert(0, y) if d == dist[x] else todo.append(y))
    return set(dist)


def goal_loop(g: ModelGraph, model, name: str) -> set[str]:
    """A goal's control loop, as ``around=loop/NAME`` drew it (graph.select), with the goal and its roles' blocks."""
    lp = model.loop(name)
    if lp is None:
        return set()
    others = model.flows_of(lp.stock)
    ids = {f"stock.{lp.stock}" if f"stock.{lp.stock}" in g.nodes else f"auxiliary.{lp.stock}", f"controller.{name}",
           f"goal.{name}", *(f"sensor.{s}" for s in lp.sensors), *(f"valve.{v}" for v in lp.valves),
           *(f"flow.{f}" for f in lp.flows), *(f"flow.{f.name}" for f in others),
           *(f"valve.{v.name}" for f in others if (v := model.valve_of(f.name)))}
    spec = getattr(model, "spec", None)
    if spec is not None and name in spec.goals:      # (the blocks along it and the long way round, as Blocks draws it)
        sl = spec.loop(name)
        ids |= {*(f"block.{b}" for b in [*sl.controllers, *sl.actuators]), *map(str, sl.through),
                *(f"flow.{v}" for v in [*sl.valves, *sl.disturbances, *getattr(sl, "others", [])])}
    ids = {x for x in ids if x in g.nodes}
    for x in list(ids):
        ids |= {s for s, e in g.neighbours(x, ("fills",), "in")}
    return ids


def loops_through(g: ModelGraph, model, parts: set[str], scope: set[str]) -> set[str]:
    """``loops``, the widening step (docs/QUERYING.md *Narrowing and widening*): the parts selected and every loop
    through one of them, by loop membership (never by distance, as ``around``): each goal's control loop
    (``goal_loop``) holding a selected part, and each feedback loop (the Dynamics diagram's R1, B1) passing through
    one; within ``scope`` (what the query's start selects, less what ``drop where`` removed). One loop for a goal; for
    a block, a stock or a flow that several loops share, each of them."""
    out = set(parts)
    for n in g.nodes.values():
        if n.kind == "goal":
            lp = goal_loop(g, model, n.name)
            if lp & parts:
                out |= lp
    from ..graph import causal_loops
    for c in causal_loops(model):
        lp = set()
        for p in c["parts"]:
            if p in g.nodes:
                lp.add(p)
            elif p.startswith("goal.") and f"controller.{p[5:]}" in g.nodes:
                lp |= {p, f"controller.{p[5:]}"} & set(g.nodes)
        if lp & parts:
            out |= lp
    return out & scope


def feedback_loop(g: ModelGraph, model, name: str) -> set[str] | None:
    """A feedback loop's parts, by its name or its Dynamics label (R1, B2)."""
    from ..dynamics import drawn_labels
    from ..graph import causal_loops
    spec = getattr(model, "spec", None)
    every = causal_loops(model)
    tags = drawn_labels(spec, every) if spec is not None else {}
    for c in every:
        if name in (c["name"], tags.get(c["name"])):
            out = set()
            for p in c["parts"]:
                if p in g.nodes:
                    out.add(p)
                elif p.startswith("goal.") and f"controller.{p[5:]}" in g.nodes:
                    out |= {p, f"controller.{p[5:]}"} & set(g.nodes)
            return out
    return None


# ---- where: a part's properties
def prop_of(g: ModelGraph, spec, snap_loops: dict | None, nid: str, prop: str, at: tuple[int, int]):
    n = g.nodes[nid]
    if prop == "kind":
        return n.kind
    if prop in ("name", "id"):
        return n.name if prop == "name" else n.id
    if prop in ("system",):
        return n.system or ""
    if prop == "scope":                 # the systems that contain it (spec/scope.py: defined there, or ancillary)
        return scoped_in(spec, n.kind, n.name)
    if prop == "internal":
        from ..fold import upkeep
        if n.kind == "materialization":        # ergostat's own (ergostat.*, session, sealed, a template's), as the process map
            from .answer import own_materialization
            if not own_materialization(spec, n.name) and n.name in (getattr(spec, "items", None) or {}):
                return True
        return any(upkeep(spec, s) for s in g.chains.get(nid, ()))
    if prop in ("rung", "daemon"):
        return n.props.get(prop) if n.kind == "block" else None
    if prop == "inferred":
        if n.kind not in INFERRED_ON:
            raise QueryError(f"inferred is not held for a {n.kind} yet (only stocks, flows, auxiliaries, parameters "
                             "and information edges say whether they were declared or inferred)", at)
        return bool(n.props.get("inferred"))
    if prop in ("wired", "unwired"):
        got = wired(g, spec, nid)
        return None if got is None else got if prop == "wired" else not got
    if prop == "state":
        if n.kind == "system" and snap_loops is not None:     # (the worst of the goals inside it: its own news)
            from ..fold import WORST
            got = {lp.get("word") or "unmeasured" for g_, lp in snap_loops.items()
                   if (lp.get("system") or getattr(spec.goals.get(g_), "system", None) if spec is not None else None)
                   and n.name in spec.chain(lp.get("system") or spec.goals[g_].system)}
            return next((w for w in WORST if w in got), None)
        if n.kind != "goal":
            return None
        lp = (snap_loops or {}).get(n.name) or {}
        return lp.get("word") or "unmeasured"
    if prop in n.props:
        return n.props[prop]
    raise QueryError(f"{prop} is not a property of a part ({', '.join(PROPS)})", at)


# ---- wired: whether a part is joined to another part of the model (the owner, 2026-12-07: "a lonely block... the
# diagram means nothing to me"; NOTES.md, *A lonely block is not structure*)
# A part that is never drawn joined to anything says nothing by being alone: a system, a daemon and a budget (the graph
# gives them no edges), and a block in the role of a collector or a sampler (it records what it saw; the drawings draw
# it blank: layout/takeaways.py's rule for "X is wired to nothing in the model")
NEVER_WIRED = ("system", "daemon", "budget")
BLANK_ROLES = ("collector", "sampler")


def wired(g: ModelGraph, spec, nid: str) -> bool | None:
    """Whether a part is wired to another part of the whole model, by an edge of any kind (flow, information, signal,
    fills, counts), or, for a block, by what it reads or commands and what commands it (its inputs, outputs and goals:
    the control view's wires); a block that reads or commands itself, a self-loop, is wired. None for a part never
    drawn wired (NEVER_WIRED, BLANK_ROLES): neither ``wired`` nor ``unwired`` holds of it."""
    n = g.nodes[nid]
    if n.kind in NEVER_WIRED:
        return None
    blocks = getattr(spec, "blocks", None) or {}
    if n.kind == "block" and n.name in blocks:
        try:
            if spec.role(blocks[n.name]) in BLANK_ROLES:
                return None
        except Exception:                           # (a role the spec cannot say: taken as no blank one)
            pass
    if g.out.get(nid) or g.into.get(nid):
        return True
    return nid in _block_wires(g, spec)


def _block_wires(g: ModelGraph, spec) -> set[str]:
    """The parts a block's own wires join (each block that reads or commands a part of the graph, itself too, and
    that part), worked out once a graph."""
    got = getattr(g, "_block_wires", None)
    if got is not None:
        return got
    got = set()
    for name, b in (getattr(spec, "blocks", None) or {}).items():
        me = f"block.{name}"
        try:
            refs = [*b.reads(), *b.targets()]
        except Exception:                           # (a block whose wires cannot be read: none)
            refs = []
        for r in refs:
            other = f"{getattr(r, 'kind', '')}.{getattr(r, 'name', '')}"
            if other in g.nodes:
                got |= {me, other}
    try:
        g._block_wires = got
    except Exception:
        pass
    return got


def test(cond: Cond, value_of, b: Binding, chains_of=None) -> bool:
    """A condition held against one row: ``value_of(prop, at)`` its value."""
    if cond.op == "and":
        return all(test(c, value_of, b, chains_of) for c in cond.args)
    if cond.op == "or":
        return any(test(c, value_of, b, chains_of) for c in cond.args)
    if cond.op == "not":
        return not test(cond.args[0], value_of, b, chains_of)
    if cond.op == "test":
        return bool(value_of(cond.prop, cond.at))
    if cond.op == "in":
        got = value_of(cond.prop, cond.at)
        return str(got) in {b.text(v) for v in cond.value}
    op, v = cond.value
    if cond.prop == "scope":            # scope = SYSTEM: the system contains it ("" the top level's, $system there)
        want = "" if v.kind == "var" and b.values.get(v.text) == "" else b.text(v)
        held = want in value_of(cond.prop, cond.at)
        return held if op == "=" else not held
    want = b.text(v)
    if op in ORDERED:
        return ordered(value_of(cond.prop, cond.at), op, number_of(want, v.at), cond.prop, cond.at)
    if cond.prop == "in" and chains_of is not None:
        return want in chains_of()
    got = value_of(cond.prop, cond.at)
    got = "" if got is None else str(got).lower() if isinstance(got, bool) else str(got)
    if op == "~":
        return fnmatch.fnmatchcase(got, want)
    return (got == want) if op == "=" else (got != want)


UNITS = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0, "w": 604800.0}
NUMBERS = "a number or a duration (5, 1.5, 30s, 5m, 2h, 1d)"


def number_of(text: str, at=None) -> float:
    """A value ``<``, ``>``, ``<=`` or ``>=`` compares with: a number, or a duration in seconds (30s, 5m, 2h, 1d, 1w)."""
    t = str(text).strip()
    for u in sorted(UNITS, key=len, reverse=True):
        if t.endswith(u) and t[:-len(u)]:
            try:
                return float(t[:-len(u)]) * UNITS[u]
            except ValueError:
                break
    try:
        return float(t)
    except ValueError:
        raise QueryError(f"< > <= >= compare {NUMBERS}, not {t!r}", at) from None


def ordered(got, op: str, want: float, prop: str, at) -> bool:
    """``got op want`` for a number or a duration (seconds); a row with none passes no comparison; a text that is not a
    number is an error at the test (the comparison means nothing of it)."""
    if got is None or got == "":
        return False
    if isinstance(got, bool) or not isinstance(got, int | float | str):
        raise QueryError(f"{prop} is not a number or a duration: {op} compares {NUMBERS}", at)
    try:
        x = float(got)
    except ValueError:
        raise QueryError(f"{prop} is not a number or a duration ({got!r}): {op} compares {NUMBERS}", at) from None
    return {"<": x < want, ">": x > want, "<=": x <= want, ">=": x >= want}[op]


SCOPED = {"stock": "stocks", "flow": "flows", "auxiliary": "auxiliaries", "parameter": "parameters", "goal": "goals",
          "block": "blocks", "sensor": "sensors", "materialization": "materializations"}


def scoped_in(spec, kind: str, name: str) -> tuple[str, ...]:
    """The systems that contain a part (spec/scope.py: those it is defined in, and those an edge brings it into,
    ancillary there; ``""`` the top level), from the scope worked out once per version of the model; and each system
    whose view sees through to one of those (a transparent parent with it alone inside: ``scope.seers``)."""
    if spec is None or kind not in SCOPED:
        return ()
    from ..spec.scope import scope, seers
    got = scope(spec)
    kept = spec.lookups().kept
    index = kept.get("scoped_in")
    if index is None or index[0] is not got:
        held: dict = {}
        seen = {system: seers(spec, system) for system in got}
        for system, x in got.items():
            for plural, rows in (x.get("contains") or {}).items():
                for r in rows:
                    for s in (system, *seen[system]):
                        if s not in held.setdefault((plural, r["name"]), []):
                            held[(plural, r["name"])].append(s)
        index = kept["scoped_in"] = (got, {k: tuple(v) for k, v in held.items()})
    return index[1].get((SCOPED[kind], name), ())


def needed_only(spec, system: str | None) -> frozenset[str]:
    """The goals in a system's view only because it needs them (its ``needs:``, spec/scope.py 4; through a system with
    nothing of its own, the child it is seen through to's): shown there only while stuck (``shown``). Nothing else
    brought them in: a goal the view also has by an edge is shown whatever its state, as before."""
    if spec is None or not (getattr(spec, "needs", None) or {}):
        return frozenset()
    from ..spec.scope import scope, seen_through
    got = scope(spec)
    kept = spec.lookups().kept
    key = ("needed_only", system or "")
    held = kept.get(key)
    if held is not None and held[0] is got:
        return held[1]
    needed: set[str] = set()
    other: set[str] = set()
    for s in (system or "", *seen_through(spec, system or None)):
        for r in ((got.get(s) or {}).get("contains") or {}).get("goals", []):
            (needed if r.get("needed") else other).add(r["name"])
    out = frozenset(needed - other)
    kept[key] = (got, out)
    return out


def stuck_goals(loops: dict | None) -> set[str]:
    """The goals stuck now, from the snapshot's loops (their words, fold.WORST)."""
    return {k for k, lp in (loops or {}).items() if lp.get("word") == "stuck"}


def stuck_of(a):
    """The stuck goals of an asker's snapshot, as a callable: read only when a view has a goal it needs."""
    return lambda: stuck_goals(a.snap.get("loops"))


def shown(spec, system: str, goal: str, stuck) -> bool:
    """A goal is in the view of ``system`` (``""`` the top level): contained by it (``scoped_in``), and, when it is there
    only because the system needs it, stuck now (``stuck``: a set of goal names, or a callable giving one, asked only
    then). Met goals never percolate (the owner's decision of 2026-12-01)."""
    if system not in scoped_in(spec, "goal", goal):
        return False
    if goal not in needed_only(spec, system):
        return True
    return goal in (stuck() if callable(stuck) else (stuck or ()))


def stubs(g: ModelGraph, sel: Selection) -> list[dict]:
    """Each kept part's lost neighbours (one a part, by the edge's kind), and for a part left with no line after
    ``drop edges`` each edge dropped: what a drawing marks at the boundary, so nothing reads as disconnected."""
    kept, out = sel.parts, []
    live = [k for k in EDGE_KINDS if k not in sel.dropped_edges]
    for nid in sorted(kept):
        for y, e in g.neighbours(nid, live, "both"):
            if y not in kept:
                out.append({"part": nid, "neighbour": y, "edge": e.kind, "direction": "out" if e.source == nid else "in",
                            "says": f"{e.kind} {'to' if e.source == nid else 'from'} {g.nodes[y].name}"})
        if sel.dropped_edges and not any(y in kept for y, _ in g.neighbours(nid, live, "both")):
            for y, e in g.neighbours(nid, sel.dropped_edges, "both"):
                out.append({"part": nid, "neighbour": y, "edge": e.kind, "direction": "out" if e.source == nid else "in",
                            "dropped": True, "says": f"{e.kind} {'to' if e.source == nid else 'from'} {g.nodes[y].name}"})
    return out
