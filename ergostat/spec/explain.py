"""``ergostat explain``: the model, or one part of it, in sentences: what it is, what it is
connected to, and (with a project) what it is doing now. Written for a person new to the system,
and for an AI agent asked to change it."""

from __future__ import annotations

from ..durations import human
from .ir import Block, Ref, Spec, sign_text


def _signed(x, r: Ref) -> str:
    """A driven-by as written: +stock.x, -auxiliary.y, or bare when its sign is not known; one
    declared immediate (instant: true) says so."""
    now = " (at once)" if str(r) in getattr(x, "instant", ()) else ""
    return (sign_text(x.polarity.get(str(r))) or "") + str(r) + now


def _sp(g, r=None) -> str:
    v = g.hold.value if r is None else r
    tol = f" (give or take {g.tolerance:g})" if g.tolerance else ""
    return f"{g.hold.op} {v:g}{tol}"


def _when(x) -> str:
    if getattr(x, "cron", None):
        return f"on cron {x.cron}"
    if getattr(x, "every", None):
        return f"every {human(x.every)}"
    if getattr(x, "on", None):
        return trigger_words(None, x)
    return ""


def span(sec: float) -> str:
    """``600`` as ``10 minutes``: a wait as a sentence says it."""
    for size, word in ((86400, "day"), (3600, "hour"), (60, "minute"), (1, "second")):
        if sec >= size or size == 1:
            n = round(sec / size, 2)
            return f"{n:g} {word}{'' if n == 1 else 's'}"
    return ""


def seen_words(spec, r: Ref) -> str:
    """How soon a level is seen to move: as the events are recorded (counted from a materialization), at its sensor's
    reading (polled: no sooner), or as what its equation reads is."""
    from .triggers import counted
    if spec is None:
        return ""
    got = counted(spec, r)
    if got:
        kinds = ", ".join(dict.fromkeys(str(s.items.get("kind")) for s in got))
        return f"{r.name} is counted from events (materialization {kinds}), so it is seen as they are recorded"
    x = spec.measured(r.kind).get(r.name) if r.kind in ("stock", "auxiliary") else None
    sensors = list((getattr(x, "sensors", None) or {}).values())
    if sensors:
        s = sensors[0]
        when = f"on cron {s.cron}" if s.cron else f"every {span(s.every)}" if s.every else "by hand" if s.manual else ""
        return f"{r.name} is read {when}, so it is seen to move no sooner than its next reading" if when else ""
    if getattr(x, "equation", None) is not None:
        return f"{r.name} is worked out from its equation at each pass, so it moves as soon as what it reads does"
    return ""


def trigger_words(spec, b) -> str:
    """A block's ``on:`` in one plain sentence (SPEC §9.3): an event, a delay after it, or a level."""
    t = b.on
    lv = t.level
    if lv is not None:
        up = lv.direction == "up"
        what = f"{lv.of.kind} {lv.of.name}"
        if lv.by is not None:
            out = f"when {what} has {'risen' if up else 'fallen'} by {lv.by:g} since its last run began" + (
                f", and at most {span(lv.at_most)} apart while it moves at all" if lv.at_most is not None else
                " (no heartbeat, at-most: never: a level that moves less than that never runs it)")
        else:
            out = (f"when {what} {'rises past' if up else 'falls past'} {lv.crosses:g}, once a crossing (re-armed back "
                   f"{'under' if up else 'over'} {lv.until:g})") + (
                f", and again every {span(lv.at_most)} while it stays past it" if lv.at_most is not None else "")
        seen = seen_words(spec, lv.of)
        return out + (f"; {seen}" if seen else "")
    types = " or ".join(t.events) if t.goal is None else f"miss of goal {t.goal}"
    if not t.after:
        return f"on each {types} event"
    out = f"{span(t.after)} after each {types} event (a delay: nothing runs unless the event came)"
    if t.backoff:
        f, cap = t.backoff
        out += f", the wait {'doubled' if f == 2 else f'multiplied by {f:g}'} for the same item again, at most {span(cap)}"
    return out


def _items(q: dict) -> str:
    where = "".join(f", {k} {'/'.join(map(str, v)) if isinstance(v, list) else v}" for k, v in (q.get("where") or {}).items())
    if q.get("entering") or q.get("leaving"):
        verb = "entering" if q.get("entering") else "leaving"
        return f"{'sums the ' + q['sum'] + ' of' if q.get('sum') else 'counts'} {q['kind']} items {verb} " \
               f"{q.get('entering') or q.get('leaving')}{where} (per hour, over " \
               f"{human(q.get('over') or 3600)})"
    states = " or ".join(q.get("state") or []) or "any state"
    if q.get("measure") == "oldest":
        return f"reads the hours the oldest {q['kind']} item has been in {states}{where}"
    if q.get("measure") == "age":
        return f"reads the hours since the oldest {q['kind']} item in {states}{where} was first seen"
    return f"counts the {q['kind']} items in {states}{where}"


def _changes(c: dict) -> str:
    verb = {"rises": "rose", "falls": "fell", "net": "changed, net", "rest": "changed, net, less what its other flows moved"}[c["what"]]
    return f"reads how much stock {c.get('stock')}'s readings {verb} (per hour, over {human(c['over'])})"


def _sensor(s) -> str:
    how = (f"reads the built-in measure {s.builtin}" if s.builtin else
           f"runs `{s.run}`" if s.run else f"is read by its daemon {s.daemon}" if s.daemon
           else f"queries {s.query.get('source')}" if s.query else _items(s.items) if s.items
           else _changes(s.changes) if s.changes
           else "is read by a person" if s.manual else f"is {s.description}" if s.description else "is not read")
    when = _when(s) if not s.manual else ""
    return f"{s.of.kind}.{s.of.name}.{s.name} {how}" + (f" {when}" if when else "")


def law_words(b: Block) -> str:
    """An external block's declared law (SPEC §12d) in words with its parameters, in the names of what it reads and
    sets (its identify:); '' when it declares none."""
    if b.law is None:
        return ""
    p, idf = b.law.params, b.params.get("identify") or {}
    x = idf["input"].name if idf.get("input") else "its input"
    after = lambda s: f"only after {human(s)}" if s else "at once"     # noqa: E731
    if b.law.kind == "kubernetes-hpa":
        y = idf["output"].name if idf.get("output") else "its output"
        return (f"scales to ceil({y} x {x} / {p['target']:g}), within {p['min']:g}..{p['max']:g}, down "
                f"{after(p['stabilize-down'])}, up {after(p['stabilize-up'])}; it holds while {x} is within "
                f"{p['tolerance'] * 100:g}% of its target, and is evaluated every {human(p['every'])}")
    return (f"fires {'once' if p['for'] else 'as soon as'} {x} is {p['side']} {p['threshold']:g}"
            + (f" for {human(p['for'])}" if p["for"] else "") + ", resolves as soon as it is back")


class Explainer:
    def __init__(self, spec: Spec, project=None):
        self.s, self.p = spec, project
        self.now = None
        if project is not None:
            from .engine import Engine
            e = Engine(project, say=lambda _: None)
            e._initial()
            e.measure()
            self.signals, self.status = e.signals, e.status
            for name, g in spec.goals.items():  # the status as recorded, without recording anything
                y = e.signals.get(str(g.of))
                if y is not None:
                    self.signals[f"goal.{name}.error"] = g.hold.error(y)
        else:
            self.signals, self.status = {}, {}

    def value(self, ref: str) -> str:
        v = self.signals.get(ref)
        return "" if v is None else f"{v:g}"

    def model(self) -> str:
        from .architecture import nearly_decomposable, size, size_said
        s = self.s
        def n(k, w):
            return f"{k} {w}{'' if k == 1 else 's'}"
        cols = sum(1 for b in s.blocks.values() if s.role(b) == "collector")   # they measure; not counted as blocks
        out = [f"{s.name}: {n(len(s.stocks), 'stock')}, {n(len(s.flows), 'flow')}, "
               + (f"{len(s.auxiliaries)} auxiliar{'y' if len(s.auxiliaries) == 1 else 'ies'}, " if s.auxiliaries else "")
               + f"{n(len(s.goals), 'goal')}, "
               f"{n(len(s.blocks) - cols, 'block')}" + (f", {n(cols, 'collector')}" if cols else "") +
               f" ({', '.join(str(f.name) for f in s.files)})."]
        if s.systems:
            def walk(parent, depth):
                out_ = []
                for x in s.subsystems(parent):
                    ins = sum(1 for p in s.interface(x) if p["dir"] == "in")
                    outs = sum(1 for p in s.interface(x) if p["dir"] == "out")
                    nd = nearly_decomposable(s, x)
                    out_.append(f"{'  ' * depth}- {x}: {ins} in, {outs} out; {size_said(size(s, x))}" + (f"; {nd}" if nd else ""))
                    out_ += walk(x, depth + 1)
                return out_
            top = nearly_decomposable(s, None)
            out.append("Systems (explain system.NAME for one)" + (f"; the model is {top}" if top else "") + ":")
            out += walk(None, 1)
        if s.items:
            out.append("Items: " + "; ".join(f"{k.name} ({k.id}" + (f": {' → '.join(k.states)}" if k.states else "") + ")"
                                            for k in s.items.values()) + ".")
        for g in s.goals:
            lp = s.loop(g)
            out.append("")
            out.append(self.goal(g, brief=True) + ("" if lp.closes else ""))
        loose = [b for b in s.blocks.values() if not any(b.name in s.loop(g).actuators + s.loop(g).controllers for g in s.goals)]
        if loose:
            out.append("")
            out.append("Blocks serving no goal: " + "; ".join(self.block_line(b) for b in loose) + ".")
        out += self.feedback()
        ms = self.modes()
        if ms is not None:
            from ..numbers.modes import said
            out += ["", *said(ms)]
        return "\n".join(out)

    def modes(self):
        """The stocks' modes at the start (``numbers/modes.py``), once per model; None when no flow or auxiliary
        has an equation (then nothing is imported)."""
        s = self.s
        if not any(x.equation is not None for t in (s.flows, s.auxiliaries) for x in t.values()):
            return None
        kept = s.lookups().kept
        if "numbers.modes" not in kept:
            from ..numbers import modes as md
            try:
                kept["numbers.modes"] = md.at_start(s)
            except (ArithmeticError, ValueError) as e:   # the arithmetic failing: said, never taken as no modes;
                                                         # any other error is a bug and is raised, not worded
                kept["numbers.modes"] = md.Modes(f"{type(e).__name__}: {e}", [], [])
        return kept["numbers.modes"]

    def feedback(self) -> list[str]:
        """The causal loops, as system dynamics counts them: reinforcing, balancing, not known."""
        from .causal import loops
        ls = sorted(loops(self.s), key=lambda lp: (lp.polarity is None, len(lp.parts)))   # the ones whose sign is known first
        if not ls:
            return []
        word = {"R": "reinforcing", "B": "balancing", None: "sign not known"}
        count = ", ".join(f"{sum(lp.polarity == k for lp in ls)} {word[k]}" for k in ("B", "R", None)
                          if any(lp.polarity == k for lp in ls))
        out = ["", f"Feedback loops ({count}; R reinforces, B balances):"]
        for lp in ls[:12]:
            out.append(f"  {lp.polarity or '?'} {lp.name}: " + " → ".join(lp.parts) +
                       (f" (not known: {', '.join(f'{x.source} → {x.target}' for x in lp.unknown[:2])})" if lp.unknown else "")
                       + self.crosses(lp.parts))
        if len(ls) > 12:
            out.append(f"  ... and {len(ls) - 12} more.")
        return out

    def remote(self, name: str) -> str:
        """How a remote is, as its box says it (SPEC §4c): 'remote NAME's (runs at URL, model vM, read T ago)'."""
        from ..remote import box
        b = box(self.s, name)
        v = f", model v{b['version'][:7]}" if b["version"] else ""
        return f"remote {name}'s (runs at {b['url']}{v}, {b['now']})"

    def crosses(self, parts: list[str]) -> str:
        """' (crosses remote NAME: part, part)' for the remote parts among these, else ''."""
        from ..remote import remote_of
        by: dict[str, list[str]] = {}
        for p in parts:
            if (n := remote_of(self.s, p)) is not None:
                by.setdefault(n, []).append(p)
        return f" (crosses {'; '.join(f'remote {n}: ' + ', '.join(ps) for n, ps in by.items())})" if by else ""

    def block_line(self, b: Block) -> str:
        outs = ", ".join(str(t) for t in b.targets()) or "nothing"
        when = _when(b)
        return f"{b.name} ({b.type}{', ' + when if when else ''}) → {outs}"

    def goal(self, name: str, brief: bool = False) -> str:
        s, g = self.s, self.s.goals[name]
        lp = s.loop(name)
        what = g.of
        head = f"Goal {name}{' (critical)' if g.critical else ''}: {what} {_sp(g)}."
        lines = [head]
        if g.owner:
            lines.append(f"  Owner: {g.owner}.")
        if lp.sensors:
            t = s.measured(what.kind)[what.name]
            lines.append("  Measured: " + "; ".join(_sensor(x) for x in t.sensors.values()) + ".")
        else:
            lines.append(f"  Nothing measures {what}: nobody can tell whether this goal holds.")
        if lp.controllers:
            parts = []
            for c in lp.controllers:
                b = s.blocks[c]
                desc = self.describe_controller(b)
                parts.append(desc)
            lines.append("  Served: " + "; ".join(parts) + ".")
        if lp.actuators:
            def acts(a):
                b = s.blocks[a]
                moves = ", ".join(str(t) for t in b.targets() if t.kind == "flow")
                said = ", ".join(str(r) for r in b.affects)
                return f"{a} ({b.type}) " + "; ".join(
                    ([f"moves {moves}"] if moves else []) +
                    ([f"affects {said} (declared: through events or SQL, not drawn)"] if said else [])) if moves or said \
                    else f"{a} ({b.type})"
            lines.append("  Acting: " + "; ".join(acts(a) for a in lp.actuators) + ".")
        elif lp.through and self.stepped(lp.through):
            knob = self.stepped(lp.through)
            lines.append("  Closes through a setting it steps: " + " → ".join(lp.through) +
                         f". The controller moves {knob} by each step (a two-way flow): the setting is a stock, it keeps "
                         f"its value between steps (integral action), so the loop settles where the error is 0. Here "
                         f"{knob} is the manipulated variable and {what} the process variable.")
        elif lp.through and any(p.startswith("stock.") for p in lp.through):
            lines.append("  Closes the long way, through other stocks: " + " → ".join(lp.through) +
                         ". Each stock along it is a queue the loop waits on, so it answers only as fast as they drain.")
        elif lp.through:
            lines.append("  Closes through what it sets: " + " → ".join(lp.through) +
                         f". The controller states an auxiliary's value each run (no memory of its own), and {what} "
                         f"follows it (driven-by).")
        else:
            lines.append("  Missing feedback: nothing ergostat can see acts on it when it is off.")
        if lp.disturbances:
            ds = []
            for f in lp.disturbances:
                setter = s.actuator_of(f)
                ds.append(f"{f}" + (f" (set by {setter.name}, {setter.type})" if setter else
                                    f" (declared {s.flows[f].rate:g}/h)" if s.flows[f].rate is not None else " (unmeasured)"))
            lines.append("  Disturbances: " + ", ".join(ds) + ".")
        moved = [*lp.disturbances, *lp.others]                 # (another loop's valve, a remote's among them: Loop.others)
        on = [f"{what.kind}.{what.name}", *lp.through, *(f"flow.{f}" for f in moved),
              *(f"{r.kind}.{r.name}" for f in moved for r in s.flows[f].driven_by),
              *(f"{r.kind}.{r.name}" for c in dict.fromkeys(lp.controllers + lp.actuators) for r in s.blocks[c].inputs.values())]
        crossing = self.crosses(list(dict.fromkeys(on)))
        if crossing:
            lines.append(f"  Its loop reads a remote's parts{crossing}: each is a measured input here (a disturbance, or a "
                         f"setpoint handed to us), never an actuator: only its remote acts on it.")
        if self.p is not None:
            y = self.value(str(what))
            st = self.status.get(name, "unknown")
            if y:
                e = self.signals.get(f"goal.{name}.error")
                lines.append(f"  Now: {what} is {y}; {st}" + (f", error {e:g}" if e else "") + ".")
            else:
                lines.append("  Now: no reading yet.")
        return "\n".join(lines)

    def stepped(self, through: list[str]) -> str | None:
        """The stock along a loop that its controller steps: the first stock, filled by a two-way flow
        that a block of the loop moves (the setting an integral controller keeps)."""
        for i, p in enumerate(through[:-1]):
            if p.startswith("flow.") and through[i + 1].startswith("stock."):
                f = self.s.flows.get(p.split(".", 1)[1])
                return through[i + 1] if f is not None and f.two_way and self.s.actuator_of(f.name) else None
        return None

    def gated(self, b: Block) -> list[str]:
        """The blocks an implied gate runs: its own outputs, or, for a gate joined with others (``goal: {all|any:
        [...]}``), the blocks the ``select`` joining them commands."""
        got = [t.name for t in b.targets() if t.kind == "block"]
        if not b.implied:
            return got
        for x in self.s.blocks.values():
            if x.type == "select" and x.implied and any(r.kind == "block" and r.name == b.name for r in x.inputs.values()):
                got += [t.name for t in x.targets() if t.kind == "block"]
        return list(dict.fromkeys(got))

    def describe_controller(self, b: Block) -> str:
        targets = ", ".join(self.gated(b)) or ", ".join(str(t) for t in b.targets())
        if b.type == "onoff":
            until = b.params.get("until")
            of = self.s.goals[b.params["goal"]].of
            if b.params.get("when") == "met":
                core = f"runs {targets} while the goal is met"
            else:
                core = f"runs {targets} while the goal is off, until " + (f"{of} {until}" if until else "it holds")
        elif b.type == "cusum":
            core = (f"sums how far each reading of {self.s.goals[b.goal].of} is past the setpoint (less a slack) and "
                    f"reopens the goal once the sum passes {b.params.get('threshold')}" if b.goal else "a cusum")
        elif b.type == "proportional":
            core = f"commands {targets} with {b.params['gain']}× the size of the error"
            if b.params.get("max") is not None:
                core += f", at most {b.params['max']}"
        elif b.type == "expr":
            core = f"computes {b.params['expr']} → {targets}"
        elif any(t.kind == "flow" for t in b.targets()):
            moves = ", ".join(t.name for t in b.targets() if t.kind == "flow")
            core = f"({b.type}) reads it and moves {moves}"
        elif b.machine:
            core = (f"a {b.type} that decides for {targets}" if targets else f"a {b.type}") + \
                (f" ({_when(b)})" if _when(b) else "")
        else:
            core = f"a {b.type} → {targets}" if targets else f"a {b.type}"
        by = targets or ", ".join(self.gated(b))
        return f"{b.name} {('(implied by ' + by + ' naming the goal) ') if b.implied and by else ''}{core}"

    def block(self, name: str) -> str:
        s, b = self.s, self.s.blocks[name]
        role = s.role(b)
        article = "an" if b.type[0] in "aeiou" else "a"
        lines = [f"Block {name}: {article} {b.type} block, {role}" + (f", on agent {b.agent}" if b.agent else "")
                 + (" (implied: ergostat put it there)" if b.implied else "") + "."]
        if b.description:
            lines.append(f"  {b.description}")
        if b.type in ("emit", "program") and getattr(b, "emitter", None) is not None:
            lines.append(f"  An event rule: says one event, {b.emitter.type}, with no program (emit:), worked out in "
                         f"ergostat's own process.")
        elif b.type == "program" and b.params.get("run") is None and b.params.get("daemon") is not None:
            lines.append(f"  Its daemon: `{b.params.get('daemon')}`")
        elif b.type == "program":
            lines.append(f"  Runs: `{b.params.get('run')}`")
        elif b.type == "ai":
            from ..library.untrusted import close
            lines.append(f"  Prompt: {close(str(b.params.get('prompt'))[:120])}")   # a marked prompt cut stays marked
        elif b.type == "person":
            lines.append(f"  Asks: {b.params.get('ask')}")
        elif b.type == "external":
            lines.append("  Performed by something ergostat does not run: it is judged by the sensors on what it moves.")
            if b.law is not None:
                lines.append(f"  Its law, declared {b.law.kind}: {law_words(b)} (an assumption until tested against the "
                             "record).")
        cmd = s.commanders_of(name)
        if b.goal and b.machine:
            from .gates import gates_of
            gs = gates_of(b)
            how = " and " if b.params.get("gate", "all") == "all" else " or "
            said = how.join(f"goal {g['name']} is {'met' if g['when'] == 'met' else 'off'}" for g in gs) or \
                f"goal {b.goal} is off"
            lines.append(f"  Runs while {said} (through {', '.join(c.name for c in cmd)}).")
        elif cmd:
            lines.append(f"  Commanded by {', '.join(c.name for c in cmd)}: it runs while that is nonzero, once per reading.")
        elif b.machine and b.on is not None:
            lines.append(f"  Started {'by its level' if b.on.level is not None else 'by events'}: it runs "
                         f"{trigger_words(s, b)}.")
        elif b.machine and _when(b):
            lines.append(f"  Nothing commands it: it runs {_when(b)} (an open loop).")
        if b.machine and b.on is None and b.type in ("program", "ai", "person", "emit"):   # always said, default or written
            from .pacing import words as pacing_words
            if said := pacing_words(s, b):
                lines.append(f"  Pacing: {said}.")
        if b.inputs:
            lines.append("  Reads: " + ", ".join(f"{r}" + (f" = {self.value(str(r))}" if self.value(str(r)) else "")
                                                for r in b.inputs.values()) + ".")
        if b.targets():
            lines.append("  Outputs to: " + ", ".join(str(t) for t in b.targets()) + ".")
        if b.max is not None:
            lines.append(f"  Its commands are clamped to {b.max:g}.")
        served = [g for g in s.goals if name in s.loop(g).actuators + s.loop(g).controllers]
        if served:
            lines.append(f"  Serves: {', '.join('goal.' + g for g in served)}.")
        if self.p is not None:
            runs = self.p.events.query(n=1, item=name, type="agent.ran")
            if runs:
                d = runs[-1]["data"]
                lines.append(f"  Last run: moved {d.get('moved') or 'nothing'}" +
                             (f" of {d['commanded']:g} commanded" if "commanded" in d else "") + ".")
        return "\n".join(lines)

    def stock(self, name: str) -> str:
        s, st = self.s, self.s.stocks[name]
        lines = [f"Stock {name}" + (f" ({st.unit})" if st.unit else "") + (f": {st.description}" if st.description else "") + ". "
                 "It has memory: its value persists, and changes only through its flows."]
        if st.limit is not None:
            lines.append(f"  It fails at {st.limit:g}.")
        if st.sensors:
            lines.append("  Measured: " + "; ".join(_sensor(x) for x in st.sensors.values()) + ".")
        ins = [f.name for f in s.flows_of(name) if f.target == name]
        outs = [f.name for f in s.flows_of(name) if f.source == name]
        two = lambda f: ", two-way" if s.flows[f].two_way else ""                    # noqa: E731
        if ins:
            lines.append(f"  Filled by: {', '.join(f'{f} (+{two(f)})' for f in ins)}.")
        if outs:
            lines.append(f"  Drained by: {', '.join(f'{f} (−{two(f)})' for f in outs)}.")
        stepped = [f for f in ins + outs if s.flows[f].two_way and s.actuator_of(f)]
        for g in s.goals:
            lp = s.loop(g)
            if stepped and lp.through and f"stock.{name}" in lp.through and lp.through.index(f"stock.{name}") > 0 and \
                    lp.through[lp.through.index(f"stock.{name}") - 1] in {f"flow.{f}" for f in stepped}:
                lines.append(f"  In goal {g}'s loop it is the manipulated variable: a setting {s.actuator_of(stepped[0]).name} "
                             f"steps, kept between steps (integral action).")
        goals = [g for g, x in s.goals.items() if x.of == Ref("stock", name)]
        lines.append(f"  Goals: {', '.join(goals)}." if goals else "  No goal is about it.")
        if self.p is not None and self.value(f"stock.{name}"):
            lines.append(f"  Now: {self.value(f'stock.{name}')}.")
        return "\n".join(lines)

    def auxiliary(self, name: str) -> str:
        s, v = self.s, self.s.auxiliaries[name]
        lines = [f"Auxiliary {name}" + (f" ({v.unit})" if v.unit else "") + (f": {v.description}" if v.description else "") + ". "
                 "It has no memory: its value is determined at each moment by others" +
                 (" (its equation is not written, so it is measured)." if v.equation is None else ", by its equation.")]
        if v.equation is not None:
            lines.append(self.equation(name, v.equation))
        if v.exogenous:
            lines.append("  Exogenous: an input from outside the model; nothing in it drives it.")
        setter = s.setter_of(name)
        if setter:
            lines.append(f"  Set by block {setter.name} ({setter.type}): each run states its whole value, from what the block "
                         f"reads now.")
        real = [x for x in v.sensors.values() if not (x.name == "set" and setter and not x.measured and not x.manual)]
        if real:
            lines.append("  Measured: " + "; ".join(_sensor(x) for x in real) + ".")
        if v.driven_by:
            lines.append("  It follows " + ", ".join(_signed(v, r) for r in v.driven_by) + " (driven-by: declared, not yet "
                         "checked; + rises with it, − falls, unsigned not known).")
        readers = [b.name for b in s.blocks.values() if Ref("auxiliary", name) in [Ref(r.kind, r.name) for r in b.reads()]]
        if readers:
            lines.append(f"  Read by: {', '.join(readers)}.")
        goals = [g for g, x in s.goals.items() if x.of == Ref("auxiliary", name)]
        lines.append(f"  Goals: {', '.join(goals)} (in each one's loop it is the process variable)." if goals
                     else "  No goal is about it.")
        if setter and any(setter.name in lp.actuators or f"block.{setter.name}" in lp.through for lp in s.loops()):
            lines.append("  In a loop whose controller sets it, it is the manipulated variable.")
        if self.p is not None and self.value(f"auxiliary.{name}"):
            lines.append(f"  Now: {self.value(f'auxiliary.{name}')}.")
        return "\n".join(lines)

    def equation(self, name: str, e, per_hour: bool = False) -> str:
        """An equation, and each parameter it names with its value and where the value comes from:
        declared, estimated (kept apart until accepted), or not known (SPEC §7b)."""
        est = {}
        if self.p is not None:
            from ..numbers.estimate import load
            est = load(self.p, self.s)
        out = [f"  {name} = {e.text}" + (" (per hour)" if per_hour else "")]
        for n in e.parameters:
            x = self.s.parameters[n]
            v = (f"a lookup of {len(x.table)} points" if x.table else f"{x.value:g}" + (f" {x.unit}" if x.unit else "")
                 if x.value is not None else "not known yet")
            said = "declared" if x.value is not None or x.table else ("to be estimated" if x.estimate else "no value")
            got = est.get(n) or {}
            if got.get("value") is not None:
                said += f"; estimated {got['value']:.4g} from {got.get('n')} points (ergostat proposals)"
            out.append(f"    {n} = {v} ({said})")
        return "\n".join(out)

    def flow(self, name: str) -> str:
        s, f = self.s, self.s.flows[name]
        ends = f"from {f.source or 'outside'} to {f.target or 'outside'}"
        setter = s.actuator_of(name)
        lines = [f"Flow {name}: {ends}" + (", either way (two-way: what moves it may move it back)" if f.two_way else "")
                 + "."]
        if setter:
            lines.append(f"  Set by block {setter.name} ({setter.type}).")
        else:
            lines.append("  Nothing in the model sets it: " + (f"a declared rate of {f.rate:g}/h." if f.rate is not None else
                                                               "its equation says its rate." if f.equation is not None else
                                                               "a disturbance, estimated from what its stocks do."))
        if f.equation is not None:
            lines.append(self.equation(name, f.equation, per_hour=True))
        if f.driven_by:
            lines.append("  Its rate follows " + ", ".join(_signed(f, r) for r in f.driven_by) + " (driven-by: an influence" +
                         (", sized by its equation)." if f.equation is not None else ", declared, not yet checked against the record)."))
        if f.sensors:
            lines.append("  Measured: " + "; ".join(_sensor(x) for x in f.sensors.values()) + " (a rate per hour).")
        return "\n".join(lines)

    def system(self, name: str) -> str:
        from .architecture import nearly_decomposable, size, size_said
        s = self.s
        kids = s.subsystems(name)
        mine = lambda table: [x for x in table.values() if name in s.chain(x.system)]   # noqa: E731
        stocks, goals = mine(s.stocks), mine(s.goals)
        blocks = [b for b in mine(s.blocks) if not b.implied and s.role(b) != "collector"]
        cols = [b for b in mine(s.blocks) if s.role(b) == "collector"]
        lines = [f"System {name}" + (f": {s.systems[name]}" if s.systems.get(name) else "") + "."]
        from ..remote import system_remote
        if (rn := system_remote(s, name)) is not None:
            lines.append(f"  It is {self.remote(rn)}: its parts are read here, never run here.")
        if s.within.get(name):
            lines.append(f"  Within {' → '.join(s.chain(s.within[name]))}.")
        lines.append(f"  Holds {len(stocks)} stocks, {len(goals)} goals, {len(blocks)} blocks" +
                     (f", {len(cols)} collector{'' if len(cols) == 1 else 's'}" if cols else "") +
                     (f"; systems inside: {', '.join(kids)}" if kids else "") + ".")
        lines.append(f"  Size: {size_said(size(s, name))}.")
        if nearly_decomposable(s, name):
            lines.append(f"  It is {nearly_decomposable(s, name)}.")
        if s.needs.get(name):                            # what its own idea of working depends on inside it (declared)
            lines.append("  Needs: " + ", ".join(f"goal {g} (in {s.goals[g].system})" for g in s.needs[name]
                                                 if g in s.goals) + ", shown here while it is stuck.")
        from .scope import lines as contains           # what it contains, worked out from the graph (SPEC §4a)
        got = contains(s, name, "    ")
        if got:
            lines.append("  Contains " + got[0].split(": ", 1)[1])
            lines += got[1:]
        ports = s.interface(name)
        for d, title in (("in", "In"), ("out", "Out")):
            ps = [p for p in ports if p["dir"] == d]
            if not ps:
                lines.append(f"  {title}: nothing" + (" (nothing outside reaches in)" if d == "in" else " (nothing outside sees it)") + ".")
                continue
            lines.append(f"  {title}:")
            for p in ps:
                peers = ", ".join(p["peers"])
                if d == "in":
                    what = (f"{p['part']} reads {peers}" if p["kind"] == "signal" else
                            f"{peers} → {p['part']} ({p['kind']})")
                else:
                    what = (f"{peers} reads {p['part']}" if p["kind"] == "signal" else
                            f"{p['part']} → {peers} ({p['kind']})")
                lines.append(f"    {what}")
        if self.p is not None:                    # with a project: how often the interface changed (SPEC §4a)
            from ..interface_history import said
            lines.append("  " + said(self.p, s, name))
        inner = s.inner_loops(name)
        if inner:
            lines.append(f"  Seen from outside, it is an inner loop: it is given a setpoint for {', '.join(inner)} and holds it, "
                         f"and what it holds is read back out. An outer loop can treat it as one block (a cascade).")
        ms = self.modes()
        if ms is not None:
            from ..numbers.modes import said
            inside = lambda m: m.most_in is not None and name in s.chain(s.stocks[m.most_in[6:]].system)  # noqa: E731
            lines += said(ms, "Modes most in it (at the start, of the stocks' Jacobian; explain for all):", inside, "    ")
        if self.p is not None and goals:
            st = [self.status.get(g.name, "unknown") for g in goals]
            lines.append("  Now: " + ", ".join(f"{st.count(k)} {k}" for k in ("holding", "off", "unknown") if st.count(k)) + ".")
        if self.p is not None:
            from ..control import rga
            try:
                said = rga.line(rga.of(self.p, s, name))
            except Exception as e:                      # explain says the rest whatever this does
                said = f"Relative gain array: not computed: {type(e).__name__}: {e}."
            if said:
                lines.append(f"  {said}")
            lines += self.vsm(name)
        return "\n".join(lines)

    def vsm(self, name: str) -> list[str]:
        """The latest applied architecture review of the system (``numbers/vsm_review.py``), read from the record."""
        from ..numbers import vsm_review as vr
        r = vr.latest(self.p, name)
        if r is None:
            return []
        out = [f"  Viable System Model: (the latest review, seq {r['seq']}, by {r.get('model')}, "
               f"${float(r.get('cost_usd') or 0):.4f} {r.get('cost')})"]
        fns = r.get("functions") or {}
        for s in vr.CODES:
            f = fns.get(s)
            said = ("not said (unsupported)" if s in (r.get("unsupported") or []) else "not said") if f is None else \
                f"present ({', '.join(f['parts'])})" if f["present"] else "missing"
            out.append(f"    {s} {vr.NAMES[s]}: {said}")
        left = ((r.get("purpose") or {}).get("uncovered")) or []
        if left:
            out.append("    Purpose left uncovered: " + "; ".join(f"\"{u['quote']}\"" for u in left))
        if r.get("signature") != vr.signature(self.s, name) or r.get("words") != vr.words(self.s, name):
            out.append("    (reviewed on an earlier version of this system)")
        return out

    def ref(self, text: str) -> str:
        if text.startswith("system.") or (text in self.s.systems and Ref.parse(text) is None and not any(
                text in t for t in (self.s.goals, self.s.blocks, self.s.stocks, self.s.flows))):
            name = text.removeprefix("system.")
            if name not in self.s.systems:
                raise KeyError(f"no system {name!r} (systems: {', '.join(sorted(self.s.systems)) or 'none'})")
            return self.system(name)
        r = Ref.parse(text)
        if r is None:
            for kind, table in (("goal", self.s.goals), ("block", self.s.blocks), ("stock", self.s.stocks),
                                ("flow", self.s.flows), ("auxiliary", self.s.auxiliaries)):
                if text in table:
                    r = Ref(kind, text)
                    break
        if r is None:
            raise KeyError(f"no part named {text!r}: name a goal, block, stock, flow or auxiliary (goal.inbox-short, or "
                           f"inbox-short)")
        table = {"goal": self.s.goals, "block": self.s.blocks, "stock": self.s.stocks, "flow": self.s.flows,
                 "auxiliary": self.s.auxiliaries}[r.kind]
        if r.name not in table:
            raise KeyError(f"no {r.kind} {r.name!r}")
        text = getattr(self, r.kind)(r.name)
        from ..remote import remote_of
        if (rn := remote_of(self.s, f"{r.kind}.{r.name}")) is not None:  # a remote's part: whose, where, how fresh
            text = f"{self.remote(rn)} {text[0].lower()}{text[1:]}" + (
                f"\n  It is never run here: remote {rn} runs it." if r.kind == "block" else "")
        if self.p is not None:                  # with a project: the open items about it (SPEC §5a, *About*)
            from .about import explain_line
            said = explain_line(self.p.events, self.s, f"{r.kind}.{r.name}")
            text += f"\n{said}" if said else ""
        return text


def explain(spec: Spec, what: str | None = None, project=None) -> str:
    e = Explainer(spec, project)
    return e.model() if not what else e.ref(what)
