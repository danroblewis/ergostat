"""The model's shape, per view: the scope graph (docs/proposals/model-shaped-pages.md 3; the owner, 2026-12-06: "this is
generating another graph instead of a stricter hierarchy ... a graph to explore and not a tree to traverse, and that
graph gives the solver more things to explore and solve with").

A slice of the model (a set of the graph's node ids, as a query's selection holds them) is cut by graph analysis,
never by declaration (invariant 8), once per view, each on that view's own links:

- ``dynamics``: the stocks, flows, auxiliaries and parameters, joined by ``flow`` and ``information`` edges;
- ``control``: the goals, controllers, valves, the sensors a controller reads, the stocks and flows those sensors
  measure and the valves set, joined by ``signal`` edges and the plant's ``flow`` edges between them; and each goal's
  loop on its own (``loop``), which may share a valve or a stock with another;
- ``process``: the materializations, joined by the relations between them (declared or inferred: the model's, never the
  record's); and each materialization's lifecycle on its own (``lifecycle``: the materialization and what it counts);
- ``model``: the union of every link kind above and the ``counts`` edges: two of its parts have no relationship in the
  model at all, so they are *truly separable*.

The **context** is left out of every part first: what touches everything and says nothing of how any one part works
(a budget, a daemon, a system's own node, a block that fills roles in two or more parts or in none, a collector wired
to nothing, ergostat's own upkeep systems (modelling) beside a slice that has parts of its own, ergostat's own
materializations), and any other node of a ``HUB_KINDS`` kind whose removal leaves its neighbours in ``HUB_PARTS`` or more
parts (a hub the model leans on: said, never hidden; the threshold is the owner's to choose).

A part of one node with nothing wired to it is **loose** in that view, not a part (a sensor alone, a parameter alone),
except content (a stock, an auxiliary, a goal), gathered into one last part of its view, ``rest``; and a materialization,
which is a lifecycle of its own.

Each part is a **scope**: an id (``VIEW:NAME``), a name (its goal's, else its main stock's, else its materialization's, else
its most wired node's), the element set (node ids), and the truly separable parts it falls in. The **scope graph**:
the scopes across views as nodes, an edge between two scopes that share elements (how many, the Jaccard index, and
which contains the other). The dynamics may be one part where the control is three; the process often many where the
others are one: the views cut the same elements differently, and the overlaps say how.

Computed once per slice and kept on the model's graph (made again with it, when the model is loaded again); its cost
is the slice's size, never the record's."""

from __future__ import annotations

from dataclasses import dataclass, field

from .graph import ModelGraph

VIEWS = ("dynamics", "control", "process", "model")
SUBS = {"loop": "control", "lifecycle": "process"}          # the scopes inside a view's parts: a goal's loop, a lifecycle
DYNAMIC = ("stock", "flow", "auxiliary", "parameter")
CONTROL = ("goal", "controller", "valve")
CONTEXT_KINDS = ("budget", "daemon", "system")
CONTENT = ("stock", "auxiliary", "goal")                    # wired to nothing, still something: gathered into ``rest``
HUB_KINDS = ("parameter", "auxiliary", "materialization")        # (PLACEHOLDER: the owner decides which kinds may be a hub)
HUB_PARTS = 3                                               # (PLACEHOLDER: a hub joins this many parts or more)
KEPT = 32                                                   # slices kept per model load


@dataclass
class Scope:
    id: str
    view: str                     # dynamics | control | process | model | loop | lifecycle
    name: str
    elements: frozenset
    rest: bool = False            # content wired to nothing, gathered
    parts: list = field(default_factory=list)     # the truly separable parts (model scopes) it falls in

    @property
    def of(self) -> str:
        """The view whose diagram draws it: a loop is drawn by control, a lifecycle by process."""
        return SUBS.get(self.view, self.view)

    def row(self, g: ModelGraph) -> dict:
        kinds = lambda k: sorted(g.nodes[x].name for x in self.elements if g.nodes[x].kind == k)  # noqa: E731
        return {"scope": self.id, "view": self.view, "name": self.name, "elements": len(self.elements),
                "stocks": kinds("stock") + kinds("auxiliary"), "flows": kinds("flow"), "goals": kinds("goal"),
                "materializations": kinds("materialization"), "blocks": kinds("block"), "parts": list(self.parts),
                "rest": self.rest}


@dataclass
class ScopeGraph:
    scopes: list[Scope]
    edges: list[dict]
    context: frozenset
    loose: dict                   # view -> the loose node ids
    hubs: list[str]

    def by_id(self, sid: str) -> Scope | None:
        return next((s for s in self.scopes if s.id == sid), None)

    def counts(self) -> dict:
        out = {v: 0 for v in (*VIEWS, *SUBS)}
        for s in self.scopes:
            out[s.view] += 1
        return out

    def said(self, g: ModelGraph) -> dict:
        """The scope graph as data: each scope's row with its element ids, the overlaps, the context and the loose."""
        return {"scopes": [{**s.row(g), "ids": sorted(s.elements)} for s in self.scopes], "overlaps": self.edges,
                "context": sorted(self.context), "loose": {v: sorted(x) for v, x in self.loose.items() if x},
                "hubs": list(self.hubs), "counts": self.counts()}


def _components(nodes: set[str], adj: dict[str, set[str]]) -> list[set[str]]:
    seen: set[str] = set()
    out = []
    for n in sorted(nodes):
        if n in seen:
            continue
        comp, stack = set(), [n]
        seen.add(n)
        while stack:
            x = stack.pop()
            comp.add(x)
            for y in adj.get(x, ()):
                if y in nodes and y not in seen:
                    seen.add(y)
                    stack.append(y)
        out.append(comp)
    return out


def _adj(pairs) -> dict[str, set[str]]:
    adj: dict[str, set[str]] = {}
    for a, b in pairs:
        if a != b:
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
    return adj


def relations(g: ModelGraph, spec) -> list[tuple[str, str]]:
    """The materializations' relations to each other, as the model declares or infers them (never the record's links)."""
    out = []
    for name, k in sorted(((getattr(spec, "items", None) or {}) if spec is not None else {}).items()):
        for r in (getattr(k, "relations", None) or {}).values():
            for t in getattr(r, "kinds", ()) or ():
                a, b = f"materialization.{name}", f"materialization.{t}"
                if a in g.nodes and b in g.nodes and a != b:
                    out.append((a, b))
    return out


def _context(g: ModelGraph, model, parts: set[str], start: str | None) -> set[str]:
    """What touches everything: the context kinds, ergostat's own materializations, its upkeep systems' parts (when the slice
    has others), and the blocks (attached to their part afterwards, when they fill roles in one)."""
    spec = getattr(model, "spec", None)
    out = {x for x in parts if g.nodes[x].kind in CONTEXT_KINDS}
    if spec is not None:
        from ..fold import internal_below
        from ..spec.ir import SESSION
        inner = internal_below(spec, start)
        own = {x for x in parts if set(g.chains.get(x) or ()) & inner}
        # (ergostat's built-in materializations and session; a template's (modelling's) go with its system, by the rule above)
        own |= {x for x in parts if g.nodes[x].kind == "materialization" and (g.nodes[x].name == SESSION or (
            g.nodes[x].name.startswith("ergostat.") and g.nodes[x].system in (None, "ergostat")))}
        if own and parts - own - out:
            out |= own
    return out


def _union_pairs(g: ModelGraph, keep: set[str], rel: list[tuple[str, str]]) -> list[tuple[str, str]]:
    pairs = [(e.source, e.target) for e in g.edges if e.kind in ("flow", "information", "signal", "counts")
             and e.source in keep and e.target in keep]
    return pairs + [(a, b) for a, b in rel if a in keep and b in keep]


def _hubs(nodes: set[str], adj: dict[str, set[str]], g: ModelGraph) -> list[str]:
    """The nodes of a hub kind whose removal leaves their neighbours in HUB_PARTS or more parts."""
    out = []
    for x in sorted(nodes):
        if g.nodes[x].kind not in HUB_KINDS or len(adj.get(x, ())) < HUB_PARTS:
            continue
        rest = nodes - {x}
        near = {y for y in adj[x] if y in rest}
        comps = _components(_reach(near, rest, adj), adj)
        if sum(1 for c in comps if c & near) >= HUB_PARTS:
            out.append(x)
    return out


def _reach(start: set[str], nodes: set[str], adj: dict[str, set[str]]) -> set[str]:
    seen, stack = set(start), list(start)
    while stack:
        x = stack.pop()
        for y in adj.get(x, ()):
            if y in nodes and y not in seen:
                seen.add(y)
                stack.append(y)
    return seen


def _name(g: ModelGraph, elems: set[str], adj: dict[str, set[str]], view: str) -> str:
    """A part's name: its goal's (the first by name), else its main stock's (the most wired), else its materialization's,
    else its most wired node's."""
    deg = lambda x: len(adj.get(x, set()) & elems)          # noqa: E731
    for kinds in (("goal",), ("stock", "auxiliary"), ("materialization",)):
        if view == "dynamics" and kinds == ("goal",):
            continue
        xs = [x for x in elems if g.nodes[x].kind in kinds]
        if xs:
            if kinds == ("goal",):
                return sorted(g.nodes[x].name for x in xs)[0]
            return g.nodes[sorted(xs, key=lambda x: (-deg(x), x))[0]].name
    return g.nodes[sorted(elems, key=lambda x: (-deg(x), x))[0]].name


def compute(g: ModelGraph, model, parts: set[str], start: str | None = None) -> ScopeGraph:
    """The scope graph of a slice (its node ids): see the module's words."""
    parts = {x for x in parts if x in g.nodes}
    spec = getattr(model, "spec", None)
    context = _context(g, model, parts, start)
    rel = relations(g, spec)
    blocks = {x for x in parts if g.nodes[x].kind == "block"}
    keep = parts - context - blocks
    # the truly separable parts: every link kind but fills, the hubs then taken out as context
    uadj = _adj(_union_pairs(g, keep, rel))
    hubs = _hubs(keep, uadj, g)
    if hubs:
        context |= set(hubs)
        keep -= set(hubs)
        uadj = _adj(_union_pairs(g, keep, rel))
    scopes: list[Scope] = []
    loose: dict[str, set[str]] = {}
    taken: set[str] = set()

    def add(view: str, elems: set[str], adj, rest: bool = False, name: str | None = None) -> Scope:
        base = "rest" if rest else name or _name(g, elems, adj, view)
        sid, k = f"{view}:{base}", 2
        while sid in taken:
            sid, k = f"{view}:{base}-{k}", k + 1
        taken.add(sid)
        s = Scope(sid, view, base, frozenset(elems), rest)
        scopes.append(s)
        return s

    def cut(view: str, nodes: set[str], adj, singles_are_parts=False) -> list[Scope]:
        got, rest = [], set()
        for c in sorted(_components(nodes, adj), key=lambda c: (-len(c), min(c))):
            if view == "control" and not any(g.nodes[x].kind in ("goal", "controller") for x in c):
                loose.setdefault(view, set()).update(c)      # (a valve moving a flow, no one deciding: no loop)
                continue
            if len(c) == 1 and not singles_are_parts:
                (x,) = c
                if g.nodes[x].kind in CONTENT:
                    rest.add(x)
                else:
                    loose.setdefault(view, set()).add(x)
                continue
            got.append(add(view, c, adj))
        if rest:
            got.append(add(view, rest, adj, rest=True))
        return got

    # the blocks: each joins the part of the roles it fills, when they are all in one; else it is context
    def with_blocks(ss: list[Scope]) -> None:
        for b in sorted(blocks):
            roles = {e.target for e in g.out.get(b, ()) if e.kind == "fills"}
            homes = [s for s in ss if s.elements & roles]
            if len(homes) == 1:
                homes[0].elements = homes[0].elements | {b}

    model_parts = cut("model", keep, uadj, singles_are_parts=False)
    with_blocks(model_parts)
    # dynamics
    dyn = {x for x in keep if g.nodes[x].kind in DYNAMIC}
    dadj = _adj((e.source, e.target) for e in g.edges if e.kind in ("flow", "information") and e.source in dyn
                and e.target in dyn)
    cut("dynamics", dyn, dadj)
    # control: the goals, controllers, valves and the sensors a controller reads, with the plant they measure and set
    ctl = {x for x in keep if g.nodes[x].kind in CONTROL}
    for x in list(ctl):
        if g.nodes[x].kind == "controller":
            ctl |= {s for s, e in g.neighbours(x, ("signal",), "in") if g.nodes[s].kind == "sensor" and s in keep}
    plant = set()
    for x in ctl:
        if g.nodes[x].kind == "sensor":
            plant |= {m for m, e in g.neighbours(x, ("signal",), "in") if m in keep}
        if g.nodes[x].kind == "valve":
            plant |= {f for f, e in g.neighbours(x, ("signal",), "out") if f in keep}
    ctl |= plant
    cadj = _adj([(e.source, e.target) for e in g.edges if e.kind == "signal" and e.source in ctl and e.target in ctl]
                + [(e.source, e.target) for e in g.edges if e.kind == "flow" and e.source in plant and e.target in plant])
    control_parts = cut("control", ctl, cadj)
    with_blocks(control_parts)
    # each goal's loop
    if model is not None:
        from .select import goal_loop
        for x in sorted(x for x in keep if g.nodes[x].kind == "goal"):
            lp = (goal_loop(g, model, g.nodes[x].name) & parts) - context
            lp = {y for y in lp if g.nodes[y].kind != "block" or y in blocks}
            if len(lp) > 1:
                add("loop", lp, cadj, name=g.nodes[x].name)
    # process: the materializations joined by their relations; each lifecycle on its own
    projs = {x for x in keep if g.nodes[x].kind == "materialization"}
    padj = _adj((a, b) for a, b in rel if a in projs and b in projs)
    counted = {p: {t for t, e in g.neighbours(p, ("counts",), "out") if t in keep} for p in projs}
    for s in cut("process", projs, padj, singles_are_parts=True):
        s.elements = s.elements | {t for p in s.elements if p in counted for t in counted[p]}
    if len(projs) > 1 or any(counted.values()):
        for p in sorted(projs):
            add("lifecycle", {p} | counted[p], padj, name=g.nodes[p].name)
    # each scope's truly separable parts, and the overlaps
    for s in scopes:
        s.parts = [m.id for m in model_parts if m.elements & s.elements] if s.view != "model" else [s.id]
    return ScopeGraph(scopes, overlaps(scopes), frozenset(context), loose, hubs)


def overlaps(scopes: list[Scope]) -> list[dict]:
    """An edge between two scopes that share elements: how many, the Jaccard index, and which contains the other."""
    out = []
    for i, a in enumerate(scopes):
        for b in scopes[i + 1:]:
            shared = len(a.elements & b.elements)
            if not shared:
                continue
            union = len(a.elements | b.elements)
            contains = "same" if a.elements == b.elements else a.id if b.elements <= a.elements else \
                b.id if a.elements <= b.elements else None
            out.append({"a": a.id, "b": b.id, "shared": shared, "jaccard": round(shared / union, 3),
                        **({"contains": contains} if contains else {})})
    return out


def scopes_of(g: ModelGraph, model, parts: set[str], start: str | None = None) -> ScopeGraph:
    """The scope graph of a slice, computed once a model load (kept on its graph, the KEPT most recent slices)."""
    kept = g.__dict__.setdefault("_scopes", {})
    key = (start, frozenset(parts))
    got = kept.get(key)
    if got is None:
        got = compute(g, model, parts, start)
        if len(kept) >= KEPT:
            kept.pop(next(iter(kept)))
        kept[key] = got
    return got


# ---- a drawing's items: the parts it draws apart, each said in the model's scopes
DRAWN_VIEW = {"dynamics": ("dynamics",), "control": ("control", "loop"), "process": ("process", "lifecycle")}
_BLANK_KINDS = ("cloud", "input", "output", "term")
_BLANK_ROLES = ("collector", "sampler")
_PART_RE = __import__("re").compile(r"\b(stock|flow|auxiliary|goal|block|materialization|sensor|valve|controller)\.([^\s:>]+)")
_PREFIX = {"stock": "stock", "flow": "flow", "blk": "block", "sum": "goal", "ref": "goal"}


def _drawn_elements(n: dict, corr: dict, g: ModelGraph) -> set[str]:
    """The model parts a drawn node is: the correspondence's (correspond.py), its id's, its materialization's."""
    nid = str(n.get("id"))
    out = {x for x in ((corr.get(nid) or {}).get("is") or ()) if x in g.nodes}
    out |= {f"{k}.{v}" for k, v in _PART_RE.findall(nid) if f"{k}.{v}" in g.nodes}
    head, _, rest = nid.partition(":")
    if head in _PREFIX and f"{_PREFIX[head]}.{rest}" in g.nodes:
        out.add(f"{_PREFIX[head]}.{rest}")
    if n.get("materialization") and f"materialization.{n['materialization']}" in g.nodes:
        out.add(f"materialization.{n['materialization']}")
    return out


def drawing_items(got: dict, g: ModelGraph, sg: ScopeGraph, shape: str) -> dict:
    """A drawing (dynamics, control or process: nodes and edges) cut into the parts it draws apart, as the page's
    split.ts cuts it (union-find over its edges and a node's parent; a blank node wired to nothing, a cloud or a
    collector, loose; content wired to nothing gathered into one last part, ``rest``), each part an item: its drawn
    node ids, the model parts it draws (``elements``), the scope of this view it is (``scope``: the one sharing most,
    by the Jaccard index) and every scope of this view it draws something of (``scopes``: more than one when the
    drawing joins what the model's links keep apart). Each item is the diagram shape over its nodes: the same answer,
    cut (``loose`` names what is in none)."""
    nodes = [n for n in got.get("nodes") or [] if isinstance(n, dict)]
    edges = [e for e in got.get("edges") or [] if isinstance(e, dict)]
    ids = [str(n.get("id")) for n in nodes]
    known = set(ids)
    up = {i: i for i in ids}

    def find(x: str) -> str:
        while up[x] != x:
            up[x] = up[up[x]]
            x = up[x]
        return x
    degree: dict[str, int] = {}

    def join(a: str, b: str) -> None:
        if a in known and b in known:
            ra, rb = find(a), find(b)
            if ra != rb:
                up[max(ra, rb)] = min(ra, rb)
    for e in edges:
        s, t = str(e.get("source", e.get("from", ""))), str(e.get("target", e.get("to", "")))
        join(s, t)
        degree[s] = degree.get(s, 0) + 1
        degree[t] = degree.get(t, 0) + 1
    for n in nodes:
        par = n.get("parent")
        if par and str(par) in known:
            join(str(n["id"]), str(par))
            degree[str(n["id"])] = degree.get(str(n["id"]), 0) + 1
    groups: dict[str, list[dict]] = {}
    for n in nodes:
        groups.setdefault(find(str(n["id"])), []).append(n)
    corr = ((got.get("corr") or {}).get("shapes") or {})
    mine = [s for s in sg.scopes if s.view in DRAWN_VIEW.get(shape, ())]
    items, rest, loose = [], [], []
    for grp in groups.values():
        if len(grp) == 1 and not degree.get(str(grp[0]["id"])):
            n = grp[0]
            if n.get("kind") in _BLANK_KINDS or n.get("role") in _BLANK_ROLES:
                loose.append(str(n["id"]))
            else:
                rest.append(n)
            continue
        items.append(grp)
    items.sort(key=lambda grp: (-len(grp), min(str(n["id"]) for n in grp)))
    if rest:
        items.append(rest)
    out = []
    for k, grp in enumerate(items):
        elems = set().union(*(_drawn_elements(n, corr, g) for n in grp))
        scored = sorted(((len(s.elements & elems) / max(1, len(s.elements | elems)), s) for s in mine
                         if s.elements & elems), key=lambda x: (-x[0], x[1].id))
        base = [x for x in scored if x[1].view == shape]
        best = (base or scored or [(0.0, None)])[0]
        primary = best[1]
        out.append({"item": k, "nodes": [str(n["id"]) for n in grp], "elements": sorted(elems),
                    "scope": primary.id if primary else None, "label": primary.name if primary else None,
                    "jaccard": round(best[0], 3), "scopes": [s.id for _, s in base],
                    "parts": sorted({p for _, s in scored for p in s.parts}),
                    **({"context": True} if elems and not scored and elems <= sg.context else {}),
                    **({"rest": True} if rest and grp is rest else {})})
    return {"items": out, "loose": sorted(loose)}
