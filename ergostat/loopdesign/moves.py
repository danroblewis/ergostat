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
- ``add-integral BLOCK [ti=D]``: a setting stock, its two-way flow, an ``integral`` on the same goal (no leak, its
  limits [0, M]: no wind-up), and an ``expr`` Σ adding it to BLOCK's output;
- ``add-limit BLOCK max=N [rate=R] [name=N]``, ``add-delay BLOCK delay=D [name=N]``: a block after BLOCK;
- ``use-onoff [until=V] [capacity=C]``: the controller replaced by a relay with hysteresis, times a capacity;
- ``remove BLOCK``: the block out, what it read joined to what it commanded;
- reality: ``dead-time PART=D``, ``most PART=N``, ``ramp PART=R``, ``sensor-lag PART=D``, ``noise FLOW=S``;
- ``edit`` (the whole design, from the file or given YAML)."""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import yaml

from ..durations import human
from .file import DesignError, compile_design, goal_of, refs, seconds

TUNABLE = ("gain", "max", "min", "until", "delay", "limits", "alpha", "rate", "expr", "leak", "deadband")
REALITY = {"dead-time": "dead-time", "most": "most", "ramp": "ramp", "sensor-lag": "sensor-lag", "noise": "noise"}
DESIGN_OPS = ("tune", "tune-simc", "add-integral", "add-limit", "add-delay", "use-onoff", "remove")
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


@dataclass
class Context:
    spec: object
    goal: str
    every: float                  # seconds
    valve: str | None
    valve_flow: str | None


def context(d: dict) -> Context:
    from .test import plan_of, valve_of
    spec, errors, _ = compile_design(d)
    if spec is None:
        raise MoveError("the design does not compile: " + "; ".join(errors[:3]))
    plan = plan_of(d, spec)
    valve, vflow = valve_of(spec, plan.goal)
    return Context(spec, plan.goal, plan.every, valve, vflow)


def parse(words: list[str] | str) -> tuple[str, list[str]]:
    """A move as typed: ``tune desk.gain=8`` → ("tune", ["desk.gain=8"])."""
    if isinstance(words, str):
        words = words.split()
    words = [str(w) for w in words if str(w).strip()]
    if not words:
        raise MoveError(f"no move: one of {', '.join(OPS)}")
    op = words[0]
    if op not in OPS:
        raise MoveError(f"no move {op!r}: the moves are {', '.join(OPS)}")
    return op, words[1:]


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
    taken = set(d.get("blocks") or {}) | set(d.get("stocks") or {}) | set(d.get("flows") or {}) | set(d.get("goals") or {})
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
    g = ctx.spec.goals[ctx.goal]
    return -1 if f.source == g.of.name else 1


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
    unit = (out.get("stocks") or {}).get(ctx.spec.goals[ctx.goal].of.name, {}).get("unit") or "items"
    out.setdefault("stocks", {})[stock] = {"unit": unit, "initial": 0,
                                           "description": f"the steady part of what {name} asks for (an hour), set by {integ}"}
    out.setdefault("flows", {})[flow] = {"to": stock, "two-way": True, "description": f"each step {integ} makes"}
    out["blocks"][integ] = {"type": "integral", "goal": ctx.goal, "gain": gain, "limits": [0, most], "deadband": 0,
                            "out": f"flow.{flow}",
                            "description": f"integral action: each reading, adds its gain × the error (no leak; within "
                                           f"[0, {most:g}], so it never winds up; no deadband, so it brings the stock "
                                           f"back to the setpoint itself)"}
    _insert_after(out, name, total, {"type": "expr", "in": {"p": f"block.{name}", "i": f"stock.{stock}"}, "expr": "p + i",
                                     "description": f"Σ: {name}'s correction plus the steady part"})
    said = (f"added integral action to {name} ({integ}): integral time {human(ti * 3600)} ({abs(gain):g} a reading), "
            f"within [0, {most:g}]")
    notes = [f"P leaves an offset under a steady load (y = r + d/Kp); integral action removes it. Its deadband is 0: "
             f"with the goal's tolerance as its deadband (the default) it would stop inside the band, but past the "
             f"setpoint, and a goal once off stays off until back to its setpoint",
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
        raise MoveError(f"{name} reads nothing in the chain (it is where the loop starts): use-onoff replaces a controller")
    _bypass(out, name)
    return Made("remove", args, "design", f"removed {name}", out, part=name)


def _bypass(out: dict, name: str, skip: str | None = None) -> None:
    """``name`` out of the chain: what it read takes over what it commanded, and its readers read that instead."""
    blocks = out["blocks"]
    b = blocks.pop(name)
    src = next((r for r in refs(b.get("in")) if r != skip), None)
    if src and src.startswith("block.") and b.get("out") is not None and src[6:] in blocks:
        blocks[src[6:]]["out"] = b["out"]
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
    elif op == "noise" and str(v).strip().endswith("%"):
        val = _num(str(v).strip()[:-1], op) / 100
        words = f"{val:.0%}"
    else:
        val = _num(v, op)
        words = f"{val:g}"
    if op in ("dead-time", "most", "ramp") and part not in (out.get("blocks") or {}):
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
            "noise": f"reality: {part} is noisy, ±{val if isinstance(val, str) else format(val, '.0%')}"}[op]
    return Made(op, args, "reality", said, out, part=part)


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
        if t in ("limit", "delay", "integral"):
            out.append(("remove", [n]))
    if any(isinstance(b, dict) and b.get("type") == "proportional" and b.get("goal") == ctx.goal for b in blocks.values()):
        out.append(("use-onoff", []))
    if ctx.valve:
        if not re_.get("dead-time"):
            out.append(("dead-time", [f"{ctx.valve}=15m"]))
        if re_.get("most") is None:
            out.append(("most", [f"{ctx.valve}=9"]))
    stock = ctx.spec.goals[ctx.goal].of.name
    if not ((d.get("reality") or {}).get(stock) or {}).get("sensor-lag"):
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
        uniq = [(op, a) for op, a in uniq if _about(op, a, ctx, d) == part]
    return uniq


def _about(op: str, args: list[str], ctx: Context, d: dict) -> str | None:
    """The part a candidate is about (a click on a block narrows to its moves)."""
    if op in ("tune",):
        return args[0].split(".", 1)[0]
    if op in ("add-integral", "add-limit", "add-delay", "remove"):
        return args[0] if args else None
    if op in ("tune-simc", "use-onoff"):
        try:
            return _controller(d, ctx)
        except MoveError:
            return None
    if op in REALITY:
        return args[0].split("=", 1)[0]
    return None


def _round(x: float) -> float | int:
    if x == 0:
        return 0
    r = round(x, max(0, 3 - int(math.floor(math.log10(abs(x))))))
    return int(r) if r == int(r) else r
