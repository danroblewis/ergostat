"""Which parts of a drawing moved in the window: each node and edge of the Dynamics and Blocks drawings marked
``active`` (true or false) from the moment's snapshot (state.py), so that, while the drawing shows its numbers, the
parts where nothing moved are drawn in the muted grey and the rest in ink (docs/DESIGN.md §8.1: de-emphasise to
emphasise; tone, never hue). Nothing is hidden or moved: the mark is data, the page draws it.

Active in the snapshot's window: a flow that moved anything (its rate is not 0, or its valve opened); a stock whose
level changed or that holds something (its level is not 0); a block that ran, is running or failed (its agent's
runs), or a controller that decided; a sensor that read; a goal whose error is not 0 or that is off; a disturbance
whose rate is not 0. A wire or connector is active when both its ends are, or when the signal it carries moved. What
is not known (nothing read) is active: what is not measured is never greyed. No snapshot, no marks."""

from __future__ import annotations

from .spec.ir import Ref

Known = bool | None          # True: it moved; False: nothing moved in the window; None: not known (drawn as active)


class Activity:
    """The snapshot read for what moved in its window."""

    def __init__(self, snap: dict, spec=None):
        self.snap, self.spec = snap or {}, spec
        self.since = float(self.snap.get("at") or 0.0) - float(self.snap.get("window") or 0.0)
        self._systems: dict[str, Known] = {}

    # -- the parts

    def stock(self, name: str) -> Known:
        s = (self.snap.get("stocks") or {}).get(name)
        if s is None:                                 # an auxiliary: what the loop that holds it reads
            lp = next((x for x in (self.snap.get("loops") or {}).values() if x.get("stock") == name), None)
            v = lp.get("value") if lp else None
            return None if v is None else _nonzero(v)
        v = s.get("value")
        if v is None:
            return None
        pts = s.get("points") or []
        changed = bool(s.get("change")) or any(p[1] != pts[0][1] for p in pts[1:])
        return changed or _nonzero(v)

    def flow(self, name: str) -> Known:
        f = (self.snap.get("flows") or {}).get(name)
        if f is None:
            return None
        if ((f.get("openings") or {}).get("count") or 0) > 0:
            return True
        r = f.get("rate")
        return None if r is None else _nonzero(r)

    def goal(self, name: str) -> Known:
        lp = (self.snap.get("loops") or {}).get(name)
        if lp is None:
            return None
        if lp.get("status") == "off" or lp.get("missed"):
            return True
        e = lp.get("error")
        return None if e is None or not isinstance(e, (int, float)) else _nonzero(e)

    def agent(self, name: str) -> Known:
        """A block's agent: it ran, failed or is running in the window; a daemon, that it printed a line or served."""
        a = (self.snap.get("agents") or {}).get(name)
        d = (self.snap.get("daemons") or {}).get(name)
        if d is not None and ((d.get("last_line") or 0) >= self.since or (d.get("in_flight") or 0) > 0):
            return True
        if a is None:
            return None if d is None else False
        return bool((a.get("runs") or 0) > 0 or (a.get("failed") or 0) > 0 or a.get("running_since") is not None
                    or _at(a.get("last")) >= self.since)

    def controller(self, name: str) -> Known:
        """A block: its agent ran, or, as a controller, it decided or opened its valve in the window."""
        got = self.agent(name)
        if got:
            return True
        roles = ((self.snap.get("agents") or {}).get(name) or {}).get("roles") or []
        names = {name, *(r.get("name") for r in roles if r.get("kind") == "controller")}
        mine = [lp for lp in (self.snap.get("loops") or {}).values()
                if lp.get("controller") in names or (lp.get("last_decision") or {}).get("source") == name]
        if not mine:
            return got
        return any(_at(lp.get("last_decision")) >= self.since or (lp.get("last_opening") or 0) >= self.since
                   for lp in mine)

    def sensor(self, names: list[str]) -> Known:
        """Sensors (the model's names: OF.NAME): whether any of them read in the window."""
        read = self.snap.get("sensors_read")
        if read is None:
            return None
        got = [read[n] for n in names if n in read]
        if not got:
            return None
        return any(t is not None and t >= self.since for t in got)

    def variable(self, var: str) -> Known:
        """A part by its key (``stock.X``, ``flow.X``, ``auxiliary.X``, ``goal.G`` or ``block.B``)."""
        kind, _, name = var.partition(".")
        if kind in ("stock", "auxiliary"):
            return self.stock(name)
        if kind == "flow":
            return self.flow(name)
        if kind == "goal":
            return self.goal(name.split(".")[0])
        if kind == "block":
            return self.controller(name)
        return None

    def system(self, name: str) -> Known:
        """A system drawn closed: active when any part inside it (at any depth) is, not known when none is known."""
        if name in self._systems:
            return self._systems[name]
        spec, got = self.spec, None
        if spec is not None:
            parts = [(k, n) for k, t in (("stock", spec.stocks), ("auxiliary", spec.auxiliaries), ("flow", spec.flows),
                                         ("goal", spec.goals), ("block", spec.blocks)) for n in t]
            for k, n in parts:
                if name not in spec.chain(spec.owner(Ref(k, n))):
                    continue
                a = self.variable(f"{k}.{n}")
                if a:
                    got = True
                    break
                if a is False:
                    got = False
        self._systems[name] = got
        return got


def _nonzero(v) -> bool:
    try:
        return abs(float(v)) > 1e-12
    except (TypeError, ValueError):
        return True


def _at(x) -> float:
    t = x.get("time") if isinstance(x, dict) else None
    return float(t) if isinstance(t, (int, float)) else float("-inf")


def _mark(nodes: list[dict], edges: list[dict], of_node, of_edge) -> None:
    """``active`` on each node (``of_node``: Known), then on each edge: its signal moved (``of_edge``), or both its
    ends are active. Not known is active."""
    on = {}
    for n in nodes:
        a = of_node(n)
        on[n["id"]] = n["active"] = a is not False
    for e in edges:
        a = of_edge(e)
        e["active"] = bool(a) or (on.get(e.get("source"), True) and on.get(e.get("target"), True))


# ---- the Dynamics drawing

def dynamics(g: dict, snap: dict | None, spec=None) -> dict:
    """The Dynamics drawing's nodes and edges marked ``active`` (in place; ``g`` returned)."""
    if not snap or not g.get("nodes"):
        return g
    act = Activity(snap, spec)

    def node(n: dict) -> Known:
        k, id_ = n.get("kind"), str(n.get("id") or "")
        if n.get("goal") and n.get("role") in ("desired", "gap"):
            return act.goal(n["goal"])
        if k in ("stock", "auxiliary") and id_.startswith("stock:"):
            return act.stock(id_.split(":", 1)[1])
        if k in ("valve", "disturbance", "cloud") and n.get("flow"):
            got = act.flow(n["flow"])
            if got is not None or k == "cloud":
                return got
        if k in ("valve", "disturbance") and n.get("rate") is not None:   # (a residual: its rate)
            return _nonzero(n["rate"])
        if k == "system":
            return act.system(n.get("label") or "")
        return None

    def edge(e: dict) -> Known:
        return act.flow(e["flow"]) if e.get("kind") == "pipe" and e.get("flow") else None

    _mark(g["nodes"], g.get("edges") or [], node, edge)
    return g


# ---- the Blocks drawing

def blocks(g: dict, snap: dict | None, spec) -> dict:
    """The Blocks drawing's nodes and edges marked ``active`` (in place; ``g`` returned). A bus, a mux or a port is
    active when a wire through it is."""
    if not snap or not g.get("nodes"):
        return g
    act = Activity(snap, spec)

    def sensors(var: str) -> list[str]:
        kind, _, name = var.partition(".")
        try:
            t = spec.measured(kind).get(name)
        except Exception:
            t = None
        return [f"{name}.{x}" for x in (t.sensors if t else {})]

    def node(n: dict) -> Known:
        id_, role = str(n.get("id") or ""), n.get("role")
        kind, _, rest = id_.partition(":")
        if kind in ("ref", "sum") and role in ("reference", "comparator"):
            return act.goal(rest)
        if kind == "blk":
            return act.controller(rest)
        if kind == "sen":
            return act.sensor(sensors(rest))
        if kind == "col":
            return act.sensor([rest])
        if kind in ("proc", "gen", "out", "dist"):
            return act.variable(n.get("part") or rest)
        if kind == "psum":
            return act.variable(rest)
        if role == "subsystem" or kind == "sys":
            return act.system(n.get("system_name") or n.get("system") or rest)
        return None

    def edge(e: dict) -> Known:
        key = str(e.get("key") or "")
        parts = key.split(".")
        if key.startswith("goal.") and len(parts) >= 2:
            return act.goal(parts[1])
        if key.startswith("cmd.") and len(parts) >= 2:
            return act.controller(parts[1])
        if key.startswith("meas.") and len(parts) >= 3:
            return act.variable(f"{parts[1]}.{parts[2]}")
        if parts[0] in ("stock", "flow", "auxiliary") and len(parts) >= 2:
            return act.variable(key)
        return None

    nodes, edges = g["nodes"], g.get("edges") or []
    joins = {n["id"] for n in nodes if n.get("kind") in ("mux", "demux", "port") or str(n.get("id", "")).startswith("bus:")}
    _mark(nodes, edges, lambda n: None if n["id"] in joins else node(n), edge)
    if joins:                                         # a join: active when a wire through it is (its wires again)
        through: dict[str, bool] = {}
        for e in edges:
            for end in (e.get("source"), e.get("target")):
                if end in joins:
                    through[end] = through.get(end, False) or e["active"]
        for n in nodes:
            if n["id"] in joins:
                n["active"] = through.get(n["id"], True)
        on = {n["id"]: n["active"] for n in nodes}
        for e in edges:
            if e.get("source") in joins or e.get("target") in joins:
                e["active"] = bool(edge(e)) or (on.get(e.get("source"), True) and on.get(e.get("target"), True))
    return g
