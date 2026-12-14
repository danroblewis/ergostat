"""What ``check`` reports about a model that compiles (SPEC §12's findings): not errors, but the
places where the system is not doing what it seems to say. Some need the record (a stock heading
for its limit, a critical goal decaying); those take a project."""

from __future__ import annotations

from .ir import Ref, Spec, collector, template_made
from .livedyn import live_parts
from .load import Problem


def within_stock(spec: Spec, b) -> str:
    """What a block with no output does when the events it says (``on: {emits: [...]}``) move a materialization's items
    between two states one stock's sensor counts together (the fan-in rule's ``change.gathered``: split to gathered,
    both in ``changes-open``): in words, else ``""``."""
    emits = list(getattr(b.on, "emits", None) or []) if b.on is not None else []
    said = []
    for t in emits:
        for k in spec.items.values():
            to = (k.on or {}).get(t)
            if not to:
                continue
            for st in spec.stocks.values():
                for sn in (st.sensors or {}).values():
                    its = getattr(sn, "items", None) or {}
                    states = its.get("state") or []
                    states = [states] if isinstance(states, str) else list(states)
                    if its.get("kind") == k.name and to in states:
                        fro = [x for x in (k.moves_from or {}).get(t, ()) if x in states]
                        said.append(f"moves {k.name} items to {to}" + (f" from {', '.join(fro)}" if fro else "")
                                    + f" ({t}), inside stock {st.name}")
    return "; ".join(dict.fromkeys(said))


def find(spec: Spec, extremes: bool = True) -> list[Problem]:
    """Every finding; ``extremes=False`` leaves out the extreme-conditions tests (``late``), which run the
    model's equations many times over (a second or more on a large model) and are wanted only where
    findings are shown."""
    out: list[Problem] = []

    def say(code, msg, where, about):
        out.append(Problem("finding", msg, where, code, about))
    for name, g in spec.goals.items():
        lp = spec.loop(name)
        what = g.of
        target = spec.measured(what.kind).get(what.name)
        has_sensor = bool(target and target.sensors) or (what.kind == "flow" and target and target.rate is not None) \
            or f"{what.kind}.{what.name}" in live_parts(spec)     # worked out live from its equation (livedyn.py)
        if not has_sensor:
            say("unjudgeable-goal", f"goal {name}: {what} has no sensor, so nothing can tell whether the goal holds",
                g.where, f"goal.{name}")
        if not lp.actuators and not lp.through:
            serving = [b for b in spec.blocks.values() if any(r.kind == "goal" and r.name == name for r in b.reads())]
            why = (f"{', '.join(b.name for b in serving)} read{'s' if len(serving) == 1 else ''} it, but nothing it commands "
                   f"moves a flow of {what.name}") if serving else "no block reads it"
            say("missing-feedback", f"goal {name}{' (critical)' if g.critical else ''}: missing feedback: {why}", g.where,
                f"goal.{name}")
    for name, b in spec.blocks.items():
        if not b.outputs and not collector(b) and not candidate_of(spec, name) and b.type != "cusum":
            # (a collector's effect is the events it prints; a move's candidate's, its decisions, and in approval the
            # incumbent's output it acts through; a cusum's, its goal's status: it holds the goal met, a drift: section)
            inside = within_stock(spec, b)
            if inside:
                say("moves-within-stock", f"block {name}: {inside}: a move within one stock, which no flow counts (its "
                    f"effect is the items' states, seen on their pages and in the stock's sensor's states)", b.where,
                    f"block.{name}")
            else:
                say("no-visible-effect", f"block {name}: no output, so it has no visible effect: either it does nothing "
                    f"worth modelling, or the flow it changes is missing (out: flow.<name>)", b.where, f"block.{name}")
        if b.type == "external":
            continue
        moves = [t for t in b.targets() if t.kind == "flow"]
        commanded = spec.commanders_of(name) or [r for r in b.inputs.values() if r.kind in ("goal", "stock", "flow", "auxiliary")] \
            or b.takes or (b.type == "integral" and b.goal) or b.type == "anneal" \
            or (b.on is not None and b.on.level is not None) \
            or (getattr(b, "resident", None) is not None and b.affects)   # its level starts it: sampled on delta (§9.3);
        # a resident that says what it affects is driven by its items and woken by their news: its items command it
        # the items it takes start it: the queue commands it (SPEC
        #                                                  §9.5); an integral is stepped by its goal's error (§9.2)
        if moves and not commanded and spec.role(b) == "actuator" and b.type != "judge":   # the judge's clock is its own
            say("acting-on-its-own", f"block {name}: moves {', '.join(str(t) for t in moves)} on its own schedule; nothing "
                f"commands it (an open loop)", b.where, f"block.{name}")
        named = {r.name for r in b.inputs.values() if r.kind == "block"} if b.builtin else set()
        cmd = [c for c in spec.commanders_of(name) if spec.role(c) == "controller"
               and c.name not in named]     # (a built-in naming them in its in: combines them: an expr's gates, a select)
        if len(cmd) > 1:
            say("competing-commands", f"block {name}: commanded by {', '.join(c.name for c in cmd)}; put a select in front "
                f"to say how they combine", b.where, f"block.{name}")
    for name, g in spec.goals.items():
        if g.of.kind != "stock":
            continue
        lp = spec.loop(name)
        for a in lp.actuators:
            for t in spec.blocks[a].targets():
                f = spec.flows.get(t.name) if t.kind == "flow" else None
                if f is None or f.name in lp.valves:
                    continue
                if f.target == g.of.name and g.hold.op in ("<=", "<"):
                    say("own-disturbance", f"block {a}: serves goal {name} but also adds to {g.of.name} (flow {f.name}): "
                        f"it is its own disturbance", spec.blocks[a].where, f"block.{a}")
    for st in spec.stocks.values():
        if not spec.flows_of(st.name):
            say("stock-without-flows", f"stock {st.name}: no flow fills or drains it, so nothing in the model moves it. A "
                f"stock has memory: its value persists, and changes only through its flows. A quantity without memory, "
                f"determined at each moment by others (a ratio, a score), is an auxiliary: give it its flows, or move it "
                f"to auxiliaries:",
                st.where, f"stock.{st.name}")
        if not (st.unit or "").strip() and not template_made(st):   # a property of the model, not a request (SPEC §12e)
            say("no-unit", f"stock {st.name}: no unit. Give it the natural unit of what it counts (alerts, tickets, GB), "
                f"never a generic one: its flows take it per hour, and the dimensional checks then hold them to it",
                st.where, f"stock.{st.name}")
        if st.limit is not None and not any(g.of == Ref("stock", st.name) for g in spec.goals.values()):
            say("unguarded-limit", f"stock {st.name}: has a limit ({st.limit:g}) but no goal: nothing keeps it from it",
                st.where, f"stock.{st.name}")
    for f in spec.flows.values():                   # a causal claim its measurement does not support
        causes = [r.name for r in f.driven_by if r.kind == "flow" and r.name != f.name]
        what = next((s.changes["what"][:-1] for s in f.sensors.values() if s.changes and s.changes["what"] in ("rises", "falls")),
                    None)
        if causes and what:
            ys = " and ".join(causes)
            say("measured-not-caused", f"flow {f.name}: measured as every {what} of {f.target or f.source}, but drawn as "
                f"caused by {ys}: either measure what {ys} contribute{'s' if len(causes) == 1 else ''} (a materialization: sensor, "
                f"with sum: for what each one moved), or say it is any {what} (drop the cause from driven-by)",
                f.where, f"flow.{f.name}")
    if spec.stocks and not any(b.type == "judge" for b in spec.blocks.values()):
        from .load import Where
        say("no-modelling-loop", "the model has no loop that improves it: nothing measures its fit, proposes changes or "
            "judges them. Add one line, uses: {modelling: {use: modelling}} (SPEC §12e; docs/ADDING.md), and the "
            "model's error is a stock held by a goal, an improver proposes while it is off, and ergostat's judge tests "
            "each change on the record after it", Where(spec.files[0], 1) if spec.files else None, "model")
    from .itemindex import upkept
    if upkept(spec) and getattr(getattr(spec, "storage", None), "every_set", False):
        from .load import Where
        say("unused-rollup-every", "storage.rollup.every: unused under use: upkeep, whose record-compactor and "
            "measurement-retainer roll up and retain instead of the engine; set how often with the use's rollup-every "
            "and retain-every (with: {rollup-every: 1h}), and drop storage.rollup.every",
            Where(spec.files[0], 1) if spec.files else None, "model")
    unbounded(spec, say)
    unsigned(spec, say)
    structure(spec, say)
    leased_state(spec, say)
    # a materialization's state stocks, chained (the record's moves, when there is a record)
    from .chains import findings as chained
    chained(spec, say)
    from .equation_checks import findings as numbers
    numbers(spec, say)
    from .waits import findings as waits  # a materialization whose waiting `why` cannot explain (SPEC §5a)
    waits(spec, say)
    from .architecture import findings as architecture  # how it is divided into systems: notes (SPEC §12)
    architecture(spec, lambda code, msg, where, about: out.append(Problem("note", msg, where, code, about)))
    from .craft import notes as craft  # the craft of a model (docs/MODELLING-WELL.md): notes
    craft(spec, lambda code, msg, where, about: out.append(Problem("note", msg, where, code, about)))
    from .stories import notes as stories  # a built story the model makes impossible (docs/stories): notes
    stories(spec, lambda code, msg, where, about: out.append(Problem("note", msg, where, code, about)))
    if extremes:
        out += late(spec)
    return out              # (the items about parts are check's alone, after all of these: about.findings)


def late(spec: Spec, wait: float | None = None) -> list[Problem]:
    """The findings that run the model: its extreme-conditions tests (``numbers/extremes.py``), waiting at most
    ``wait`` seconds for those running in the background (None: until done); while some are not run, a note says so
    (``extremes-running``)."""
    from ..numbers import extremes
    from ..numbers.extremes_cache import said
    out: list[Problem] = []
    status = extremes.findings(spec, lambda code, msg, where, about: out.append(Problem("finding", msg, where, code, about)),
                               wait=wait)
    if said(status):
        out.append(Problem("note", said(status), None, "extremes-running" if status.get("running") else "extremes-skipped"))
    return out


def own_capped(b) -> bool:
    """An ``ai`` block whose ``run:`` is ergostat's own program under its own day's cap (``-m ergostat ... --daily``:
    the modelling and repair templates' tiers, each call reserved against it, numbers/modeller.py), or its free
    stand-in (``-m ergostat.library.run standin``: no AI at all)."""
    run = str(b.params.get("run") or "")
    return " -m ergostat" in run and ("--daily" in run or " standin " in f"{run} ")


def cost_gated(spec: Spec, b) -> bool:
    """Whether ``b`` is gated on a goal on what the AI spends (a part read from ``ergostat.cost.*``): read by it, by its
    ``takes: faults: healthy:``, or by a block that commands it, at any remove."""
    from .compile import spend_fails_closed
    seen, todo = set(), [b]
    while todo:
        x = todo.pop()
        if x.name in seen:
            continue
        seen.add(x.name)
        refs = list(x.reads()) + ([x.takes.healthy] if x.takes and x.takes.healthy else [])
        for r in refs:
            g = spec.goals.get(r.name) if r.kind == "goal" else None
            if g is not None and g.of.kind in ("stock", "flow", "auxiliary") and \
                    spend_fails_closed(spec.measured(g.of.kind).get(g.of.name)):
                return True
        todo += [c for c in spec.commanders_of(x.name) if c.name not in seen]
    return False


def _is_state(node, field: str) -> bool:
    """Whether ``node`` reads the item's state before the event: ``item.state``, ``item['state']``, or a ``state``
    handler's ``current``."""
    import ast
    if isinstance(node, ast.Attribute) and node.attr == "state":
        return isinstance(node.value, ast.Name) and node.value.id == "item"
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == "item":
        return isinstance(node.slice, ast.Constant) and node.slice.value == "state"
    return field == "state" and isinstance(node, ast.Name) and node.id == "current"


def _texts(node) -> list[str]:
    import ast
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [x for e in node.elts for x in _texts(e)]
    return []


def compared_states(tree, field: str) -> list[str]:
    """The states an expression compares the item's state with (``item.state == 'received'``,
    ``current in ['a', 'b']``), in order, once each."""
    import ast
    got = []
    for n in ast.walk(tree) if tree is not None else ():
        if isinstance(n, ast.Compare):
            sides = [n.left, *n.comparators]
            if any(_is_state(x, field) for x in sides):
                got += [s for x in sides if not _is_state(x, field) for s in _texts(x)]
    return list(dict.fromkeys(got))


def leased_state(spec: Spec, say) -> None:
    """A materialization's handler that compares the item's state with a state a block takes its items at: while a run holds
    the item its state is ``leased`` (SPEC §9.5), so the comparison is false exactly while the work is being done, and
    the run's own event does not move it on (the run ends with the item still leased, it is given back, taken again: a
    loop). ``moves-from:`` says the same thing and reads a leased item as at the state it was taken from."""
    import ast

    from .ir import DEAD, LEASED
    takers: dict[str, dict[str, list[str]]] = {}       # materialization → state taken at → the blocks that take there
    for b in spec.blocks.values():
        if b.takes is not None:
            for s in b.takes.at:
                takers.setdefault(b.takes.kind, {}).setdefault(s, []).append(b.name)
    for kname, at in takers.items():
        k = spec.items.get(kname)
        if k is None:
            continue
        for ek in k.kinds or ():
            for field, v in [("when", ek.when), *(ek.fields or {}).items()]:
                hit = [s for s in compared_states(getattr(v, "tree", None), field) if s in at and s not in (LEASED, DEAD)]
                if not hit:
                    continue
                s, blocks = hit[0], ", ".join(at[hit[0]])
                sv = (ek.fields or {}).get("state")
                to = sv.literal if isinstance(getattr(sv, "literal", None), str) else next(
                    (n.value for n in ast.walk(getattr(sv, "tree", None) or ast.Constant(None))
                     if isinstance(n, ast.Constant) and n.value in k.states and n.value not in (*at, LEASED, DEAD)), None)
                how = f"state: set('{to}') with" if to else "a constant state: set('S'), with"
                say("compares-leased-state",
                    f"materialization {kname}: events.{ek.name}.{field} compares the item's state with {s!r}, but "
                    f"{'block' if ',' not in blocks else 'blocks'} {blocks} take{'s' if ',' not in blocks else ''} its items "
                    f"at {s}, and while a run holds one its state is {LEASED}, not {s}: the comparison is false exactly "
                    f"while the work is done, so the run's own event does not move the item on, the run ends with it "
                    f"still {LEASED}, and it is given back and taken again (a loop). Write {how} moves-from: "
                    f"{{{ek.name}: [{s}]}} instead: it reads a leased item as at the state it was taken from",
                    ek.where or k.where, f"materialization.{kname}")


def candidate_of(spec: Spec, name: str):
    """The move (``moving:``) whose candidate the block ``name`` is, or None."""
    return next((b.moving for b in spec.blocks.values() if getattr(b, "moving", None) is not None and b.moving.to == name),
                None)


def unbounded(spec: Spec, say) -> None:
    """``ai-unbounded``: an ``ai`` block nothing bounds by money (no ``budget:``, no gate on a spend goal, not ergostat's
    own capped program): its sessions run uncapped and nothing would say so (factory-lessons.md, lesson 16)."""
    if getattr(spec, "budget", None) is not None:
        return
    for name, b in spec.blocks.items():
        if b.type == "ai" and not own_capped(b) and not cost_gated(spec, b) and \
                (getattr(candidate_of(spec, name), "phase", None) not in ("assist", "shadow")):   # (each call in ai-daily)
            say("ai-unbounded", f"block {name}: an AI block with nothing bounding what it spends: its sessions run "
                f"uncapped. Add budget: {{daily: 5, max-cost: 0.5}} to the model (a day's money, each run's reserve "
                f"and cap), or gate it on a goal on ergostat.cost.usd (docs/AGENT-GUIDE.md §3b)", b.where,
                f"block.{name}")


def unsigned(spec: Spec, say) -> None:
    """The causal links whose sign the model could say and does not (SPEC §12a): what a machine
    block reads, where no goal it serves tells the sign, and an unsigned driven-by. Each makes every
    feedback loop through it of unknown polarity. One finding per part, naming each link."""
    from .causal import input_sign, served
    serves = served(spec)
    for b in spec.blocks.values():
        if b.builtin or b.type == "external" and not b.inputs:
            continue
        bare = [str(r) for port, r in b.inputs.items()
                if r.kind in ("stock", "flow", "auxiliary") and input_sign(spec, b, r, port, serves) is None]
        if bare:
            say("unsigned-link", f"block {b.name}: reads {', '.join(bare)} with no sign, so every feedback loop through "
                f"{'it' if len(bare) == 1 else 'them'} is of unknown polarity: write the sign on each (in: "
                f"+{bare[0]} when {b.name} does more as it rises, -{bare[0]} when less)", b.where, f"block.{b.name}")
    for kind, table in (("flow", spec.flows), ("auxiliary", spec.auxiliaries)):
        for x in table.values():
            bare = [str(r) for r in x.driven_by if str(r) not in x.polarity     # (an exogenous input is in no loop)
                    and not (r.kind == "auxiliary" and r.name in spec.auxiliaries and spec.auxiliaries[r.name].exogenous)]
            if bare:
                say("unsigned-link", f"{kind} {x.name}: driven-by {', '.join(bare)} with no sign, so every feedback loop "
                    f"through {'it' if len(bare) == 1 else 'them'} is of unknown polarity: write the sign on each "
                    f"(+{bare[0]} or -{bare[0]})", x.where, f"{kind}.{x.name}")


# ---- the structure system dynamics asks of a model (SPEC §12): Sterman, *Business Dynamics*, ch. 21's
# structure assessment, dimensional consistency and extreme-condition tests, done on the structure alone

DIMENSIONLESS = {"", "share", "fraction", "ratio", "%", "percent", "1", "points", "score"}


def base_unit(u: str) -> str | None:
    """A unit as a plain count of something, singular, with any per-hour taken off (``alerts/h`` →
    ``alert``); None when it is a ratio, a share or a compound, whose conversion cannot be told."""
    u = (u or "").strip().lower()
    for tail in ("/h", "/hour", " per hour", "/hr"):
        if u.endswith(tail):
            u = u[: -len(tail)].strip()
    if u in DIMENSIONLESS or "/" in u or " per " in u or "*" in u or " " in u:
        return None
    return u[:-1] if u.endswith("s") and len(u) > 3 else u


def unit_of(spec: Spec, r: Ref) -> str:
    x = spec.measured(r.kind).get(r.name)
    if x is None:
        return ""
    if r.kind == "flow" and not x.unit:
        return next((spec.stocks[e].unit for e in (x.source, x.target) if e in spec.stocks), "")
    return x.unit


def _through_a_delay(f) -> set[str]:
    """The causes a flow's equation takes in only through a delay: the delay's own stocks are what lies
    between, so the link is not a rate following a rate at once."""
    from .equation import delayed_refs
    return set(delayed_refs(f.equation.tree)) if f.equation else set()


def _units_said(spec: Spec, f) -> bool:
    """A flow whose equation says, in units that check, how its causes convert into it (a coflow's
    alerts-per-outage)."""
    if f.equation is None:
        return False
    from .equation_checks import units
    got, want, problems = units(spec, "flow", f.name)
    return not problems and got is not None and got == want


def _drains_by_delay(spec: Spec, f) -> bool:
    """An outflow that is a material delay of what flows into its own stock (DELAY3(flow.in, T)): the
    delay's stages hold what is in the stock, so with it empty nothing comes out."""
    if f.equation is None or not f.source:
        return False
    from .equation import delayed_refs
    inflows = {f"flow.{g.name}" for g in spec.flows_of(f.source) if g.target == f.source}
    parts = set(f.equation.refs)
    return bool(parts) and parts <= set(delayed_refs(f.equation.tree, material=True)) and parts <= inflows


def structure(spec: Spec, say) -> None:
    for f in spec.flows.values():
        delayed = _through_a_delay(f)
        rates = [r for r in f.driven_by if r.kind == "flow" and str(r) not in f.instant and f"flow.{r.name}" not in delayed]
        if rates:
            r = rates[0]
            say("rate-driven-by-rate",
                f"flow {f.name}: driven-by {', '.join(str(x) for x in rates)}, a rate following a rate. A connector acts at "
                f"once, so this says {f.name} now depends on {r.name} now. A cause acting over time goes through a stock: "
                f"what {r.name} moves accumulates somewhere (a stock it fills), and {f.name} follows that stock "
                f"(driven-by: +stock.<what accumulates>), or drains it as a flow of its own. If the dependence really is "
                f"immediate ({f.name} changes in the same moment as {r.name}, with nothing between), say so on the link: "
                f"driven-by: [{{cause: +{r}, instant: true}}]",
                f.where, f"flow.{f.name}")
        mine = base_unit(unit_of(spec, Ref("flow", f.name)))
        converted = any(r.kind == "auxiliary" or r == Ref("stock", f.source or "") for r in f.driven_by) or _units_said(spec, f)
        odd = [r for r in f.driven_by if r.kind == "flow" and mine and (b := base_unit(unit_of(spec, r))) and b != mine]
        if odd and not converted:
            r = odd[0]
            u, v = unit_of(spec, Ref("flow", f.name)).split("/")[0].strip(), base_unit(unit_of(spec, r))
            ratio = f"{u}-per-{v}".replace(" ", "-")
            take = (f"; or, since it drains {f.source}, drive it from {f.source} too (driven-by: +stock.{f.source}): "
                    f"then it takes a share of what is there" if f.source else "")
            say("units-mismatch",
                f"flow {f.name}: in {u}, driven-by {r} in {unit_of(spec, r)}, with nothing between that converts one "
                f"into the other. A rate that follows a rate of something else moves so many of its own units for each "
                f"of the other's (a coflow): say how many with an auxiliary (auxiliaries: {{{ratio}: {{unit: {u}/{v}}}}}) "
                f"and drive the flow from both (driven-by: [+{r}, +auxiliary.{ratio}]){take}",
                f.where, f"flow.{f.name}")
        if f.source and f.driven_by and spec.actuator_of(f.name) is None and not f.two_way and not depends_on(spec, f, f.source) \
                and not _drains_by_delay(spec, f):
            say("outflow-ignores-stock",
                f"flow {f.name}: drains {f.source}, but its rate follows {', '.join(str(r) for r in f.driven_by)} and not "
                f"{f.source} itself, so with {f.source} empty it would still run and take it below zero. An outflow "
                f"takes what is there: add the stock to what drives it (driven-by: [+stock.{f.source}, ...])",
                f.where, f"flow.{f.name}")
    for st in spec.stocks.values():
        fl = spec.flows_of(st.name)
        if not fl or st.cumulative:
            continue
        if not any(f.source == st.name or f.two_way for f in fl):
            say("stock-without-outflow",
                f"stock {st.name}: flows fill it ({', '.join(f.name for f in fl)}) and nothing drains it, so in the model "
                f"it can only grow. If what is in it leaves (is finished, expires, is thrown away), give it that outflow "
                f"(flows: {{<name>: {{from: {st.name}}}}}); if it is a running total that by its nature never drains "
                f"(spent so far, kept so far), say so: cumulative: true",
                st.where, f"stock.{st.name}")
    for a in spec.auxiliaries.values():
        if not a.driven_by and not a.exogenous and spec.setter_of(a.name) is None and a.equation is None:
            say("auxiliary-without-causes",
                f"auxiliary {a.name}: nothing drives it and it is not marked as an input from outside, so the model "
                f"cannot say why it changes. Name what it is worked out from (driven-by: [+stock.x, ...]), or, if "
                f"nothing in the model moves it (the weather, a price, a constant), say so: exogenous: true",
                a.where, f"auxiliary.{a.name}")


def depends_on(spec: Spec, f, stock: str, seen: frozenset = frozenset()) -> bool:
    """Whether a flow's rate follows the stock, directly or through an auxiliary that does."""
    for r in f.driven_by:
        if r.kind == "stock" and r.name == stock:
            return True
        if r.kind == "auxiliary" and r.name not in seen and r.name in spec.auxiliaries:
            if depends_on(spec, spec.auxiliaries[r.name], stock, seen | {r.name}):
                return True
    return False
