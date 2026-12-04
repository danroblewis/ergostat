"""A loop design's loop as the textbook draws it (docs/proposals/designing-loops-step-by-step.md, the status of round
2): the row ``modelquery/control.loop_row`` answers, redrawn from the design's own wiring while a query is bound to a
design (``page.bound``).

- **The integral as its own block**: P and the integral side by side, the error picked off to both and their outputs
  added by a summer (a circle with its signs), never "desk, then desk-i" in one box. Its mark is marks.py's.
- **A summer is a circle with its signs**: an ``expr`` Σ of the design (the integral's, the feedforward's) is drawn
  as one, not as a box saying f(·).
- **The feedforward**: its gain block above the summer before the valve, fed from the measured disturbance.
- **The sensor**: a filter's 1/(τs + 1) in the sensor's box; a second sensor mixed by a summer (or mean, max, min) on
  the return path, the second measurement coming in from below.
- **A cascade nested**: the inner loop (its own summer, controller, valve and return) drawn inside a dashed frame in
  the outer row, where the outer controller's output becomes the inner setpoint; the inner goal's own row is not drawn
  apart.
- **The process is the stock the loop keeps** (``test.watch``), 1/s, when the goal holds a measurement of it.

Nothing here changes how a goal's page draws a model's loop: only a loop design's rows are redrawn."""

from __future__ import annotations

import re

from .file import goal_of, refs

MACHINE = ("person", "ai", "program", "external", "emit")
_SMOOTH = re.compile(r"^\s*SMOOTH3?\(\s*((?:stock|auxiliary|flow)\.[a-z0-9-]+)\s*,\s*([\d.]+)\s*\)\s*$")
_P = r"(?:stock|auxiliary|flow)\.[a-z0-9-]+"
_W = r"(?:([\d.]+|[a-z][a-z0-9-]*)\s*\*\s*)?"          # a weight: a number, or a parameter's name
_SUM = re.compile(rf"^\s*({_P})\s*([+-])\s*{_W}({_P})\s*$")
_MEAN = re.compile(rf"^\s*\(\s*({_P})\s*\+\s*{_W}({_P})\s*\)\s*/\s*2\s*$")
_MAXMIN = re.compile(rf"^\s*(MAX|MIN)\(\s*({_P})\s*,\s*{_W}({_P})\s*\)\s*$")


def _weight(d: dict, w: str | None) -> float:
    """A mix's weight as written: a number, a parameter's value, or none (1)."""
    if not w:
        return 1.0
    try:
        return float(w)
    except ValueError:
        p = (d.get("parameters") or {}).get(w)
        v = p.get("value") if isinstance(p, dict) else p
        try:
            return float(v)
        except (TypeError, ValueError):
            return 1.0


def _name(ref: str) -> str:
    return ref.split(".", 1)[1]


def _next(blocks: dict, cur: str, d: dict | None = None) -> str | None:
    """What ``cur`` commands: its ``out:`` (a block, or a goal: a cascade), else the block that reads it (an integral
    that steps a setting: the block that reads the setting's stock)."""
    outs = refs((blocks.get(cur) or {}).get("out"))
    for r in outs:
        if r.startswith("block.") or r.startswith("goal."):
            return r
    reads = {f"block.{cur}"}
    for r in outs:
        if r.startswith("flow.") and d is not None:
            st = ((d.get("flows") or {}).get(r[5:]) or {}).get("to")
            if st:
                reads.add(f"stock.{st}")
    for n, b in blocks.items():
        if n != cur and isinstance(b, dict) and reads & set(refs(b.get("in"))):
            return f"block.{n}"
    return None


def sensor_of(d: dict, goal: str) -> dict:
    """What the goal measures, unpicked: (the stock read, a filter's τ in hours, a mix: its fn, the second part, its
    weight and sign), from the auxiliaries add-filter and add-sensor write."""
    g = (d.get("goals") or {}).get(goal) or {}
    aux = d.get("auxiliaries") or {}
    out: dict = {"filter": None, "mix": None, "mixes": []}
    ref = f"stock.{g['stock']}" if g.get("stock") else f"auxiliary.{g.get('auxiliary')}"
    for _ in range(8):                                     # (mixes nested: a second sensor mixed onto the first)
        if not ref.startswith("auxiliary."):
            break
        name = _name(ref)
        eq = str((aux.get(name) or {}).get("equation") or "")
        if (m := _SMOOTH.match(eq)) and out["filter"] is None:
            out["filter"] = {"name": name, "tau": float(m.group(2))}
            ref = m.group(1)
        elif m := _SUM.match(eq):
            out["mixes"].append({"name": name, "fn": "sum", "with": _name(m.group(4)), "sign": m.group(2),
                                 "weight": _weight(d, m.group(3))})
            ref = m.group(1)
        elif m := _MEAN.match(eq):
            out["mixes"].append({"name": name, "fn": "mean", "with": _name(m.group(3)), "sign": "+",
                                 "weight": _weight(d, m.group(2))})
            ref = m.group(1)
        elif m := _MAXMIN.match(eq):
            out["mixes"].append({"name": name, "fn": m.group(1).lower(), "with": _name(m.group(4)), "sign": "+",
                                 "weight": _weight(d, m.group(3))})
            ref = m.group(2)
        else:
            break
    out["read"] = ref
    out["mix"] = out["mixes"][0] if out["mixes"] else None     # (the outermost: what the controller reads)
    return out


def _filter_mark(tau_h: float) -> dict:
    from ..durations import human
    from ..marks import frac, mi, mk, mn, mo, row
    return mk("filter", frac(mn(1), row(mi("τ"), mi("s"), mo("+"), mn(1))), "declared",
              f"a first-order filter on the measurement: τ = {human(tau_h * 3600)} (SMOOTH)", linear=True)


def _ff_mark(k: float, dist: str) -> dict:
    from ..marks import mk, sub
    return mk("feedforward", sub("K", "ff"), "declared", f"feedforward: {k:g} × the measured {dist}", linear=True)


def design_rows(a, g, rows: list[dict], d: dict) -> list[dict]:
    """The rows of a loop design, redrawn (the module's docstring): a cascade's inner goal nested in the row of the goal
    whose chain sets it, never drawn apart."""
    blocks = d.get("blocks") or {}
    set_by: dict[str, str] = {}
    for n, b in blocks.items():
        for r in refs((b or {}).get("out") if isinstance(b, dict) else None):
            if r.startswith("goal."):
                set_by[r[5:]] = n
    by_goal = {r["goal"]: r for r in rows}
    main = goal_of(d)
    out = []
    for r in rows:
        if r["goal"] in set_by and r["goal"] != main:
            continue                                       # (nested in its outer row)
        try:
            out.append(_row(a, g, r, d, by_goal, set_by))
        except Exception:                                  # noqa: BLE001 (never the drawing's undoing: drawn as the model's)
            out.append(r)
    return out


def _row(a, g, r: dict, d: dict, by_goal: dict, set_by: dict) -> dict:
    from ..marks import ONE_OVER_S, mk
    from ..modelquery.control import _block, marks_of
    spec, snap = a.spec, a.snap
    blocks = d.get("blocks") or {}
    goal = r["goal"]
    r = dict(r)
    r["design"] = True
    ctl = (r.get("controller") or {}).get("block")
    if not ctl:
        return r
    marks = marks_of(spec, snap)
    t = d.get("test") or {}
    watch = t.get("watch") if goal == goal_of(d) else None
    stock = watch or (spec.goals[goal].of.name if spec.goals[goal].of.kind == "stock" else None)

    # the controller's chain, walked from the design's wiring: summers as circles, the integral apart, the valve last
    integ = next((n for n, b in blocks.items() if isinstance(b, dict) and b.get("type") == "integral"
                  and b.get("goal") == goal and n != ctl), None)
    setting = None
    if integ:
        st = next((_name(x) for x in refs(blocks[integ].get("out")) if x.startswith("flow.")), None)
        setting = st and ((d.get("flows") or {}).get(st) or {}).get("to")
    chain: list[dict] = []
    cur, valve_block, inner = ctl, None, None
    for _ in range(16):
        nx = _next(blocks, cur)
        if nx is None:
            break
        if nx.startswith("goal."):
            inner = nx[5:]
            break
        n = nx[6:]
        b = blocks.get(n) or {}
        ins = refs(b.get("in"))
        if b.get("type") in MACHINE:
            item = _block(spec, g, snap, n, "actuator")
            item["role"] = "valve"
            chain.append(item)
            valve_block = n
            break
        if b.get("type") == "expr" and setting and f"stock.{setting}" in ins:
            chain.append({"kind": "sum", "block": n, "signs": ["+", "+"], "below": "integral"})
        elif b.get("type") == "expr" and any(x.startswith("flow.") for x in ins):
            dist = next(_name(x) for x in ins if x.startswith("flow."))
            k = re.search(r"([\d.]+)\s*\*\s*d", str(b.get("expr") or ""))
            minus = re.search(r"-\s*[\d.]+\s*\*\s*d", str(b.get("expr") or ""))
            kk = float(k.group(1)) if k else 1.0
            chain.append({"kind": "sum", "block": n, "signs": ["+", "−" if minus else "+"], "above": "ff",
                          "ff": {"block": n, "from": dist, "mark": _ff_mark(kk, dist)}})
        else:
            chain.append(_block(spec, g, snap, n, "actuator"))
        cur = n
    if integ and any(c.get("below") == "integral" for c in chain):
        r["integral"] = {"block": integ, "mark": marks.get(integ), "rung": "rule",
                         "said": (blocks[integ].get("description") or "")}
        c = dict(r["controller"])
        c["also"] = [x for x in (c.get("also") or []) if x.get("block") != integ]
        r["controller"] = c
    if inner:
        r["inner"] = _inner(a, g, inner, d, by_goal, stock)
        chain.append({"kind": "inner", "block": f"goal.{inner}", **r["inner"]})
        valve_block = r["inner"].get("valve")
    r["chain"] = chain
    if inner and r["inner"].get("process"):
        ip = r["inner"]["process"]["name"]
        link = next((f for f in spec.flows.values() if stock and f.source == ip and f.target == stock
                     and f.equation is not None), None)
        if link is None:
            # (an outer loop over a loop that keeps the stock: the process, its valve and d are inside the inner frame;
            # what the outer goal holds is worked out from it, drawn as its own function after the frame)
            _outer_process(spec, r, goal)
            return r
        # (a cascade on the process: the inner loop keeps the supply line; what it passes on reaches the outer stock
        # through the line's own flow, drawn after the frame as its gain, then the stock's summer with d, then 1/s)
        from ..marks import frac, mi, mn
        tp = next(iter(link.equation.parameters), None)
        chain.append({"kind": "block", "block": link.name, "rung": "",
                      "mark": mk("gain", frac(mn(1), mi("T")), "declared",
                                 f"{link.name} = {link.equation.text}: the supply line empties over T"
                                 + (f" ({tp})" if tp else ""), linear=True),
                      "fn": "1/T", "says": link.equation.text})
        r["chain"] = chain
        r["valve"] = {"flow": link.name, "block": None, "drawn": False, "value": None, "per": "hour", "sign": 1,
                      "class": "computed"}
        r["v"] = {"value": None, "per": "hour", "sign": 1, "class": "computed"}
        from .test import inputs_of
        ds = [n for n in inputs_of(spec) if stock in (spec.flows[n].source, spec.flows[n].target)]
        if ds:
            r["d"] = {"names": ds, "value": None, "per": "hour",
                      "signs": [1 if spec.flows[n].target == stock else -1 for n in ds], "class": "computed"}
        unit = spec.stocks[stock].unit or ""
        r["process"] = {"fn": "1/s", "identified": False, "integrator": True, "part": f"stock.{stock}", "name": stock,
                        "says": f"stock{', ' + unit if unit not in ('', '1') else ''}",
                        "mark": mk("stock", ONE_OVER_S, "structural", "a stock: an integrator of its flows", linear=True)}
        r["sensor"] = {**(r.get("sensor") or {}), "part": "sensor"}
        return r

    # the valve, the process (the stock kept), the disturbance
    line = _supply_line(spec, stock, valve_block) if not inner else None
    if line is not None:                                   # (the valve fills a supply line: drawn after it, then its flow)
        name, link = line
        lag, gain = _line_marks(spec, name, link)
        chain.append({"kind": "block", "block": name, "rung": "stock, lag T", "mark": lag, "fn": "1/(s + 1/T)"})
        chain.append({"kind": "block", "block": link.name, "rung": "", "mark": gain, "fn": "1/T"})
        r["chain"] = chain
        r.pop("valve", None)
        r["valve"] = {"flow": link.name, "block": None, "drawn": False, "value": None, "per": "hour", "sign": 1,
                      "class": "computed"}
        r["v"] = {"value": None, "per": "hour", "sign": 1, "class": "computed"}
    if stock and stock in spec.stocks:
        vflow = None if line is not None else next((f.name for f in spec.flows_of(stock) if (
            m := spec.actuator_of(f.name)) is not None and m.name == valve_block), None)
        if vflow:
            sign = 1 if spec.flows[vflow].target == stock else -1
            r["valve"] = {"flow": vflow, "block": valve_block, "drawn": False, "value": None, "per": "hour",
                          "sign": sign, "class": "computed"}
            r["v"] = {"value": None, "per": "hour", "sign": sign, "class": "computed"}
        unit = (spec.stocks[stock].unit or "") if stock in spec.stocks else ""
        if stock != spec.goals[goal].of.name:
            r["process"] = {"fn": "1/s", "identified": False, "integrator": True, "part": f"stock.{stock}",
                            "name": stock, "says": f"stock{', ' + unit if unit not in ('', '1') else ''}",
                            "mark": mk("stock", ONE_OVER_S, "structural", "a stock: an integrator of its flows", linear=True)}
            r["y"] = {**(r.get("y") or {}), "part": f"stock.{stock}", "unit": unit}
        from .test import inputs_of
        ds = [n for n in inputs_of(spec) if stock in (spec.flows[n].source, spec.flows[n].target)]
        if ds:
            r["d"] = {"names": ds, "value": None, "per": "hour",
                      "signs": [1 if spec.flows[n].target == stock else -1 for n in ds], "class": "computed"}

    # the sensor: a filter in its box, a second sensor mixed on the return path
    sn = sensor_of(d, goal)
    if sn["filter"] or sn["mix"]:
        s = dict(r.get("sensor") or {"name": stock or goal, "rung": "person", "every": "read by hand"})
        s["part"] = "sensor"
        s["name"] = _name(sn["read"])
        if sn["filter"]:
            s["mark"] = _filter_mark(sn["filter"]["tau"])
            s["filter"] = sn["filter"]
            from ..durations import human
            s["every"] = f"filtered, τ {human(sn['filter']['tau'] * 3600)}"
        if sn["mix"]:
            s["mix"], s["mixes"] = sn["mix"], sn["mixes"]
        r["sensor"] = s
    elif r.get("sensor"):
        r["sensor"] = {**r["sensor"], "part": "sensor"}
    return r


def _line_marks(spec, line: str, link) -> tuple[dict, dict]:
    """A supply line drawn as the textbook does: the line itself, a stock that empties over T, 1/(s + 1/T); its
    outflow into the stock kept, its gain 1/T."""
    from ..marks import frac, mi, mk, mn, mo, row
    tp = next(iter(link.equation.parameters), None)
    lag = mk("stock", frac(mn(1), row(mi("s"), mo("+"), frac(mn(1), mi("T")))), "declared",
             f"a stock that empties over T: {link.name} = {link.equation.text}", linear=True)
    gain = mk("gain", frac(mn(1), mi("T")), "declared",
              f"{link.name} = {link.equation.text}: the supply line empties over T" + (f" ({tp})" if tp else ""), linear=True)
    return lag, gain


def _supply_line(spec, stock: str | None, valve_block: str | None):
    """(the line, its flow into ``stock``) when the valve fills a stock that reaches ``stock`` through a flow worked
    out from it (``received: stock.on-order / lead-time``); else None."""
    if not stock or stock not in spec.stocks:
        return None
    for f in spec.flows.values():
        if f.target == stock and f.source in spec.stocks and f.equation is not None \
                and [str(x) for x in f.equation.refs] == [f"stock.{f.source}"]:
            if any(g.target == f.source and (m := spec.actuator_of(g.name)) is not None and m.name == valve_block
                   for g in spec.flows.values()):
                return f.source, f
    return None


def _outer_process(spec, r: dict, goal: str) -> None:
    """The outer row's process when the inner loop holds the stock: the outer goal's auxiliary as a function of it (a
    wait by Little's law), or the stock itself (an outer loop on the same stock: 1)."""
    from ..marks import F, mk
    of = spec.goals[goal].of
    for k in ("valve", "v", "d"):
        r.pop(k, None)
    if of.kind == "auxiliary" and of.name in spec.auxiliaries:
        a = spec.auxiliaries[of.name]
        eq = a.equation.text if a.equation else ""
        r["process"] = {"fn": "f(·)", "identified": True, "part": f"auxiliary.{of.name}", "name": of.name,
                        "says": f"auxiliary{', ' + a.unit if a.unit not in ('', '1', None) else ''}",
                        "mark": mk("auxiliary", F, "declared", f"{of.name} = {eq}")}
        r["y"] = {**(r.get("y") or {}), "part": f"auxiliary.{of.name}", "unit": a.unit or ""}
    else:
        r["process"] = {"fn": "1", "identified": True, "part": str(of), "name": of.name,
                        "says": "the inner loop's stock, as it is"}


def _inner(a, g, goal: str, d: dict, by_goal: dict, outer_stock: str | None, depth: int = 0) -> dict:
    """A cascade's inner loop, summed up for its frame: its goal, its controller's mark, the blocks between it and its
    valve, its valve, and its process when it keeps another stock than the outer loop's."""
    from ..modelquery.control import _block, loop_row, marks_of
    spec = a.spec
    r = by_goal.get(goal) or loop_row(a, g, goal)
    blocks = d.get("blocks") or {}
    ctl = (r.get("controller") or {}).get("block")
    marks = marks_of(spec, a.snap)
    out: dict = {"goal": goal, "keeps": r.get("keeps"), "controller": dict(r.get("controller") or {}), "between": [],
                 "valve": None}
    # (its integral as its own block under its controller, as the outer row draws one; its Σ a circle)
    integ = next((n for n, b in blocks.items() if isinstance(b, dict) and b.get("type") == "integral"
                  and b.get("goal") == goal and n != ctl), None)
    setting = None
    if integ:
        st = next((_name(x) for x in refs(blocks[integ].get("out")) if x.startswith("flow.")), None)
        setting = st and ((d.get("flows") or {}).get(st) or {}).get("to")
    cur = ctl
    for _ in range(16):
        nx = _next(blocks, cur, d) if cur else None
        if nx is not None and nx.startswith("goal.") and depth < 3 and nx[5:] in spec.goals:
            # (a cascade inside this loop: its frame nested in this one, its valve this loop's)
            sub = _inner(a, g, nx[5:], d, by_goal, outer_stock, depth + 1)
            out["between"].append({"kind": "inner", "block": nx, **sub})
            out["valve"], out["through"] = sub.get("valve"), True
            for k in ("valve_rung", "valve_fn", "valve_mark", "valve_word"):
                out[k] = sub.get(k)
            break
        if nx is None or not nx.startswith("block."):
            break
        n = nx[6:]
        b = blocks.get(n) or {}
        ins = refs(b.get("in"))
        if b.get("type") in MACHINE:
            out["valve"] = n
            got = _block(spec, g, a.snap, n, "actuator")
            out["valve_rung"], out["valve_fn"] = got["rung"], got["fn"]
            out["valve_mark"], out["valve_word"] = got.get("mark"), got.get("word")
            break
        if b.get("type") == "expr" and setting and f"stock.{setting}" in ins:
            out["between"].append({"kind": "sum", "block": n, "signs": ["+", "+"], "below": "integral"})
        elif b.get("type") == "expr" and any(x.startswith("flow.") for x in ins):
            out["between"].append({"kind": "sum", "block": n, "signs": ["+", "+"], "ff": next(
                _name(x) for x in ins if x.startswith("flow."))})
        elif not (b.get("type") == "expr" and str(b.get("expr") or "").strip() in ("i", "p")):   # (a pass-through)
            out["between"].append(_block(spec, g, a.snap, n, "actuator"))
        cur = n
    if integ and any(x.get("below") == "integral" for x in out["between"]):
        out["integral"] = {"block": integ, "mark": marks.get(integ), "rung": "rule"}
        out["controller"]["also"] = [x for x in (out["controller"].get("also") or []) if x.get("block") != integ]
    drawn = {x.get("block") for x in out["between"]}      # (a summer that reads the error's sign: drawn, not said again)
    if out["controller"].get("also"):
        out["controller"]["also"] = [x for x in out["controller"]["also"] if x.get("block") not in drawn]
    of = spec.goals[goal].of
    out["measures"] = of.name
    kept = of.name if of.kind == "stock" else None
    if kept is None and of.kind == "auxiliary":            # (a measurement of the stock: a filter's, a mix's)
        at = [of.name]
        for _ in range(4):                                 # (through a filter of a mix: driven by what it smooths)
            ds = [r for x in at for r in (spec.auxiliaries[x].driven_by if x in spec.auxiliaries else [])]
            kept = next((r.name for r in ds if r.kind == "stock"), None)
            at = [r.name for r in ds if r.kind == "auxiliary"]
            if kept or not at:
                break
        if kept is None and goal == goal_of(d):
            kept = (d.get("test") or {}).get("watch")
    if kept and kept in spec.stocks:
        from .test import inputs_of
        ds = [n for n in inputs_of(spec) if kept in (spec.flows[n].source, spec.flows[n].target)]
        vflow = next((f.name for f in spec.flows_of(kept) if (m := spec.actuator_of(f.name)) is not None
                      and m.name == out["valve"]), None)
        unit = spec.stocks[kept].unit or ""
        from ..marks import ONE_OVER_S, mk
        drain = next((f for f in spec.flows.values() if f.source == kept and f.equation is not None
                      and [str(x) for x in f.equation.refs] == [f"stock.{kept}"]), None)
        if drain is not None:                              # (a supply line: it empties over T, a first-order lag)
            from ..marks import frac as _fr, mi as _mi, mn as _mn, mo as _mo, row as _rw
            pmark = mk("stock", _fr(_mn(1), _rw(_mi("s"), _mo("+"), _fr(_mn(1), _mi("T")))), "declared",
                       f"a stock that empties over T: {drain.name} = {drain.equation.text}", linear=True)
            psays = "stock, lag T"
        else:
            pmark = mk("stock", ONE_OVER_S, "structural", "a stock: an integrator of its flows", linear=True)
            psays = f"stock{', ' + unit if unit not in ('', '1') else ''}"
        out["process"] = {"name": kept, "says": psays, "mark": pmark,
                          "v_sign": (1 if vflow and spec.flows[vflow].target == kept else -1), "flow": vflow,
                          "d": ds, "d_signs": [1 if spec.flows[n].target == kept else -1 for n in ds]}
    t = spec.measured(of.kind).get(of.name)
    out["sensor"] = {"name": of.name, "fn": "read" if t is not None and t.sensors else "measure"}
    sn = sensor_of(d, goal)                                # (its own second sensors, mixed inside its frame)
    if sn["mixes"]:
        out["sensor"].update(name=_name(sn["read"]), mixes=sn["mixes"], fn="read")
    return out
