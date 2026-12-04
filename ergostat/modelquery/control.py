"""Each goal's loop as one textbook row (the Blocks diagram's ``layout: row``, the component sheet K-Blocks; v2's
Proposal 1): r → Σ → controller → actuators → valve → Σ ← d → process → y, the sensor on the one return path below.
The parts come from the model (``Spec.loop``: its controllers, the blocks along it, the flow that moves what it holds,
its disturbances and sensors); the readings from the moment's snapshot (each loop's value, error and word, each
flow's rate, each block's running); where it is stopped or under way from its steps (stuck.py), never a scan of the
record. Each value says its class: ``literal`` (from the model) or ``computed`` (ergostat's own number).

A goal nothing acts for has no controller (``controller: None``: drawn dashed, "nothing acts for it"); a process
nobody identified is ``P``, ``identified: False`` (drawn "P, not identified", never a made-up transfer function:
docs/MODELLING-WELL.md section 2)."""

from __future__ import annotations

LITERAL, COMPUTED = "literal", "computed"
LAWS = {"judge": "test", "onoff": "on/off", "proportional": "Kₚ", "expr": "f(·)", "select": "select"}


def verb(name: str) -> str:
    """A block's function, the short word drawn inside it, when it writes no ``function:``, from its name: drafter draft, model-reviewer review,
    improver improve, modeller model; a flow's from its name: events-taken take, task-starts start. A name it cannot
    make a verb of is its last word whole, never cut (classifier, hiring)."""
    w = (name or "").split("-")[-1].lower()
    base = w
    for suf in ("er", "or"):
        if w.endswith(suf) and len(w) > len(suf) + 2:
            base = w[: -len(suf)]
            break
    else:
        if w.endswith("en") and len(w) > 4:               # taken, written: take, write
            base = w[:-1] if not w[-3] == w[-4] else w[:-3] + "e"
        elif w.endswith("ed") and len(w) > 4:
            base = w[:-2]
        elif w.endswith("s") and not w.endswith("ss") and len(w) > 4:
            return w[:-1]
        else:
            return w
    if base[-1:] == "i" or not any(c in "aeiouy" for c in base):
        return w                                          # classifi, rul: no verb made, the word kept whole
    if len(base) > 2 and base[-1] == base[-2] and base[-1] not in "s":
        return base[:-1]                                  # modell, writt: model, writ
    if base[-1:] in ("v", "c", "z", "g") or (base.endswith("s") and base[-2:-1] in "aeiou") or \
            base[-2:] in ("at", "ut", "ul", "ur", "ot", "al") or base == "writ":
        return base + "e"                                 # improv, rais, chang, integrat, rul: improve ... rule
    return base


_MARKS: list = [None, None, {}]          # (spec, the snapshot's moment and laws, block -> its mark)


def marks_of(spec, snap: dict) -> dict[str, dict]:
    """Each block's mark (marks.py), as the whole Blocks view draws it: the same function on the same reading of the
    model and the same identified laws (``snap["laws"]``), so the row and the system agree."""
    key = (snap.get("at"), repr(sorted((snap.get("laws") or {}).items(), key=lambda x: x[0])))
    if _MARKS[0] is spec and _MARKS[1] == key:
        return _MARKS[2]
    from ..blockdiagram import _Diagram
    from ..marks import mark
    d = _Diagram(spec, snap)
    out = {}
    for n in spec.blocks:
        try:
            out[n] = mark(d, n)
        except Exception as e:                         # (said, never the row's undoing)
            out[n] = {"key": "error", "math": None, "sketch": None, "source": "structural", "said": f"{type(e).__name__}: {e}",
                      "linear": False, "text": ""}
    _MARKS[:] = [spec, key, out]
    return out


def _block(spec, g, snap: dict, name: str, role: str) -> dict:
    b = spec.blocks.get(name)
    node = g.nodes.get(f"block.{name}")
    props = node.props if node is not None else {}
    from ..spec.ir import block_rung
    rung = props.get("rung") if node is not None else (block_rung(spec, name) if b is not None else "program")
    ag = (snap.get("agents") or {}).get(name) or {}
    said = getattr(b, "function", None)
    fn = said or LAWS.get(getattr(b, "type", ""), "") or verb(name)
    mark = marks_of(spec, snap).get(name) if b is not None else None
    return {"block": name, "rung": rung, "model": props.get("model"), "type": getattr(b, "type", None), "fn": fn,
            "fn_class": LITERAL if said else COMPUTED, "mark": mark, "word": said,
            "role": role, "running": bool(ag.get("running_since")), "implied": bool(getattr(b, "implied", False)),
            "pool": getattr(b, "pool", 1) or 1}


def _mover(spec, flow: str) -> str | None:
    """The block whose output is this flow, if one is."""
    for b in spec.blocks.values():
        if any(t.kind == "flow" and t.name == flow for t in b.targets()):
            return b.name
    return None


def _rate(snap: dict, flow: str) -> tuple[float | None, str]:
    f = (snap.get("flows") or {}).get(flow) or {}
    return f.get("rate"), f.get("per") or "hour"


def _sign(spec, flow: str, stock: str) -> int:
    f = spec.flows.get(flow)
    return 1 if f is not None and f.target == stock else -1


def _sensor(spec, what) -> dict | None:
    t = spec.measured(what.kind).get(what.name)
    xs = [x for x in (t.sensors.values() if t else []) if x.measured or x.manual]
    if not xs:
        return None
    x = xs[0]
    from ..durations import human
    every = f"every {human(x.every)}" if x.every else "on a cron schedule" if x.cron else ""
    if x.manual:
        fn, rung, how = "read", "person", "read by hand"
    elif x.items:                        # what it measures of the items: an age (oldest), a mean... or a count
        m = str(x.items.get("measure") or "count")
        fn = {"oldest": "age", "count": "count"}.get(m, m)
        rung, how = "projection", every
    elif x.builtin:
        fn, rung, how = "measure", "built-in measure", every
    elif x.changes:
        fn, rung, how = "rate", "computed", every
    else:
        fn, rung, how = "read", "program", every
    return {"part": f"sensor.{what.name}.{x.name}", "name": x.description if 0 < len(x.description or "") <= 40
            else (what.name if x.name == "main" else x.name), "fn": fn, "rung": rung, "every": how}


# what stopped, in the word the diagram says it with (the owner, 2026-11-30: the one part where the loop stops may be
# drawn in red with its word; a quiet step in amber): the words stuck.py's steps say it in, and the word and tone
STOP_WORDS = (("failed", "failed", "off"), ("timed out", "timed out", "off"), ("never run", "never ran", "off"),
              ("never ran", "never ran", "off"), ("capped", "capped", "off"), ("cannot spend", "capped", "off"),
              ("has not run", "not run", "off"), ("produced nothing", "nothing produced", "warn"),
              ("proposed nothing", "nothing proposed", "warn"), ("sent back", "sent back", "warn"),
              ("for you", "waiting for you", "warn"), ("nothing acts", "nothing acts", "off"))


def stop_word(line: str | None) -> tuple[str, str]:
    """(the word for what stopped, its tone: off in red, warn in amber) for a step's line; "stops", off, else."""
    low = (line or "").lower()
    return next(((w, t) for k, w, t in STOP_WORDS if k in low), ("stops", "off"))


def _step(spec, chain: list[dict], got: dict | None, word: str) -> dict | None:
    """Where the loop is now, as a part of its row and a word: the first step that stops (stuck here), else the one
    under way (now); with its line (what stuck.py says of it)."""
    if not got:
        return None
    steps = got.get("steps") or []
    names = [c["block"] for c in chain]
    stop = next((s for s in steps if s.get("stuck")), None)
    s = stop or next((s for s in steps if s.get("step") == "changes" and s.get("at")), None) \
        or next((s for s in steps if s.get("step") == "block" and "is running" in (s.get("says") or "")), None)
    if s is None:
        return None
    part = None
    if s.get("step") == "block":
        part = s.get("block")
    elif s.get("step") == "changes":
        at = s.get("at")
        if at == "judge":
            part = next((c["block"] for c in chain if c.get("type") == "judge"), None)
        elif at == "reviewer":
            part = next((n for n in names if n.endswith("reviewer")), None) or \
                next((c["block"] for c in chain if c.get("type") == "judge"), None)
        elif at == "you":
            part = "valve"
    elif s.get("step") == "stock":
        part = "process"
    if part is None:
        part = names[0] if names else "process"
    stop, tone = stop_word(s.get("says")) if s.get("stuck") else (None, None)
    return {"part": part, "says": "stuck here" if s.get("stuck") else "now", "stuck": bool(s.get("stuck")),
            "line": s.get("says") or "", "word": stop, "tone": tone}


def loop_row(a, g, name: str) -> dict:
    """Goal ``name``'s loop as the row the Blocks diagram draws (``layout: row``)."""
    from ..blockdiagram import _hold, process_text
    spec, snap = a.spec, a.snap
    if getattr(a, "p", None) is not None and "laws" not in snap:   # the identified laws the whole view draws (no flapping)
        from ..numbers import external as ex
        try:
            snap = {**snap, "laws": ex.held(a.p, spec)}
        except Exception:                          # (never the row's undoing: drawn with the rung's marks)
            pass
    gl = spec.goals[name]
    lp = spec.loop(name)
    snl = (snap.get("loops") or {}).get(name) or {}
    what = gl.of
    st = (snap.get("stocks") or {}).get(what.name) or {}
    unit = st.get("unit") or getattr(spec.stocks.get(what.name), "unit", "") or ""

    # the controller: the blocks that read it (written first; an implied on/off only when nothing written reads it)
    written = [c for c in lp.controllers if not getattr(spec.blocks.get(c), "implied", False)]
    ctl_names = written or list(lp.controllers)
    controller = None
    if ctl_names:
        controller = _block(spec, g, snap, ctl_names[0], "controller")
        controller["also"] = [{"block": c, "rung": _block(spec, g, snap, c, "controller")["rung"]} for c in ctl_names[1:]]
    seen = set(ctl_names) | set(lp.controllers)
    names: list[str] = []
    for x in (t.split(".", 1)[1] for t in lp.through if t.startswith("block.")):
        if x not in seen and x in spec.blocks and x not in names:
            names.append(x)

    def upstream(a: str) -> list[str]:
        """The blocks between the controller and actuator ``a`` that command it in turn (pctl → lim → dl → server),
        ending with ``a``."""
        out = [a]
        while len(out) < 16:
            up = [c.name for c in spec.commanders_of(out[0]) if c.name not in out and c.name not in seen]
            if not up:
                break
            out.insert(0, up[0])
        return out
    beside: list[str] = []                                # actuators side by side with the last one drawn
    for a in lp.actuators:
        if a in seen or a in names or a in beside or a not in spec.blocks:
            continue
        p = [x for x in upstream(a) if x not in names and x not in beside]
        if not names or (names[-1] in upstream(a)):       # after what is drawn: in series
            names += p
        else:                                             # its own path from the controller: in parallel
            beside += p
    chain = [_block(spec, g, snap, x, "actuator") for x in names]
    if chain and beside:
        chain[-1]["beside"] = [{"block": x, "rung": _block(spec, g, snap, x, "actuator")["rung"]} for x in beside]

    # the valve: the flow that moves what it holds (a block's output, else the last flow along the loop into it); the
    # last block drawn's, when it moves one
    flows_of = {f.name for f in spec.flows_of(what.name)} if what.kind == "stock" else set()
    along = [t.split(".", 1)[1] for t in lp.through if t.startswith("flow.") and t.split(".", 1)[1] in flows_of]
    last = chain[-1]["block"] if chain else ctl_names[0] if ctl_names else None
    vflow = next((f for f in lp.valves if _mover(spec, f) == last), None) or (lp.valves or along[-1:] or [None])[0]
    valve = None
    if vflow:
        rate, per = _rate(snap, vflow)
        mover = _mover(spec, vflow)
        by = next((c for c in [*([controller] if controller else []), *chain] if c["block"] == mover), None)
        if by is not None and by is (chain[-1] if chain else controller):
            by["role"] = "valve"                          # the last actuator moves it: it is the valve
            valve = {"flow": vflow, "block": by["block"], "drawn": False}
        else:
            said = getattr(spec.flows.get(vflow), "function", None)
            valve = {"flow": vflow, "block": mover, "fn": said or verb(vflow), "fn_class": LITERAL if said else COMPUTED,
                     "drawn": True,
                     "rung": _block(spec, g, snap, mover, "valve")["rung"] if mover else "flow",
                     "running": bool(mover and ((snap.get("agents") or {}).get(mover) or {}).get("running_since"))}
        valve.update({"value": rate, "per": per, "sign": _sign(spec, vflow, what.name), "class": COMPUTED})

    ds = [f for f in lp.disturbances if f != vflow]
    rates = [_rate(snap, f) for f in ds]
    known = [r for r, _ in rates if r is not None]
    net = sum(r * _sign(spec, f, what.name) for f, (r, _) in zip(ds, rates) if r is not None) if known else None
    d = {"names": ds, "value": net, "per": rates[0][1] if rates else "hour",
         "signs": [_sign(spec, f, what.name) for f in ds], "class": COMPUTED} if ds else None
    others = [{"flow": f, "block": _mover(spec, f), "sign": _sign(spec, f, what.name)} for f in lp.others]   # another
    # loop's valves into its stock: inputs a valve controls, so never d (invariant 7)

    if gl.process:
        num, den = process_text(gl.process)
        from ..marks import mk, process_math
        how = f"identified {gl.process['identified']}" if gl.process.get("identified") else "declared"
        process = {"fn": f"{num}/({den})", "identified": True,
                   "mark": mk("process", process_math(gl.process), "identified" if gl.process.get("identified") else
                              "declared", f"the loop {name}'s process ({how})", linear=True, above=how)}
    elif what.kind == "stock" and flows_of:
        from ..marks import ONE_OVER_S, mk
        process = {"fn": "1/s", "identified": False, "integrator": True,      # a stock: an integrator
                   "mark": mk("stock", ONE_OVER_S, "structural", "a stock: an integrator of its flows", linear=True)}
    else:
        process = {"fn": "P", "identified": False}
    process.update({"part": f"{what.kind}.{what.name}", "name": what.name,
                    "says": f"{'stock' if what.kind == 'stock' else what.kind}{', ' + unit if unit not in ('', '1') else ''}"})

    running = sum(1 for c in [controller] if c and c["running"])
    u = ({"value": f"{running} of {controller['pool']}" if running else "0", "class": COMPUTED} if controller
         else {"value": "none", "class": COMPUTED})
    got = snl.get("stuck")
    if got is None and snl.get("status") == "off" and controller is not None:
        from .. import stuck
        try:
            got = stuck.of(a.p, snap, name)
        except Exception as e:                      # (never the answer's undoing)
            got = {"says": f"cannot say ({type(e).__name__})", "steps": []}
    word = snl.get("word") or "unmeasured"
    from ..loopdesign import page as ldp
    if isinstance(ldp.bound.get(), ldp.Binding):       # (a loop design: a simulation, never measured; its state is its
        word, snl = "", {**snl, "why": None}           # test's, said in its scores)
    return {
        "goal": name, "system": gl.system, "keeps": snl.get("keeps") or f"keeps {what.name} {_hold(gl)}",
        "word": word, "why": snl.get("why"), "defined": "declared", "off_since": snl.get("off_since"),
        "r": {"value": _hold(gl), "class": LITERAL},
        "e": {"value": snl.get("error"), "class": COMPUTED},
        "y": {"part": f"{what.kind}.{what.name}", "value": snl.get("value"), "unit": unit, "class": COMPUTED},
        "ym": {"value": st.get("value"), "at": st.get("at"), "class": COMPUTED},
        "d": d, "u": u, "v": {k: valve[k] for k in ("value", "per", "sign", "class")} if valve else None,
        "controller": controller, "chain": chain, "valve": valve, "process": process, "others": others,
        "sensor": _sensor(spec, what),
        "step": _step(spec, [*([controller] if controller else []), *chain], got, word),
    }


def loop_rows(a, g, goals: list[str] | None, system: str | None, top: bool = False) -> list[dict]:
    """The rows of ``goals`` (a ``goal`` step's), else of every goal of the system's view (``top``: the top level's;
    docs/proposals/hierarchical-views.md 3.1: its own and those an edge brings into it, never one a subsystem keeps to
    itself), else (``all``) of every goal."""
    spec = a.spec
    if spec is None:
        return []
    if not goals:
        from .select import shown, stuck_of
        here = "" if top else system
        stuck = stuck_of(a)          # (a goal there only because the system needs it: a row only while stuck)
        goals = [n for n in spec.goals if here is None or system in ("all", "*")
                 or shown(spec, here if spec.systems else "", n, stuck) or not spec.systems]
    rows = [loop_row(a, g, n) for n in dict.fromkeys(goals) if n in spec.goals]
    from ..loopdesign import page as ldp
    b = ldp.bound.get()
    if isinstance(b, ldp.Binding):                     # (a loop design: drawn from its own wiring, a cascade nested)
        from ..loopdesign.drawing import design_rows
        rows = design_rows(a, g, rows, b.design)
    return rows
