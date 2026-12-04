"""A loop design from the model's own loop (docs/proposals/designing-loops-step-by-step.md, section 8), and the
canonical loop for a goal when the model has none.

``reduced`` reads the model's loop for a goal (``Spec.loop``, the blocks between its controller and its valve in
order) and writes **step 0, the primitive**: the goal; its stock with every flow (an input at its **declared** rate,
else 1 an hour, said: no record is read); the controller as written; the valve, the model's own machine block with its
kind; the sensor. Every built-in the reduction left out goes on the **expansion path**, in the loop's order, as a
design move with the model's own values and names (``add-limit pctl max=3 name=lim``), so ``expand`` puts the model's
loop back one part at a time. A machine block that both decides and moves the flow stays one part: run by its declared
law when it has one; otherwise a stand-in (a proportional, gain 1, in front of it) only when asked, listed under
``stand-ins:`` with its basis, never adopted."""

from __future__ import annotations

from ..durations import human
from ..spec.ir import Ref, Setpoint
from .file import EVERY, TOP, DesignError

LEFT_OUT = ("limit", "delay")            # the built-ins a reduction takes out and puts back by expand


def _plain(v):
    if isinstance(v, Ref):
        return str(v)
    if isinstance(v, Setpoint):
        return str(v)
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_plain(x) for x in v]
    if isinstance(v, float) and v == int(v):
        return int(v)
    return v


def block_yaml(b) -> dict:
    """A compiled block as the YAML that writes it."""
    out: dict = {"type": b.type}
    for k, v in (b.params or {}).items():
        if k in ("in", "out", "description"):
            continue
        out[k] = _plain(v)
    if b.inputs:
        if list(b.inputs) == ["in"]:
            out["in"] = str(b.inputs["in"])
        else:
            out["in"] = {p: str(r) for p, r in b.inputs.items()}
    outs = [str(r) for rs in (b.outputs or {}).values() for r in rs]
    if outs:
        out["out"] = outs[0] if len(outs) == 1 else outs
    if getattr(b, "agent", None):
        out["agent"] = b.agent
    if getattr(b, "every", None) and b.type not in ("proportional", "limit", "delay", "integral", "expr", "onoff"):
        out["every"] = human(b.every)
    if getattr(b, "description", ""):
        out["description"] = b.description
    return out


def sensor_yaml(spec, stock: str) -> dict:
    """The model's own sensor on a stock as the design keeps it (so its drawing says its rung: a program's reading
    ``every 2s``, not a person's), or read by hand when the model has none the design can say. The test never runs
    it: it reads the simulated stock (through ``reality``'s lag)."""
    t = spec.measured("stock").get(stock)
    xs = [x for x in (t.sensors.values() if t else []) if x.measured or x.manual]
    x = xs[0] if xs else None
    if x is None or x.manual:
        return {"manual": True}
    when = {"every": human(x.every)} if x.every else {"cron": x.cron} if x.cron else {}
    if x.run and not x.builtin:
        return _plain({"run": x.run, **when})
    if x.items:
        return _plain({"items": dict(x.items), **when})
    return {"manual": True}


def canonical(name: str, spec, goal: str, valve_kind: str = "person") -> tuple[dict, list[str]]:
    """The canonical loop for a goal on a stock: a proportional controller, a valve (a person by default), the
    process (the stock), the sensor; its inputs at their declared rates. (design, notes)"""
    g = spec.goals.get(goal)
    if g is None:
        raise DesignError(f"no goal {goal}: the goals are {', '.join(spec.goals)}")
    if g.of.kind != "stock":
        raise DesignError(f"goal {goal} holds {g.of}: a loop design starts from a goal on a stock")
    s = spec.stocks[g.of.name]
    op, r = g.hold.op, float(g.hold.value)
    inflows = [f for f in spec.flows_of(s.name) if f.target == s.name]
    outflows = [f for f in spec.flows_of(s.name) if f.source == s.name]
    drains = op in ("<=", "<", "==")
    notes = []
    flows: dict = {}
    extra_stocks: dict = {}
    extra_params: dict = {}
    for f in inflows + outflows:
        act = spec.actuator_of(f.name)
        if act is not None:
            continue
        body = {("to" if f.target == s.name else "from"): s.name}
        up = _upstream(spec, f, s.name)
        if up is not None:                         # (a supply line: the stock it drains from kept, its equation as written)
            body.update(up[0])
            extra_stocks.update(up[1])
            extra_params.update(up[2])
        elif f.equation is None:
            body["rate"] = float(f.rate) if f.rate is not None else 1.0
            if f.rate is None:
                notes.append(f"{f.name} has no declared rate: taken as 1 an hour (no record is read)")
        else:
            body["rate"] = float(f.rate) if f.rate is not None else 1.0
            notes.append(f"{f.name}'s equation is left out: the test loads the loop with it at a rate")
        if f.description:
            body["description"] = f.description
        flows[f.name] = _plain(body)
    if op == "==" and extra_stocks:               # (held at a level through a supply line: the valve fills the line)
        drains = False
    vflow = "served" if drains else "supplied"
    valve = {"person": "reviewer", "ai": "agent", "program": "program"}.get(valve_kind, "valve")
    into = s.name
    if extra_stocks and not drains:               # (a supply line: the valve fills it, the model's own flow and valve)
        into = next(iter(extra_stocks))
        mf = next((f for f in spec.flows_of(into) if f.target == into and spec.actuator_of(f.name) is not None), None)
        if mf is not None:
            vflow, valve = mf.name, spec.actuator_of(mf.name).name
        notes.append(f"the valve fills {into}, the supply line, which reaches {s.name} through its own flow (the "
                     f"process has a lag)")
    while vflow in flows:
        vflow += "-2"
    flows[vflow] = {("from" if drains else "to"): into, "description": "the valve's flow"}
    ctl = next((b.name for b in spec.blocks.values() if b.type == "proportional" and b.goal == goal), "desk")
    body_valve: dict = {"type": valve_kind, "out": f"flow.{vflow}", "description": "the valve"}
    if valve_kind == "person":
        body_valve["ask"] = (f"{'Take from' if drains else 'Add to'} {into} at the rate asked (ERGOSTAT_COMMAND, "
                             f"{s.unit or 'items'} an hour).")
    elif valve_kind == "ai":
        body_valve["prompt"] = f"Move {s.name} at the rate asked (ERGOSTAT_COMMAND, {s.unit or 'items'} an hour)."
    elif valve_kind == "program":
        body_valve["run"] = "true"
    else:
        raise DesignError("--valve: person, ai or program")
    d = {TOP: name,
         "stocks": {s.name: _plain({"unit": s.unit or "items", "initial": s.initial if s.initial is not None else 0,
                                    "sensor": sensor_yaml(spec, s.name), **({"description": s.description} if s.description else {})})},
         "flows": flows,
         **({"parameters": extra_params} if extra_params else {}),
         "goals": {goal: _plain({"stock": s.name, "hold": f"{op} {r:g}", "tolerance": g.tolerance or 0,
                                 **({"description": g.description} if g.description else {})})},
         "blocks": {ctl: {"type": "proportional", "goal": goal, "gain": 2, "max": 30, "out": f"block.{valve}",
                          "description": f"the controller: Kp, {s.unit or 'items'} an hour per {s.unit or 'item'} past "
                                         f"the setpoint"},
                    valve: body_valve},
         "test": {"length": human(EVERY * 144), "every": human(EVERY)},
         "reality": {}}
    d["stocks"].update(extra_stocks)
    _auxiliaries(d, spec)
    from .test import plan_of
    from .file import compile_design
    sp, errors, _ = compile_design(d)
    if sp is None:
        raise DesignError("the canonical loop does not compile: " + "; ".join(errors[:3]))
    plan = plan_of(d, sp)
    d["test"]["setpoint"] = {goal: [[_t(a), _plain(v)] for a, v in plan.setpoint]}
    d["test"]["inputs"] = {n: [[_t(a), _plain(v)] for a, v in sch] for n, sch in plan.inputs.items()}
    return d, notes


def _upstream(spec, f, stock: str):
    """An inflow worked out from the stock it drains (``received: stock.on-order / lead-time``, a supply line): its
    ends, equation and driven-by as written, and that stock and the parameters it names; None for any other flow."""
    if f.equation is None or f.target != stock or not f.source or f.source not in spec.stocks:
        return None
    if any(str(r) != f"stock.{f.source}" for r in f.equation.refs):
        return None
    params = {}
    for name in f.equation.parameters:
        p = spec.parameters.get(name)
        if p is None or p.value is None:
            return None
        params[name] = _plain({"value": p.value, **({"unit": p.unit} if p.unit else {}),
                               **({"description": p.description} if getattr(p, "description", "") else {})})
    up = spec.stocks[f.source]
    body = {"from": f.source, "equation": f.equation.text,
            "driven-by": [f"{'-' if f.polarity.get(str(r), 1) < 0 else '+'}{r}" for r in f.driven_by] if f.driven_by
            else [f"+stock.{f.source}"]}
    stocks = {f.source: _plain({"unit": up.unit or "items", "initial": up.initial if up.initial is not None else 0,
                                "sensor": {"manual": True}, **({"description": up.description} if up.description else {})})}
    return body, stocks, params


def _t(seconds: float):
    return 0 if seconds == 0 else human(seconds)


def reduced(name: str, spec, goal: str, stand_in: bool = False) -> tuple[dict, list[tuple[str, list[str]]], list[str]]:
    """The model's loop for ``goal`` at its most primitive, its expansion path, and its notes."""
    g = spec.goals.get(goal)
    if g is None:
        raise DesignError(f"no goal {goal}: the goals are {', '.join(spec.goals)}")
    lp = spec.loop(goal)
    if lp is None or not lp.actuators:
        raise DesignError(f"goal {goal} has no loop in the model: start from the canonical one (without --reduce)")
    d, notes = canonical(name, spec, goal)
    d["blocks"], d["flows"] = {}, {k: v for k, v in d["flows"].items() if v.get("description") != "the valve's flow"}
    valve = next((a for a in lp.actuators if a in spec.blocks and not spec.blocks[a].builtin), None)
    if valve is None:
        raise DesignError(f"goal {goal}'s loop has no machine block as its valve")
    vb = spec.blocks[valve]
    vflow = next((t.name for t in vb.targets() if t.kind == "flow"), None)
    f = spec.flows[vflow]
    d["flows"][vflow] = _plain({k: v for k, v in (("from", f.source), ("to", f.target), ("description", f.description))
                                if v})
    if f.source and f.source != g.of.name or f.target and f.target != g.of.name:
        other = f.source if f.source != g.of.name else f.target
        if other and other in spec.stocks:
            d["stocks"][other] = {"unit": spec.stocks[other].unit or "items", "initial": _plain(spec.stocks[other].initial or 0)}
    vy = block_yaml(vb)
    if vb.agent and vb.agent in spec.agents:
        a = spec.agents[vb.agent]
        d["agents"] = {a.name: _plain({"kind": a.kind, **({"description": a.description} if a.description else {})})}
    path: list[tuple[str, list[str]]] = []
    ctls = [c for c in lp.controllers if c in spec.blocks and spec.blocks[c].builtin
            and not getattr(spec.blocks[c], "implied", False)]      # (an implied gate: the block's own goal:)
    if not ctls:                                            # it decides and acts: one part
        if vb.law is not None:
            notes.append(f"{valve} both decides and moves {vflow}: one part, run by its declared law (stated, not "
                         f"identified from the record)")
        elif stand_in:
            si = f"{valve}-stand-in"
            d["blocks"][si] = {"type": "proportional", "goal": goal, "gain": 1, "out": f"block.{valve}",
                               "description": f"stand-in for {valve}'s own deciding"}
            d["stand-ins"] = {si: f"stand-in for {valve} ({_rung(spec, valve)}): the test cannot run an agent's "
                                  f"deciding; a proportional, gain 1, a guess"}
            vy.pop("goal", None)
        else:
            raise DesignError(f"{valve} ({_rung(spec, valve)}) both decides and moves {vflow}, with no declared law: "
                              f"the test cannot run its deciding. --stand-in puts a proportional (gain 1, a guess) in "
                              f"front of it, listed under stand-ins:")
        d["blocks"][valve] = vy
    else:
        ctl = ctls[0]
        chain = _chain(spec, ctl, valve)
        d["blocks"][ctl] = block_yaml(spec.blocks[ctl])
        prev, kept = ctl, ctl
        for n in chain:
            b = spec.blocks[n]
            if b.type in LEFT_OUT:
                if b.type == "limit":
                    args = [prev] + [f"{k}={_plain(b.params[k])}" for k in ("max", "min", "rate") if b.params.get(k) is not None]
                    path.append(("add-limit", args + [f"name={n}"]))
                else:
                    path.append(("add-delay", [prev, f"delay={human(float(b.params.get('delay') or 0))}", f"name={n}"]))
                prev = n
            else:
                y = block_yaml(b)
                y["in"] = f"block.{kept}"
                d["blocks"][n] = y
                d["blocks"][kept]["out"] = f"block.{n}"
                notes.append(f"{n} ({b.type}) is kept as written: the reduction takes out limits and delays only")
                prev = kept = n
        d["blocks"][kept]["out"] = f"block.{valve}"
        d["blocks"][valve] = vy
        if path:
            notes.append("left out, to put back by expand: " + ", ".join(f"{a[-1][5:]} ({op[4:]})" for op, a in path))
    _auxiliaries(d, spec)
    return d, path, notes


def _auxiliaries(d: dict, spec) -> None:
    """The model's auxiliaries worked out from the design's own parts (a wait by Little's law from the queue and what
    is served): kept in the design, so an outer loop can hold one (``add-outer-loop wait hold="<= 2"``); one naming a
    part the design has not is left out."""
    have = {f"stock.{x}" for x in d.get("stocks") or {}} | {f"flow.{x}" for x in d.get("flows") or {}}
    aux = {}
    for name, a in spec.auxiliaries.items():
        if a.equation is None or not a.equation.refs or not set(a.equation.refs) <= have:
            continue
        body = {"unit": a.unit or "", "equation": a.equation.text}
        if a.driven_by:
            body["driven-by"] = [f"{'-' if a.polarity.get(str(r), 1) < 0 else '+'}{r}" for r in a.driven_by]
        if a.description:
            body["description"] = a.description
        aux[name] = body
    if aux:
        d["auxiliaries"] = aux
    else:
        d.pop("auxiliaries", None)


def _chain(spec, ctl: str, valve: str) -> list[str]:
    """The built-ins between a controller and its valve, in order (following each one's out:)."""
    out, cur, seen = [], ctl, set()
    while cur not in seen:
        seen.add(cur)
        nxt = next((r.name for rs in spec.blocks[cur].outputs.values() for r in rs if r.kind == "block"), None)
        if nxt is None or nxt == valve or nxt not in spec.blocks:
            break
        out.append(nxt)
        cur = nxt
    return out


def _rung(spec, block: str) -> str:
    from ..spec.ir import block_rung
    r = block_rung(spec, block) or spec.blocks[block].type
    return {"ai": "AI agent", "narrow-ai": "narrow AI agent"}.get(r, r)
