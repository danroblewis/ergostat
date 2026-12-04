"""The test a loop design is tried on (docs/proposals/designing-loops-step-by-step.md, 4.1 to 4.4): the closed-loop
projection (``numbers/closedloop.closed``: the goals and built-in blocks worked out by the engine's own code, each
machine block by a model) run on a timeline of its own from 0, with a small control hook (``TestControl``) that sets the
inputs and the setpoint on the test's schedule and records r, y, e, u and the valve's flow at each pass.

The valve is a machine block (a built-in cannot move a flow), so the test **assumes** how its agent acts: its flow's
``equation:`` while commanded, else form ``command`` (the flow follows the size of the command), with the design's
``reality:`` (the agent's dead time, its most, its ramp). Said in every run's notes. Nothing is read from the record."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from ..durations import human
from ..numbers import closedloop as cl
from ..numbers import observe as ob
from ..numbers import simulate as sim
from ..numbers.blockmodels import BlockModel
from .file import EVERY, PASSES, DesignError, compile_design, goal_of, seconds
from .file import refs as _refs


@dataclass
class Plan:
    """The test, worked out: its goal, length, period, the setpoint's and each input's schedule (elapsed seconds →
    value), the marks (what happens when), and what is not tested."""

    goal: str
    stock: str
    op: str
    r0: float
    tolerance: float
    every: float
    length: float
    setpoint: list[tuple[float, float]]
    inputs: dict[str, list[tuple[float, float]]]
    marks: list[dict]
    untested: list[str] = field(default_factory=list)
    said: list[str] = field(default_factory=list)
    ref: str = ""                 # what y is read from: the watched stock (``test.watch``), else the goal's own part
    unit: str = "items"           # y's unit (a wait's: h)

    def __post_init__(self):
        self.ref = self.ref or f"stock.{self.stock}"


def _schedule(raw, where: str) -> list[tuple[float, float]]:
    if isinstance(raw, int | float) and not isinstance(raw, bool):
        return [(0.0, float(raw))]
    if not isinstance(raw, list) or not raw:
        raise DesignError(f"{where}: a list of [when, value] pairs, like [[0, 10], [3h, 6]]")
    out = []
    for x in raw:
        if not isinstance(x, list | tuple) or len(x) != 2:
            raise DesignError(f"{where}: each entry is [when, value]")
        out.append((seconds(x[0], where), float(x[1])))
    return sorted(out)


def value_at(sched: list[tuple[float, float]], t: float) -> float:
    v = sched[0][1]
    for at, x in sched:
        if at <= t + 1e-9:
            v = x
        else:
            break
    return v


def inputs_of(spec) -> list[str]:
    """The flows no block moves and no equation works out (an arrival from outside, a use that drains a stock): the
    disturbances the test loads the loop with."""
    from ..numbers.blockmodels import actuated
    act = actuated(spec)
    sets = set(cl.settings_of(spec).values())
    return [n for n, f in spec.flows.items() if f.equation is None and f"flow.{n}" not in act
            and f"flow.{n}" not in sets]


def plan_of(d: dict, spec) -> Plan:
    t = d.get("test") or {}
    goal = goal_of(d)
    g = spec.goals.get(goal)
    if g is None:
        raise DesignError(f"no goal {goal}")
    if g.of.kind not in ("stock", "auxiliary"):
        raise DesignError(f"goal {goal} holds {g.of}: the test runs a goal on a stock or an auxiliary")
    # (y is what the loop really keeps: a goal moved onto a filtered or mixed measurement, add-filter's or add-sensor's,
    # still has its stock watched: ``test.watch``; else the goal's own part)
    watch = str(t.get("watch") or "")
    if watch and watch not in spec.stocks and watch not in spec.auxiliaries:
        raise DesignError(f"test.watch: {watch} is not a stock or an auxiliary")
    watched = watch or g.of.name
    ref = (f"stock.{watched}" if watched in spec.stocks else f"auxiliary.{watched}")
    every = seconds(t["every"], "test.every") if t.get("every") else EVERY
    length = seconds(t["length"], "test.length") if t.get("length") else every * PASSES
    r0, op, tol = float(g.hold.value), g.hold.op, float(g.tolerance or 0.0)
    marks, untested, said = [], [], []
    sp = (t.get("setpoint") or {}).get(goal) if isinstance(t.get("setpoint"), dict) else None
    if sp is not None:
        setpoint = _schedule(sp, f"test.setpoint.{goal}")
    elif r0 == 0:
        setpoint = [(0.0, r0)]
        untested.append("setpoint tracking: the setpoint is 0, so its step is not tested")
    else:
        harder = r0 * 0.6 if op in ("<=", "<", "==") else r0 * 1.4
        harder = round(harder, 6)
        setpoint = [(0.0, r0), (length / 4, harder)]
    for (a, x), (b, y) in zip(setpoint, setpoint[1:], strict=False):
        word = {"<=": "ceiling", "<": "ceiling", ">=": "floor", ">": "floor"}.get(op, "setpoint")
        marks.append({"at": b, "said": f"{word} {x:g} → {y:g}", "kind": "setpoint"})
    inputs: dict[str, list[tuple[float, float]]] = {}
    given = t.get("inputs") if isinstance(t.get("inputs"), dict) else None
    for n in inputs_of(spec):
        f = spec.flows[n]
        if given is not None and n in given:
            inputs[n] = _schedule(given[n], f"test.inputs.{n}")
        elif given is not None:
            inputs[n] = [(0.0, float(f.rate if f.rate is not None else 1.0))]
        else:
            rate = float(f.rate) if f.rate is not None else 1.0
            if f.rate is None:
                said.append(f"{n} has no rate: the test takes 1 an hour")
            inputs[n] = [(0.0, rate), (length / 2, rate * 2), (length * 3 / 4, rate)]
    for n, sched in inputs.items():
        for (_, x), (b, y) in zip(sched, sched[1:], strict=False):
            words = (f"{n} back to {y:g} an hour" if y == sched[0][1] else f"{n} ×{y / x:g}" if x and y / x == 2.0
                     else f"{n} {x:g} → {y:g} an hour")
            marks.append({"at": b, "said": words, "kind": "load"})
    if not inputs:
        untested.append("disturbance rejection: the goal's stock has no input from outside")
    marks.sort(key=lambda m: m["at"])
    if watch and watch != g.of.name:
        said.append(f"y is {watch}, what the loop keeps; goal {goal} judges its measurement, {g.of.name}")
    part = spec.stocks.get(watched) or spec.auxiliaries.get(watched)
    return Plan(goal, watched, op, r0, tol, every, length, setpoint, inputs, marks, untested, said, ref,
                (getattr(part, "unit", "") or "items"))


class _NoRecord:
    """A record with nothing in it (nothing is read from the record in a loop design's test)."""

    class events:
        query = staticmethod(lambda *a, **k: [])

    class measurements:
        latest = staticmethod(lambda *a, **k: None)
        range = staticmethod(lambda *a, **k: [])


class TestControl(cl._Control):
    """``closedloop._Control`` with the test's schedule: each pass sets every input's rate and the goal's setpoint from
    the plan, reads the stock through the sensor's lag, and records r, y, e, u and d per point."""

    def __init__(self, *a, plan: Plan, valve: str | None, valve_flow: str | None, lag: dict, noise: dict, t0: float,
                 **k):
        super().__init__(*a, **k)
        self.plan, self.valve, self.valve_flow, self.lag, self.noise, self.t0 = plan, valve, valve_flow, lag, noise, t0
        self.lagged: dict[str, tuple[float, float]] = {}
        self.rnd = {r: random.Random(seed) for r, (_, seed) in noise.items()}
        self.factor = dict.fromkeys(noise, 1.0)
        self.rec = {k: [] for k in ("r", "y", "e", "u", "d", "m")}

    def _read(self, r: str, v: float, t: float) -> float:
        lag = self.lag.get(r)
        if not lag:
            return v
        got = self.lagged.get(r)
        if got is None:
            self.lagged[r] = (t, v)
            return v
        t1, x = got
        x += (v - x) * (1.0 - math.exp(-max(0.0, t - t1) / lag))
        self.lagged[r] = (t, x)
        return x

    def _set(self, t: float, passing: bool) -> None:
        el = t - self.t0
        for n, sched in self.plan.inputs.items():
            r = f"flow.{n}"
            if passing and r in self.noise:
                s = self.noise[r][0]
                self.factor[r] = max(0.0, 1.0 + s * self.rnd[r].gauss(0.0, 1.0))
            self.V[r] = value_at(sched, el) * self.factor.get(r, 1.0)
        r = value_at(self.plan.setpoint, el)
        self.sh.fixed[self.plan.goal] = r
        self.sh.setpoint[self.plan.goal] = r

    def step(self, t: float, dt: float) -> None:
        passing = self.every is None or self.next_pass is None or t >= self.next_pass - 1e-6
        self._set(t, passing)
        for r in self.drains:                                # an outflow the test loads: drained at its rate now
            if r[5:] in self.plan.inputs:
                self.want[r] = self.V[r]
        super().step(t, dt)

    def point(self, i: int, t: float) -> None:
        super().point(i, t)
        g = self.plan.goal
        self.rec["r"].append(self.sh.setpoint.get(g, self.plan.r0))
        self.rec["y"].append(self.V.get(self.plan.ref))
        self.rec["m"].append(self.G.get(str(self.spec.goals[g].of)))
        self.rec["e"].append(self.G.get(f"goal.{g}.error"))
        self.rec["u"].append(self.amount(self.valve) if self.valve else None)
        self.rec["d"].append(sum(self.V.get(f"flow.{n}", 0.0) for n in self.plan.inputs))

    def notes(self) -> list[str]:
        return []


@dataclass
class Result:
    """One test run: elapsed seconds, the series (r, y, e, u, v, d), each stock's level, the share of each point the goal
    was off, the marks, the notes, and whether it is to be trusted."""

    plan: Plan
    times: list[float]
    series: dict[str, list]
    levels: dict[str, list]
    off: list[float]
    notes: list[str]
    invalid: list[str]
    valve: str | None
    valve_said: str
    most: float | None = None
    one_sided: bool = True
    aux: dict = field(default_factory=dict)      # each auxiliary's value over the test
    source: str | None = None                    # the stock the valve takes from (None: it fills from outside)
    source_unit: str = "items"                   # its unit (an outer loop's y may be in another: a wait in h)

    @property
    def valid(self) -> bool:
        return not self.invalid

    def as_dict(self) -> dict:
        return {"times": self.times, "series": self.series, "levels": self.levels, "off": self.off,
                "marks": self.plan.marks, "notes": self.notes, "invalid": self.invalid, "valve": self.valve,
                "valve_said": self.valve_said, "goal": self.plan.goal, "every": self.plan.every,
                "length": self.plan.length, "untested": self.plan.untested}


def kept_stock(spec, goal: str, depth: int = 0) -> str | None:
    """The stock a goal's loop keeps: its own, else (an outer loop's goal on an auxiliary) the stock of the goal whose
    setpoint its controller sets, else the stock its auxiliary is driven by."""
    g = spec.goals[goal]
    if g.of.kind == "stock":
        return g.of.name
    if depth < 4:
        for b in spec.blocks.values():
            if b.goal == goal or any(r.kind == "goal" and r.name == goal for r in b.reads()):
                for t in b.targets():
                    if t.kind == "goal" and t.name in spec.goals and t.name != goal:
                        got = kept_stock(spec, t.name, depth + 1)
                        if got:
                            return got
    a = spec.auxiliaries.get(g.of.name) if g.of.kind == "auxiliary" else None
    return next((r.name for r in (a.driven_by if a else []) if r.kind == "stock"), None)


def valve_of(spec, goal: str, stock: str | None = None) -> tuple[str | None, str | None]:
    """The goal's valve: the machine block that moves a flow of its stock (the loop's first actuator), and that flow.
    ``stock``: the stock the loop keeps when its goal holds a measurement of it (an auxiliary: a filter's, a mix's);
    with a cascade the valve is the inner loop's, found by the stock's flows."""
    g = spec.goals[goal]
    stock = stock if stock in spec.stocks else kept_stock(spec, goal)
    if stock and stock in spec.stocks:
        for f in spec.flows_of(stock):
            b = spec.actuator_of(f.name)
            if b is not None and not b.builtin:
                return b.name, f.name
        for f in spec.flows_of(stock):                     # (a supply line: the valve fills the stock this one drains)
            up = f.source if f.target == stock and f.equation is not None and f.source in spec.stocks else None
            for uf in (spec.flows_of(up) if up else ()):
                b = spec.actuator_of(uf.name)
                if uf.target == up and b is not None and not b.builtin:
                    return b.name, uf.name
    lp = spec.loop(goal)
    for a in (lp.actuators if lp else []):
        b = spec.blocks.get(a)
        if b is not None and not b.builtin:
            for t in b.targets():
                if t.kind == "flow":
                    return a, t.name
    g = spec.goals[goal]
    for f in spec.flows_of(g.of.name):
        b = spec.actuator_of(f.name)
        if b is not None and not b.builtin:
            return b.name, f.name
    return None, None


def models_of(spec, reality: dict, grid: ob.Grid) -> dict[str, BlockModel]:
    """Each machine block's flow → its model in the test: a declared law as written, an equation while commanded, else
    form ``command`` with the reality given for that block."""
    from ..numbers.blockmodels import identify
    got = identify(_NoRecord, spec, ob.Data(grid))
    out = {}
    for r, m in got.items():
        if m.form in ("law", "equation", "declared") or not isinstance(m, BlockModel):
            out[r] = m
            continue
        re_ = reality.get(m.block) or {}
        cm = BlockModel(m.block, r, form="command", label=m.label, gate=m.gate, gating=m.gating, source=m.source,
                        target=m.target, basis="the loop design's assumption")
        cm.dead = seconds(re_["dead-time"], f"reality.{m.block}.dead-time") / 3600.0 if re_.get("dead-time") else 0.0
        cm.most = float(re_["most"]) if re_.get("most") is not None else None
        cm.ramp = float(re_["ramp"]) if re_.get("ramp") is not None else None
        if re_.get("does") is not None:                      # it does a share of what it is told (an uncertain gain)
            dz = str(re_["does"]).strip()
            cm.share = float(dz[:-1]) / 100 if dz.endswith("%") else float(dz)
        out[r] = cm
    return out


def run(d: dict, spec=None) -> Result:
    """The design's test, run (the module's docstring)."""
    if spec is None:
        spec, errors, _ = compile_design(d)
        if spec is None:
            raise DesignError("it does not compile: " + "; ".join(errors[:3]))
    plan = plan_of(d, spec)
    reality = d.get("reality") or {}
    if not isinstance(reality, dict):
        raise DesignError("reality: a map of part → its truths")
    n = max(2, round(plan.length / plan.every))
    t0 = 0.0
    grid = ob.Grid(t0 - plan.every, t0, 1)
    data = ob.Data(grid)
    pl = sim.plan(spec)
    valve, vflow = valve_of(spec, plan.goal, plan.stock)
    models = models_of(spec, reality, grid)
    for name, f in spec.flows.items():                       # every flow given a value (one an equation works out: 0)
        ref = f"flow.{name}"
        if ref in pl.eqs or ref in models:
            data.values[ref] = [0.0]
        elif name in plan.inputs:
            data.values[ref] = [plan.inputs[name][0][1]]
        else:
            data.values[ref] = [float(f.rate) if f.rate is not None and f.source is not None else 0.0]
    for name in spec.auxiliaries:
        ref = f"auxiliary.{name}"
        if ref not in pl.eqs:
            data.values[ref] = [0.0]
    state = {s: float(spec.stocks[s].initial if spec.stocks[s].initial is not None else 0.0) for s in pl.integrate}
    at = sim.Run([], {}, {}, [], state, {})
    lag, noise = {}, {}
    for part, x in reality.items():
        if not isinstance(x, dict):
            raise DesignError(f"reality.{part}: a map, like {{dead-time: 15m}}")
        if x.get("sensor-lag"):
            lag[f"stock.{part}"] = seconds(x["sensor-lag"], f"reality.{part}.sensor-lag")
        if x.get("noise"):
            nz = str(x["noise"]).strip()                # (20% as typed, or 0.2)
            noise[f"flow.{part}"] = (float(nz[:-1]) / 100 if nz.endswith("%") else float(nz), int(x.get("seed") or 1))
    got = cl.closed(spec, data, at, plan.length, pl, n, models, cl.Start(), "hold", None, None, every=plan.every,
                    control=TestControl, control_args={"plan": plan, "valve": valve, "valve_flow": vflow, "lag": lag,
                                                       "noise": noise, "t0": t0})
    ctl = got.control
    times = [t - t0 for t in got.times]
    series = dict(ctl.rec)
    series["v"] = list(got.values.get(f"flow.{vflow}") or [None] * n) if vflow else [None] * n
    levels = {s: list(got.values.get(f"stock.{s}") or []) for s in spec.stocks}
    # (an auxiliary nothing in the loop reads, a wait kept for an outer loop to hold, may run away when what it divides
    # by is near 0: said, never what makes the run invalid)
    read = {str(g.of) for g in spec.goals.values()}
    read |= {str(r) for b in spec.blocks.values() for r in b.inputs.values()}
    read |= {r for x in (*spec.auxiliaries.values(), *spec.flows.values()) if x.equation for r in x.equation.refs}
    unread = tuple(f"auxiliary.{a} " for a in spec.auxiliaries if f"auxiliary.{a}" not in read)
    invalid = [x for x in got.invalid if not x.startswith(unread)] if unread else list(got.invalid)
    aside = [x.replace(": the run blew up there", " (nothing in the loop reads it)") for x in got.invalid if x not in invalid]
    for k in ("y", "u"):
        bad = next((i for i, v in enumerate(series[k]) if v is not None and (v != v or abs(v) > 1e12)), None)
        if bad is not None:
            invalid.append(f"{k} ran away at {human(times[bad])}")
    m = models.get(f"flow.{vflow}") if vflow else None
    valve_said = ""
    notes = []
    if m is not None and m.form == "command":
        kind = (spec.blocks[valve].type if valve in spec.blocks else "agent")
        valve_said = (f"{valve} (a {_kind_word(spec, valve)}): the test assumes it does what it is told at once, at the "
                      f"rate it is told; the engine only tells it the rate (as ERGOSTAT_COMMAND)")
        share = getattr(m, "share", None)
        if m.dead or m.most is not None or m.ramp is not None or share is not None:
            valve_said += "; reality: " + ", ".join(
                x for x in (f"starts {human(m.dead * 3600)} late" if m.dead else "",
                            f"does {share:.0%} of what it is told" if share is not None else "",
                            f"at most {m.most:g} an hour" if m.most is not None else "",
                            f"changes at most {m.ramp:g} an hour per hour" if m.ramp is not None else "") if x)
        del kind
    elif m is not None:
        valve_said = m.said()
    elif valve is None:
        notes.append(f"goal {plan.goal} has no valve: no machine block moves a flow of {plan.stock}")
    notes += [valve_said] if valve_said else []
    notes += [f"{r[6:]}: read {human(s)} late (a first-order lag)" for r, s in lag.items()]
    notes += [f"{r[5:]}: noisy, ±{s:.0%} a reading (seed {seed})" for r, (s, seed) in noise.items()]
    notes += plan.said + [f"not tested: {u}" for u in plan.untested]
    notes += [x for x in got.notes if ("equation failed" in x or "clamped" in x) and not x.startswith(unread or ("\0",))]
    notes += aside
    notes.append(f"missed is the share of the test goal {plan.goal} is off as the engine judges it: off once past its "
                 f"setpoint by more than its tolerance, and off until back within its setpoint")
    sided = plan.op in ("<=", "<", ">=", ">")
    if sided:
        side, other = ("above the ceiling", "below") if plan.op in ("<=", "<") else ("below the floor", "above")
        # (only a lone proportional leaves the valve off on the met side; an integral's steady part, a cascade's inner
        # loop or a feedforward go on driving it there)
        more = [n for n, b in (d.get("blocks") or {}).items() if isinstance(b, dict)
                and (b.get("type") == "integral" or (b.get("type") == "expr" and str(b.get("expr") or "").strip() not in ("i", "p"))
                     or any(r.startswith("goal.") for r in _refs(b.get("out"))))]
        notes.append(f"one-sided: the controller acts only {side}; {other} it the valve is off" if not more else
                     f"one-sided: the goal's error is 0 {other} the {side.split()[-1]}, so the proportional adds "
                     f"nothing there; the rest of the chain ({', '.join(sorted(more)[:3])}) still drives the valve")
    aux = {a: list(got.values.get(f"auxiliary.{a}") or []) for a in spec.auxiliaries}
    src = (spec.flows[vflow].source or None) if vflow and vflow in spec.flows else None
    return Result(plan, times, series, levels, list(ctl.off.get(plan.goal) or []), notes, invalid, valve, valve_said,
                  m.most if m is not None and m.form == "command" else None, sided, aux,
                  src, (getattr(spec.stocks.get(src), "unit", "") or "items") if src else "items")


def _kind_word(spec, block: str) -> str:
    from ..spec.ir import block_rung
    r = block_rung(spec, block) or spec.blocks[block].type
    return {"ai": "AI agent", "narrow-ai": "narrow AI agent"}.get(r, r)


def sketch(res: Result, width: int = 60, height: int = 8) -> list[str]:
    """y over the test as a few lines of text (the setpoint as ·), for ``play`` and the CLI."""
    ys = [v for v in res.series["y"] if v is not None]
    rs = res.series["r"]
    if not ys:
        return []
    lo, hi = min(min(ys), min(rs)), max(max(ys), max(rs))
    hi = hi if hi > lo else lo + 1
    n = len(ys)
    cols = [min(n - 1, int(i * n / width)) for i in range(width)]
    grid = [[" "] * width for _ in range(height)]
    for c, i in enumerate(cols):
        rr = height - 1 - round((rs[i] - lo) / (hi - lo) * (height - 1))
        grid[rr][c] = "·"
        yy = height - 1 - round((ys[i] - lo) / (hi - lo) * (height - 1))
        grid[yy][c] = "█"
    lines = []
    for k, row in enumerate(grid):
        v = hi - (hi - lo) * k / (height - 1)
        lines.append(f"{v:7.3g} │" + "".join(row))
    lines.append("        └" + "─" * width)
    lines.append(f"         0{' ' * (width - len(human(res.plan.length)) - 1)}{human(res.plan.length)}")
    return lines
