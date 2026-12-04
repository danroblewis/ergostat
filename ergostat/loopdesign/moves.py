"""The moves a loop design is changed by (docs/proposals/designing-loops-step-by-step.md, 5.2): each a function, the
design in, the design out, with its words and its kind.

- **design** moves change the loop (its blocks, goals, stocks and flows): what the designer builds and could adopt;
- **reality** moves change only ``reality:``, a truth of the world the design must cope with. They start a new epoch.

Each move's design is compiled as ``ergostat check`` compiles a model; one that does not compile is refused with the
compiler's words, and nothing is recorded. Names a move adds never collide (``desk-i``, ``desk-i-2``).

The moves, in the CLI's own words (the page and the MCP tools take the same):

- ``tune BLOCK.KEY=V`` (gain, max, min, until, delay, limits, alpha, rate, expr, leak, deadband);
- ``tune-simc [tc=D]``: SIMC for an integrating process with dead time (Skogestad 2003): the queue taken as an
  integrator of gain k = 1 (one item per item-an-hour), θ = the valve's dead time + half the test's period; P only,
  Kc = 1/(k(τc + θ)); with an integral, τI = 4(τc + θ), its gain = ±Kc·T/τI a reading;
- ``add-integral BLOCK [ti=D] [relax=D]``: a setting stock, its two-way flow, an ``integral`` on the same goal (its
  limits [0, M]: no wind-up; on a one-sided goal a leak, so it relaxes back over ``relax`` (1h) while the goal is met,
  since a ceiling's error is never negative and the integral could otherwise only grow), and an ``expr`` Σ adding it
  to BLOCK's output;
- ``add-limit BLOCK max=N [rate=R] [name=N]``, ``add-delay BLOCK delay=D [name=N]``: a block after BLOCK;
- ``use-onoff [until=V] [capacity=C]``: the controller replaced by a relay with hysteresis, times a capacity;
- ``remove BLOCK``: the block out, what it read joined to what it commanded;
- ``add-filter [tau=D]``: the measurement smoothed (a first-order filter, SMOOTH) before the controller reads it;
- ``add-sensor PART [mix=sum|mean|max|min] [weight=W]``: a second measurement mixed with the first by a summer (or
  their mean, the larger, the smaller); the goal then holds the mix;
- ``add-feedforward [from=FLOW] [gain=K]``: the measured disturbance added to the command before the valve (a Σ);
- ``add-cascade [gain=G]``: an inner loop on the valve: the outer controller sets the inner loop's setpoint (the rate
  to serve at), an inner integral controller holds the valve's flow at it;
- ``add-outer-loop PART hold="<= V" [gain=G]``: an outer goal on PART whose integral controller sets this loop's
  setpoint; the test then judges the outer goal (a new epoch: another goal is judged);
- reality: ``dead-time PART=D``, ``most PART=N``, ``ramp PART=R``, ``sensor-lag PART=D``, ``noise FLOW=S``,
  ``does PART=SHARE`` (it does a share of what it is told: an uncertain valve gain, what a cascade's inner loop corrects);
- ``edit`` (the whole design, from the file or given YAML)."""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import re

import yaml

from ..durations import human
from .file import DesignError, compile_design, goal_of, refs, seconds

TUNABLE = ("gain", "max", "min", "until", "delay", "limits", "alpha", "rate", "expr", "leak", "deadband")
REALITY = {"dead-time": "dead-time", "most": "most", "ramp": "ramp", "sensor-lag": "sensor-lag", "noise": "noise",
           "does": "does"}
DESIGN_OPS = ("tune", "tune-simc", "add-integral", "add-limit", "add-delay", "use-onoff", "remove", "add-filter",
              "add-sensor", "add-feedforward", "add-cascade", "add-outer-loop", "add-anti-windup")
MIXES = ("sum", "mean", "max", "min")
OPS = (*DESIGN_OPS, *REALITY, "edit")


class MoveError(ValueError):
    """A move that cannot be made, in words."""


@dataclass
class Made:
    """A move made: the design after it, its kind, its words, and what it noted."""

    op: str
    args: list[str]
    kind: str
    said: str
    design: dict
    notes: list[str] = field(default_factory=list)
    part: str | None = None
    fresh: bool = False           # a design move that changes which goal the test judges: a new epoch


@dataclass
class Context:
    spec: object
    goal: str
    every: float                  # seconds
    valve: str | None
    valve_flow: str | None
    stock: str = ""               # the stock the loop keeps (its goal's, or the one test.watch names)


def context(d: dict) -> Context:
    from .test import plan_of, valve_of
    spec, errors, _ = compile_design(d)
    if spec is None:
        raise MoveError("the design does not compile: " + "; ".join(errors[:3]))
    plan = plan_of(d, spec)
    from .test import kept_stock
    valve, vflow = valve_of(spec, plan.goal, plan.stock)
    stock = plan.stock if plan.stock in spec.stocks else (kept_stock(spec, plan.goal) or plan.stock)
    return Context(spec, plan.goal, plan.every, valve, vflow, stock)


def parse(words: list[str] | str) -> tuple[str, list[str]]:
    """A move as typed: ``tune desk.gain=8`` → ("tune", ["desk.gain=8"])."""
    if isinstance(words, str):
        import shlex
        try:
            words = shlex.split(words)                    # (hold="<= 2" stays one word)
        except ValueError:
            words = words.split()
    words = [str(w) for w in words if str(w).strip()]
    if not words:
        raise MoveError(f"no move: one of {', '.join(OPS)}")
    op = words[0]
    if op not in OPS:
        raise MoveError(f"no move {op!r}: the moves are {', '.join(OPS)}")
    return op, words[1:]


def typed(op: str, args: list[str]) -> str:
    """A move as it is typed back (``add-outer-loop wait hold="<= 2"``): a value with a space or a < or > quoted."""
    out = [op]
    for x in args:
        k, eq, v = x.partition("=")
        out.append(f'{k}="{v}"' if eq and any(c in v for c in ' <>|&;') else x)
    return " ".join(out)


def _kv(args: list[str]) -> tuple[list[str], dict[str, str]]:
    pos, kv = [], {}
    for a in args:
        if "=" in a:
            k, v = a.split("=", 1)
            kv[k.strip()] = v.strip()
        else:
            pos.append(a)
    return pos, kv


def _value(v: str):
    try:
        x = yaml.safe_load(v)
    except yaml.YAMLError:
        return v
    if isinstance(x, float) and x == int(x) and "." not in v:
        return int(x)
    return x


def _num(v, what: str) -> float | int:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise MoveError(f"{what}: {v!r} is not a number") from None
    return int(x) if x == int(x) and abs(x) < 1e15 else x


def _name(d: dict, base: str) -> str:
    taken = (set(d.get("blocks") or {}) | set(d.get("stocks") or {}) | set(d.get("flows") or {}) | set(d.get("goals") or {})
             | set(d.get("auxiliaries") or {}) | set(d.get("parameters") or {}))
    if base not in taken:
        return base
    i = 2
    while f"{base}-{i}" in taken:
        i += 1
    return f"{base}-{i}"


def _named(d: dict, kv: dict, base: str) -> str:
    """A new block's name: ``name=`` when given (an expansion puts the model's own back), else a free one."""
    if kv.get("name"):
        n = kv["name"]
        if n in (d.get("blocks") or {}):
            raise MoveError(f"there is a block {n} already")
        return n
    return _name(d, base)


def _block(d: dict, name: str) -> dict:
    b = (d.get("blocks") or {}).get(name)
    if not isinstance(b, dict):
        raise MoveError(f"no block {name}: the blocks are {', '.join(d.get('blocks') or {})}")
    return b


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:.3g}"
    return str(v)


def _insert_after(d: dict, name: str, new: str, body: dict) -> None:
    """``new`` placed after ``name``: it reads ``name``, takes over what ``name`` commanded, and whatever read ``name``
    reads ``new`` instead."""
    blocks = d["blocks"]
    b = blocks[name]
    body = dict(body)
    if "in" not in body:
        body["in"] = f"block.{name}"
    if b.get("out") is not None:
        body["out"] = b.pop("out")
        if body["in"] == f"block.{name}":            # (both ends written, as a model writes them: pctl out: block.lim)
            b["out"] = f"block.{new}"
    for other, x in blocks.items():
        if other in (name, new) or not isinstance(x, dict):
            continue
        x_in = x.get("in")
        if isinstance(x_in, str) and x_in == f"block.{name}":
            x["in"] = f"block.{new}"
        elif isinstance(x_in, dict):
            x["in"] = {k: (f"block.{new}" if v == f"block.{name}" else v) for k, v in x_in.items()}
        elif isinstance(x_in, list):
            x["in"] = [f"block.{new}" if v == f"block.{name}" else v for v in x_in]
    blocks[new] = body


def _sign(ctx: Context) -> int:
    """−1 when the valve drains the goal's stock (more of it lowers the level), else +1."""
    if ctx.valve_flow is None:
        return -1
    f = ctx.spec.flows[ctx.valve_flow]
    return -1 if f.source == (ctx.stock or ctx.spec.goals[ctx.goal].of.name) else 1


def _theta(d: dict, ctx: Context) -> float:
    """Hours: the valve's dead time plus half the test's period (the sampler and hold)."""
    re_ = (d.get("reality") or {}).get(ctx.valve or "") or {}
    dead = seconds(re_["dead-time"], "dead-time") if re_.get("dead-time") else 0.0
    return (dead + ctx.every / 2) / 3600.0


def _controller(d: dict, ctx: Context) -> str:
    """The loop's controller: the proportional (or on/off) on its goal."""
    for n, b in (d.get("blocks") or {}).items():
        if isinstance(b, dict) and b.get("goal") == ctx.goal and b.get("type") in ("proportional", "onoff"):
            return n
    raise MoveError(f"no proportional or on/off block on goal {ctx.goal}")


def _integrals(d: dict, goal: str) -> list[str]:
    return [n for n, b in (d.get("blocks") or {}).items() if isinstance(b, dict) and b.get("type") == "integral"
            and b.get("goal") == goal]


def _most(d: dict, ctx: Context, b: dict) -> float:
    re_ = (d.get("reality") or {}).get(ctx.valve or "") or {}
    if b.get("max") is not None:
        return float(b["max"])
    if re_.get("most") is not None:
        return float(re_["most"])
    return 100.0


# ---- the moves

def tune(d: dict, ctx: Context, args: list[str]) -> Made:
    pos, kv = _kv(args)
    if pos or not kv:
        raise MoveError("tune BLOCK.KEY=VALUE, like tune desk.gain=8")
    out = copy.deepcopy(d)
    said = []
    part = None
    for k, v in kv.items():
        if "." not in k:
            raise MoveError(f"tune {k}={v}: name the block and its key, like desk.gain={v}")
        name, key = k.split(".", 1)
        if key not in TUNABLE:
            raise MoveError(f"tune: {key} is not tuned here; the keys are {', '.join(TUNABLE)}")
        b = _block(out, name)
        was, now = b.get(key), _value(v)
        b[key] = now
        part = part or name
        nums = isinstance(was, int | float) and isinstance(now, int | float)
        if b.get("type") == "integral" and key == "gain" and nums:
            said.append(_integral_said(out, name, was, now))
            continue
        verb = ("raised" if nums and now > was else "lowered" if nums and now < was else "set")
        said.append(f"{verb} {name}'s {key}" + (f" from {_fmt(was)}" if was is not None else "") + f" to {_fmt(now)}")
    if out == d:                                      # (like an edit that changes nothing: never recorded as a step)
        raise MoveError(f"tune {' '.join(args)}: " + "; ".join(f"{k.replace('.', chr(39) + 's ', 1)} is already "
                        f"{_fmt(_value(v))}" for k, v in kv.items()) + ": nothing to record")
    return Made("tune", args, "design", "; ".join(said), out, part=part)


def _owner_of(d: dict, integ: str) -> str:
    """The block an integral was added beside (its Σ reads both): the controller's name, for the owner's words."""
    blocks = d.get("blocks") or {}
    goal = (blocks.get(integ) or {}).get("goal")
    for n, x in blocks.items():                       # (the controller on the same goal: whose integral action it is)
        if isinstance(x, dict) and x.get("goal") == goal and x.get("type") in ("proportional", "onoff"):
            return n
    st = next((r[5:] for r in refs((blocks.get(integ) or {}).get("out")) if r.startswith("flow.")), None)
    st = st and ((d.get("flows") or {}).get(st) or {}).get("to")
    for x in blocks.values():
        if isinstance(x, dict) and x.get("type") == "expr" and st and f"stock.{st}" in refs(x.get("in")):
            for r in refs(x.get("in")):
                if r.startswith("block."):
                    return r[6:]
    return integ


def _integral_said(d: dict, name: str, was: float, now: float) -> str:
    """An integral's gain in the owner's words: its size (the sign only says which way the valve moves the stock),
    stronger or weaker, and whose integral action it is."""
    whose = _owner_of(d, name)
    a, b = abs(float(was)), abs(float(now))
    verb = "strengthened" if b > a else "weakened" if b < a else "kept"
    times = f" ×{b / a:.3g}" if a and b and a != b else ""
    return (f"{verb} {whose}'s integral action{times} ({name}: {_fmt(a)} → {_fmt(b)} items an hour more or less a "
            f"reading, per item off)")


def tune_simc(d: dict, ctx: Context, args: list[str]) -> Made:
    from ..control import tuning
    _, kv = _kv(args)
    th = _theta(d, ctx)
    tc = seconds(kv["tc"], "tc") / 3600.0 if kv.get("tc") else None
    ctl = _controller(d, ctx)
    out = copy.deepcopy(d)
    b = _block(out, ctl)
    if b.get("type") != "proportional":
        raise MoveError(f"tune-simc tunes a proportional controller; {ctl} is {b.get('type')}")
    ints = _integrals(out, ctx.goal)
    got = tuning.simc({"form": "integrating", "K": 1.0, "theta": th}, "PI" if ints else "P", None, tc)
    if got is None:
        raise MoveError("SIMC gives no controller for this loop")
    kc = round(got["Kc"], 3)
    was = b.get("gain")
    b["gain"] = kc
    said = f"tuned by SIMC: {ctl}'s gain {_fmt(was)} → {kc:g}"
    notes = [f"SIMC (Skogestad): Kc = 1/(k(τc + θ)), θ = {human(th * 3600)} (the valve's start plus half a reading's "
             f"period), τc = {human(got['tc'] * 3600)}; the queue taken as an integrator: one item more an hour served "
             f"takes one item an hour off it (k = 1)"]
    if ints:
        ti = got["Ti"]
        T = ctx.every / 3600.0
        g = round(_sign(ctx) * kc * T / ti, 4)
        for n in ints:
            out["blocks"][n]["gain"] = g
        said += f", integral time {human(ti * 3600)} ({', '.join(ints)}: {abs(g):g} a reading)"
        notes.append("τI = 4(τc + θ); an integral's gain a reading = ±Kc·T/τI")
    return Made("tune-simc", args, "design", said, out, notes, part=ctl)


def add_integral(d: dict, ctx: Context, args: list[str]) -> Made:
    pos, kv = _kv(args)
    name = pos[0] if pos else _controller(d, ctx)
    out = copy.deepcopy(d)
    b = _block(out, name)
    if b.get("type") != "proportional":
        raise MoveError(f"add-integral adds integral action beside a proportional block; {name} is {b.get('type')}")
    if _integrals(out, ctx.goal):
        raise MoveError(f"goal {ctx.goal} already has integral action ({', '.join(_integrals(out, ctx.goal))})")
    kc = float(b.get("gain") or 1.0)
    th = _theta(d, ctx)
    ti = seconds(kv["ti"], "ti") / 3600.0 if kv.get("ti") else 8 * th
    T = ctx.every / 3600.0
    gain = round(_sign(ctx) * kc * T / ti, 4)
    most = _most(d, ctx, b)
    stock, flow = _name(out, f"{name}-base"), None
    flow = _name(out, f"{stock}-moves")
    integ, total = _name(out, f"{name}-i"), _name(out, f"{name}-sum")
    unit = (out.get("stocks") or {}).get(ctx.stock, {}).get("unit") or "items"
    sided = ctx.spec.goals[ctx.goal].hold.op in ("<=", "<", ">=", ">")
    relax = seconds(kv["relax"], "relax") if kv.get("relax") else 3600.0
    leak = round(min(1.0, ctx.every / relax), 4) if sided and relax > 0 else 0
    out.setdefault("stocks", {})[stock] = {"unit": f"{unit}/h", "initial": 0,
                                           "description": f"the steady part of what {name} asks for (an hour), set by {integ}"}
    out.setdefault("flows", {})[flow] = {"to": stock, "two-way": True, "description": f"each step {integ} makes"}
    out["blocks"][integ] = {"type": "integral", "goal": ctx.goal, "gain": gain, "limits": [0, most], "deadband": 0,
                            **({"leak": leak} if leak else {}), "out": f"flow.{flow}",
                            "description": f"integral action: each reading the goal is off, adds its gain × the error "
                                           f"(within [0, {most:g}], so it never winds up; no deadband, so it brings the "
                                           f"stock back to the setpoint itself)"
                                           + (f"; each reading it is met, relaxes {leak:.0%} of the way back to 0 (a "
                                              f"one-sided goal's error is 0 while it is met, so without it the integral "
                                              f"could only grow)" if leak else "")}
    _insert_after(out, name, total, {"type": "expr", "in": {"p": f"block.{name}", "i": f"stock.{stock}"}, "expr": "p + i",
                                     "description": f"Σ: {name}'s correction plus the steady part"})
    said = (f"added integral action to {name} ({integ}): integral time {human(ti * 3600)} ({abs(gain):g} a reading), "
            f"within [0, {most:g}]")
    notes = [f"P leaves an offset under a steady load (y = r + d/Kp); integral action removes it. Its deadband is 0: "
             f"with the goal's tolerance as its deadband (the default) it would stop inside the band, but past the "
             f"setpoint, and a goal once off stays off until back to its setpoint",
             *([f"the goal is one-sided: while it is met its error is 0, so an integral alone never unwinds and the "
                f"valve would stay at what the worst moment needed (the stock drained, the load unseen); its leak "
                f"relaxes it back over about {human(relax)} while the goal is met (relax=D to change it)"] if leak else []),
             f"its gain = Kc·T/τI = {kc:g} × {human(T * 3600)} / {human(ti * 3600)} = {abs(gain):g} a reading (written "
             f"{gain:g}: {'negative because more of the valve lowers the stock' if gain < 0 else 'positive'}; the sign "
             f"is its direction, its size its strength)"]
    return Made("add-integral", args, "design", said, out, notes, part=name)


def add_limit(d: dict, ctx: Context, args: list[str]) -> Made:
    pos, kv = _kv(args)
    if not pos or "max" not in kv:
        raise MoveError("add-limit BLOCK max=N [rate=R]")
    name = pos[0]
    out = copy.deepcopy(d)
    _block(out, name)
    n = _num(kv["max"], "max")
    body = {"type": "limit", "max": n, "description": f"asks at most {n:g} an hour"}
    if kv.get("rate"):
        body["rate"] = _num(kv["rate"], "rate")
        body["description"] += f", changing at most {body['rate']:g} an hour per hour"
    new = _named(out, kv, f"{name}-lim")
    _insert_after(out, name, new, body)
    for i in _integrals(out, ctx.goal):
        lim = out["blocks"][i].get("limits") or [0, n]
        out["blocks"][i]["limits"] = [lim[0], n]
    return Made("add-limit", args, "design", f"limited what {name} asks to {n:g} an hour"
                + (f", changing at most {body['rate']:g} an hour per hour" if "rate" in body else ""), out, part=name)


def add_delay(d: dict, ctx: Context, args: list[str]) -> Made:
    pos, kv = _kv(args)
    if not pos or "delay" not in kv:
        raise MoveError("add-delay BLOCK delay=D, like add-delay desk delay=15m")
    name = pos[0]
    out = copy.deepcopy(d)
    _block(out, name)
    secs = seconds(kv["delay"], "delay")
    new = _named(out, kv, f"{name}-wait")
    _insert_after(out, name, new, {"type": "delay", "delay": kv["delay"], "description": f"the ask waits {human(secs)}"})
    return Made("add-delay", args, "design", f"made what {name} asks wait {human(secs)}", out,
                ["a deliberate wait in the loop: rarely good, it adds dead time the controller must live with"], part=name)


def use_onoff(d: dict, ctx: Context, args: list[str]) -> Made:
    _, kv = _kv(args)
    ctl = _controller(d, ctx)
    out = copy.deepcopy(d)
    b = _block(out, ctl)
    g = ctx.spec.goals[ctx.goal]
    r = float(g.hold.value)
    until = _num(kv["until"], "until") if kv.get("until") else round(r * 0.8, 3)
    cap = _num(kv["capacity"], "capacity") if kv.get("capacity") else _most(d, ctx, b)
    op = g.hold.op if g.hold.op != "==" else "<="
    body = {"type": "onoff", "goal": ctx.goal, "until": f"{op} {until:g}",
            "description": f"on while goal {ctx.goal} is off, until back to {op} {until:g}"}
    if b.get("out") is not None:
        body["out"] = b["out"]
    out["blocks"][ctl] = body
    _insert_after(out, ctl, _name(out, f"{ctl}-size"), {"type": "expr", "in": {"a": f"block.{ctl}"}, "expr": f"a * {cap:g}",
                                                        "description": f"on is {cap:g} an hour"})
    return Made("use-onoff", args, "design", f"replaced {ctl} with an on/off controller: {cap:g} an hour while off, "
                f"until back to {op} {until:g}", out, part=ctl)


def remove(d: dict, ctx: Context, args: list[str]) -> Made:
    pos, _ = _kv(args)
    if not pos:
        raise MoveError("remove BLOCK")
    name = pos[0]
    out = copy.deepcopy(d)
    b = _block(out, name)
    if name == ctx.valve:
        raise MoveError(f"{name} is the loop's valve: a loop design always has one")
    blocks = out["blocks"]
    gone = [name]
    if b.get("goal") and any(f"goal.{b.get('goal')}" in refs(x.get("out")) for x in blocks.values() if isinstance(x, dict)):
        raise MoveError(f"{name} is a cascade's inner controller: back-to the step before the cascade takes it out")
    if b.get("type") == "expr" and re.match(r"^\s*a\s*\+\s*[\d.]+\s*$", str(b.get("expr") or "")) \
            and any(r.startswith("goal.") for x in [b] + [x for x in blocks.values() if isinstance(x, dict)
                                                          and f"block.{name}" in refs(x.get("in"))]
                    for r in refs(x.get("out"))):
        raise MoveError(f"{name} is a cascade's inner setpoint (the supply line at rest, plus what the outer chain "
                        f"asks): back-to the step before the cascade takes it out")
    sets = any(r.startswith("goal.") for r in refs(b.get("out")))
    if any(r.startswith("goal.") for r in refs(b.get("in"))) or (sets and not any(r.startswith("block.") for r in refs(b.get("in")))):
        raise MoveError(f"{name} is part of a cascade (it {'sets the inner setpoint' if sets else 'reads the inner error'}): "
                        f"back-to the step before the cascade takes it out")
    if b.get("type") == "integral":                         # its setting goes with it, and the Σ that read it
        for r in refs(b.get("out")):
            if r.startswith("flow."):
                f = (out.get("flows") or {}).pop(r[5:], None)
                st = f and (f.get("to") or f.get("from"))
                if st:
                    (out.get("stocks") or {}).pop(st, None)
                    for n, x in list(blocks.items()):
                        if isinstance(x, dict) and x.get("type") == "expr" and f"stock.{st}" in refs(x.get("in")):
                            _bypass(out, n, skip=f"stock.{st}")
                            gone.append(n)
        blocks.pop(name)
        return Made("remove", args, "design", f"removed {' and '.join(gone)}: no integral action", out, part=name)
    ins = [r for r in refs(b.get("in"))]
    if not ins:
        raise MoveError(f"{name} is the loop's controller (where the chain starts, from {b.get('goal') or 'its goal'}'s "
                        f"error): a loop design always has one; use-onoff replaces it, tune {name}.gain=K changes it")
    _bypass(out, name)
    return Made("remove", args, "design", f"removed {name}", out, part=name)


def _bypass(out: dict, name: str, skip: str | None = None) -> None:
    """``name`` out of the chain: what it read takes over what it commanded, and its readers read that instead."""
    blocks = out["blocks"]
    b = blocks.pop(name)
    src = next((r for r in refs(b.get("in")) if r != skip), None)
    if src and src.startswith("block.") and src[6:] in blocks:
        if b.get("out") is not None:
            blocks[src[6:]]["out"] = b["out"]
        elif blocks[src[6:]].get("out") == f"block.{name}":   # (wired by its reader's in: alone)
            blocks[src[6:]].pop("out")
    for x in blocks.values():
        if not isinstance(x, dict):
            continue
        x_in = x.get("in")
        if isinstance(x_in, str) and x_in == f"block.{name}":
            x["in"] = src
        elif isinstance(x_in, dict):
            x["in"] = {k: (src if v == f"block.{name}" else v) for k, v in x_in.items()}


def reality(d: dict, ctx: Context, op: str, args: list[str]) -> Made:
    pos, kv = _kv(args)
    if pos or len(kv) != 1:
        raise MoveError(f"{op} PART=VALUE, like dead-time {ctx.valve or 'reviewer'}=15m")
    part, v = next(iter(kv.items()))
    out = copy.deepcopy(d)
    re_ = out.get("reality") if isinstance(out.get("reality"), dict) else {}
    out["reality"] = re_
    if op in ("dead-time", "sensor-lag"):
        secs = seconds(v, op)
        val, words = v, human(secs)
    elif op in ("noise", "does") and str(v).strip().endswith("%"):
        val = _num(str(v).strip()[:-1], op) / 100
        words = f"{val:.0%}"
    else:
        val = _num(v, op)
        words = f"{val:g}"
    if op == "does" and not (0 < float(val) <= 10):
        raise MoveError("does PART=SHARE: the share of what it is told it does, like does reviewer=60%")
    if op in ("dead-time", "most", "ramp", "does") and part not in (out.get("blocks") or {}):
        raise MoveError(f"{op}: {part} is not a block (the valve's agent is {ctx.valve})")
    if op == "sensor-lag" and part not in (out.get("stocks") or {}):
        raise MoveError(f"sensor-lag: {part} is not a stock")
    if op == "noise" and part not in (out.get("flows") or {}):
        raise MoveError(f"noise: {part} is not a flow")
    re_.setdefault(part, {})[op] = val
    said = {"dead-time": f"reality: {part} takes {words} to start on what it is told",
            "most": f"reality: {part} does at most {words} an hour",
            "ramp": f"reality: {part} changes its pace at most {words} an hour per hour",
            "sensor-lag": f"reality: {part} is read {words} late",
            "noise": f"reality: {part} is noisy, ±{val if isinstance(val, str) else format(val, '.0%')}",
            "does": f"reality: {part} does {val if isinstance(val, str) else format(val, '.0%')} of what it is told"}[op]
    return Made(op, args, "reality", said, out, part="sensor" if op == "sensor-lag" else part)


# ---- the structural moves: a filter, a second sensor, a feedforward, a cascade, an outer loop

def _measured(d: dict, goal: str) -> tuple[str, str]:
    """(the goal's key, the part it holds): ``stock``/``auxiliary`` and its name."""
    g = (d.get("goals") or {}).get(goal) or {}
    for k in ("stock", "auxiliary"):
        if g.get(k):
            return k, str(g[k])
    raise MoveError(f"goal {goal} holds neither a stock nor an auxiliary")


def _remeasure(out: dict, ctx: Context, aux: str, body: dict) -> None:
    """The goal moved onto ``aux`` (a measurement of what it held), the stock it keeps watched by the test."""
    out.setdefault("auxiliaries", {})[aux] = body
    g = out["goals"][ctx.goal]
    for k in ("stock", "auxiliary"):
        g.pop(k, None)
    out["goals"][ctx.goal] = {"auxiliary": aux, **g}
    if not isinstance(out.get("test"), dict):
        out["test"] = {}
    out["test"].setdefault("watch", ctx.stock)


def _ref(d: dict, part: str) -> str:
    for kind, key in (("stock", "stocks"), ("flow", "flows"), ("auxiliary", "auxiliaries")):
        if part in (d.get(key) or {}):
            return f"{kind}.{part}"
    raise MoveError(f"{part} is not a stock, flow or auxiliary of the design")


def _unit(d: dict, ctx: Context) -> str:
    return ((d.get("stocks") or {}).get(ctx.stock) or {}).get("unit") or "items"


def add_filter(d: dict, ctx: Context, args: list[str]) -> Made:
    _, kv = _kv(args)
    tau = seconds(kv.get("tau") or "30m", "tau")
    if tau <= 0:
        raise MoveError("add-filter tau=D: a time constant over 0, like tau=30m")
    kind, held = _measured(d, ctx.goal)
    out = copy.deepcopy(d)
    aux = _name(out, f"{held}-seen")
    _remeasure(out, ctx, aux, {"unit": _unit(d, ctx), "equation": f"SMOOTH({kind}.{held}, {tau / 3600:.4g})",
                               "driven-by": [f"+{kind}.{held}"], "sensor": {"manual": True},
                               "description": f"{held} as the controller sees it: smoothed over {human(tau)} (a first-order "
                                              f"filter on the sensor)"})
    return Made("add-filter", args, "design", f"filtered the measurement of {held}: smoothed over {human(tau)} before "
                f"the controller reads it ({aux})", out,
                ["a filter takes the noise out of what the controller reads, and adds lag: the loop sees the queue late "
                 "by about its time constant"], part="sensor")


def add_sensor(d: dict, ctx: Context, args: list[str]) -> Made:
    pos, kv = _kv(args)
    if not pos:
        raise MoveError("add-sensor PART [mix=sum|mean|max|min] [weight=W], like add-sensor arrivals mix=sum weight=0.5")
    part = pos[0]
    mix = kv.get("mix", "sum")
    if mix not in MIXES:
        raise MoveError(f"add-sensor mix={mix}: one of {', '.join(MIXES)}")
    kind, held = _measured(d, ctx.goal)
    second = _ref(d, part)
    if second == f"{kind}.{held}":
        raise MoveError(f"{part} is what the goal already measures")
    first = f"{kind}.{held}"
    rate = second.startswith("flow.")
    w = _num(kv["weight"], "weight") if kv.get("weight") else (0.5 if rate else 1)
    if w == 0:
        raise MoveError("add-sensor weight=0 measures nothing")
    # (a rate is weighted in every mix, so like is mixed with like: items an hour × a parameter in hours is items)
    out = copy.deepcopy(d)
    if rate:
        pname = _name(out, f"{part}-ahead")
        out.setdefault("parameters", {})[pname] = {
            "value": abs(w), "unit": "h",
            "description": f"how far ahead the second sensor looks: {part} × {human(abs(w) * 3600)} is what "
                           f"{'arrives' if w > 0 else 'leaves'} in that time"}
        scaled = f"{pname} * {second}"
    else:
        scaled = f"{abs(w):g} * {second}" if w != 1 and abs(w) != 1 else second
    said2 = f"{abs(w):g} × {part}" if (rate or abs(w) != 1) else part
    if mix == "sum":
        eq = f"{first} {'-' if w < 0 else '+'} {scaled}"
        how = f"a summer: {held} {'−' if w < 0 else '+'} {said2}"
    elif mix == "mean":
        eq, how = f"({first} + {scaled}) / 2", f"their mean: ({held} + {said2}) / 2"
    else:
        eq, how = (f"{mix.upper()}({first}, {scaled})",
                   f"the {'larger' if mix == 'max' else 'smaller'} of {held} and {said2}")
    sign = "-" if (w < 0 and mix == "sum") else "+"
    if second.startswith("flow."):                    # (a second sensor: the flow measured)
        f = out["flows"][part]
        if not f.get("sensor") and not f.get("sensors"):
            f["sensor"] = {"manual": True}
    aux = _name(out, f"{ctx.stock}-mixed")
    _remeasure(out, ctx, aux, {"unit": _unit(d, ctx), "equation": eq, "driven-by": [f"+{first}", f"{sign}{second}"],
                               "sensor": {"manual": True},
                               "description": f"what the controller reads: {held} and {part} mixed by {how}"})
    notes = [f"the goal now holds {aux} = {eq}; the scores still judge {ctx.stock} itself"]
    if rate:
        notes.append(f"a rate mixed with a level: {part} × {abs(w):g} h is what {'arrives' if w > 0 else 'leaves'} in "
                     f"the next {human(abs(w) * 3600)} (items, like {held}), so the controller acts before the "
                     f"{held} grows (anticipation)")
    return Made("add-sensor", args, "design", f"added a second sensor on {part}, mixed with {held} by {how} ({aux})",
                out, notes, part="sensor")


def _last_before_valve(d: dict, ctx: Context) -> str:
    """The block whose output commands the valve (the end of the controller's chain)."""
    for n, b in (d.get("blocks") or {}).items():
        if isinstance(b, dict) and ctx.valve and f"block.{ctx.valve}" in refs(b.get("out")):
            return n
    raise MoveError(f"no block commands the valve {ctx.valve}")


def _disturbance(d: dict, ctx: Context, given: str | None) -> str:
    from .test import inputs_of
    ins = [n for n in inputs_of(ctx.spec) if ctx.spec.flows[n].source == ctx.stock or ctx.spec.flows[n].target == ctx.stock]
    if given:
        if given not in (d.get("flows") or {}):
            raise MoveError(f"{given} is not a flow of the design")
        return given
    if not ins:
        raise MoveError(f"{ctx.stock} has no disturbance to measure: name one, from=FLOW")
    return ins[0]


def add_feedforward(d: dict, ctx: Context, args: list[str]) -> Made:
    _, kv = _kv(args)
    dist = _disturbance(d, ctx, kv.get("from"))
    # (with a cascade the feedforward adds to the inner loop's setpoint: the block that sets it; else before the valve)
    setter = next((n for n, b in (d.get("blocks") or {}).items()
                   if isinstance(b, dict) and any(r.startswith("goal.") for r in refs(b.get("out")))), None)
    last = setter or _last_before_valve(d, ctx)
    # (into a cascade on the process: the inner setpoint is a level, its at-rest part a constant the feedforward now
    # replaces: the disturbance times the line's lag T, less what the constant assumed)
    sb = (d.get("blocks") or {}).get(last) or {}
    at_rest = (re.match(r"^\s*(?:a|\(a if e [<>]= 0 else -a\))\s*\+\s*([\d.]+)\s*$", str(sb.get("expr") or ""))
               if setter else None)
    lag = _supply_lag(d, ctx) if at_rest else None
    k = _num(kv["gain"], "gain") if kv.get("gain") else (lag or 1)
    vf, df = ctx.spec.flows[ctx.valve_flow], ctx.spec.flows[dist]
    opposed = (vf.source == ctx.stock) != (df.source == ctx.stock)   # one fills, the other drains: cancel it by matching
    if at_rest:
        opposed = df.source == ctx.stock                 # (the line fills the stock: a drain is matched by more in it)
    sign = 1 if opposed else -1
    out = copy.deepcopy(d)
    f = out["flows"][dist]
    if not f.get("sensor") and not f.get("sensors"):
        f["sensor"] = {"manual": True}
    name = _name(out, f"{dist}-ff")
    base = float(at_rest.group(1)) if at_rest else 0.0
    _insert_after(out, last, name, {"type": "expr", "in": {"p": f"block.{last}", "d": f"flow.{dist}"},
                                    "expr": f"max(0, p {'+' if sign > 0 else '-'} {abs(k):g} * d"
                                            + (f" - {base:g})" if base else ")"),
                                    "description": f"Σ: the feedback plus {abs(k):g} × the measured {dist} "
                                                   f"(feedforward: acts on the disturbance before {ctx.stock} moves)"
                                                   + (f", less the {base:g} the inner setpoint assumed at rest"
                                                      if base else "")})
    return Made("add-feedforward", args, "design", f"added a feedforward from {dist} (measured): {abs(k):g} × {dist} "
                f"{'added to' if sign > 0 else 'taken from'} what {last} asks, "
                f"{'the inner loop setpoint' if setter else 'before ' + str(ctx.valve)} ({name})", out,
                [f"{dist} is now measured (a sensor on it); the feedforward cancels what it would do to {ctx.stock}, and "
                 f"the feedback corrects what it misses"], part=name)


def add_cascade(d: dict, ctx: Context, args: list[str]) -> Made:
    _, kv = _kv(args)
    on = kv.get("on", "valve")
    if on not in ("valve", "process"):
        raise MoveError("add-cascade on=valve|process: an inner loop on the valve's flow, or on the stock between the "
                        "valve and the process (a supply line)")
    if on == "process":
        return _cascade_on_process(d, ctx, args, kv)
    if not ctx.valve or not ctx.valve_flow:
        raise MoveError("add-cascade: the loop has no valve")
    if any(isinstance(b, dict) and any(r.startswith("goal.") for r in refs(b.get("out"))) for b in (d.get("blocks") or {}).values()):
        raise MoveError("the loop has a cascade already")
    last = _last_before_valve(d, ctx)
    g = _num(kv["gain"], "gain") if kv.get("gain") else 0.5
    out = copy.deepcopy(d)
    vf = ctx.valve_flow
    rate = _name(out, f"{vf}-rate")
    goal = _name(out, f"{vf}-at")
    cmd = _name(out, f"{ctx.valve}-pace")
    moves = _name(out, f"{cmd}-moves")
    integ = _name(out, f"{ctx.valve}-loop")
    hold = _name(out, f"{ctx.valve}-ask")
    most = _most(d, ctx, (d.get("blocks") or {}).get(_controller(d, ctx)) or {})
    out.setdefault("auxiliaries", {})[rate] = {"unit": f"{_unit(d, ctx)}/h", "equation": f"flow.{vf}",
                                               "driven-by": [f"+flow.{vf}"], "sensor": {"manual": True},
                                               "description": f"the inner loop's measurement: the rate {vf} goes at"}
    out["goals"][goal] = {"auxiliary": rate, "hold": "== 0", "tolerance": 0.25,
                          "description": f"the inner loop: {vf} at the rate the outer controller sets"}
    out.setdefault("stocks", {})[cmd] = {"unit": f"{_unit(d, ctx)}/h", "initial": 0,
                                         "description": f"the pace the inner loop asks of {ctx.valve}, set by {integ}"}
    out.setdefault("flows", {})[moves] = {"to": cmd, "two-way": True, "description": f"each step {integ} makes"}
    blocks = out["blocks"]
    blocks[last]["out"] = f"goal.{goal}"                     # the outer chain now sets the inner setpoint
    blocks[integ] = {"type": "integral", "goal": goal, "gain": g, "limits": [0, most], "deadband": 0,
                     "out": f"flow.{moves}",
                     "description": f"the inner controller: each reading, moves the pace by {g:g} × how far {vf} is "
                                    f"from its setpoint"}
    blocks[hold] = {"type": "expr", "in": {"i": f"stock.{cmd}"}, "expr": "i", "out": f"block.{ctx.valve}",
                    "description": f"the inner loop's command to {ctx.valve}"}
    return Made("add-cascade", args, "design", f"added a cascade: an inner loop holds {vf} at the rate {last} sets "
                f"({goal}, by {integ}, {g:g} of the error a reading)", out,
                [f"the outer controller no longer commands {ctx.valve}: it sets the inner loop's setpoint (goal {goal}); "
                 f"the inner loop takes out what the valve does differently from what it is told (its start, its most, "
                 f"its pace), faster than the outer loop could"], part=integ)


def _inner_integral(d: dict) -> str | None:
    """A cascade's inner controller: the integral on a goal whose setpoint another block sets."""
    blocks = d.get("blocks") or {}
    set_goals = {r[5:] for b in blocks.values() if isinstance(b, dict) for r in refs(b.get("out")) if r.startswith("goal.")}
    return next((n for n, b in blocks.items() if isinstance(b, dict) and b.get("type") == "integral"
                 and b.get("goal") in set_goals and not any(r.startswith("goal.") for r in refs(b.get("out")))), None)


def _windup_candidates(d: dict, ctx: Context, mode: str = "clamp") -> list[str]:
    """The integrals that can take this anti-windup on this loop's valve, the inner one first: its own goal's or a
    cascade's; back-calculation only on an integral whose goal measures what the valve does (a cascade's inner loop)."""
    blocks = d.get("blocks") or {}
    inner = _inner_integral(d)
    out = [inner] if inner else []
    out += [n for n in _integrals(d, ctx.goal) if n not in out]
    if mode == "back":
        out = [n for n in out if _can_back(d, ctx, n)]
    return [n for n in out if (blocks[n].get("windup") or {}).get(mode) is None]


def _can_back(d: dict, ctx: Context, name: str) -> bool:
    b = (d.get("blocks") or {}).get(name) or {}
    g = (d.get("goals") or {}).get(str(b.get("goal"))) or {}
    return bool(g.get("auxiliary")) and b.get("goal") != ctx.goal


def _no_windup_candidate(d: dict, ctx: Context, mode: str) -> str:
    """Why no integral is left for ``add-anti-windup mode=MODE``, in the words of what the loop has."""
    blocks = d.get("blocks") or {}
    ints = ([_inner_integral(d)] if _inner_integral(d) else []) + _integrals(d, ctx.goal)
    ints = list(dict.fromkeys(ints))
    has = {n: next(iter(blocks[n]["windup"])) for n in ints if isinstance(blocks[n].get("windup"), dict)}
    cascade = any(isinstance(b, dict) and any(r.startswith("goal.") for r in refs(b.get("out"))) for b in blocks.values())
    if not ints:
        if cascade:
            return ("add-anti-windup: no integral on this loop to wind up: the cascade's inner controller is a "
                    "proportional (it holds no sum); add-integral first")
        return "add-anti-windup: no integral on this loop (add-integral or add-cascade first)"
    if mode == "back":
        backs = [n for n in ints if _can_back(d, ctx, n)]
        if not backs:
            return ("add-anti-windup mode=back: back-calculation tracks what the valve achieves, which only a "
                    "cascade's inner integral measures (" + ("this cascade's inner controller is a proportional"
                                                            if cascade else "add-cascade first")
                    + f"); mode=clamp works on any integral ({', '.join(ints)})")
        return f"add-anti-windup: {', '.join(backs)} has back-calculation already"
    said = ", ".join(f"{n}: {m}" for n, m in has.items())
    return f"add-anti-windup: every integral on this loop has anti-windup already ({said})"


def add_anti_windup(d: dict, ctx: Context, args: list[str]) -> Made:
    """Anti-windup on an integral (``windup:``): while the stock the valve takes from is empty, the valve cannot do more
    than arrives, so the integral is held (``clamp``) or moved back toward what the valve achieves (``back``,
    back-calculation: only an integral whose goal measures what the valve does, a cascade's inner loop). On an
    integral with the other kind already, it switches to this one."""
    pos, kv = _kv(args)
    mode = kv.get("mode", "clamp")
    if mode not in ("clamp", "back"):
        raise MoveError("add-anti-windup [INTEGRAL] mode=clamp|back [gain=K] [below=V]")
    if not ctx.valve_flow:
        raise MoveError("add-anti-windup: the loop has no valve")
    src = ctx.spec.flows[ctx.valve_flow].source
    if not src:
        raise MoveError(f"add-anti-windup: {ctx.valve_flow} takes from no stock, so nothing saturates it")
    name = pos[0] if pos else next(iter(_windup_candidates(d, ctx, mode)), None)
    if not name:
        raise MoveError(_no_windup_candidate(d, ctx, mode))
    b = _block(d, name)
    if b.get("type") != "integral":
        raise MoveError(f"add-anti-windup: {name} is {b.get('type')}; anti-windup is an integral's")
    was = next(iter(b["windup"]), None) if isinstance(b.get("windup"), dict) else None
    if was == mode:
        raise MoveError(f"{name} has anti-windup already ({mode}"
                        + (f", below {b['windup'].get('below', 1):g}" if b['windup'].get('below') is not None else "")
                        + ")" + ("; mode=back switches it to back-calculation" if mode == "clamp" and _can_back(d, ctx, name)
                                 else "; mode=clamp switches it to clamping" if mode == "back" else ""))
    out = copy.deepcopy(d)
    ob = out["blocks"][name]
    if mode == "clamp":
        below = _num(kv["below"], "below") if kv.get("below") else 1
        ob["windup"] = {"clamp": f"stock.{src}", "below": below}
        how = f"held while {src} is empty, under {below:g} (clamping: no step that would raise it)"
    else:
        g = (out.get("goals") or {}).get(str(ob.get("goal"))) or {}
        track = g.get("auxiliary")
        if not track or ob.get("goal") == ctx.goal:
            inner = _inner_integral(d)
            raise MoveError(f"add-anti-windup mode=back: {name} holds {ob.get('goal')}, not what {ctx.valve_flow} "
                            f"achieves; back-calculation is only for a cascade's inner integral"
                            + (f" ({inner})" if inner else " (add-cascade first)") + "; mode=clamp works on any integral")
        k = _num(kv["gain"], "gain") if kv.get("gain") else 0.5
        if not 0 < float(k) <= 1:
            raise MoveError("add-anti-windup: gain over 0, at most 1 (the share of the way back a reading)")
        below = _num(kv["below"], "below") if kv.get("below") else 1
        ob["windup"] = {"back": f"stock.{src}", "track": f"auxiliary.{track}", "gain": k, "below": below}
        how = (f"moved {k:g} of the way back to what {ctx.valve_flow} achieves ({track}) each reading {src} is empty, "
               f"under {below:g} (back-calculation)")
    said = re.sub(r"; anti-windup: .*$", "", str(ob.get("description") or ""))
    ob["description"] = said + f"; anti-windup: {how}"
    return Made("add-anti-windup", args, "design",
                (f"switched {name}'s anti-windup from {was} to {mode}: {how}" if was else f"added anti-windup to {name}: {how}"), out,
                [f"while {src} is empty, {ctx.valve} cannot do more than arrives, whatever it is told; without "
                 f"anti-windup {name} keeps adding the error it cannot take out, and when the load comes back the "
                 f"valve is at what the empty moments asked for (it winds up, and overshoots after)"], part=name)


def _supply_lag(d: dict, ctx: Context) -> float | None:
    """The supply line's lag T in hours (its outflow ``stock.LINE / T``, T a parameter or a number), else None."""
    p = _process_stock(d, ctx)
    f = next((x for x in ctx.spec.flows.values() if p and x.source == p and x.equation is not None), None)
    if f is None:
        return None
    m = re.match(r"^\s*stock\.[a-z0-9-]+\s*/\s*([a-z0-9.-]+)\s*$", f.equation.text)
    if not m:
        return None
    t = m.group(1)
    try:
        return float(t)
    except ValueError:
        v = ((d.get("parameters") or {}).get(t) or {})
        v = v.get("value") if isinstance(v, dict) else v
        return float(v) if isinstance(v, int | float) else None


def _process_stock(d: dict, ctx: Context) -> str | None:
    """The stock between the valve and the process: the one the valve fills (or drains) that reaches the loop's stock
    through a flow of its own (a supply line, worked out from it: ``received: stock.on-order / lead-time``)."""
    if not ctx.valve_flow:
        return None
    vf = ctx.spec.flows[ctx.valve_flow]
    p = vf.target or vf.source
    if not p or p == ctx.stock or p not in ctx.spec.stocks:
        return None
    if any((f.source == p and f.target == ctx.stock) or (f.target == p and f.source == ctx.stock)
           for f in ctx.spec.flows.values()):
        return p
    return None


def _cascade_on_process(d: dict, ctx: Context, args: list[str], kv: dict) -> Made:
    """``add-cascade on=process``: an inner loop on the stock between the valve and the process (the supply line). The
    outer controller sets how much should be in it (its setpoint: the level at rest plus what the outer chain asks);
    an inner proportional controller commands the valve to keep it there."""
    p = _process_stock(d, ctx)
    if p is None:
        raise MoveError(f"add-cascade on=process: {ctx.valve_flow} moves {ctx.stock} itself; on=process needs a stock "
                        f"between the valve and the process (a supply line). add-cascade (on=valve) holds the valve's "
                        f"flow instead")
    if any(isinstance(b, dict) and any(r.startswith("goal.") for r in refs(b.get("out"))) for b in (d.get("blocks") or {}).values()):
        raise MoveError("the loop has a cascade already")
    last = _last_before_valve(d, ctx)
    out = copy.deepcopy(d)
    st = out["stocks"][p]
    base = float(st.get("initial") or 0)
    g = _num(kv["gain"], "gain") if kv.get("gain") else 1
    goal, sp, ctl = _name(out, f"{p}-held"), _name(out, f"{p}-wanted"), _name(out, f"{p}-ctl")
    unit = st.get("unit") or "items"
    fill = ctx.spec.flows[ctx.valve_flow].target == p
    # (two-sided: a supply line above its setpoint is drawn down as one under it is filled, else it only ratchets up)
    out["goals"][goal] = {"stock": p, "hold": f"== {base:g}", "tolerance": 0,
                          "description": f"the inner loop: {p} at the level the outer controller sets"}
    blocks = out["blocks"]
    most = _most(d, ctx, blocks.get(last) or {})
    blocks[last]["out"] = f"block.{sp}"
    blocks[sp] = {"type": "expr", "in": {"a": f"block.{last}"}, "expr": f"a + {base:g}", "out": f"goal.{goal}",
                  "description": f"the inner setpoint: {p} at rest ({base:g} {unit}) plus what {last} asks"}
    # (an outer goal held both ways, a band: its proportional is a size, so above the setpoint it would still ask for
    # more in the line; signed by the outer error, the line's setpoint goes under its rest while the stock is over)
    signed = ""
    if ctx.spec.goals[ctx.goal].hold.op == "==":
        osign = ("e >= 0" if any(f.source == p and f.target == ctx.stock for f in ctx.spec.flows.values())
                 else "e <= 0")          # (the line fills the stock: more in it while the stock is short)
        sb = blocks[last]
        pin = (sb.get("in") or {}).get("p") if isinstance(sb.get("in"), dict) else None
        if sb.get("type") == "expr" and str(sb.get("expr") or "").replace(" ", "") == "p+i" and pin:
            sb["in"] = {**sb["in"], "e": f"goal.{ctx.goal}.error"}
            sb["expr"] = f"(p if {osign} else -p) + i"
            sb["description"] = (str(sb.get("description") or "") +
                                 f"; the correction signed by {ctx.goal}'s error (less in the line while it is over)")
            signed = last
        elif sb.get("type") == "proportional":
            blocks[sp]["in"] = {"a": f"block.{last}", "e": f"goal.{ctx.goal}.error"}
            blocks[sp]["expr"] = f"(a if {osign} else -a) + {base:g}"
            blocks[sp]["description"] += f", signed by {ctx.goal}'s error (under its rest while over)"
            signed = sp
    drain = next((f for f in ctx.spec.flows.values() if (f.source == p and f.target == ctx.stock)
                  or (f.target == p and f.source == ctx.stock)), None)
    keep = _name(out, f"{p}-sum")
    blocks[ctl] = {"type": "proportional", "goal": goal, "gain": g, "max": most, "out": f"block.{keep}",
                   "description": f"the inner controller: {g:g} {unit} an hour per {unit[:-1] if unit.endswith('s') else unit} "
                                  f"{p} is short of its setpoint"}
    fl = out["flows"][drain.name]
    if not fl.get("sensor") and not fl.get("sensors"):
        fl["sensor"] = {"manual": True}
    sign = "e >= 0" if fill else "e <= 0"                 # (a proportional is its size; the error's sign its way)
    blocks[keep] = {"type": "expr", "in": {"p": f"block.{ctl}", "o": f"flow.{drain.name}", "e": f"goal.{goal}.error"},
                    "expr": f"max(0, o + (p if {sign} else -p))", "out": f"block.{ctx.valve}",
                    "description": f"Σ: what {p} passes on ({drain.name}, measured) plus the inner correction, signed: "
                                   f"more while {p} is short of its setpoint, less while it holds more; it replaces "
                                   f"what leaves, so {p} settles at its setpoint, neither short of it nor over"}
    return Made("add-cascade", args, "design", f"added a cascade on the process: an inner loop holds {p} at the level "
                f"{last} sets ({goal}, by {ctl}, gain {g:g})", out,
                [*([f"{ctx.goal} is held both ways (a band), so the outer correction is signed by its error ({signed}): "
                    f"while {ctx.stock} is over its setpoint the line's setpoint goes under its rest and the line is "
                    f"drawn down"] if signed else []),
                 f"the outer controller no longer commands {ctx.valve}: it sets how much should be in {p} (at rest "
                 f"{base:g}, plus what it asks); the inner loop replaces what {p} passes on ({drain.name}) and corrects "
                 f"the rest; it sees {p} at once, so it corrects the supply line before "
                 f"{ctx.stock} feels its lag (a supply-line correction: Sterman's ch. 17)"], part=ctl)


def add_outer_loop(d: dict, ctx: Context, args: list[str]) -> Made:
    import re
    pos, kv = _kv(args)
    if not pos or "hold" not in kv:
        raise MoveError('add-outer-loop PART hold="<= V" [gain=G], like add-outer-loop wait hold="<= 2"')
    part = pos[0]
    ref = _ref(d, part)
    if ref.startswith("flow."):
        raise MoveError(f"add-outer-loop: {part} is a flow; an outer goal holds a stock or an auxiliary")
    m = re.match(r"^\s*(<=|>=|==)\s*(-?[\d.]+)\s*$", kv["hold"].strip('"').strip("'"))
    if not m:
        raise MoveError(f'add-outer-loop: hold="<= V", ">= V" or "== V", not {kv["hold"]}')
    op, v = m.group(1), float(m.group(2))
    inner = ctx.spec.goals[ctx.goal]
    r_in = float(inner.hold.value)
    out = copy.deepcopy(d)
    goal = _name(out, f"{part}-held")
    ctl = _name(out, f"{part}-ctl")
    kind = ref.split(".", 1)[0]
    out["goals"][goal] = {kind: part, "hold": f"{op} {v:g}", "tolerance": round(max(abs(v) * 0.1, 0.01), 4),
                          "description": f"the outer loop: {part} {op} {v:g}"}
    g = _num(kv["gain"], "gain") if kv.get("gain") else round(0.2 * r_in / (abs(v) or 1.0), 4)
    leak = round(min(1.0, ctx.every / 3600.0), 4) if op != "==" else 0
    out["blocks"][ctl] = {"type": "integral", "goal": goal, "gain": g, "limits": [0, round(r_in * 2, 4)],
                          "start": r_in, "deadband": 0, **({"leak": leak, "base": r_in} if leak else {}),
                          "out": f"goal.{ctx.goal}",
                          "description": f"the outer controller: moves goal {ctx.goal}'s setpoint by {g:g} × how far "
                                         f"{part} is from {v:g}, each reading it is off"
                                         + (f"; while it is met, relaxes {leak:.0%} a reading back to {r_in:g}" if leak else "")}
    t = out.setdefault("test", {})
    t["goal"] = goal
    if isinstance(t.get("setpoint"), dict):
        t["setpoint"].pop(ctx.goal, None)
        if not t["setpoint"]:
            t.pop("setpoint")
    t.pop("watch", None)
    return Made("add-outer-loop", args, "design", f"added an outer loop: {goal} ({part} {op} {v:g}) whose controller "
                f"{ctl} sets {ctx.goal}'s setpoint", out,
                [f"the test now judges the outer goal {goal}: a new epoch, since another goal is judged; its test steps "
                 f"{goal}'s own setpoint (from {v:g} to {round(v * (0.6 if op != '>=' else 1.4), 6):g} a quarter of the "
                 f"way in), as every goal's test does",
                 f"{ctx.goal}'s setpoint starts at {r_in:g} and moves within [0, {r_in * 2:g}]"], part=ctl, fresh=True)


def edit(d: dict, ctx: Context | None, new: dict) -> Made:
    from .file import DESIGN_ONLY, TOP
    if not isinstance(new, dict) or TOP not in new:
        raise MoveError(f"edit: a loop design, its first key {TOP}: NAME")
    new = copy.deepcopy(new)
    new[TOP] = d.get(TOP)
    changed = sorted(k for k in set(d) | set(new) if d.get(k) != new.get(k))
    if not changed:
        raise MoveError("edit: the file is the design as it is now: nothing to record (edit "
                        "loop-designs/NAME.loop-design.yaml first)")
    test_changed = [k for k in changed if k in DESIGN_ONLY]
    # (a change to test: or reality: changes what every later step is tried on: a new epoch, whatever else changed,
    # so it is never compared with a step tried on the old test)
    kind = "reality" if test_changed else "design"
    said = f"edited {', '.join(changed)}"
    if test_changed and len(test_changed) < len(changed):
        said += f" (the loop and the test together: {' and '.join(test_changed)} changed, so a new epoch)"
    return Made("edit", [], kind, said, new)


def apply(d: dict, op: str, args: list[str], yaml_text: str | None = None) -> Made:
    """The move made on ``d``, checked: the design after it compiles, else MoveError with the compiler's words."""
    from .file import load_text
    ctx = context(d)
    if op == "edit":
        if not yaml_text:
            raise MoveError("edit: give the design's YAML (the file, --file, or the tool's yaml)")
        made = edit(d, ctx, load_text(yaml_text))
    elif op == "tune":
        made = tune(d, ctx, args)
    elif op == "tune-simc":
        made = tune_simc(d, ctx, args)
    elif op == "add-integral":
        made = add_integral(d, ctx, args)
    elif op == "add-limit":
        made = add_limit(d, ctx, args)
    elif op == "add-delay":
        made = add_delay(d, ctx, args)
    elif op == "use-onoff":
        made = use_onoff(d, ctx, args)
    elif op == "remove":
        made = remove(d, ctx, args)
    elif op in STRUCTURAL:
        made = STRUCTURAL[op](d, ctx, args)
    elif op in REALITY:
        made = reality(d, ctx, op, args)
    else:
        raise MoveError(f"no move {op!r}: the moves are {', '.join(OPS)}, and back-to N, expand")
    spec, errors, warns = compile_design(made.design)
    if spec is None:
        raise MoveError(f"{op} refused: the design after it does not compile: " + "; ".join(errors[:3]))
    try:
        goal_of(made.design)
    except DesignError as e:
        raise MoveError(str(e)) from None
    made.notes += [f"check: {w}" for w in warns if "no output" not in w][:3]
    return made


STRUCTURAL = {"add-filter": add_filter, "add-sensor": add_sensor, "add-feedforward": add_feedforward,
              "add-cascade": add_cascade, "add-outer-loop": add_outer_loop, "add-anti-windup": add_anti_windup}


# ---- what could be done next

def candidates(d: dict, part: str | None = None) -> list[tuple[str, list[str]]]:
    """The catalogue's moves that apply to the design now, as (op, args): the gain doubled and halved, SIMC, integral
    action, a limit at the valve's most, a deliberate wait, an on/off controller, each built-in taken out; and the
    reality moves a designer would check next. ``part``: only that block's (empty: every part)."""
    ctx = context(d)
    out: list[tuple[str, list[str]]] = []
    blocks = d.get("blocks") or {}
    ints = _integrals(d, ctx.goal)
    re_ = (d.get("reality") or {}).get(ctx.valve or "") or {}
    for n, b in blocks.items():
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "proportional":
            g = float(b.get("gain") or 1.0)
            out += [("tune", [f"{n}.gain={_round(g * 2)}"]), ("tune", [f"{n}.gain={_round(g / 2)}"])]
            out.append(("tune-simc", []))
            if not ints:
                out.append(("add-integral", [n]))
            out.append(("add-delay", [n, f"delay={human(ctx.every)}"]))
            if re_.get("most") is not None and not any(isinstance(x, dict) and x.get("type") == "limit" for x in blocks.values()):
                out.append(("add-limit", [n, f"max={float(re_['most']):g}"]))
        elif t == "onoff":
            pass
        elif t == "integral":
            g = float(b.get("gain") or 0.0)
            if g:
                out += [("tune", [f"{n}.gain={_round(g * 2)}"]), ("tune", [f"{n}.gain={_round(g / 2)}"])]
        inner = t == "integral" and any(isinstance(x, dict) and f"goal.{b.get('goal')}" in refs(x.get("out"))
                                        for x in blocks.values())
        ff = t == "expr" and any(r.startswith("flow.") for r in refs(b.get("in")))      # (a feedforward's summer)
        if (t in ("limit", "delay", "integral") and not inner) or ff:
            try:
                remove(d, ctx, [n])                              # (never offered when it would be refused)
                out.append(("remove", [n]))
            except MoveError:
                pass
    if any(isinstance(b, dict) and b.get("type") == "proportional" and b.get("goal") == ctx.goal for b in blocks.values()):
        out.append(("use-onoff", []))
    out += _structural_candidates(d, ctx)
    if ctx.valve:
        if not re_.get("dead-time"):
            out.append(("dead-time", [f"{ctx.valve}=15m"]))
        if re_.get("most") is None:
            out.append(("most", [f"{ctx.valve}=9"]))
        if re_.get("does") is None:
            out.append(("does", [f"{ctx.valve}=60%"]))
    stock = ctx.stock or ctx.spec.goals[ctx.goal].of.name
    if stock in (d.get("stocks") or {}) and not ((d.get("reality") or {}).get(stock) or {}).get("sensor-lag"):
        out.append(("sensor-lag", [f"{stock}=10m"]))
    for fn, f in (d.get("flows") or {}).items():      # (an input no valve sets: noisy, as the world's inputs are)
        if (isinstance(f, dict) and fn != ctx.valve_flow and (f.get("to") == stock or f.get("from") == stock)
                and f.get("rate") is not None and not ((d.get("reality") or {}).get(fn) or {}).get("noise")):
            out.append(("noise", [f"{fn}=20%"]))
    seen, uniq = set(), []
    for op, args in out:
        k = (op, tuple(args))
        if k not in seen:
            seen.add(k)
            uniq.append((op, args))
    if part:
        uniq = [(op, a) for op, a in uniq if part in _abouts(op, a, ctx, d)]
        if part in blocks and ("remove", [part]) not in uniq:
            uniq.append(("remove", [part]))           # (a block clicked: its removal offered, or refused with why)
    return uniq


# ---- typed on the page: completion, and a part's numbers

USAGE = {"tune": "tune BLOCK.KEY=VALUE", "tune-simc": "tune-simc", "add-integral": "add-integral [BLOCK] [ti=D] [relax=D]",
         "add-limit": "add-limit BLOCK max=V", "add-delay": "add-delay BLOCK delay=D", "use-onoff": "use-onoff",
         "remove": "remove BLOCK", "add-filter": "add-filter [tau=D]", "add-sensor": "add-sensor PART [mix=sum|mean|max|min] [weight=W]",
         "add-feedforward": "add-feedforward [from=FLOW] [gain=K]", "add-cascade": "add-cascade [on=valve|process] [gain=K]",
         "add-outer-loop": 'add-outer-loop PART hold="<= V" [gain=G]', "add-anti-windup": "add-anti-windup [INTEGRAL] [mode=clamp|back]",
         "dead-time": "dead-time VALVE=D", "most": "most VALVE=V", "ramp": "ramp VALVE=V", "sensor-lag": "sensor-lag STOCK=D",
         "noise": "noise FLOW=20%", "does": "does VALVE=60%", "back-to": "back-to N", "expand": "expand"}
COMPLETIONS_MOST = 24


def complete(d: dict, text: str, steps: int | None = None) -> list[tuple[str, str]]:
    """What the line typed so far could become, each (the whole line, a few words): the move names while the first word
    is typed, then that move's parts and keys (a block's tunable numbers at their values now), the catalogue's moves
    that start so first."""
    words = text.split(" ")
    head, last = words[:-1], words[-1]
    out: list[tuple[str, str]] = []

    def add(line: str, said: str = "") -> None:
        keys = [w.split("=", 1)[0] for w in line.split() if "=" in w and not w.startswith(("hold=", '"'))]
        if len(keys) != len(set(keys)):
            return                                         # (a key typed already: never offered twice)
        if line.startswith(text) and line != text and all(line != x for x, _ in out):
            out.append((line, said))
    if not head:
        for op in (*DESIGN_OPS, *REALITY, "back-to", "expand"):
            add(op + ("" if op in ("tune-simc", "use-onoff", "expand") else " "), USAGE.get(op, op))
        return out[:COMPLETIONS_MOST]
    op = head[0]
    try:
        ctx = context(d)
        for cop, cargs in candidates(d):
            if cop == op:
                add(typed(cop, cargs), "offered by next")
    except MoveError:
        ctx = None
    blocks = {n: b for n, b in (d.get("blocks") or {}).items() if isinstance(b, dict)}
    pre = " ".join(head) + " "
    if op == "tune":
        for n, b in blocks.items():
            for k in TUNABLE:
                v = b.get(k)
                if isinstance(v, int | float) and not isinstance(v, bool):
                    add(f"{pre}{n}.{k}={_round(float(v))}", f"{n}'s {k} now")
    elif op == "add-anti-windup" and ctx is not None and not (ctx.valve_flow and ctx.spec.flows[ctx.valve_flow].source):
        pass                                                  # (nothing saturates a valve that takes from no stock)
    elif op in ("add-integral", "add-limit", "add-delay", "remove", "add-anti-windup"):
        want = {"add-integral": ("proportional",), "add-anti-windup": ("integral",)}.get(op)
        named = [w for w in head[1:] if w and "=" not in w]
        typed_kv = dict(w.split("=", 1) for w in head[1:] if "=" in w)
        for n, b in blocks.items() if not named else ():          # (one block a move: none once it is named)
            if want is not None and b.get("type") not in want:
                continue
            if ctx is not None and op == "add-anti-windup":
                mode = typed_kv.get("mode", "clamp")
                if n not in _windup_candidates(d, ctx, mode) and n not in _windup_candidates(d, ctx, "back"):
                    continue                                       # (has both it could take, or cannot take one)
            if ctx is not None and op == "remove":
                try:
                    remove(d, ctx, [n])
                except MoveError:
                    continue                                       # (refused: the valve, a cascade's parts)
            add(pre + n + " ", f"{b.get('type')} block")
        for k in {"add-limit": ["max=", "min=", "rate="], "add-delay": ["delay=15m"], "add-integral": ["ti=", "relax=1h"],
                  "add-anti-windup": ["mode=clamp", "mode=back", "below=1"]}.get(op, []):
            add(pre + k, "")
    elif op in ("add-sensor", "add-outer-loop"):
        # (the controllers' own parts left out: an integral's setting and its moves, a cascade's inner measurement)
        own_flows = {r[5:] for b in blocks.values() if b.get("type") == "integral" for r in refs(b.get("out"))
                     if r.startswith("flow.")}
        own_stocks = {f.get("to") or f.get("from") for n, f in (d.get("flows") or {}).items()
                      if n in own_flows and isinstance(f, dict)}
        own_aux = {g.get("auxiliary") for gn, g in (d.get("goals") or {}).items()
                   if isinstance(g, dict) and ctx is not None and gn != ctx.goal}
        own = own_flows | own_stocks | own_aux
        if not [w for w in head[1:] if w and "=" not in w]:
            for key, kind in (("flows", "flow"), ("auxiliaries", "auxiliary"), ("stocks", "stock")):
                for n in d.get(key) or {}:
                    if n not in own:
                        add(pre + n + " ", kind)
        for k in (["mix=sum", "mix=mean", "mix=max", "mix=min", "weight=0.5"] if op == "add-sensor" else ['hold="<= ', "gain="]):
            add(pre + k, "")
    elif op == "add-feedforward":
        for n in d.get("flows") or {}:
            add(f"{pre}from={n} ", "a measured disturbance")
        add(pre + "gain=1", "")
    elif op == "add-cascade":
        add(pre + "on=valve", "an inner loop on the valve's flow")
        add(pre + "on=process", "an inner loop on the stock between the valve and the process")
        add(pre + "gain=", "")
    elif op == "add-filter":
        add(pre + "tau=15m", "its time constant")
    elif op in REALITY:
        parts = ([ctx.valve] if ctx and ctx.valve and op in ("dead-time", "most", "ramp", "does") else
                 list(d.get("stocks") or {}) if op == "sensor-lag" else list(d.get("flows") or {}))
        example = {"dead-time": "15m", "most": "9", "ramp": "4", "does": "60%", "sensor-lag": "10m", "noise": "20%"}[op]
        for n in parts:
            add(f"{pre}{n}={example}", USAGE.get(op, ""))
    elif op == "back-to" and steps is not None:
        for i in range(steps):
            add(f"{pre}{i}", f"step {i}'s loop again")
    del last
    return out[:COMPLETIONS_MOST]


def tunables(d: dict, part: str | None) -> list[dict]:
    """A block's numbers a person may tune (a gain, a most, a leak), each with the move that sets it (``tune
    BLOCK.KEY={}``): every block's when no part is chosen."""
    out = []
    for n, b in (d.get("blocks") or {}).items():
        if not isinstance(b, dict) or (part and n != part):
            continue
        for k in TUNABLE:
            v = b.get(k)
            if isinstance(v, int | float) and not isinstance(v, bool):
                out.append({"part": n, "key": k, "value": _round(float(v)), "type": b.get("type"),
                            "move": f"tune {n}.{k}={{}}", "said": f"{n}'s {k}"})
    return out


def _structural_candidates(d: dict, ctx: Context) -> list[tuple[str, list[str]]]:
    """A filter on the sensor (unless filtered), a feedforward from the stock's disturbance, a second sensor on it
    mixed by a summer, a cascade on the valve: each once."""
    from .test import inputs_of
    out: list[tuple[str, list[str]]] = []
    blocks = d.get("blocks") or {}
    try:
        kind, held = _measured(d, ctx.goal)
        _controller(d, ctx)
    except MoveError:
        return out
    aux = (d.get("auxiliaries") or {}).get(held) or {}
    if kind == "stock" or "SMOOTH" not in str(aux.get("equation") or ""):
        out.append(("add-filter", [f"tau={human(max(ctx.every * 3, 900))}"]))
    ins = [n for n in inputs_of(ctx.spec) if ctx.stock in (ctx.spec.flows[n].source, ctx.spec.flows[n].target)]
    has_ff = any(isinstance(b, dict) and b.get("type") == "expr" and any(f"flow.{n}" in refs(b.get("in")) for n in ins)
                 for b in blocks.values())
    if ins and not has_ff and ctx.valve:
        out.append(("add-feedforward", [f"from={ins[0]}"]))
    if ins and kind == "stock":
        out.append(("add-sensor", [ins[0], "mix=sum", "weight=0.5"]))
    if ctx.valve and not any(isinstance(b, dict) and any(r.startswith("goal.") for r in refs(b.get("out")))
                             for b in blocks.values()):
        out.append(("add-cascade", []))
        if _process_stock(d, ctx):
            out.append(("add-cascade", ["on=process"]))
    if ctx.valve_flow and ctx.spec.flows[ctx.valve_flow].source:
        for n in _windup_candidates(d, ctx)[:1]:
            out.append(("add-anti-windup", [n]))
            if n == _inner_integral(d):
                out.append(("add-anti-windup", [n, "mode=back"]))
    out += _outer_candidates(d, ctx)
    return out


def _outer_candidates(d: dict, ctx: Context) -> list[tuple[str, list[str]]]:
    """An outer loop on each auxiliary the kept stock drives that no goal holds and no move made (a wait by Little's
    law): its ceiling 80% of its 90th percentile over the test now (a floor 120% of it), so the outer loop has work to
    do."""
    if any(isinstance(b, dict) and b.get("type") == "integral" and f"goal.{ctx.goal}" in refs(b.get("out"))
           for b in (d.get("blocks") or {}).values()):
        return []                                         # (it has one)
    held = {str(g.get("auxiliary")) for g in (d.get("goals") or {}).values() if isinstance(g, dict)}
    made = ("-seen", "-mixed", "-rate")
    parts = [a for a, x in (d.get("auxiliaries") or {}).items() if isinstance(x, dict) and a not in held
             and not any(a.endswith(m) or f"{m}-" in a for m in made) and f"stock.{ctx.stock}" in str(x.get("equation"))]
    if not parts:
        return []
    from .test import run
    try:
        res = run(d)
    except Exception:                                      # noqa: BLE001 (a test that cannot run offers no outer loop)
        return []
    op = ctx.spec.goals[ctx.goal].hold.op
    out = []
    for a in parts:
        xs = sorted(v for v in (res.aux.get(a) or []) if v is not None and v == v and v > 0)
        if not xs:
            continue
        hi = xs[min(len(xs) - 1, int(len(xs) * 0.9))]        # (its 90th percentile: the loop's bad moments now)
        v = _round(hi * (1.2 if op in (">=", ">") else 0.8))
        v = float(f"{v:.2g}")
        out.append(("add-outer-loop", [a, f"hold={'>=' if op in ('>=', '>') else '<='} {v:g}"]))
    return out


def _abouts(op: str, args: list[str], ctx: Context, d: dict) -> set[str]:
    """Every part a candidate is about: the one ``_about`` names, and what else it touches (a feedforward and a
    second sensor are about the disturbance they measure, a sensor's lag and an outer loop about the stock)."""
    out = {_about(op, args, ctx, d)}
    pos, kv = _kv(args)
    if op == "add-feedforward":
        out.add(kv.get("from") or "")
    if op == "add-sensor" and pos:
        out.add(pos[0])
    if op in ("sensor-lag", "add-filter", "add-outer-loop", "add-cascade"):
        out.add(ctx.stock)
    if op == "add-outer-loop" and pos:
        out.add(pos[0])
    out.discard(None)
    out.discard("")
    return out


def _about(op: str, args: list[str], ctx: Context, d: dict) -> str | None:
    """The part a candidate is about (a click on a block narrows to its moves)."""
    if op in ("tune",):
        return args[0].split(".", 1)[0]
    if op in ("add-integral", "add-limit", "add-delay", "remove", "add-anti-windup"):
        return args[0] if args else None
    if op in ("tune-simc", "use-onoff"):
        try:
            return _controller(d, ctx)
        except MoveError:
            return None
    if op == "sensor-lag":
        return "sensor"
    if op in REALITY:
        return args[0].split("=", 1)[0]
    if op in ("add-filter", "add-sensor"):
        return "sensor"
    if op in ("add-feedforward", "add-cascade"):
        return ctx.valve
    if op == "add-outer-loop":
        return args[0] if args else None
    return None


def _round(x: float) -> float | int:
    if x == 0:
        return 0
    r = round(x, max(0, 3 - int(math.floor(math.log10(abs(x))))))
    return int(r) if r == int(r) else r
