"""What a change asked for on the Query page would do, worked out before anything is written (the owner, 2026-12-06:
"a TENTATIVE change: the page shows what would happen if the change were made, so approving or denying in the Inbox has
real context ... only certain changes can be simulated ... whatever would be possible to simulate would be a net
benefit"; and "the big benefit of having models and simulations is to test if there would be awful outcomes, or our
intended outcomes").

Each preview says how it was got, in words, since two kinds are not alike:

- **exact** (the record, worked out again): a goal's setpoint tried on its own readings over the window (``goal_past``:
  how often and how long it would have been off, beside how often it was); a materialization's field given a type, its
  objects folded again from their events into a scratch copy of the materialization (``refold``: the events the new type
  would refuse, the objects that would come out different, the values that do not fit). Nothing is estimated: the
  record is the record.
- **simulated** (the model, run ahead): a goal's setpoint, a parameter, a declared law's parameter, the loops running
  (``simulate``: ``numbers/closedloop.py``'s closed-loop projection and its Monte Carlo). Before and after start from
  the same state and draw the same numbers (common random numbers: one seed for both), in several scenarios, the awful
  ones included (arrivals three times what they are, an outage of the blocks that take items, costs three times what
  they are); a table of the goals per scenario. Beside every simulated preview, how far today's model can be trusted
  (``honesty``): its replay of the last week against what happened.

Nothing here writes anything: the change itself goes through the model-change machinery (``numbers/improve.submit``)."""

from __future__ import annotations

import copy
import math
import time

from ..durations import human as dur

WINDOW = 86400.0             # the past a goal's setpoint is tried on, at most (the record's, when shorter)
POINTS = 288                 # readings of the goal's part over that window (five minutes each over a day)
REFOLD_MOST = 300            # objects folded again, at most (the newest)
WEEK = 7 * 86400.0           # the record today's model is held against (honesty)
RUNS = 24                    # Monte Carlo runs a scenario, before and after alike
SCENARIO_BUDGET = 6.0        # seconds of wall time each run of a scenario may take
SEED = 20261206
SIMULATED = "simulated"
EXACT = "exact"


def _num(v: float) -> str:
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "–"
    return f"{v:.3g}" if abs(v) < 1000 else f"{v:,.0f}"


# ---- exact: a goal's setpoint on its own readings

def _stretches(vals: list, times: list, goal, setpoint) -> tuple[int, float, int]:
    """How often (each time it turned off) and how long (seconds) the goal reads off over these readings, with the
    engine's own hysteresis (``Goal.status``), and how many readings there were."""
    was_off, turned, off_s, n = False, 0, 0.0, 0
    step = (times[1] - times[0]) if len(times) > 1 else 0.0
    hold = copy.copy(goal)
    hold.hold = setpoint
    for v in vals:
        if v is None:
            continue
        n += 1
        off = hold.status(float(v), was_off) == "off"
        if off and not was_off:
            turned += 1
        if off:
            off_s += step
        was_off = off
    return turned, off_s, n


def goal_past(p, spec, name: str, setpoint, window: float = WINDOW, now: float | None = None) -> dict:
    """Goal ``name`` held at ``setpoint`` (a ``Setpoint``) over the last ``window`` of its own readings, beside as it is
    written: ``{how: exact, readings, window, now: {off, seconds}, then: {off, seconds}, said}``."""
    from ..numbers import observe as ob
    g = spec.goals[name]
    until = now or time.time()
    oldest = min((t for t in (p.events.first_time(), p.measurements.first_time()) if t), default=None)
    since = max(until - window, oldest) if oldest and oldest < until else until - window
    grid = ob.Grid(since, until, POINTS)
    data = ob.measured(p, grid)
    ref = str(g.of)
    vals = data.values.get(ref) or []
    times = grid.times()
    a_off, a_s, n = _stretches(vals, times, g, g.hold)
    b_off, b_s, _ = _stretches(vals, times, g, setpoint)
    span = until - since
    if not n:
        said = (f"goal {name} has no readings of {ref} in the last {dur(span)}: what it would have done cannot be worked "
                f"out from the record")
    else:
        said = (f"held at {setpoint}, goal {name} would have been off {b_off} time{'s' * (b_off != 1)} in the last "
                f"{dur(span)} ({dur(b_s)} off in all); as written ({g.hold}) it was off {a_off} time{'s' * (a_off != 1)} "
                f"({dur(a_s)} off)")
    return {"how": EXACT, "goal": name, "part": ref, "readings": n, "window": span,
            "was": {"setpoint": str(g.hold), "off": a_off, "seconds": a_s},
            "would": {"setpoint": str(setpoint), "off": b_off, "seconds": b_s}, "said": said}


# ---- exact: a materialization's field typed, its objects folded again

def _typed_kind(kind, field_name: str, type_text: str):
    """A scratch copy of materialization ``kind`` with ``field_name`` declared of ``type_text`` (its fold and the rest kept)."""
    from ..spec import fields as fl
    k = copy.copy(kind)
    declared = dict(getattr(kind, "declared", None) or {})
    t = fl.parse_type(type_text)
    was = declared.get(field_name)
    declared[field_name] = copy.copy(was) if was is not None else fl.Field(field_name, t)
    declared[field_name].type = t
    k.declared = declared
    return k


def refold(p, spec, materialization: str, field_name: str, type_text: str, window: float = WINDOW,
           now: float | None = None, most: int = REFOLD_MOST) -> dict:
    """Materialization ``materialization``'s objects changed in the last ``window`` (the newest ``most``), each folded again from
    its events as written and with ``field_name`` of ``type_text``, both into scratch copies (the record and the item
    index are not touched): the events the type would refuse (a value not of it refuses its whole event), the objects
    that would come out different, and the values of the field that do not fit, a few of them shown."""
    from ..spec import fields as fl
    from ..spec import items as its
    kind = spec.items.get(materialization)
    if kind is None:
        raise ValueError(f"no materialization {materialization}")
    t = fl.parse_type(type_text)
    new = _typed_kind(kind, field_name, type_text)
    until = now or time.time()
    _, latest = its.in_states_page(p.events, spec, materialization, n=most)       # the newest first
    ids = [i.id for i in latest if i.last >= until - window]
    folded = refused = differ = misfit = 0
    shown: list[str] = []
    reasons: list[str] = []
    for i in ids:
        evs = its.events_for(p.events, kind, i, spec=spec)
        if not evs:
            continue
        a = its.fold(i, evs, kind)
        b = its.fold(i, evs, new)
        folded += 1
        v = a.fields.get(field_name)
        if v is not None and not t.fits(v):
            misfit += 1
            if len(shown) < 5:
                shown.append(f"{i}: {str(v)[:40]!r}")
        extra = len(b.refused) - len(a.refused)
        if extra > 0:
            refused += extra
            for r in b.refused[len(a.refused):][:1]:
                if len(reasons) < 3 and r.get("why"):
                    reasons.append(str(r["why"])[:120])
        if a.fields != b.fields or a.state != b.state:
            differ += 1
    kept = folded - differ
    said = (f"{materialization}.{field_name} as {t}: of its {folded} object{'s' * (folded != 1)} changed in the last "
            f"{dur(window)}, folded again from their events, {kept} come out the same and {differ} differ; "
            f"{refused} event{'s' * (refused != 1)} would be refused (a value not of the type refuses its event)"
            + (f"; {misfit} hold a value that is not {t} today ({', '.join(shown)})" if misfit else
               f"; every value it holds today is {t}" if folded else ""))
    return {"how": EXACT, "materialization": materialization, "field": field_name, "type": str(t), "objects": folded,
            "same": kept, "differ": differ, "refused": refused, "misfit": misfit, "examples": shown,
            "why_refused": reasons, "said": said}


# ---- simulated: the loops running ahead, before and after, in scenarios

def scenarios(spec, data) -> list[dict]:
    """The scenarios a simulated preview is run in: as things are, then the awful ones the model can say anything of
    (each said, or why it is left out): arrivals three times what they are (each inflow from outside no block moves);
    an outage (each block that takes items failing nearly every run); a cost spike (each flow or auxiliary counted in
    money three times what it is)."""
    from ..numbers import closedloop as cl
    act = cl.actuated(spec)
    inflows = [f"flow.{n}" for n, f in spec.flows.items() if f.source is None and f.target and f.equation is None
               and f"flow.{n}" not in act and any(v is not None for v in (data.values.get(f"flow.{n}") or []))]
    takers = [b for b, x in spec.blocks.items() if x.takes]
    money = [f"flow.{n}" for n, f in spec.flows.items() if _money(f.unit) and f.equation is None and f"flow.{n}" not in act]
    out = [{"name": "as things are", "whatif": {}}]
    out.append({"name": "arrivals ×3", "whatif": {r: "x3" for r in inflows}} if inflows else
               {"name": "arrivals ×3", "left_out": "the model has no inflow from outside that no block moves"})
    out.append({"name": "an outage", "whatif": {f"block.{b}.failure": "0.95" for b in takers}} if takers else
               {"name": "an outage", "left_out": "no block takes items, so none can fail its runs here"})
    out.append({"name": "a cost spike ×3", "whatif": {r: "x3" for r in money}} if money else
               {"name": "a cost spike ×3", "left_out": "no flow in the model is counted in money"})
    return out


def _money(unit: str | None) -> bool:
    u = (unit or "").lower()
    return any(w in u for w in ("$", "usd", "dollar", "cost", "eur"))


def honesty(p, spec, now: float | None = None) -> dict:
    """How far today's model can be trusted: its replay of the last week (or the record, when shorter) against what
    happened, the scaled error (``nmse``: 0 follows the record exactly, 1 no better than its mean) and R²."""
    from ..numbers import observe as ob
    from ..numbers import proposals as pr
    from ..numbers import simulate as sim
    until = now or time.time()
    oldest = min((t for t in (p.events.first_time(), p.measurements.first_time()) if t), default=None)
    since = max(until - WEEK, oldest) if oldest and oldest < until else until - WEEK
    data = ob.measured(p, ob.Grid(since, until, 336))
    got = pr._total(spec, data, sim.plan(spec))
    tot = got.get("total") or {}
    nmse, r2 = tot.get("nmse"), tot.get("r2")
    if nmse is None:
        said = (f"honesty: not known: nothing the model works out is measured over the last {dur(until - since)}, so "
                f"what it simulates is not checked against the record")
    else:
        word = "close" if nmse < 0.25 else "rough" if nmse < 1 else "poor: no better than the mean"
        said = (f"honesty: today's model replays the last {dur(until - since)} with a scaled error of {_num(nmse)} "
                f"({word}; 0 follows the record exactly, 1 is no better than its mean)"
                + (f", R² {_num(r2)}" if r2 is not None else ""))
    return {"window": until - since, "nmse": nmse, "r2": r2, "said": said}


def simulate(p, spec, tried: dict[str, str], runs: int = RUNS, seed: int = SEED, now: float | None = None,
             budget: float = SCENARIO_BUDGET) -> dict:
    """The change ``tried`` (``closedloop.parse_whatif``'s words: ``goal.NAME``, ``block.NAME.PARAMETER``, a parameter's
    name) run ahead with the loops running, before and after, in each scenario (``scenarios``), the same start and the
    same draws for both (one seed: common random numbers). ``{how: simulated, horizon, runs, scenarios: [{name, goals:
    [{goal, before, after}], left_out?}], honesty, notes}``; each goal's before and after: the chance it is off at the
    horizon and the hours off expected."""
    from ..numbers import closedloop as cl
    from ..numbers import observe as ob
    from ..numbers import proposals as pr
    from ..numbers import sensitivity as sens
    from ..numbers import simulate as sim
    until = now or time.time()
    trust = honesty(p, spec, until)
    if not cl.has_controllers(spec):
        return {"how": SIMULATED, "scenarios": [], "honesty": trust, "notes": [
            "the model has no controller to run ahead, so nothing is simulated with the loops running"]}
    grid = ob.reference(p, until)
    data = ob.measured(p, grid)
    params_after, other_after = cl.parse_whatif(spec, tried)
    moved = pr.what_if(spec, params_after) if params_after else {}
    models = cl.identify(p, spec, data)
    start = cl.start_of(p, spec, until)
    base_pl = sim.plan(spec)
    run = sim.replay(spec, data, base_pl)
    horizon = sim.horizon_of(run, grid.until - grid.since)
    points = 24
    est = sens.estimates(p, spec)
    out, notes = [], []
    shown = goals_shown(spec, tried)
    for sc in scenarios(spec, data):
        if sc.get("left_out"):
            out.append({"name": sc["name"], "left_out": sc["left_out"], "goals": []})
            continue
        try:
            _, w_before = cl.parse_whatif(spec, dict(sc["whatif"]))
            _, w_after = cl.parse_whatif(spec, {**sc["whatif"], **{k: v for k, v in tried.items() if k not in params_after}})
        except cl.WhatIfError as e:
            out.append({"name": sc["name"], "left_out": str(e), "goals": []})
            continue
        before = cl.risk(spec, data, run, horizon, points, models, start, est, None, "hold", w_before, runs, seed, budget)
        after = cl.risk(spec, data, run, horizon, points, models, start, est, moved or None, "hold", w_after, runs, seed,
                        budget)
        rows = []
        for g in shown:
            b, a = (before.get("goals") or {}).get(g), (after.get("goals") or {}).get(g)
            if b is None and a is None:
                continue
            rows.append({"goal": g, "before": _goal_said(b), "after": _goal_said(a)})
        for got in (before, after):
            if got.get("stopped"):
                notes.append(f"{sc['name']}: {got['stopped']}")
        out.append({"name": sc["name"], "goals": rows, "runs": min(before.get("made") or 0, after.get("made") or 0),
                    "invalid": [before.get("invalid") or 0, after.get("invalid") or 0]})
    return {"how": SIMULATED, "horizon": horizon, "runs": runs, "seed": seed, "scenarios": out, "honesty": trust,
            "notes": notes}


def goals_shown(spec, tried: dict) -> list[str]:
    """The goals a simulated preview's table shows: the model's own, not ergostat's bookkeeping (modelling's, which
    holds the model, not the work), unless the change is to one of them."""
    from ..spec.ir import modelling_systems
    own = modelling_systems(spec)
    named = {k[5:] for k in tried if k.startswith("goal.")}
    got = [g for g, x in spec.goals.items() if g in named or not (x.system and (x.system in own or
                                                                              x.system.split(".")[0] in own))]
    return got or list(spec.goals)


def _goal_said(x: dict | None) -> dict | None:
    if not x:
        return None
    return {"p_off": round(float(x.get("p_off_end") or 0.0), 3), "hours_off": round(float(x.get("expected_off") or 0.0), 3)}


# ---- the previews in words, as the conversation shows them (Markdown: the Transcript draws it)

def _cell(x: dict | None) -> str:
    if not x:
        return "–"
    return f"{x['p_off']:.0%} off · {dur(x['hours_off'] * 3600.0) if x['hours_off'] > 0 else 'none'}"


def markdown(pv: dict) -> str:
    """A preview as the conversation shows it: what was got and how (exact or simulated, said first, in words), a table
    of the goals per scenario for a simulated one, and its honesty beside it."""
    if pv.get("how") == EXACT:
        return f"*Exact, from the record:* {pv['said']}."
    lines = [f"*Simulated, from the model:* the loops run ahead {dur(pv['horizon']) if pv.get('horizon') else ''}, "
             f"before and after from the same start with the same draws ({pv.get('runs')} runs a scenario, one seed)."]
    for sc in pv.get("scenarios") or []:
        if sc.get("left_out"):
            lines.append(f"- {sc['name']}: not run ({sc['left_out']})")
            continue
        if not sc["goals"]:
            lines.append(f"- {sc['name']}: no goal is run ahead")
            continue
        lines.append("")
        lines.append(f"| {sc['name']} | before | after |")
        lines.append("|---|---|---|")
        for r in sc["goals"]:
            lines.append(f"| {r['goal']} | {_cell(r['before'])} | {_cell(r['after'])} |")
    lines += [f"- {n}" for n in pv.get("notes") or []]
    if pv.get("honesty"):
        lines.append("")
        lines.append(f"*{pv['honesty']['said'][0].upper() + pv['honesty']['said'][1:]}.*")
    return "\n".join(lines)
