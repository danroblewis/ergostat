"""The graph a model query asks (docs/bible/proposals/model-query.md 5.1, revision 4): one directed graph of the model's
parts, the same for the three views, built once a model load (kept in the spec's lookups, made again when they are).

Its nodes are model parts only, each ``kind.name`` as the model names it:

- ``stock``, ``flow``, ``auxiliary``, ``parameter``: the dynamics parts;
- ``sensor``, ``controller``, ``valve``: the three roles (invariant 2), named as the flat model names them (a sensor
  ``inbox.main``, a goal's controller by the goal's name, a valve by the block that moves its flow);
- ``block``: an agent, with its rung (``person``, ``ai``, ``narrow-ai``, ``decision``, ``program``, ``rule``) and the
  daemon ergostat runs for it (``daemon``: a collector's), if any;
- ``goal``, ``materialization`` and ``budget`` (a cap the model declares: ``budget.daily`` the model's own day budget, and a
  template's caps, modelling's ``ai-daily`` and ``draft-budget``, with the blocks each covers);
- ``daemon`` (a long-lived runner the model declares, ``daemons:``, with the blocks it serves) and ``system`` (a system
  the model declares, in itself and the systems it is within): parts for their readings only (the engine's state of a
  daemon, a system's quiet sentence), never drawn and with no edges; ``fold`` and ``in`` still speak of systems.

Its edges, each of one kind: ``flow`` (a stock to its outflow, an inflow to its stock), ``information`` (what a flow or
an auxiliary is driven by, with its sign; a parameter its equation names), ``signal`` (a stock or flow to its sensor,
the sensor to the controller reading it, the controller to the valve it sets, the valve to its flow, a goal to its
controller), ``fills`` (a block to the role it fills) and ``counts`` (a materialization to the stock or flow it counts).

What a view draws beside these (clouds, gaps, desired levels, shadows, summing junctions, a materialization's states) is
derived after the query, never selectable."""

from __future__ import annotations

from dataclasses import dataclass, field

NODE_KINDS = ("stock", "flow", "auxiliary", "parameter", "sensor", "controller", "valve", "block", "goal", "materialization",
              "budget", "daemon", "system")
EDGE_KINDS = ("flow", "information", "signal", "fills", "counts")
RUNG_WORDS = {"narrow": "narrow-ai", "narrow_ai": "narrow-ai"}
BUDGET_VALUES = ("ai-daily", "draft-budget")       # a template's caps (its values), each a budget of its system's blocks


@dataclass
class Node:
    id: str
    kind: str
    name: str
    system: str | None = None
    props: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    kind: str
    sign: str | None = None
    inferred: bool = False


class ModelGraph:
    """The nodes by id, the edges, and each node's edges out and in (by kind), with each node's chain of systems."""

    def __init__(self):
        self.nodes: dict[str, Node] = {}
        self.edges: list[Edge] = []
        self.out: dict[str, list[Edge]] = {}
        self.into: dict[str, list[Edge]] = {}
        self.chains: dict[str, list[str]] = {}

    def add(self, kind: str, name: str, system: str | None = None, **props) -> str:
        nid = f"{kind}.{name}"
        if nid not in self.nodes:
            self.nodes[nid] = Node(nid, kind, name, system, props)
        return nid

    def link(self, a: str, b: str, kind: str, sign: str | None = None, inferred: bool = False) -> None:
        if a in self.nodes and b in self.nodes and a != b:
            e = Edge(a, b, kind, sign, inferred)
            self.edges.append(e)
            self.out.setdefault(a, []).append(e)
            self.into.setdefault(b, []).append(e)

    def neighbours(self, nid: str, kinds, direction: str = "both") -> list[tuple[str, Edge]]:
        got = []
        if direction in ("out", "both"):
            got += [(e.target, e) for e in self.out.get(nid, ()) if e.kind in kinds]
        if direction in ("in", "both"):
            got += [(e.source, e) for e in self.into.get(nid, ()) if e.kind in kinds]
        return got

    def find(self, name: str, kinds=NODE_KINDS) -> str | None:
        """A bare name's part: the first kind in ``kinds`` that has one of that name."""
        return next((f"{k}.{name}" for k in kinds if f"{k}.{name}" in self.nodes), None)


def _sign(v) -> str | None:
    if v in (1, "+", "1"):
        return "+"
    if v in (-1, "-", "-1"):
        return "-"
    return None


def build(model) -> ModelGraph:
    """The model's graph (5.1), from its compiled spec and its flat roles."""
    g = ModelGraph()
    spec = getattr(model, "spec", None)
    sp = spec if spec is not None else None
    stocks = getattr(sp, "stocks", None) or {}
    flows = getattr(sp, "flows", None) or {}
    auxes = getattr(sp, "auxiliaries", None) or {}
    params = getattr(sp, "parameters", None) or {}
    goals = getattr(sp, "goals", None) or {}
    blocks = getattr(sp, "blocks", None) or {}
    kinds = getattr(sp, "items", None) or {}

    def sys_of(part) -> str | None:
        s = getattr(part, "system", None)
        if s:
            return s
        tags = getattr(part, "systems", None) or []
        return tags[0] if tags else None

    for n, x in model.stocks.items():                 # (the flat model's stocks hold the auxiliaries too)
        own = auxes.get(n) if n in auxes else stocks.get(n)
        kind = "auxiliary" if (n in auxes or getattr(x, "auxiliary", False)) else "stock"
        g.add(kind, n, sys_of(own) or sys_of(x), inferred=bool(getattr(own, "inferred", None)),
              unit=getattr(x, "unit", ""))
    for n, x in params.items():
        g.add("parameter", n, x.system, inferred=bool(x.inferred), unit=x.unit, value=x.value)
    for n, f in model.flows.items():
        own = flows.get(n)
        g.add("flow", n, sys_of(own) or sys_of(f), inferred=bool(getattr(own, "inferred", None)),
              disturbance=bool(f.disturbance))
    for n, a in model.agents.items():
        b = blocks.get(n)
        g.add("block", n, sys_of(b) if b is not None else None, rung=RUNG_WORDS.get(a.kind, a.kind),
              type=getattr(b, "type", None), model=_model_of(b), daemon=_daemon_of(b))
    for n, b in blocks.items():
        if f"block.{n}" not in g.nodes:
            g.add("block", n, b.system, rung=None, type=b.type, model=_model_of(b), daemon=_daemon_of(b))
    for n, x in goals.items():
        g.add("goal", n, x.system, of=str(x.of), hold=f"{x.hold.op} {x.hold.value:g}", unit="",
              tolerance=float(x.tolerance or 0.0))
    from ..spec.item_systems import OTHER, kind_systems
    where = kind_systems(sp) if sp is not None else {}
    for n in kinds:                       # (one nothing places, the Items page's "other": in no system, at the top)
        g.add("materialization", n, (lambda s: None if s == OTHER else s)((where.get(n) or {}).get("system")))
    for n, s in model.sensors.items():
        tgt = model.stocks.get(s.measures) or model.flows.get(s.measures)
        g.add("sensor", n, sys_of(tgt) if tgt is not None else sys_of(s), measures=s.measures, implied=s.implied,
              unit=_sensor_unit(model, s))
    for n, c in model.controllers.items():
        gl = goals.get(n)
        g.add("controller", n, gl.system if gl is not None else sys_of(c), holds=c.holds, agent=c.agent)
    for n, v in model.valves.items():
        b = blocks.get(v.agent or "") or blocks.get(n)
        g.add("valve", n, (b.system if b is not None else None) or sys_of(model.flows.get(v.flow)) or sys_of(v),
              flow=v.flow, agent=v.agent)
    _budgets(g, sp, blocks)
    _daemons_and_systems(g, sp, model, blocks)

    def at(name: str) -> str | None:                  # a stock's, an auxiliary's or a flow's node, by its name
        return next((f"{k}.{name}" for k in ("stock", "auxiliary", "flow") if f"{k}.{name}" in g.nodes), None)

    for n, f in model.flows.items():                  # flow: a stock to its outflow, an inflow to its stock
        if f.source and (s := at(f.source)):
            g.link(s, f"flow.{n}", "flow")
        if f.target and (t := at(f.target)):
            g.link(f"flow.{n}", t, "flow")
    for table in (flows, auxes):                      # information: what a flow or an auxiliary is driven by
        for n, x in table.items():
            me = at(n)
            for r in x.driven_by:
                src = f"{r.kind}.{r.name}" if f"{r.kind}.{r.name}" in g.nodes else at(r.name)
                if src and me:
                    g.link(src, me, "information", _sign(x.polarity.get(str(r))), str(r) in (x.inferred_links or {}))
            eq = getattr(x, "equation", None)
            for pname in (getattr(eq, "parameters", None) or ()):
                if me:
                    g.link(f"parameter.{pname}", me, "information")
    for n, x in model.stocks.items():                 # (an older model's auxiliary: its driven-by on the flat part)
        if n not in auxes:
            for src in getattr(x, "driven_by", ()) or ():
                if (s := at(src)):
                    g.link(s, at(n) or "", "information", _sign(x.polarity.get(src)))
    for n, s in model.sensors.items():                # signal: measured → sensor → controller → valve → flow
        if (m := at(s.measures)):
            g.link(m, f"sensor.{n}", "signal")
    for n, c in model.controllers.items():
        for s in ([] if c.open_loop else c.reads):
            g.link(f"sensor.{s}", f"controller.{n}", "signal")
        for v in c.drives:
            g.link(f"controller.{n}", f"valve.{v}", "signal")
        if n in goals:
            g.link(f"goal.{n}", f"controller.{n}", "signal")
    for n, v in model.valves.items():
        g.link(f"valve.{n}", f"flow.{v.flow}", "signal")
    for t, kind in ((model.sensors, "sensor"), (model.controllers, "controller"), (model.valves, "valve")):
        for n, x in t.items():                        # fills: a block → the role it fills
            if x.agent:
                g.link(f"block.{x.agent}", f"{kind}.{n}", "fills")
    if sp is not None and kinds:                      # counts: a materialization → what it counts
        for s in sp.sensors():
            k = (s.items or {}).get("kind") if s.items else None
            if k and (m := at(s.of.name)):
                g.link(f"materialization.{k}", m, "counts")
        for n, x in stocks.items():
            k = (getattr(x, "items", None) or {}).get("kind")      # (a stock's items: {kind, state}, as compiled)
            if k and (m := at(n)):
                g.link(f"materialization.{k}", m, "counts")
    for nid, x in g.nodes.items():
        g.chains[nid] = list(sp.chain(x.system)) if sp is not None and x.system else ([x.system] if x.system else [])
    return g


def _model_of(b) -> str | None:
    p = getattr(b, "params", None) or {}
    v = p.get("model") or p.get("ai-model")
    return str(v) if v else None


def _daemon_of(b) -> str | None:
    """The daemon a block's runs are served by (its ``daemon:``, by name): one ergostat runs, a collector's."""
    return ((getattr(b, "params", None) or {}).get("daemon") or None) if b is not None else None


def _sensor_unit(model, s) -> str:
    """What a sensor's readings count: its own unit (its collector's), else what it measures: a stock's or an
    auxiliary's unit, a flow's an hour (a flow's sensor reads its rate per hour), its own unit else its stocks'."""
    if getattr(s, "unit", ""):
        return s.unit
    if (st := model.stocks.get(s.measures)) is not None:
        return getattr(st, "unit", "") or ""
    if (f := model.flows.get(s.measures)) is not None:
        u = f.unit or next((getattr(model.stocks.get(x), "unit", "") for x in (f.target, f.source)
                            if model.stocks.get(x) is not None and getattr(model.stocks.get(x), "unit", "")), "")
        return f"{u}/h" if u and u != "1" else ""
    return ""


def _budgets(g: ModelGraph, spec, blocks: dict) -> None:
    """Each cap the model declares: its own day budget (``daily``), and a template's (its values ``ai-daily``,
    ``draft-budget``), covering the blocks of that template's system."""
    if spec is None:
        return
    b = getattr(spec, "budget", None)
    if b is not None and isinstance(getattr(b, "daily", None), int | float):
        g.add("budget", "daily", None, cap=float(b.daily), covers=sorted(blocks), by="budget.daily")
    for system, u in (getattr(spec, "uses", None) or {}).items():
        for k in BUDGET_VALUES:
            v = ((u or {}).get("values") or {}).get(k)
            if isinstance(v, int | float) and not isinstance(v, bool) and f"budget.{k}" not in g.nodes:
                covers = sorted(n for n, x in blocks.items() if system in spec.chain(x.system))
                g.add("budget", k, system, cap=float(v), covers=covers, by=f"{system}.{k}")


def _daemons_and_systems(g: ModelGraph, spec, model, blocks: dict) -> None:
    """Each daemon the model declares (in the system of the first block it serves, by name), and each system."""
    for n, d in (getattr(spec, "daemons", None) or {}).items():
        serves = sorted(b for b, x in blocks.items() if _daemon_of(x) == n)
        g.add("daemon", n, blocks[serves[0]].system if serves else None, run=getattr(d, "run", None),
              concurrency=getattr(d, "concurrency", None), warm=bool(getattr(d, "warm", False)), blocks=serves)
    names = list(getattr(spec, "systems", None) or ()) if spec is not None else []
    names += [s for s in (model.system_names() if hasattr(model, "system_names") else ()) if s not in names]
    for s in names:
        x = (getattr(spec, "systems", None) or {}).get(s) if spec is not None else None
        g.add("system", s, s, description=getattr(x, "description", None) or "")


def graph_of(model) -> ModelGraph:
    """The model's graph, built once a model load (kept beside the spec's own lookups)."""
    spec = getattr(model, "spec", None)
    if spec is not None:
        kept = spec.lookups().kept
        got = kept.get("modelquery.graph")
        if got is None or got[0] is not model:
            got = kept["modelquery.graph"] = (model, build(model))
        return got[1]
    got = getattr(model, "_modelquery_graph", None)
    if got is None:
        got = build(model)
        try:
            model._modelquery_graph = got
        except Exception:
            pass
    return got
