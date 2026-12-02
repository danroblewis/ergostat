"""Systems drawn as parts: the control diagram folded by the model's tree of systems.

A system that is not open is drawn as one box, its ports the edges that cross its boundary
(each port named for the part inside it reaches, with that part's reading). Opening it puts its
parts back, inside an outline, with its own systems still boxed. Drilling into a system draws
only what is in it; what it reaches outside is drawn as terminals at its edge, named for the part
outside and the system that part is in. Folding is the cascade's view: a system seen from
outside is a block with inputs and outputs, and its loops inside are its own business.

Only a YAML model has the tree (``spec.within``); an older model is drawn as it was."""

from __future__ import annotations

from .remote import box as remote_box
from .remote import measures as remote_measures
from .spec.architecture import size, size_said
from .spec.ir import modelling_systems

WORST = ("stuck", "correcting", "unmeasured", "met")     # a goal's words, the worst first (SPEC §8)


def name_of(n: dict) -> str:
    """How a part is named at a system's edge: a flow by its own name, not its valve's."""
    return n.get("flow") if n.get("kind") in ("valve", "disturbance") and n.get("flow") else n.get("label", n["id"])


def value_of(n: dict) -> str:
    v = n.get("valueText") or n.get("rateText") or ""
    return "" if v.startswith("?") else v


def upkeep(spec, name: str) -> bool:
    """The system is ergostat's upkeep of the model (a library template marked ``internal: true``: modelling, upkeep),
    not part of the system modelled."""
    return bool(((getattr(spec, "uses", None) or {}).get(name) or {}).get("internal"))


def internal_below(spec, focus: str | None) -> set[str]:
    """The systems inside ``focus`` (None: the top level) that are ergostat's own upkeep, or inside one: what a
    system's Overview leaves out of its diagrams (``internal=hide``). ``focus`` itself is never among them: an internal
    system's own Overview draws it whole."""
    out: set[str] = set()
    for s in getattr(spec, "systems", None) or {}:
        ch = spec.chain(s)                                    # innermost first
        if focus is not None:
            if focus not in ch or s == focus:
                continue
            ch = ch[:ch.index(focus)]
        if any(upkeep(spec, x) for x in ch):
            out.add(s)
    return out


def default_open(spec, focus: str | None) -> set[str]:
    """A system alone in a parent with nothing of its own is opened: a box with nothing beside it says nothing
    (docs/proposals/hierarchical-views.md 3.1, ``scope.seen_through``). A parent that defines a stock, flow, auxiliary,
    goal or block of its own opens none: its own parts are beside the box. A ``once`` library template's system
    (``use: modelling``) is not counted beside it: it is the template's, not the model's. ergostat's own upkeep
    (``upkeep``: modelling) is never opened of itself, even alone: a model with no part of its own yet opens on that,
    not on modelling's pipeline (round 3: Diagrams opened on "AI block improver" with AI off). A remote starts closed."""
    from .spec.scope import seen_through
    return set(seen_through(spec, focus))


def inside_words(goals: dict[str, list[str]]) -> str | None:
    """A closed system's goals in its own words, quietly: "1 goal stuck inside: x", "2 goals met" (hierarchical views
    3.2: the child's news, drawn in ink on its box)."""
    if not goals:
        return None
    bad = [(w, goals[w]) for w in ("stuck", "correcting") if goals.get(w)]
    if bad:
        return "; ".join(f"{len(gs)} goal{'s' if len(gs) != 1 else ''} {w} inside: {', '.join(sorted(gs))}" for w, gs in bad)
    n = sum(len(v) for v in goals.values())
    if len(goals.get("met") or []) == n:
        return f"{n} goal{'s' if n != 1 else ''} met inside"
    return ", ".join(f"{len(goals[w])} {w}" for w in ("met", "unmeasured") if goals.get(w)) + " inside"


def chain_of(spec, model, node_id: str) -> list[str]:
    """The node's systems, outermost first."""
    kind, _, rest = node_id.partition(":")
    name = rest.split(":")[0]
    if kind in ("gap", "desired"):                     # a goal's, drawn in the dynamics view: where its controller is
        part = model.controllers.get(name)
    elif kind == "decision":                           # a block drawn as a decision: in its own system
        b = spec.blocks.get(name)
        return list(reversed(spec.chain(b.system))) if b else []
    else:
        part = model.part(name) if kind != "cloud" else model.flows.get(name)
    tags = list(getattr(part, "systems", None) or [])
    return list(reversed(tags))


def fold(g: dict, model, open_: set[str] | None, focus: str | None = None, reads: dict | None = None,
         hide: set[str] | None = None) -> dict:
    """``reads``: when the sensors of what remotes' boxes show last read (``remote.measures.read_times``); ``hide``: the
    systems left out, their parts and what joins them (``internal_below``: ergostat's own, on an Overview)."""
    spec = getattr(model, "spec", None)
    if spec is None or not spec.systems or g.get("kind") not in ("control", "dynamics"):
        return g
    if open_ is None:
        open_ = default_open(spec, focus)
    if "*" in open_:
        open_ = set(spec.systems)
    nodes = {n["id"]: n for n in g["nodes"]}
    chains = {i: chain_of(spec, model, i) for i in nodes}

    def rep(i: str) -> str:
        ch = chains[i]
        if hide and hide & set(ch):
            return "hide"
        if focus:
            if focus not in ch:
                return f"term:{i}"
            ch = ch[ch.index(focus) + 1:]
        for s in ch:
            if s not in open_:
                return f"system:{s}"
        return i

    reps = {i: rep(i) for i in nodes}
    out_nodes: dict[str, dict] = {}
    for i, n in nodes.items():
        r = reps[i]
        if r == i:
            ch = chains[i]
            shown = [s for s in ch if s in open_ and (not focus or (focus in ch and ch.index(s) > ch.index(focus)))]
            out_nodes[i] = {**n, "systems": shown[::-1]}               # the outlines it is drawn inside
    boxes: dict[str, dict] = {}
    terms: dict[str, dict] = {}
    for i, r in reps.items():
        if r.startswith("system:") and r not in boxes:
            name = r.split(":", 1)[1]
            ch = spec.chain(name)                                      # innermost first
            boxes[r] = {"id": r, "kind": "system", "label": name, "description": spec.systems.get(name, ""),
                        "systems": [s for s in ch[1:] if s in open_ and s != focus and (not focus or focus in ch[1:])],
                        "ports": [], "loops": {}, "status": None, "inner": spec.inner_loops(name),
                        "subsystems": spec.subsystems(name), "parts": 0, "remote": remote_box(spec, name),
                        "size": size_said(size(spec, name)),             # parts, loops, depth (architecture.py)
                        "upkeep": upkeep(spec, name)}                    # the model's own upkeep: drawn last, set apart
        if r.startswith("system:"):
            boxes[r]["parts"] += 1
            boxes[r].setdefault("holds", []).append(i)            # (correspond.py: what it holds, as drawn)
        elif r.startswith("term:"):
            n = nodes[i]
            ch = chains[i]
            terms[r] = {"id": r, "kind": "terminal", "label": name_of(n), "of": n.get("kind"), "systems": [],
                        "in": ch[-1] if ch else None, "valueText": value_of(n),
                        **({"measured": n["measured"], "named": n.get("label")} if n.get("measured") else {})}

    def port(box: str, side: str, orig: str) -> str:
        n = nodes[orig]
        pid = f"{box}:{side}:{orig}"
        b = boxes[box]
        if not any(p["id"] == pid for p in b["ports"]):
            b["ports"].append({"id": pid, "side": side, "part": orig, "label": name_of(n), "kind": n.get("kind"),
                               "value": value_of(n), "named": n.get("label"),   # named: the part's own label (a valve's)
                               **({"measured": n["measured"]} if n.get("measured") else {})})
        return pid

    edges, seen = [], set()
    used_terms: set[str] = set()
    for e in g["edges"]:
        s, t = reps.get(e["source"], e["source"]), reps.get(e["target"], e["target"])
        if s == t or (s.startswith("term:") and t.startswith("term:")) or "hide" in (s, t):
            continue
        if s.startswith("term:") or t.startswith("term:"):
            used_terms.add(s if s.startswith("term:") else t)
        ne = {**e, "source": s, "target": t}
        if s.startswith("system:"):
            ne["sourcePort"] = port(s, "out", e["source"])
        if t.startswith("system:"):
            ne["targetPort"] = port(t, "in", e["target"])
        if s != e["source"] or t != e["target"]:
            key = (s, ne.get("sourcePort"), t, ne.get("targetPort"), e["kind"])
            if key in seen:
                continue
            seen.add(key)
            ne["id"] = f"{e['id']}~"
        edges.append(ne)
    for lp_name, lp in (g.get("loops") or {}).items():
        ctl = f"controller:{lp_name}"
        r = reps.get(ctl, ctl)
        if r.startswith("system:"):
            st = lp.get("word") or "unmeasured"
            boxes[r]["loops"][st] = boxes[r]["loops"].get(st, 0) + 1
        lp["nodes"] = sorted({reps.get(x, x) for x in lp.get("nodes", [])} - {"hide"})
    if hide:                                             # a feedback loop through a part left out: not drawn here
        g["causalLoops"] = [c for c in g.get("causalLoops") or [] if not any(reps.get(x) == "hide" for x in c.get("nodes", []))]
    for c in g.get("causalLoops") or []:                 # each feedback loop's members, as drawn here
        ns = [reps.get(x, x) for x in c.get("nodes", [])]
        ns = [x for i, x in enumerate(ns) if not i or ns[i - 1] != x]
        while len(ns) > 1 and ns[0] == ns[-1]:
            ns.pop()
        c["nodes"] = ns
    loops = g.get("loops") or {}
    for b in boxes.values():                                 # the box as a control panel: the measures it shows
        name = b["label"]
        shown = remote_measures.refs(spec, name, loops)      # a remote's: its own rules (remote/measures.py)
        named_goal: dict[str, str] = {}
        if shown is None:
            shown = []
            for r in spec.show.get(name, []):
                if r.kind == "goal":                          # show: goal.NAME: its part, with its setpoint and state
                    of = spec.goals[r.name].of
                    nid = f"{'flow' if of.kind == 'flow' else 'stock'}:{of.name}"
                    named_goal[nid] = r.name
                    shown.append(nid)
                else:
                    shown.append(f"{'flow' if r.kind == 'flow' else 'stock'}:{r.name}")
        if not shown and b["upkeep"]:                        # ergostat's own upkeep: none unless the model writes its show:
            shown = []
        elif not shown and not b["remote"]:                  # by default its goals' measures, its own first
            mine = [(len(spec.chain(spec.goals[k].system)), k) for k in loops
                    if k in spec.goals and name in spec.chain(spec.goals[k].system)]
            shown = [f"stock:{spec.goals[k].of.name}" if spec.goals[k].of.kind != "flow" else f"flow:{spec.goals[k].of.name}"
                     for _, k in sorted(mine)][:5]
        b["measures"] = []
        for nid in dict.fromkeys(shown):
            n = nodes.get(nid, {})
            lname = nid.split(":", 1)[1]
            goal = named_goal.get(nid) or next((k for k, lp in loops.items() if lp.get("stock") == lname), None)
            lp = loops.get(goal, {}) if goal else {}
            b["measures"].append({"part": nid, "label": lname, "value": n.get("valueText") or n.get("rateText") or "?",
                                  "unit": n.get("unit", ""), "points": (n.get("points") or [])[-40:],
                                  "goal": goal, "setpoint": lp.get("setpoint"), "status": lp.get("status")})
        if b["remote"]:
            remote_measures.mark(spec, b, reads)
    from .modelquery.select import shown, stuck_goals
    here = focus or ""
    stuck = stuck_goals(loops)
    for b in boxes.values():                                 # every goal inside it, at any depth, by its state
        for k, lp in loops.items():
            if k in spec.goals and b["label"] in spec.chain(spec.goals[k].system):
                b.setdefault("goals_inside", {}).setdefault(lp.get("word") or "unmeasured", []).append(k)
    for b in boxes.values():
        # its outline: the worst of the goals inside it that the view depends on (an edge brings them here: the
        # owner's decision of 2026-12-01); every other goal's state is its quiet "inside" line, never the parent failing
        # (a goal the view has only by its needs: counted only while stuck, met goals never percolate)
        held = {w: [k for k in ks if shown(spec, here, k, stuck)] for w, ks in (b.get("goals_inside") or {}).items()}
        b["status"] = next((w for w in WORST if held.get(w)), None)
        b["inside"] = inside_words(b.get("goals_inside") or {})
        b["ports"].sort(key=lambda p: (p["side"], p["label"]))
    for e in edges:
        e["loops"] = [k for k, lp in (g.get("loops") or {}).items() if e["source"] in lp["nodes"] and e["target"] in lp["nodes"]]
    return {**g, "nodes": [*out_nodes.values(), *boxes.values(), *(terms[t] for t in sorted(used_terms))], "edges": edges,
            "open": sorted(open_), "focus": focus, "tree": {s: {"within": spec.within.get(s), "description": d,
                                                               **({"remote": True} if s in getattr(spec, "remotes", {}) else {}),
                                                               **({"modelling": True} if s in modelling_systems(spec) else {})}
                                                           for s, d in spec.systems.items()}}
