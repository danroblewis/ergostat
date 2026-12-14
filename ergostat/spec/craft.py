"""The craft of a model (docs/MODELLING-WELL.md's review checklists): what makes each diagram look the way a
professional in its discipline would have drawn it, beyond being correct. ``check`` says each as a **note** (level
``note``): never an error, never counted with the findings, but work for the modelling subsystem like any finding
(``numbers/requests.py``), each with the part it is about and why.

- ``no-description``: a stock, flow, auxiliary, parameter, goal, block, materialization or agent with no description (the
  diagrams show nothing when a reader clicks it);
- ``no-equation``: a flow between two stocks with no equation nor declared rate (replayed, never projected);
- ``collector-undescribed``: a sensor that reads the outside (``run:``, ``query:``) with no description (the Blocks
  view titles the collector with its command);
- ``event-names-mixed``: a materialization whose events are not all ``MATERIALIZATION.verb-past`` (not one with a
  ``query:`` reading more than its ids: its kinds of event name an outside log's, which ergostat does not name);
- ``queue-goal-tolerance``: a goal served by a block that takes the items its stock counts, with a tolerance (or a
  setpoint above 0) that lets items wait unseen, since the block runs only while the goal is off;
- ``schedule-removed``: a machine block with ``every:`` or ``cron:``, no ``takes:`` or ``on:``, and a ``goal:``: the
  goal's implied controller commands it, so the clock never starts it (the engine's ``_plan``): it runs only while the
  goal is off. Said by check only: it raises no modelling request (``numbers/requests.py``, ``NOT_MODELLING``);
- ``process-not-identified``: a goal whose ``process:`` has no ``identified:``, a claim nobody measured;
- ``onoff-no-hysteresis``: an ``onoff`` block (written, or implied by a block's ``goal:``) with no ``until:``, on a goal
  with an inequality (``<=``, ``>=``): it releases exactly at the threshold, so the next small disturbance turns it on
  again. ``until:`` past the threshold is the hysteresis band; so is the goal's ``tolerance:`` (it turns on past the
  setpoint by more than the tolerance, and off back within the setpoint), so a goal with one is not noted, nor a stock
  held at ``<= 0`` (a queue held empty: it releases once empty, and there is nothing below 0 to release at).

Placing agents (MODELLING-WELL.md, *Placing agents*; ``spec/placement.py``), advisory, never sent to modelling:

- ``agent-unrelated-blocks``: an AI agent one of whose blocks shares no item, stock, flow, goal or block with the others
  it fills: noise in its context;
- ``agent-over-capacity``: an agent whose blocks that take work may ask for more runs at once than its ``at-once``.

Aggregate, not per object (a system dynamics model is not a discrete-event simulation; MODELLING-WELL.md §1): each
suggests a refactor and never proposes removing anything (quiet is not absent: ``numbers/exercised.py``).

- ``one-object-stock``: a stock that can only be 0 or 1 because it reads one object's state: a ``materialization:`` sensor
  whose ``where:`` pins the materialization's whole key (or its ``id``), so one object at most matches; or, where the sensor
  is a command, a query or a daemon whose structure says nothing, a record that has read only 0 and 1. The record
  must not have read it past 1 over a meaningful span, and the extreme-conditions runs (``numbers/extremes.peaks``)
  must not push it past 1: a **dormant** stock (empty most of the time, filling when a valve fails) can, and is not
  noted. With no record yet it is said from its structure alone, the record "not judged yet";
- ``trickle-flow``: a measured flow through which fewer than ``FEW`` units pass in its window (its stock's turnover
  time, or the time its sensor reads the rate over, whichever is longer; an hour when there is neither): mostly noise,
  so no rate law can be identified from it. Only from the record (``numbers/perobject.py``); a flow the record has
  not moved is ``not-exercised``, not this, and a rare flow read over a long enough ``over:`` is not one;
- ``one-object-loop``: a goal holding a one-object stock, and the blocks it gates: a loop around one object's 0/1.

Parts a template made are left out: they are changed only through the instance's ``with:`` or the template."""

from __future__ import annotations

import re

from .ir import Spec
from .ir import template_made as _made

CODES = ("no-description", "no-equation", "collector-undescribed", "event-names-mixed",
         "queue-goal-tolerance", "schedule-removed", "process-not-identified", "onoff-no-hysteresis",
         "one-object-stock", "trickle-flow", "one-object-loop", "agent-unrelated-blocks", "agent-over-capacity")
PER_OBJECT = ("one-object-stock", "trickle-flow", "one-object-loop")   # judged on the record too (numbers/perobject.py)
IRREGULAR = {"done", "sent", "made", "taken", "begun", "written", "given", "run", "set", "put", "read", "seen", "found",
             "held", "kept", "left", "lost", "met", "paid", "sold", "told", "won", "built", "bought", "brought", "caught",
             "chosen", "drawn", "driven", "fallen", "frozen", "got", "gotten", "grown", "hidden", "known", "led", "lit",
             "meant", "overridden", "proven", "quit", "risen", "shown", "shut", "spent", "split", "spread", "stood",
             "struck", "stuck", "swept", "thought", "thrown", "withdrawn", "cut", "hit", "shed", "dealt", "ran", "went", "broke",
             "came", "gave", "took", "wrote", "rose", "fell", "sat", "spoke", "chose", "drove", "began", "grew", "knew"}




def _said(x) -> bool:
    return bool((getattr(x, "description", "") or "").strip())


def past(verb: str) -> bool:
    """A verb (the last word of an event type) in the past tense, as far as its spelling says."""
    return any(w.endswith("ed") or w in IRREGULAR or (w.endswith("en") and len(w) > 5) for w in verb.lower().split("-"))


def canonical(kind: str, event: str, state: str) -> str:
    """The event type a move into ``state`` reads best as: the materialization, then the state (when it reads as a past tense),
    else the event's own verb made the materialization's."""
    tail = event.split(".")[-1]
    verb = state if past(state) else tail
    return f"{kind}.{verb}"


def event_forms(spec: Spec, kind: str) -> list[tuple[str, str, str]]:
    """The events of a materialization not written ``MATERIALIZATION.verb-past``: ``(event, state, the name it reads best as)``."""
    k = spec.items[kind]
    out = []
    for ev, st in k.on.items():
        head, _, tail = ev.rpartition(".")
        if ev in getattr(k, "formerly", {}):
            continue                                        # kept for the record's sake: renamed already
        if head == kind and past(tail):
            continue
        out.append((ev, st, canonical(kind, ev, st)))
    return out


def notes(spec: Spec, say) -> None:
    """Every craft note: ``say(code, message, where, about)``."""
    for _sec, kind, table in (("stocks", "stock", spec.stocks), ("flows", "flow", spec.flows),
                             ("auxiliaries", "auxiliary", spec.auxiliaries), ("parameters", "parameter", spec.parameters),
                             ("goals", "goal", spec.goals), ("blocks", "block", spec.blocks),
                             ("materializations", "materialization", {n: k for n, k in spec.items.items() if not n.startswith("ergostat.")}),
                             ("agents", "agent", spec.agents)):
        for n, x in table.items():
            if _made(x) or _said(x) or getattr(x, "implied", False):
                continue
            say("no-description", f"{kind} {n}: no description, so the diagrams show nothing when a reader clicks it: "
                f"one line a newcomer can read without the YAML, in the world's words"
                + (" (for a flow, what decides it)" if kind == "flow" else ""), getattr(x, "where", None), f"materializations.{n}" if kind == "materialization" else f"{kind}.{n}")
    for n, f in spec.flows.items():
        if _made(f) or not (f.source and f.target) or f.equation is not None or f.rate is not None:
            continue
        say("no-equation", f"flow {n}: from {f.source} to {f.target} with no equation, so it is only what its sensor "
            f"reads: it can be replayed, never projected or asked what if, and the loops through it have a sign but no "
            f"size. Write the rate as the decision rule (a first-order outflow: stock.{f.source} / time-in-{f.source})",
            f.where, f"flow.{n}")
    for table, kind in ((spec.stocks, "stock"), (spec.flows, "flow"), (spec.auxiliaries, "auxiliary")):
        for n, x in table.items():
            if _made(x):
                continue
            for s in x.sensors.values():
                if (s.commands or s.query) and not (s.description or "").strip():
                    say("collector-undescribed", f"{kind} {n}: its sensor {s.name} reads the outside "
                        f"({'a command' if s.run else 'a daemon' if s.daemon else 'a query'}) with no description, so the "
                        f"Blocks view titles the "
                        f"collector with its command: say what it reads in 40 characters or fewer", s.where or x.where,
                        f"{kind}.{n}")
    for kind, k in spec.items.items():
        if kind.startswith("ergostat.") or _made(k) or not k.on or getattr(k, "query_open", False):
            continue                                 # (an open query: its kinds name an outside log's, not ergostat's)
        odd = event_forms(spec, kind)
        if odd:
            said = ", ".join(f"{e} → {c}" for e, _, c in odd[:6]) + ("…" if len(odd) > 6 else "")
            say("event-names-mixed", f"materialization {kind}: {len(odd)} of its {len(k.on)} event types are not {kind}.verb-past "
                f"(the materialization, then what happened): {said}", k.where, f"materializations.{kind}")
    for n, b in spec.blocks.items():
        by = [c.name for c in spec.commanders_of(n) if c.implied]
        if _made(b) or not (b.every or b.cron) or not b.machine or not by or b.takes or b.on:
            continue
        say("schedule-removed", f"block {n}: its {'every: ' + format(b.every, 'g') + 's' if b.every else 'cron:'} is "
            f"no schedule: its goal: {b.goal} puts {by[0]} in front of it, and the clock never starts a commanded block, "
            f"so it runs only while {b.goal} is off. To run it on its clock whatever the goal reads, read the goal "
            f"instead (in: goal.{b.goal})", b.where, f"block.{n}")
    for n, b in spec.blocks.items():
        g = spec.goals.get(b.params.get("goal")) if b.type == "onoff" else None
        if g is None or _made(b) or b.params.get("until") or g.hold.op not in ("<=", "<", ">=", ">") or g.tolerance > 0:
            continue                                 # (a tolerance is a band already: on past it, off back at the setpoint)
        lo = g.hold.op.startswith("<")
        v = g.hold.value
        if lo and v <= 0 and g.of.kind == "stock":
            continue                                 # (a queue held empty: off once it is empty, nothing below 0 to release at)
        past = v - (abs(v) * 0.2 or 1) if lo else v + (abs(v) * 0.2 or 1)
        ex = f"until: \"{'<=' if lo else '>='} {past:g}\""
        who = [r.name for r in b.outputs.get("out", []) if r.kind == "block"] if b.implied else []
        on = (f"block {', '.join(who)}: its goal: {g.name} runs it through the implied {n}, which" if who
              else f"block {n}: an onoff on goal {g.name} that")
        say("onoff-no-hysteresis", f"{on} has no until:, so it turns off exactly at the threshold ({g.hold}) and the next "
            f"small disturbance turns it on again (chattering). Give it a release point past the threshold, the "
            f"hysteresis band: {ex} on {who[0] if who else n}, or a tolerance: on goal {g.name}", b.where, f"block.{who[0] if who else n}")
    for n, g in spec.goals.items():
        if _made(g):
            continue
        proc = g.process or {}
        if proc and not proc.get("identified"):
            said = ", ".join(f"{a}: {b:g}" for a, b in proc.items() if a in ("gain", "tau", "theta") and isinstance(b, int | float))
            say("process-not-identified", f"goal {n}: its process ({said or 'as written'}) "
                f"was not identified from the record (no identified:), so a control engineer takes a guess at its word. "
                f"Leave it out until ergostat identify (or a step test) gives it", g.where, f"goal.{n}")
        st = spec.stocks.get(g.of.name) if g.of.kind == "stock" else None
        if st is None:
            continue
        counted = _states_counted(st)
        takers = [b for b in spec.blocks.values() if b.takes and b.goal == n and counted.get(b.takes.kind, set()) &
                  set(b.takes.at)]
        if not takers:
            continue
        above = g.hold.op in ("<=", "<") and g.hold.value > 0
        if g.tolerance > 0 or above:
            why = (f"a tolerance of {g.tolerance:g}" if g.tolerance > 0 else "") + \
                (" and " if g.tolerance > 0 and above else "") + (f"a setpoint of {g.hold.value:g}" if above else "")
            say("queue-goal-tolerance", f"goal {n}: {', '.join(b.name for b in takers)} take{'s' if len(takers) == 1 else ''} "
                f"the items {st.name} counts and run{'s' if len(takers) == 1 else ''} only while the goal is off, so with "
                f"{why} items wait unseen before anyone looks. Hold a queue at \"<= 0\" with tolerance: 0; a tolerance "
                f"belongs on a level", g.where, f"goal.{n}")
    alike: dict[tuple, list[str]] = {}               # two materializations that may be one: the redesigner's to judge
    for n, k in spec.items.items():
        if n.startswith("ergostat.") or _made(k) or not k.key or len(k.states) < 2:
            continue
        alike.setdefault((tuple(k.key), tuple(sorted(k.states)), tuple(sorted(k.declared or {}))), []).append(n)
    for (key, states, _), ns in alike.items():               # (the same key, states and fields: one lifecycle)
        for n in ns[1:]:
            say("materializations-alike", f"materialization {n}: the same key ({', '.join(key)}) and the same states "
                f"({', '.join(states)}) and fields as {ns[0]}: one thing's lifecycle, perhaps, seen as two materializations. Merged, "
                f"its chain and its system are one (modelling does not merge them: a redesign may)",
                spec.items[n].where, f"materializations.{n}")
    from . import placement
    placement.notes(spec, say, _made)                # where agents go: shared context, capacity (spec/placement.py)
    per_object(spec, say)


def ours(name: str, x) -> bool:
    """A part ergostat declares (``ergostat.*``), or one a template made: never noted as per object."""
    return name.startswith("ergostat.") or _made(x) or any(s.builtin for s in getattr(x, "sensors", {}).values())


def pinned(spec: Spec, st) -> tuple[str, dict] | None:
    """A stock that counts one object: its ``materialization:`` sensor counts (``measure: count``) items whose ``where:`` pins
    the materialization's whole key (each field one value), or its ``id``. ``(materialization, the pinned fields)``, else None."""
    for s in st.sensors.values():
        q = s.items or {}
        if not q.get("kind") or q.get("entering") or q.get("leaving") or (q.get("measure") or "count") != "count":
            continue
        k = spec.items.get(str(q["kind"]))
        where = {f: (v[0] if isinstance(v, list) and len(v) == 1 else v) for f, v in (q.get("where") or {}).items()}
        one = {f: v for f, v in where.items() if v is not None and not isinstance(v, list | dict)}
        key = [str(f) for f in (getattr(k, "key", None) or [])] if k is not None else []
        if key and all(f in one for f in key):
            return str(q["kind"]), {f: one[f] for f in key}
        if "id" in one:
            return str(q["kind"]), {"id": one["id"]}
    return None


def opaque(st) -> bool:
    """A stock read by a command, a query, a daemon or by hand: what it counts is not in the model."""
    return bool(st.sensors) and not any(s.items or s.changes for s in st.sensors.values())


def _one(kind: str, at: dict) -> str:
    return ", ".join(f"{f} {v}" for f, v in at.items()) if at else kind


def per_object(spec: Spec, say, judged: dict | None = None) -> None:
    """``one-object-stock``, ``trickle-flow`` and ``one-object-loop``. ``judged`` is the record's and the extreme
    conditions' word (``numbers/perobject.judge``): ``{"stocks": {name: {...}}, "flows": {name: {...}}}``; None: the
    structure alone, so only a stock that pins one object is said, its record "not judged yet"."""
    judged = judged or {}
    by_stock = judged.get("stocks") or {}
    flagged: dict[str, str] = {}
    for n, st in spec.stocks.items():
        if ours(n, st):
            continue
        pin, j = pinned(spec, st), by_stock.get(n)
        if pin is None and not (j and j.get("opaque")):
            continue
        if j is not None and not j.get("one"):
            continue                                 # read past 1, or pushed past it: an aggregate, or dormant
        kind, at = pin if pin else ("", {})
        what = (f"its sensor counts {plural(kind)} where {_one(kind, at)}: one {kind} at most, so it is 0 or 1"
                if pin else "its sensor reads the outside, and the record has read only 0 and 1")
        rec = (j or {}).get("record") or "the record: not judged yet (no readings over a meaningful span)"
        ext = (j or {}).get("extremes") or "the extreme-conditions runs: not judged yet"
        many = plural(kind) if kind else "the objects"
        flagged[n] = kind or "object"
        say("one-object-stock", f"stock {n}: one object's state, not a quantity: {what}; {rec}; {ext}. A stock-and-flow "
            f"model aggregates: count across objects instead, e.g. \"Deployments short of their desired replicas\" "
            f"rather than \"ready pods of X\" ({many} off target: the same sensor without "
            f"{' and '.join(at) or 'the pin'} in where:, and the state or field that says off target), held by a goal "
            f"\"<= 0\" with a valve that takes each short one (takes:)", st.where, f"stock.{n}")
    for n, x in sorted((judged.get("flows") or {}).items()):
        f = spec.flows.get(n)
        if f is None or ours(n, f):
            continue
        say("trickle-flow", f"flow {n}: a trickle: {x['says']}, so its readings are mostly noise and no rate law can "
            f"be identified from them. Read it over a longer time (over: on its sensor), merge it with its sibling "
            f"flows{' (' + ', '.join(x['siblings']) + ')' if x.get('siblings') else ''} into one flow of the same "
            f"stock, or treat each one as an event that starts a decision (a block with on:) rather than a rate",
            f.where, f"flow.{n}")
    for n, g in spec.goals.items():
        if _made(g) or n.startswith("ergostat.") or g.per or g.of.kind != "stock" or g.of.name not in flagged:
            continue
        gated = sorted(b.name for b in spec.blocks.values() if not _made(b) and not b.implied and (b.goal == n or b.params.get("goal") == n))
        kind = flagged[g.of.name]
        say("one-object-loop", f"goal {n}: holds {g.of.name}, one {kind}'s 0 or 1"
            + (f", and gates {', '.join(gated)}" if gated else "")
            + f": a loop around one object, one more for each object like it. Hold the count of {plural(kind)} off "
            f"target instead (one stock across them, the goal \"<= 0\"), and let one valve act on each one off target",
            g.where, f"goal.{n}")


def _states_counted(st) -> dict[str, set[str]]:
    """The materializations and states a stock's sensors count (``materialization: K, state: S``, a list of states too)."""
    out: dict[str, set[str]] = {}
    for s in st.sensors.values():
        it = s.items or {}
        if it.get("kind") and it.get("state") and it.get("measure", "count") == "count":
            states = it["state"] if isinstance(it["state"], list) else [it["state"]]
            out.setdefault(str(it["kind"]), set()).update(str(x) for x in states)
    return out


def plural(word: str) -> str:
    """A materialization's name as the unit of what a stock of it counts: alert → alerts, inquiry → inquiries."""
    w = word.strip()
    if not w:
        return w
    if re.search(r"[^aeiou]y$", w):
        return w[:-1] + "ies"
    if re.search(r"(s|x|z|ch|sh)$", w):
        return w + "es"
    return w + "s"
