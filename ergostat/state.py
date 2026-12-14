"""What we believe is true now, estimated from the record with the model.

- A stock's value is the latest reading of a sensor that measures it (unmeasured: unknown).
- A flow's rate (per hour, over the window) is its sensor's latest reading when one measures it;
  otherwise the amounts its valve opened, summed; a disturbance nothing measures is estimated
  from what its stock did that the known flows do not explain.
- A loop is open (it cannot close), unknown (no reading yet), holding (within its setpoint, give or
  take its tolerance) or off.
- A stock's residual is the change its readings show minus the change its known flows explain.
  When an estimated disturbance pushes that stock, the residual is what the disturbance is
  estimated from; otherwise it is unexplained."""

from __future__ import annotations

import threading
import time

from .durations import human
from .spec.goal_per import cascade_setpoint as per_setpoint
from .spec.goal_per import says as per_says
from .spec.goal_per import worst as per_worst
from .spec.ir import OWN_TEMPLATES, upkeep_of
from .spec.observer import opted, shown_stale
from .spec.runitems import RUN

WINDOW = 3600.0
STALE_RUNS = 3          # a reading older than this many of its agent's periods is stale



def crossings_of(project, loop: str, since: float, until: float) -> list[dict]:
    """A loop's crossings in a span, and the last one before it (whether it was off when the span
    began): never every crossing of the whole record."""
    from .spec.materializations import query
    before = query(project, "loop.*", n=1, item=loop, until=since - 1e-6, unvoided=True)
    return before + query(project, "loop.*", n=None, item=loop, since=since, until=until, unvoided=True)


def _crossings(project, loops: list[str], since: float, until: float) -> dict[str, list[dict]]:
    """``crossings_of`` for each of several loops, read together (from the item index's ``marks``)."""
    from .spec.materializations import query
    got = {lp: query(project, "loop.*", n=1, item=lp, until=since - 1e-6, unvoided=True) for lp in loops}
    for e in query(project, "loop.*", n=None, since=since, until=until, unvoided=True):
        if e.get("item") in got:
            got[e["item"]].append(e)
    return got


_BY: tuple = (None, 0, {})     # the model's sensors last asked of, how many, and each part's (what measures it)
_NEWEST = threading.local()    # while a snapshot is made: the store's newest reading of every series (``_latest``)


def _sensor_for(m, target: str) -> list:
    # (the cache is read once into ``got`` and replaced whole: another thread or model swapping it between the
    # check and the read cannot hand this call another model's sensors)
    global _BY
    got, sensors = _BY, m.sensors
    if got[0] is not sensors or got[1] != len(sensors):
        by: dict[str, list] = {}
        for s in sensors.values():
            by.setdefault(s.measures, []).append(s)
        got = (sensors, len(sensors), by)
        _BY = got
    return list(got[2].get(target, ()))


def _latest(project, series: str, at: float | None):
    """``measurements.latest(series, at)``: while a snapshot is made, from the store's ``newest()`` (read once for it)
    when that reading is at or before ``at``."""
    got = (getattr(_NEWEST, "got", None) or {}).get(series, ())
    if got and (at is None or got[0] <= at):
        return got
    return project.measurements.latest(series, at) if got or getattr(_NEWEST, "got", None) is None else None


def stock_value(project, stock: str, at: float | None = None) -> dict:
    m = project.model
    best = None
    for s in _sensor_for(m, stock):
        got = _latest(project, f"sensor/{s.name}", at)
        if got and (best is None or got[0] > best[0]):
            best = (got[0], got[1], s.name)
    if best is None:
        for kind in ("auxiliary", "stock", "flow"):         # no sensor: worked out live from its equations (livedyn.py)
            got = _latest(project, f"live/{kind}.{stock}", at)
            if got:
                return {"value": got[1], "at": got[0], "sensor": None, "live": True}
        return {"value": None, "at": None, "sensor": None}
    return {"value": best[1], "at": best[0], "sensor": best[2]}


def _range(project, series: str, since: float, until: float, sampled: bool = False) -> list[tuple[float, float]]:
    """``measurements.range`` (``sampled``: ``.sampled``) of a span: while a snapshot is made, from the window's raw
    readings it read together (``Measurements.ranges``), where they answer it alone, as the store would."""
    raw, span = getattr(_NEWEST, "raw", None), getattr(_NEWEST, "span", None)
    got = raw.get(series) if raw is not None and span[0] <= since and until <= span[1] else None
    if got is not None:
        rows = got if (since, until) == span else [x for x in got if since <= x[0] <= until]
        if not sampled or len(rows) <= 1200:              # (``sampled``'s own: its 600 points, twice)
            return rows
    m = project.measurements
    return m.sampled(series, since, until) if sampled else m.range(series, since, until)


def history(project, stock: str, since: float, until: float | None = None) -> list[tuple[float, float]]:
    pts = []
    for s in _sensor_for(project.model, stock):
        pts += (project.measurements.sampled(f"sensor/{s.name}", since, until) if until is None else
                _range(project, f"sensor/{s.name}", since, until, sampled=True))
    return sorted(pts)


def mean_rate(project, flow: str, t0: float, t1: float) -> float | None:
    """A measured flow's average rate per hour between ``t0`` and ``t1``. Each reading is a rate
    covering the time since the reading before it (the first in the window covers back to ``t0``),
    and the last one holds until ``t1``. Several sensors on one flow are averaged, not added. None
    when no sensor has a reading in the window."""
    rates = []
    for s in _sensor_for(project.model, flow):
        pts = _range(project, f"sensor/{s.name}", t0, t1)
        pts = [(t, r) for t, r in pts if t0 <= t <= t1]
        if not pts:
            continue
        if t1 - t0 <= 0:
            rates.append(pts[-1][1])
            continue
        total, prev = 0.0, t0
        for t, r in pts:
            total += r * (t - prev)
            prev = t
        total += pts[-1][1] * (t1 - prev)
        rates.append(total / (t1 - t0))
    return sum(rates) / len(rates) if rates else None


def counted(project, flow: str, t0: float, t1: float) -> float | None:
    """How many items a flow counted from the record moved between ``t0`` and ``t1``, as they moved
    (its readings, a rate over a trailing window, lag what happened): the replay's accounting basis."""
    spec = getattr(project.model, "spec", None)
    f = spec.flows.get(flow) if spec else None
    q = next((s.items for s in (f.sensors.values() if f else []) if s.items), None)
    if not q or q.get("kind") not in spec.items:
        return None
    from .spec import items as its
    if q.get("sum"):            # a field summed over the items moving (events-taken: each change's explained events)
        return float(sum(x for t, x in its.summed(project.events, spec, q, t0, t1) if t > t0))
    key, state, came = its.move_of(q)
    where = q.get("where") or {}
    return float(sum(1 for t in its.moved(project.events, spec, q["kind"], key, state, t0, t1, where, at=t1,
                                          came=its._arg(came)) if t > t0))


def moved(project, flow: str, t0: float, t1: float) -> float | None:
    """How much a measured flow moved between ``t0`` and ``t1``: what it counted, when it counts items;
    else from its readings, rates per hour."""
    got = counted(project, flow, t0, t1)
    if got is not None:
        return got
    r = mean_rate(project, flow, t0, t1)
    return None if r is None else r * (t1 - t0) / 3600.0


moved_count = counted       # (the snapshot's name for it: ``counted`` is a local there)


def stepped_by(spec, flow: str) -> str | None:
    """The built-in that steps a setting through ``flow`` (an ``integral`` or ``anneal``: a goal's ``adapt:`` or
    ``anneal:``), whose steps are the flow's."""
    for b in (spec.blocks.values() if spec is not None else ()):
        if b.type in ("integral", "anneal") and any(t.kind == "flow" and t.name == flow for t in b.targets()):
            return b.name
    return None


def setting_moved(project, block: str, t0: float, t1: float) -> float | None:
    """What a stepping block moved its setting by between ``t0`` and ``t1``: its output then less its output before
    (its first in the window, when it had none before)."""
    series = f"block/{block}"
    end = project.measurements.latest(series, t1)
    if end is None:
        return None
    was = project.measurements.latest(series, t0)
    if was is None:
        pts = _range(project, series, t0, t1)
        was = pts[0] if pts else None
    return None if was is None else end[1] - was[1]


def _discovered(project) -> list[dict]:
    """The structure finder's standing findings the Dynamics view draws, inferred (``discovery.drawable``); none when
    discovery is off or its materialization cannot be read now."""
    spec = getattr(project.model, "spec", None)
    if spec is None or "ergostat.discovery" not in spec.items:
        return []
    from .numbers import discovery as dv
    try:
        return dv.drawable(project, spec)
    except Exception:                                    # (a drawing never fails for a hint)
        return []


def snapshot(project, window: float = WINDOW, now: float | None = None) -> dict:
    """The state at ``now`` (default: now), over the window before it; a past ``now`` looks back. ``as_of``: the last
    event the record held as it was read (``seq``) and when the answer was made (``made``): how old it is. What it
    reads of the event log it reads from the item index's tables (``spec/materializations.py``), caught up once."""
    from .spec.itemindex import pinned
    newest = getattr(project.measurements, "newest", None)
    with pinned():
        _NEWEST.got = dict(newest()) if newest is not None else None
        try:
            return _snapshot(project, window, now)
        finally:
            _NEWEST.got = _NEWEST.raw = _NEWEST.span = None


def _snapshot(project, window: float, now: float | None) -> dict:
    from .spec.materializations import latest, openings, query, runs
    from .spec.materializations import opened as opened_in
    m = project.model
    seq = project.events.last_seq() if hasattr(project.events, "last_seq") else None
    live = now is None
    now = now or time.time()
    since = now - window
    oldest = min((t for t in (project.events.first_time(), project.measurements.first_time()) if t), default=None)
    start = max(since, oldest) if oldest else since    # every rate is over the time actually recorded
    hours = max(now - start, 60.0) / 3600.0
    stocks, flows, loops, residuals = {}, {}, {}, {}
    full: dict[str, list] = {}
    ranges = getattr(project.measurements, "ranges", None)    # the window's readings of every sensor, read together
    _NEWEST.raw, _NEWEST.span = (ranges(sorted(f"sensor/{s}" for s in m.sensors), start, now), (start, now)) if ranges \
        else (None, None)

    for name in m.stocks:
        v = stock_value(project, name, now)
        pts = full[name] = history(project, name, start, now)
        step = max(1, len(pts) // 80)
        stocks[name] = {**v, "unit": m.stocks[name].unit,
                        "change": (pts[-1][1] - pts[0][1]) if len(pts) >= 2 else None,
                        "points": (pts[::step] + ([pts[-1]] if pts and (len(pts) - 1) % step else [])),
                        "inflow": 0.0, "outflow": 0.0}

    # flows known from sensors or valves; a measured flow's reading is a rate per hour
    known: dict[str, float] = {}
    opens = opened_in(project, sorted({v.name for f in m.flows.values() if (v := m.valve_of(f.name))}), start, now)
    for f in m.flows.values():
        rate, how, opened = None, None, None
        if f.rate is not None:
            rate, how = f.rate, "declared"
        sensors = _sensor_for(m, f.name)
        for s in sensors:
            got = _latest(project, f"sensor/{s.name}", now)
            if got is not None:
                # what it moved in the window, over the window, when it counts items (so a stock's flows add up to its
                # change on the drawing: the same count explains the stock below); else the average of its readings,
                # not the latest: one quiet scan is not a stopped flow
                n = moved_count(project, f.name, start, now)
                avg = n / hours if n is not None else mean_rate(project, f.name, start, now)
                rate = avg if avg is not None else got[1]
                how = f"measured by {s.name}"
        if rate is None and (b := stepped_by(getattr(m, "spec", None), f.name)) is not None:
            got = setting_moved(project, b, start, now)          # a goal type's setting: what its block stepped it by
            if got is not None:
                rate, how = (got if f.target else -got) / hours, f"stepped by {b}"
        valve = m.valve_of(f.name)
        if valve is not None:
            opened = dict(opens[valve.name])
            if rate is None:
                rate, how = opened["amount"] / hours, f"opened by {valve.name}"
        if rate is not None:
            known[f.name] = rate
        flows[f.name] = {"rate": rate, "how": how or ("estimated" if f.disturbance else "unknown"), "per": "hour",
                         "from": f.source, "to": f.target, "disturbance": f.disturbance, "valve": valve.name if valve else None,
                         "openings": opened, "estimated": False}

    # residuals, and the estimated disturbances drawn from them
    def explain(name: str, pts: list) -> tuple[float, float, float, bool]:
        """Over the readings ``pts``: the change, what the known flows explain, the rest, and
        whether the rest is more than noise (5% of the flow, and twice an ordinary step)."""
        span = max(pts[-1][0] - pts[0][0], 1e-9) / 3600.0
        change = pts[-1][1] - pts[0][1]
        explained = 0.0
        for f in m.flows_of(name):
            if f.name in known:
                sign = 1 if f.target == name else -1
                if flows[f.name]["openings"] is not None and flows[f.name]["how"].startswith("opened"):
                    v = flows[f.name]["valve"]
                    explained += sign * opened_in(project, [v], pts[0][0], pts[-1][0])[v]["amount"]
                elif f.rate is not None:
                    explained += sign * f.rate * span
                else:
                    got = moved(project, f.name, pts[0][0], pts[-1][0])
                    explained += sign * (got if got is not None else known[f.name] * span)
        rest = change - explained
        raw = [x for s_ in _sensor_for(m, name) for x in _range(project, f"sensor/{s_.name}", pts[0][0], pts[-1][0])]
        raw = sorted(raw) if len(raw) <= 5000 else sorted(raw)[:5000]      # the ordinary step of the readings themselves
        steps = sorted(d for a, b in zip(raw, raw[1:], strict=False) if (d := abs(b[1] - a[1])) > 0)
        typical = steps[len(steps) // 2] if len(steps) >= 2 and len(raw) >= 4 else 0.0
        return change, explained, rest, abs(rest) > max(1e-9, 0.05 * (abs(change) + abs(explained)), 2 * typical)

    from .remote import remote_parts
    theirs = remote_parts(getattr(m, "spec", None))
    for name, s in stocks.items():
        if s["change"] is None or not m.flows_of(name):    # no flows declared: a plain measurement, nothing to explain
            continue
        if f"stock.{name}" in theirs:                      # a remote's stock: its flows are explained there (SPEC §4c)
            continue
        pts = full[name]
        span = max(pts[-1][0] - pts[0][0], 1e-9) / 3600.0
        _, explained, unexplained, significant = explain(name, pts)
        exceeds = significant           # more than noise over the window: drawn, so the drawing adds up (graph.py)
        # a real unexplained flow persists: it shows in the recent half of the window too, the same
        # way; something that happened once, long ago in the window, is not flagged for an hour
        mid = pts[0][0] + (pts[-1][0] - pts[0][0]) / 2
        recent = [p for p in pts if p[0] >= mid]
        if significant and len(recent) >= 4:
            _, _, rest2, sig2 = explain(name, recent)
            significant = sig2 and (rest2 > 0) == (unexplained > 0)
        estimated = [f for f in m.flows_of(name) if f.disturbance and f.name not in known]
        # the rest is shared among the unmeasured disturbances that push the way it went
        able = [f for f in estimated if (1 if f.target == name else -1) * unexplained > 0]
        backwards = [] if able else estimated
        share = unexplained / len(able) if able else 0.0
        if able and abs(unexplained) > 1e-9:
            for f in able:
                sign = 1 if f.target == name else -1
                flows[f.name].update(rate=sign * share / hours, how=f"estimated from {name}", estimated=True)   # (over the window, as the measured flows beside it)
            residuals[name] = {"unexplained": unexplained, "explained": explained, "change": s["change"],
                               "absorbed_by": [f.name for f in able], "significant": False, "hours": span}
        elif estimated and significant:
            # the disturbance would have to run backwards to explain it: something else is happening
            residuals[name] = {"unexplained": unexplained, "explained": explained, "change": s["change"],
                               "absorbed_by": [], "significant": True, "hours": span,
                               "why": f"{', '.join(f.name for f in backwards)} would have to run backwards to explain it"}
        else:
            residuals[name] = {"unexplained": unexplained, "explained": explained, "change": s["change"],
                               "absorbed_by": [], "significant": significant, "hours": span,
                               "exceeds": exceeds}

    for name, s in stocks.items():
        for f in m.flows_of(name):
            r = flows[f.name]["rate"]
            if r is not None:
                s["inflow" if f.target == name else "outflow"] += r

    all_loops = list(m.loops())
    crossed = _crossings(project, [lp.name for lp in all_loops], start, now)
    acting = sorted({v for lp in all_loops for v in (lp.valves or (lp.controller.drives if lp.controller.through else []))})
    opened_at = openings(project, acting, start, now)
    last_opened = latest(project, "valve.opened", acting, now)
    decided = latest(project, "controller.decided", sorted({lp.controller.name for lp in all_loops}), now)
    spec = getattr(m, "spec", None)
    for lp in all_loops:
        c = lp.controller
        value = stocks.get(c.holds, {}).get("value")
        g = spec.goals.get(lp.name) if spec is not None else None
        r = per_setpoint(spec, project.measurements, g, now) if g is not None and g.per and value is not None else None
        held = per_worst(spec, g, r, project.events, now) if g is not None and g.per and value is not None else None
        if held:
            value = held[0]                              # the worst item's or group's (SPEC §8, per:), against its cascade's
        missed = None                                    # outside its setpoint now (an open loop's too: §8, its word)
        if not lp.closes:
            status, error = "open", None
            if value is not None:
                missed = c.status(value, was_off=False) == "off"
        elif value is None:
            status, error = "unknown", None
        else:
            last = query(project, "loop.*", n=1, item=lp.name, until=now, unvoided=True)
            was_off = bool(last and last[-1]["type"] == "loop.off")
            error, status = (g.hold.error(value, r), g.status(value, was_off, r)) if held else \
                (c.error(value), c.status(value, was_off=was_off))
            if g is not None and not held and (g.judged_while or any(
                    b.type == "cusum" and b.goal == lp.name for b in spec.blocks.values())):
                status = "off" if was_off else "holding"   # judged only while another misses, or met until a drift:
                                                           # the engine's word (its loop.* events), not the bare value's
            missed = status == "off"
        decisions = [decided[c.name]] if decided.get(c.name) else []
        acts_on = lp.valves or (c.drives if c.through else [])    # the long way: where its controller acts, first along it
        last_open = max((o["time"] for v in acts_on if (o := last_opened.get(v))), default=None)
        knob = next((p.split(".", 1)[1] for p in c.through if p.startswith("auxiliary.")), None) if not acts_on else None
        if knob:                                                  # it acts by setting an auxiliary: when it last set it
            last_open = max((e["time"] for t in ("auxiliary.set", "variable.set")      # variable.set: its old name, in old records
                             if (e := latest(project, t, [knob], now)[knob])), default=None)
        reads = [_latest(project, f"sensor/{s}", now) for s in lp.sensors]
        last_read = max((r[0] for r in reads if r), default=None)
        stale = shown_stale(project, m.spec, lp.name, status, now) if getattr(m, "spec", None) else None
        if stale is not None:                             # its reading is too old to trust (SPEC §9.6)
            status = "stale"
        # how much of the recorded window the loop spent off, from its crossings
        crossings = crossed[lp.name]
        off_time, off_from = 0.0, None
        before = [e for e in crossings if e["time"] < start]
        if before and before[-1]["type"] == "loop.off":
            off_from = start
        episodes = []                                    # (went off, back holding) within the window
        for e in crossings:
            if e["time"] < start:
                continue
            if e["type"] == "loop.off" and off_from is None:
                off_from = e["time"]
            elif e["type"] == "loop.holding" and off_from is not None:
                off_time += e["time"] - off_from
                episodes.append((off_from, e["time"]))
                off_from = None
        if off_from is not None:
            off_time += now - off_from
        off_share = off_time / max(now - start, 1.0)
        # how fast it answers: from going off to its valve's first opening, and to holding again
        import bisect
        opens = sorted(t for v in acts_on for t in opened_at.get(v, ()))
        answers = []
        for t0, t1 in episodes + ([(off_from, now)] if off_from is not None and off_from > start else []):
            if t0 <= start:                               # went off before the window: its start is unknown
                continue
            i = bisect.bisect_left(opens, t0)
            if i < len(opens) and opens[i] < t1:          # an opening while it was off, not after it came back
                answers.append(opens[i] - t0)
        recoveries = sorted(t1 - t0 for t0, t1 in episodes if t0 > start)
        answers.sort()
        cycled = bool(last_read and last_read >= since and ((decisions and decisions[-1]["time"] >= since)
                                                           or (last_open and last_open >= since)))
        own = upkeep_of(spec, g) if g is not None else None
        loops[lp.name] = {"system": g.system if g is not None else None, **({"upkeep": own} if own else {}), "stock": c.holds,
                          "setpoint": c.setpoint, "tolerance": c.tolerance, "band": c.band_text(), "value": value,
                          "error": error, "status": status, "missed": missed, "gaps": lp.gaps, "sensors": lp.sensors, "valves": lp.valves,
                          "flows": lp.flows, "controller": c.name, "last_read": last_read,
                          "last_decision": decisions[-1] if decisions else None, "last_opening": last_open,
                          "observed": cycled, "off_share": round(off_share, 3), "open_loop": lp.open_loop,
                          "off_since": off_from, "off_before_window": off_from is not None and off_from <= start,
                          "answers_in": answers[len(answers) // 2] if answers else None,
                          "back_in": recoveries[len(recoveries) // 2] if recoveries else None,
                          "back_in_slowest": recoveries[-1] if recoveries else None,
                          "times_off": len(episodes) + (off_from is not None),   # each time off in the window, this one too
                          "times_back": len(recoveries),
                          **({"stale": stale, "on_stale": opted(m.spec).goals[lp.name]} if stale is not None else {})}
        if held:
            loops[lp.name].update(per=g.per, breaking=held[1], breaking_n=held[2],
                                  **({"setpoint": f"{g.hold.op} {r:g}"} if r is not None else {}))
        loops[lp.name]["off_by_words"] = off_by_words(loops[lp.name]["setpoint"], error, c.tolerance,
                                                      getattr(m.stocks.get(c.holds), "unit", ""), status == "off")
        loops[lp.name].update(goal_row(loops[lp.name], getattr(m.stocks.get(c.holds), "unit", "")))
        counted = never_negative(spec, c.holds)
        loops[lp.name]["keeps"] = keeps_words(c.holds, loops[lp.name]["setpoint"], counted) if held else \
            goal_keeps(spec, g, c.holds, loops[lp.name]["setpoint"])
        from .correction import band                     # the allowed region, a sparkline's shading (SPEC §8)
        loops[lp.name]["allowed"] = band(loops[lp.name]["setpoint"], c.tolerance, counted)

    contradicted: dict[str, list[dict]] = {}          # claims the record contradicts, by the block that made them (SPEC §12g)
    for e in query(project, "ergostat.claim.contradicted", n=500, since=since, until=now):
        contradicted.setdefault(e["data"].get("block") or "", []).append(e)
    agents = {}
    blocks = getattr(getattr(m, "spec", None), "blocks", None) or {}
    names = list(m.agents)
    ran, failed, started = (latest(project, t, names, now) for t in ("agent.ran", "agent.failed", "agent.started"))
    tallied = runs(project, names, since, now)
    down: list = []                                   # when ergostat stopped, asked once and only for a run left open

    def stopped(begun_at: float) -> float | None:
        if not down:
            from .runner import stopped_at
            down.append(stopped_at(project))
        t = down[0]
        return t if t is not None and begun_at <= t <= now + 1 else None
    for a in m.agents.values():
        counted = tallied[a.name]
        last_any = max((e for e in (ran[a.name], failed[a.name]) if e), key=lambda e: e["seq"], default=None)
        begun = started[a.name]
        running_since = begun["time"] if begun and (last_any is None or begun["seq"] > last_any["seq"]) else None
        roles = m.roles_of(a.name)
        b_ = getattr(getattr(m, "spec", None), "blocks", {}).get(a.name)
        keeps = b_.goal if b_ is not None and b_.implied and b_.goal in m.controllers else None   # keep-GOAL: it decides for GOAL
        stale = []
        if a.every or a.cron:                             # a reading older than a few of its runs is stale
            for r in roles:
                if r.kind == "sensor":
                    got = _latest(project, f"sensor/{r.name}", now)
                    if got is None or _missed(a, got[0], now):
                        stale.append(r.name)
        b = blocks.get(a.name)                            # its block: the goal its valves serve, and whether it takes items
        goal = b.goal if b is not None else None
        out_ = _latest(project, f"block/{a.name}", now) if b is not None and not b.machine else None   # a built-in's u
        agents[a.name] = {"kind": a.kind, "rung": a.rung, "leased": bool(b is not None and b.takes),
                          "roles": [{"kind": r.kind, "name": r.name, **({"goal": goal} if goal and r.kind == "valve" else {})}
                                    for r in roles] + (
                              [{"kind": "controller", "name": keeps}] if keeps and all(r.name != keeps for r in roles) else []),
                          "every": a.every, "on": a.on, "cron": a.cron, "schedule": a.schedule, **counted,
                          "last": last_any, "failing": bool(last_any and last_any["type"] == "agent.failed"),
                          "stale": stale, "runs_itself": bool(a.command and a.kind != "person"),
                          "running_since": running_since, "contradicted": len(contradicted.get(a.name, [])),
                          # (a run left open when ergostat stopped: it was running then, not now)
                          **({"running_stopped": stop_} if running_since is not None and (stop_ := stopped(running_since)) else {}),
                          **({"stand_in": True} if " standin " in f" {a.command or ''} " else {}),   # ergostat's free stand-in runs it
                          # a built-in block's output now (a relay's 1 or 0, a controller's command): the engine's series
                          **({"output": out_[1], "output_since": out_[0]} if out_ else {}),
                          "contradicted_latest": (contradicted[a.name][-1]["data"].get("why") if contradicted.get(a.name)
                                                  else None)}

    for name, said in acted_by(project, now).items():   # what each did to the model, its runs on the record or not
        if name in agents:
            agents[name]["acted"] = said
    if live:                                          # a residual that came and went leaves a record (invariant 7)
        note_residuals(project, residuals, now)
    snap = {"at": now, "live": live, "window": window, "recorded": max(0.0, now - start) if oldest else 0.0,
            "starts": oldest, "before_record": bool(oldest and now < oldest),
            "stocks": stocks, "flows": flows, "loops": loops, "residuals": residuals,
            "agents": agents, "discovery": _discovered(project),
            # when each sensor last read (none: never): which read in the window (activity.py, the drawings' marks)
            "sensors_read": {s: (got[0] if (got := _latest(project, f"sensor/{s}", now)) else None) for s in m.sensors}}
    snap["sensors_failing"] = sensors_failing(project, now)
    snap["sensors_unmeasurable"] = sensors_unmeasurable(project, now)
    snap["hints"] = ladder_hints(project, snap)
    snap["messages"] = unrouted_messages(project, now)
    snap["inbox"], snap["quarantined"] = inbox(project, now, live), quarantined(project)
    spec = getattr(m, "spec", None)
    for lp in loops.values():                         # the interventions loop's goal: its measures, on its panel (§12p)
        st_ = (spec.stocks.get(lp["stock"]) or spec.auxiliaries.get(lp["stock"])) if spec is not None else None
        if st_ is not None and any((x.builtin or "").startswith("ergostat.interventions.") for x in st_.sensors.values()):
            from .inbox.interventions import measures as iv
            try:
                lp["interventions"] = iv(project, spec, now)
            except Exception:
                pass
    if live:                                          # a goal off: where its loop is stuck (SPEC §8), from what is kept
        from . import stuck
        stuck.attach(project, snap)
    goal_words(project, snap, live)                   # met, correcting, stuck, unmeasured: the owner's words (§8)
    snap["leases"] = lease_attention(project, now)
    snap["cycles"] = relation_cycles(project)
    snap["findings"] = findings(project)
    snap["reports"] = [{"id": r["id"], "title": r.get("title") or ""} for r in reports_drafted(project)]   # SPEC §12m
    snap["alarms"] = alarms(project, now)
    if live:                                          # the engine's own faults open now (faults.py, written on change)
        from .faults import read_state as faults_open
        snap["faults"] = faults_open(project.dir)
    if getattr(getattr(project.model, "spec", None), "daemons", None):   # the long-lived runners, as the engine last saw them
        from .daemons.supervise import read_status
        snap["daemons"] = read_status(project.dir)
    snap["as_of"] = {"seq": seq, "made": time.time()}
    return snap


FAILING_ASKS = 3   # failed reads in a row after which a sensor waits for the owner (not one blip)
RESIDUALS = "residuals.json"   # the stocks whose residual is significant now, as last recorded (note_residuals)
OBJECTS = "~objects"           # in it: each stock's significant residual is an ergostat.finding object (SPEC §12e)


def note_residuals(project, residuals: dict, now: float) -> list[dict]:
    """A stock's residual (what its known flows fail to explain, SPEC §8) recorded when it becomes significant
    (``residual.significant``: how much, of what change, why) and when it no longer is (``residual.subsided``, with
    since when), never on every look: what was last recorded is kept in ``<state>/residuals.json``, read and written
    under its lock, so the page, the CLI and the engine looking at once record each change once. A stock no longer
    checked (no flows, removed) has subsided. Returns the events recorded."""
    import fcntl
    import json
    from pathlib import Path

    from .goodmodel import ReadOnlyRecord
    d = getattr(project, "dir", None)
    if d is None:
        return []
    path, out = Path(d) / RESIDUALS, []
    sig = {n: r for n, r in residuals.items() if r.get("significant")}
    if not sig and not path.exists():                 # (the common case: nothing to say, nothing taken)
        return []
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_suffix(".lock"), "w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                was = json.loads(path.read_text()) if path.exists() else {}
            except ValueError:
                was = {}
            fresh = OBJECTS not in was                # each stock's residual an ergostat.finding (SPEC §12e): those
            was.pop(OBJECTS, None)                    # recorded before the objects were are written once now
            if not sig and not was:
                return []
            from .numbers import findingobjects as fo
            opened = set(sig) - set(was)
            for n in sorted(opened):
                r = sig[n]
                e = project.events.add("residual.significant", item=f"stock.{n}", source="ergostat", data={
                    "stock": n, "unexplained": r["unexplained"], "explained": r["explained"], "change": r["change"],
                    "hours": r.get("hours"), **({"why": r["why"]} if r.get("why") else {})})
                out.append(e)
                fo.residual_opened(project, n, r, (e or {}).get("id"))
                was[n] = now
            if fresh:
                for n in sorted((set(was) & set(sig)) - opened):   # (never one just opened: the item index may not
                    fo.residual_opened(project, n, sig[n], None)        # have it yet, and it was opened a second time)
            for n in sorted(set(was) - set(sig)):
                r = residuals.get(n) or {}
                out.append(project.events.add("residual.subsided", item=f"stock.{n}", source="ergostat", data={
                    "stock": n, "since": was.pop(n), "unexplained": r.get("unexplained"), "explained": r.get("explained")}))
                fo.residual_subsided(project, n, now)
            was[OBJECTS] = 1
            if out or fresh:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(was))
                tmp.replace(path)
    except OSError:
        return out
    except ReadOnlyRecord:                            # (a look on the last good model: recorded by the next look that may)
        return out
    return out


def sensors_failing(project, now: float) -> list[dict]:
    """The sensors whose newest read failed (a ``sensor.failed`` after their newest reading, or with none): what it
    measures, why, when it last tried and last read, and how many reads in a row failed (counted to FAILING_ASKS)."""
    from .spec.legacy import sensor_name
    from .spec.materializations import latest
    spec = getattr(project.model, "spec", None)
    if spec is None:
        return []
    sensors = {sensor_name(s.of.name, s.name): s for s in spec.sensors() if not s.manual}
    out = []
    unm = latest(project, "sensor.unmeasurable", sorted(sensors), until=now)
    for name, f in latest(project, "sensor.failed", sorted(sensors), until=now).items():
        if f is None:
            continue
        s = sensors[name]
        ok = _latest(project, s.series, now)
        if ok is not None and ok[0] >= f["time"]:
            continue                                  # read since it last failed
        if unm.get(name) is not None and unm[name]["seq"] > f["seq"]:
            continue                                  # not measurable yet since: not a fault (sensors_unmeasurable)
        row = project.events.query(n=FAILING_ASKS, type="sensor.failed", item=name,
                                   **({"since": ok[0]} if ok is not None else {}), until=now)
        out.append({"sensor": name, "part": f"{s.of.kind}.{s.of.name}", "why": (f.get("data") or {}).get("why") or "",
                    "at": f["time"], "last_read": ok[0] if ok is not None else None, "in_a_row": len(row),
                    "every": s.every})
    return out


def sensors_unmeasurable(project, now: float) -> list[dict]:
    """The sensors whose measure answered "no value yet, because ..." (``sensor.unmeasurable``, recorded when that
    starts or its why changes) and that have neither read a value nor failed since: not a fault, nothing to measure
    yet. Each with what it measures, why, and since when."""
    from .spec.legacy import sensor_name
    from .spec.materializations import latest
    spec = getattr(project.model, "spec", None)
    if spec is None:
        return []
    sensors = {sensor_name(s.of.name, s.name): s for s in spec.sensors() if not s.manual}
    failed = latest(project, "sensor.failed", sorted(sensors), until=now)
    out = []
    for name, u in latest(project, "sensor.unmeasurable", sorted(sensors), until=now).items():
        if u is None or (failed.get(name) is not None and failed[name]["seq"] > u["seq"]):
            continue
        s = sensors[name]
        ok = _latest(project, s.series, now)
        if ok is not None and ok[0] >= u["time"]:
            continue                                  # read a value since: a normal reading
        out.append({"sensor": name, "part": f"{s.of.kind}.{s.of.name}", "why": (u.get("data") or {}).get("why") or "",
                    "since": u["time"]})
    return out


def age(snap: dict, now: float | None = None) -> dict:
    """How old a snapshot is: ``as_of`` and its ``age``, the seconds since it was made."""
    made = snap["as_of"]["made"]
    return {**snap["as_of"], "age": max(0.0, (time.time() if now is None else now) - made)}


def alarms(project, now: float) -> dict:
    """The ``alarm`` blocks raised at ``now`` (their output last recorded as 1): since when (the raise's own time, from
    ``alarms.json``: ergostat/alarms.py), what they watch, the value, and the raising's object (``item``)."""
    from .alarms import bound_of, read_state
    spec, out = getattr(project.model, "spec", None), {}
    raised = read_state(project.dir) if spec is not None and getattr(project, "dir", None) else {}
    for b in (spec.blocks.values() if spec is not None else ()):
        got = project.measurements.latest(f"block/{b.name}", now) if b.type == "alarm" else None
        if got and got[1]:
            x = raised.get(b.name) or {}
            out[b.name] = {"since": x.get("raised") or got[0], "watches": ", ".join(str(r) for r in b.reads()),
                           "bound": bound_of(b), **({"item": x["item"], "value": x.get("value")} if x else {})}
    return out


_CYCLES: dict = {}


def relation_cycles(project) -> list[list[str]]:
    """Items whose precedence relations go round (SPEC §5a, *Relations*): none of them can ever be ready. Each needs
    attention. Worked out again only when the record changes."""
    spec = getattr(project.model, "spec", None)
    if spec is None or not any(r.precedence for k in spec.items.values() for r in k.relations.values()):
        return []
    ev = project.events
    key = (id(spec), ev.last_seq() if hasattr(ev, "last_seq") else None, ev.generation() if hasattr(ev, "generation") else None)
    if key in _CYCLES:
        return _CYCLES[key]
    from .precedence import relation_cycles as found
    try:
        got = found(ev, spec)[:20]
    except Exception:
        return []
    _CYCLES.clear()
    _CYCLES[key] = got
    return got


_FINDINGS: dict = {}


def findings(project) -> list[dict]:
    """For each materialization with ``attention: FIELD`` (SPEC §5a): its latest item (by its latest event, then its id) whose
    FIELD has words, and those words. Worked out again only when the record changes. One that cannot be read is
    said as unread, never left out."""
    spec = getattr(project.model, "spec", None)
    kinds = [k for k in (spec.items.values() if spec is not None else ()) if k.attention]
    if not kinds:
        return []
    ev = project.events
    key = (id(spec), ev.last_seq() if hasattr(ev, "last_seq") else None)
    if key in _FINDINGS:
        return _FINDINGS[key]
    from .spec import items as its
    out = []
    for k in kinds:
        try:
            got = [i for i in its.project(ev, spec, k.name, transcript=False)
                   if isinstance(i.fields.get(k.attention), str) and i.fields[k.attention].strip()]
        except Exception as e:
            out.append({"materialization": k.name, "item": None, "field": k.attention, "says": None,
                        "error": f"{type(e).__name__}: {e}"[:200]})
            continue
        if got:
            i = max(got, key=lambda x: (x.last, x.id))
            out.append({"materialization": k.name, "item": i.id, "field": k.attention, "says": i.fields[k.attention].strip()})
    _FINDINGS.clear()
    _FINDINGS[key] = out
    return out


def inbox(project, now: float, live: bool) -> list[dict]:
    """Everything waiting on a person (SPEC §12o), each with its class's record: each needs attention, answerable."""
    from .inbox import stats
    spec = getattr(project.model, "spec", None)
    try:
        return stats.listing(project, spec, None if live else now) if spec is not None else []
    except Exception:
        return []


def quarantined(project) -> list[dict]:
    """The workspaces quarantined (SPEC §12k): dirty or broken, waiting for the owner."""
    spec = getattr(project.model, "spec", None)
    if spec is None or not spec.workspaces:
        return []
    from .workspaces import pool
    try:
        return [s for x in spec.workspaces.values() for s in pool.slots(project, spec, x).values()
                if s["state"] == "quarantined"]
    except Exception:
        return []


def lease_attention(project, now: float) -> list[dict]:
    """Dead letters, and leases that expired over the last hour (SPEC §9.5): each needs attention."""
    spec = getattr(project.model, "spec", None)
    if spec is None or not any(b.takes for b in spec.blocks.values()):
        return []
    from .leases import measures
    try:
        return measures.attention(project, spec, now)
    except Exception:
        return []


def reports_drafted(project) -> list[dict]:
    """Reports upstream drafted and not yet read by the owner (SPEC §12m)."""
    if getattr(project.model, "spec", None) is None:
        return []
    from .reports.record import drafted
    return drafted(project)


def unrouted_messages(project, now: float) -> list[dict]:
    """The owner's messages that reached no work (SPEC §12h), as of now: each needs attention."""
    if getattr(project.model, "spec", None) is None:
        return []
    from .messages import record
    try:
        got = record.stored(project, until=now, n=2000)
    except Exception:
        return []
    return [{"id": m["id"], "text": m.get("text") or "", "why": m.get("why") or "", "time": m["time"]}
            for m in got.values() if m["state"] == "unrouted"][-20:]


def decision_kind(words) -> str:
    """A decision's words with the numbers taken out (``12 waiting`` is ``# waiting``): what decisions are grouped by."""
    import re
    return re.sub(r"-?\d+(\.\d+)?", "#", str(words)).strip() or "(no words)"


def decisions(project, controller: str, since: float, until: float | None = None) -> dict:
    """What a controller decided in the window, grouped by its words with the numbers taken out:
    how many decisions, and how often each kind came up, commonest first."""
    kinds: dict[str, int] = {}
    total = 0
    for words, n in project.events.decided(controller, since, until):
        k = decision_kind(words)
        kinds[k] = kinds.get(k, 0) + n
        total += n
    return {"count": total, "kinds": sorted(kinds.items(), key=lambda kv: -kv[1])}


LADDER_MIN, LADDER_SHARE = 10, 0.8


def _period(agent, now: float | None = None) -> float | None:
    """How often an agent runs, in seconds: its ``every``, or the gap between its next two cron
    times after ``now``; None for one that runs on events."""
    if agent.every:
        return float(agent.every)
    if agent.cron:
        from .cron import Cron
        try:
            c = Cron(agent.cron)
            t = c.next_after(now if now is not None else time.time())
            return c.next_after(t) - t
        except Exception:
            return None
    return None


def _missed(agent, since: float, now: float) -> bool:
    """Whether the agent should have run STALE_RUNS times between ``since`` and ``now``: a reading
    older than that is stale. Cron is walked run by run, so a job idle out of its hours is not."""
    if agent.every:
        return now - since > STALE_RUNS * agent.every
    if agent.cron:
        from .cron import Cron
        try:
            c, t = Cron(agent.cron), since
            for _ in range(STALE_RUNS):
                t = c.next_after(t)
                if t > now:
                    return False
            return True
        except Exception:
            return False
    return False


def ladder_hints(project, snap: dict) -> list[dict]:
    """Roles a cheaper agent could fill: a controller whose agent is a person, an AI agent or a
    decision, and that decided the same thing at least 80% of at least 10 times in the window."""
    m = project.model
    out = []
    since = snap["at"] - snap["window"]
    for name, lp in snap["loops"].items():
        # a loop off most of the time though its agents act: first, can its valve keep up with the load
        # at all (saturation)? only if it can, is it sampling too slowly?
        if not (lp.get("off_share", 0) >= 0.5 and lp["observed"]):
            continue
        if snap.get("recorded", 0) < 600:                # too little record to tell saturation from slow sampling: no
            lp["diagnosis_in"] = 600 - snap.get("recorded", 0)   # suggestion yet, only when its verdict is due
            continue
        c = m.controllers[name]
        a = m.agents.get(c.agent or "")
        stock = c.holds
        acts = [v for v in (lp["valves"] or (c.drives if c.through else [])) if v in m.valves]   # the long way: where it acts
        mine = {m.valves[v].flow for v in acts}           # what its own valves move, not the far flow it closes through
        acted = any((snap["agents"].get(m.valves[v].agent or "") or {}).get("runs") for v in acts)
        drains = any(m.flows[f].source == stock for f in lp["flows"])
        ours = sum(snap["flows"][f]["rate"] or 0 for f in mine)
        load = sum((snap["flows"][f.name]["rate"] or 0) for f in m.flows_of(stock)
                   if f.name not in mine and (f.target == stock if drains else f.source == stock))
        off = round(lp["off_share"] * 100)
        grew = snap["stocks"].get(stock, {}).get("change")
        way = ("out" if drains else "in", "in" if drains else "out")
        # the stages of the loop and how often each runs: the slowest bounds how fast it can answer
        stages = {}
        for role, part in (("sensor", (lp["sensors"] or [None])[0]), ("controller", name), ("valve", (lp["valves"] or [None])[0])):
            table = {"sensor": m.sensors, "controller": m.controllers, "valve": m.valves}[role]
            ag = m.agents.get(getattr(table.get(part), "agent", None) or "")
            if ag is not None and _period(ag, snap["at"]):
                stages[f"its {role} ({ag.name}, {ag.schedule})"] = _period(ag, snap["at"])
        slowest = max(stages, key=stages.get) if stages else None
        if load > 0 and ours < 0.95 * load:
            # falling behind: what went out was less than what came in. Saturated only when each
            # opening moved the same amount (the valve at its limit); else it may be asking too little
            from .spec.materializations import opened_amounts
            amounts = [a for v in lp["valves"] for a in opened_amounts(project, v, since, snap["at"])]
            limits = [m.valves[v].max for v in lp["valves"] if m.valves[v].max]
            at_limit = (bool(limits) and len(amounts) >= 3 and sum(a >= limits[0] * 0.999 for a in amounts) >= len(amounts) / 2) or (
                not limits and len(amounts) >= 3 and len(set(amounts)) == 1 and (amounts[0] or 0) > 0)
            # the cause, in words no view rewrites, so every page says it alike (dynamics.words)
            cause = "saturated, moving its most each run" if at_limit else "falling behind the load"
            did = "it acts but moves nothing" if acted else "nothing ran to move any"
            says = (f"goal {name} was off {off}% of the time: {cause}: {did} {way[0]} of {stock} "
                    f"while {fmt(load)}/h came {way[1]}" + (f", and {stock} grew by {fmt(grew)}" if grew and grew > 0 else "")
                    if not ours else
                    f"goal {name} was off {off}% of the time: {cause}. Its valve moved {fmt(ours)}/h {way[0]} while "
                    f"{fmt(load)}/h came {way[1]}" + (f", and {stock} grew by {fmt(grew)}" if grew and grew > 0 else "") + ". "
                    + ((f"Its openings ran at its max of {fmt(limits[0])}" if limits else f"Every opening moved {fmt(amounts[0])}")
                   + ": it needs more per run, or less load" if at_limit else
                       "More per run, or acting more often" + (f" ({slowest} is the slowest stage)" if slowest else "")))
        else:
            says = (f"goal {name} was off {off}% of the time: answering too late, though it keeps up on average"
                    + (f"; {slowest} is the slowest stage" if slowest else ""))
        # a job that empties the stock on a schedule holds only if load × period fits the room under the setpoint
        pts = snap["stocks"].get(stock, {}).get("points") or []
        op, target = c.target()
        if load > 0 and pts and op in ("<=", "<") and slowest:
            room = target - min(v for _, v in pts)
            needed = room / (load / 3600.0) if room > 0 else None
            if needed is not None and stages[slowest] > needed:     # only when it runs less often than that
                says += (f". To hold it, it would have to act at least every {human(needed)}"
                         + (" (cron cannot: once a minute is its finest)" if needed < 60 and any(
                             x.cron for x in m.agents.values() if x.name in slowest) else ""))
        out.append({"controller": name, "agent": c.agent, "kind": a.kind if a else "", "share": lp["off_share"],
                    "count": 0, "decision": "", "about": "loop", "goal": name, "says": says})
    # upstream action piling up behind a loop that is off: the anti-windup question for loops in series
    for up, lp in snap["loops"].items():
        for f in lp["flows"]:
            down_stock = m.flows[f].target
            for down, dl in snap["loops"].items():
                if down == up or dl["stock"] != down_stock or dl.get("off_share", 0) < 0.5:
                    continue
                if m.controllers[down].target()[0] not in ("<=", "<"):   # only a stock kept low can be overfed
                    continue
                moved = snap["flows"].get(f, {}).get("rate") or 0
                if moved > 0:
                    out.append({"controller": up, "agent": m.controllers[up].agent, "kind": "", "share": dl["off_share"],
                                "count": 0, "decision": "", "about": "loop", "goal": up,
                                "says": f"goal {up} keeps feeding {down_stock} ({fmt(moved)}/h) while goal {down} is off "
                                        f"{round(dl['off_share'] * 100)}% of the time: work piles up downstream. Hold it back "
                                        f"while {down} is off (its controller can read {down_stock}, or listen for loop.holding@{down})"})
    for c in m.controllers.values():
        a = m.agents.get(c.agent or "")
        if a is None or a.rung is None or a.rung > 3:
            continue
        d = decisions(project, c.name, since, snap["at"])
        if d["count"] >= LADDER_MIN and d["kinds"][0][1] / d["count"] >= LADDER_SHARE:
            word, n = d["kinds"][0]
            lower = "a rule" if a.rung >= 2 else "a decision or a rule"
            word = word.replace("#", "N")
            out.append({"controller": c.name, "agent": a.name, "kind": a.kind, "share": n / d["count"], "count": d["count"],
                        "decision": word, "about": "ladder", "says": f"{a.name} ({a.kind}) decided \"{word}\" {n} of {d['count']} times: "
                                                  f"{lower} could fill it"})
    return out


LEVELS = {"bad": 0, "warn": 1, "hint": 2}


def acted_by(project, now: float) -> dict[str, dict]:
    """What each agent did to the model over the last day, from the changes table (the item index's, never the record):
    the changes it made, reviewed, judged; ``{"made": n, "reviewed": n, "judged": n, "says": "made 3 changes"}``. An
    agent that acted is never "never ran", whether or not its runs are on the record here."""
    from .stuck import DAY, changes_of
    try:
        made = changes_of(project, now - DAY)
    except Exception:                                 # (no changes table: nothing said)
        return {}
    out: dict[str, dict] = {}
    for x in made.values():
        for who, what in ((x.get("made_by"), "made"), ((x.get("review") or {}).get("by"), "reviewed"),
                          ((x.get("verdict") or {}).get("by"), "judged")):
            if isinstance(who, str) and who:
                d = out.setdefault(who, {})
                d[what] = d.get(what, 0) + 1
    for d in out.values():
        d["says"] = ", ".join(f"{w} {n} change{'s' if n != 1 else ''}" for w in ("made", "reviewed", "judged")
                              if (n := d.get(w)))
    return out


WORDS = ("met", "correcting", "stuck", "unmeasured")     # the words a reader sees for a goal's state (SPEC §8)
STATUSES = ("holding", "off", "open", "unknown", "stale")  # the loop's own status, as its events (loop.off, loop.holding) say it


def goal_row(lp: dict, unit: str = "") -> dict:
    """A goal's one word and its row's columns, said once here for every surface that lists it (goalrow.js draws
    them). The word is put by goal_words once the snapshot knows where each loop is stuck; until then its status's
    first reading (met, unmeasured, or correcting while missed); trend and expected are filled by later work."""
    return {"word": first_word(lp),
            "row": {"measure": lp["stock"], "value": lp["value"], "unit": unit,
                    "bound_words": f"{lp['setpoint']}{lp.get('band') or ''}", "trend": None, "expected": None}}


COUNTS = ("items", "events")     # units that count things: never below 0


def never_negative(spec, stock: str) -> bool:
    """Whether a stock cannot go below 0 (a count): its sensor counts a materialization's items, it lists its items
    (``items:``), or its unit is a count of items or events (SPEC §8, *Its words*)."""
    st = (spec.stocks.get(stock) or spec.auxiliaries.get(stock)) if spec is not None else None
    if st is None:
        return False
    if getattr(st, "items", None) or (st.unit or "").strip().lower() in COUNTS:
        return True
    return any(x.items and not (x.items.get("entering") or x.items.get("leaving"))
               and (x.items.get("measure") or "count") == "count" for x in st.sensors.values())


def goal_keeps(spec, g, stock: str, setpoint: str) -> str:
    """What a goal keeps, in words (keeps_words), its setpoint in its unit's words: a goal kept in hours (a time:
    its ``timed``) says ``keeps oldest-running ≤ 21m``, never ``≤ 0.35``, as Blocks writes its setpoint."""
    if g is not None and getattr(g, "timed", False) and g.hold.value > 0:
        from .blockdiagram import _hold
        return f"keeps {stock} {_hold(g)}"
    return keeps_words(stock, setpoint, bool(spec is not None and never_negative(spec, stock)))


def keeps_words(stock: str, setpoint: str, counted: bool = False) -> str:
    """What a goal keeps, in words: ``keeps backlog ≤ 20``, ``keeps ideas ≥ 5``, ``keeps quality at 0.9``; for a
    count (``counted``: it cannot go below 0), ``≤ 0`` and ``< 1`` read ``keeps unexplained-events at 0``."""
    import re
    got = re.match(r"\s*(<=|>=|==|[<>=≤≥])\s*(-?[\d.]+(?:e[-+]?\d+)?)(.*)$", setpoint or "")
    if not got:
        return f"keeps {stock} {setpoint}".strip()
    op, v, rest = got.group(1), float(got.group(2)), got.group(3).strip()
    if counted and ((op in ("<=", "≤") and v <= 0) or (op == "<" and 0 < v <= 1)):
        return f"keeps {stock} at 0"
    if op in ("==", "="):
        return f"keeps {stock} at {fmt(v)}" + (f" {rest}" if rest else "")
    return f"keeps {stock} {({'<=': '≤', '>=': '≥'}).get(op, op)} {fmt(v)}" + (f" {rest}" if rest else "")


def first_word(lp: dict) -> str:
    s = lp.get("status")
    if s == "holding" or (s == "open" and lp.get("missed") is False):
        return "met"
    if s in ("unknown", "stale") or (s == "open" and lp.get("value") is None):
        return "unmeasured"
    return "stuck" if s == "open" else "correcting"


def goal_word(project, lp: dict, name: str, live: bool, snap: dict | None = None) -> tuple[str, str | None]:
    """A goal's word and, when it is not met, why (SPEC §8, *A goal's state*):

    - **met**: within its setpoint (give or take its tolerance);
    - **correcting**: it missed, and its loop is acting: what acts for it ran, or is running, and nothing along it
      stops (stuck.py's steps);
    - **stuck**: it missed, and its loop cannot act: it cannot close (nothing acts on it), nothing acts for it, or a
      step along it stops (never ran, failed, capped, produced nothing, its changes sent back or waiting for you, the
      stock unmoved): the first stop's line;
    - **unmeasured**: no reading yet, or its reading too old to trust: grey, never a problem."""
    s = lp.get("status")
    if s == "unknown":
        return "unmeasured", "no reading yet"
    if s == "stale":
        return "unmeasured", f"last read {human(lp['stale'])} ago, too long for its sensor" if lp.get("stale") else "its reading is stale"
    if s == "open":
        if lp.get("value") is None:
            return "unmeasured", "no reading yet"
        if not lp.get("missed"):
            return "met", None
        return "stuck", "it cannot close: " + "; ".join(lp.get("gaps") or ["nothing acts on it"])
    if s != "off":
        return "met", None
    got = lp.get("stuck")
    if got is not None:
        stop = next((x for x in got.get("steps") or [] if x.get("stuck")), None)
        if got.get("nothing"):
            return "stuck", got["says"]
        if stop is not None:
            return "stuck", stop["says"]
        return "correcting", got.get("says") or next((x["says"] for x in reversed(got.get("steps") or [])), None)
    if not live:                                     # a past moment: what acts for it, without its steps then
        from . import stuck as sk
        m = project.model
        if not sk.actors(getattr(m, "spec", None), m, name, lp):
            return "stuck", "nothing acts for it"
    return "correcting", None


def goal_words(project, snap: dict, live: bool) -> None:
    """Each goal's word and why in the snapshot (``word``, ``why``), once where each loop is stuck is known; said now
    (``live``), recorded on a change (record_words), so its object says the same word."""
    for name, lp in snap["loops"].items():
        try:
            lp["word"], lp["why"] = goal_word(project, lp, name, live, snap)
        except Exception as e:                       # never the status's undoing
            lp["word"], lp["why"] = first_word(lp), f"cannot say ({type(e).__name__}: {e})"
    if live:
        try:
            record_words(project, snap)
        except Exception:                            # (a record that cannot be written now: said again next time)
            pass
        try:
            record_delays(project, snap)
        except Exception:                            # (the same: looked at again next time)
            pass


_WORDS_LOCK = threading.Lock()
_WORDS_SAID: dict = {}                               # (record, goal) -> the word last written: one write per change


def record_words(project, snap: dict) -> None:
    """A goal missed whose word moved between stuck and correcting, recorded (``goal.stuck`` with its why,
    ``goal.acting``): the goal's object (``ergostat.goal``, spec/modelitems.py) folds these, so its state is the word
    every surface says, worked out in one place (goal_word). Only on a change from what its last such event (or its
    crossing, ``loop.off``: correcting) says: one event per change, never one per look. Met and unmeasured are its
    crossings' and the model's own (the engine writes them)."""
    from .spec import modelitems as mi
    spec = getattr(project.model, "spec", None)
    if spec is None or mi.GOAL not in (getattr(spec, "items", None) or {}):
        return
    key = id(project.events)
    with _WORDS_LOCK:
        for name, lp in snap["loops"].items():
            w = lp.get("word")
            if lp.get("status") != "off" or w not in ("stuck", "correcting"):
                continue
            if _WORDS_SAID.get((key, name)) == w:
                continue
            last = project.events.query(n=1, item=name, type=",".join((*mi.CROSSINGS, *mi.WORDS)))
            was = {"loop.off": "correcting", mi.WORD_ACTING: "correcting", mi.WORD_STUCK: "stuck"}.get(
                last[-1]["type"]) if last else None
            if was is None:                          # not missed on the record yet: its crossing comes first
                continue
            if was != w:
                project.events.add(mi.WORD_STUCK if w == "stuck" else mi.WORD_ACTING, item=name, source="ergostat",
                                   data={"why": lp.get("why")} if lp.get("why") else {})
            _WORDS_SAID[(key, name)] = w


DELAYED = "goal.delayed"     # a goal missed for longer than its on-delay (SPEC §8, *Its on-delay*): an alarm-worthy event
DELAY_DEFAULT = 3600.0       # its on-delay when it declares none and has never come back in the window: an hour
DELAY_FLOOR = 300.0          # a measured one is never shorter: a loop that came back in seconds is not late at a minute
_DELAYS_SAID: dict = {}      # (record, goal) -> the loop.off whose spell is recorded late (or found so): one look each


def on_delay(spec, name: str, lp: dict) -> tuple[float, str]:
    """A goal's on-delay (the persistence of ISA-18.2's alarms; the owner's "delay"), in seconds, and where it comes
    from: its own ``on-delay:``; else its loop's measured response, the slowest it came back from a miss in the window
    (``back_in_slowest``), at least ``DELAY_FLOOR``; else ``DELAY_DEFAULT``."""
    g = (getattr(spec, "goals", None) or {}).get(name)
    if g is not None and getattr(g, "on_delay", None):
        return float(g.on_delay), "its on-delay"
    back = lp.get("back_in_slowest")
    if isinstance(back, (int, float)) and back > 0:
        return max(DELAY_FLOOR, float(back)), "the slowest it came back in the window"
    return DELAY_DEFAULT, "an hour, the default: it has not come back in the window"


def record_delays(project, snap: dict) -> None:
    """A goal missed (stuck or correcting) for longer than its on-delay, recorded once a spell: ``goal.delayed`` about
    the goal, caused by the ``loop.off`` that began the spell, with its word then, when it went off, the on-delay and
    where that came from. What a page marks as a bad event (the item page's timeline: ``goal G | alarms``), never a move
    of the goal's object (its four words stay its state). Read from the record's index by the goal and type, once a
    spell (``_DELAYS_SAID``), never once a look."""
    from .spec.materializations import query
    spec = getattr(project.model, "spec", None)
    if spec is None:
        return
    key, now = id(project.events), float(snap.get("at") or time.time())
    with _WORDS_LOCK:
        for name, lp in snap["loops"].items():
            w = lp.get("word")                       # (missed: an open loop past its setpoint too, status open)
            if not (lp.get("status") == "off" or lp.get("missed")) or w not in ("stuck", "correcting"):
                continue
            last = query(project, "loop.*", n=1, item=name, unvoided=True)
            if not last or last[-1]["type"] != "loop.off":
                continue
            off = last[-1]
            if _DELAYS_SAID.get((key, name)) == off["id"]:
                continue
            delay, how = on_delay(spec, name, lp)
            if now - float(off["time"]) < delay:
                continue
            was = project.events.query(n=1, item=name, type=DELAYED)
            if not (was and was[-1].get("causedby") == off["id"]):
                project.events.add(DELAYED, item=name, source="ergostat", causedby=off["id"], at=now, data={
                    "word": w, "off_since": off["time"], "on_delay": delay, "from": how, "value": lp.get("value"),
                    "setpoint": lp.get("setpoint"), **({"why": str(lp["why"])[:300]} if lp.get("why") else {}),
                    "says": f"{'stuck' if w == 'stuck' else 'missed'} for {human(now - float(off['time']))}, past its "
                            f"on-delay of {human(delay)}"})
            _DELAYS_SAID[(key, name)] = off["id"]


def off_by_words(setpoint: str, error, tolerance: float = 0.0, unit: str = "", off: bool = False) -> str | None:
    """How far a goal is from its bound, the one phrase every surface outside Blocks prints (Blocks says
    e = r − y with its sign): ``off by 36 tickets`` past a <= or >= bound, ``28 short of 180`` below a
    setpoint and ``12 over 80%`` above it, ``within its band`` inside its tolerance; None when not known.
    ``off`` is the loop's status (Controller.status, with its hysteresis): an off loop is never worded as
    inside, so it gets its distance even within its tolerance, and ``at its bound`` on a strict bound at e = 0."""
    import re
    got = re.match(r"\s*(<=|>=|==|[<>=≤≥])\s*(-?[\d.]+(?:e[-+]?\d+)?)", setpoint or "")
    if error is None or not got:
        return None
    d, at = abs(error), float(got.group(2))
    say = (lambda x: f"{fmt(x)}%") if unit == "%" else (lambda x: f"{fmt(x)} {unit}" if unit else fmt(x))
    if off and not d:
        return "at its bound"
    if d and d <= tolerance and not off:
        return "within its band"
    if got.group(1) not in ("==", "="):
        return f"off by {say(d)}" if d else "within its bound"
    return f"{fmt(d)} {'short of' if error > 0 else 'over'} {say(at)}" if d else "on its setpoint"


def goals_off(snap: dict, names: bool = False) -> dict:
    """The only count of goals not met, by their words: ``system`` the goals stuck that no upkeep template made (what
    needs the owner: the header's one number), ``own`` each upkeep template's goals stuck, ``correcting`` and
    ``unmeasured`` every goal so (an upkeep goal's too); ``names`` gives the sorted names instead of counts. SPEC §8."""
    out: dict = {"system": [], "correcting": [], "unmeasured": [], "own": {t: [] for t in sorted(OWN_TEMPLATES)}}
    for name, lp in sorted(snap["loops"].items()):
        t, w = lp.get("upkeep"), lp.get("word") or first_word(lp)
        if t and w == "stuck":
            out["own"].setdefault(t, []).append(name)
        elif w == "stuck":
            out["system"].append(name)
        elif w in ("correcting", "unmeasured"):
            out[w].append(name)
    return out if names else {**{k: len(out[k]) for k in ("system", "correcting", "unmeasured")},
                              "own": {t: len(v) for t, v in out["own"].items()}}


def goals_said(g: dict) -> str:
    """``goals_off``'s counts as the CLI says them (``ergostat`` and ``ergostat projects`` alike), as the header does:
    the goals stuck (what needs the owner), then those correcting and unmeasured, then model upkeep's stuck."""
    return " · ".join([f"{g['system']} goal{'' if g['system'] == 1 else 's'} stuck"]
                      + [f"{g[k]} {k}" for k in ("correcting", "unmeasured") if g.get(k)]
                      + ([f"model upkeep {sum(g['own'].values())}"] if sum(g["own"].values()) else []))


def quiet(project, snap: dict, system: str) -> str | None:
    """A quiet system's sentence: every goal of ``system`` or of a system within it (as its closed box folds them in;
    the goals in ``snap["loops"]``, as /api/loops has them) holding, and how many items their blocks hold leases on
    now; None when one is off, open, stale or unknown, or it has none (SPEC §8, a quiet system)."""
    spec = getattr(project.model, "spec", None)
    inside = (lambda s: system in spec.chain(s)) if spec is not None else (lambda s: s == system)
    said = [lp["status"] for lp in snap["loops"].values() if lp.get("system") and inside(lp["system"])]
    if not said or any(s != "holding" for s in said):
        return None
    from .spec import items as its
    from .spec.ir import LEASED
    n = sum(its.in_states(project.events, spec, b.takes.kind, [LEASED], {"lease.block": b.name}, until=snap["at"])[0]
            for b in (spec.blocks.values() if spec is not None else ()) if b.takes and b.system and inside(b.system))
    return (f"all {len(said)} goal{'s' * (len(said) != 1)} met, "
            + (f"{n} item{'s' * (n != 1)} being worked" if n else "nothing being worked"))


def setpoint_text(lp: dict) -> str:
    return lp["setpoint"] + lp.get("band", "")


def attention(snap: dict, running: bool = True, model=None) -> list[dict]:
    """What needs the owner: problems first (bad, then warnings), suggestions (hints) last.
    Missing readings count only while running."""
    if snap.get("before_record"):
        import time as _t
        return [{"level": "warn", "what": "the record", "says": "this moment is before the record starts "
                 f"({_t.strftime('%Y-%m-%d %H:%M', _t.localtime(snap['starts']))}): nothing is known then"}]
    out = []
    from .remote import remote_parts
    spec = getattr(model, "spec", None)
    theirs = remote_parts(spec)
    mod = {i for i, u in (getattr(spec, "uses", None) or {}).items() if (u or {}).get("template") == "modelling"}
    for name, lp in snap["loops"].items():
        if f"goal.{name}" in theirs:                   # a remote's own loop: its business, said on its own page (SPEC §4c)
            continue
        if lp["status"] == "open" and f"stock.{lp['stock']}" in theirs:   # a goal here on a remote's stock: watched,
            continue                                                       # acted on there (nothing here may act on it)
        of = {"what": f"goal {name}", "goal": name}     # the goal by its name, a field: never parsed from the words
        if lp["status"] == "off" and lp.get("breaking"):
            n, each = lp["breaking_n"], lp["per"]
            out.append({"level": "bad", **of, "says": f"{n} {each}{'' if n == 1 else 's'} break{'s' if n == 1 else ''} "
                        f"it (each {each}'s {lp['stock']} {setpoint_text(lp)}): {per_says(lp)}"})
        elif lp["status"] == "off" and lp.get("per"):        # off, and none past its tolerance: holding only back within
            out.append({"level": "bad", **of, "says": f"the worst {lp['per']}'s {lp['stock']} is "
                        f"{fmt(lp['value'])}, setpoint {setpoint_text(lp)}: none is past its tolerance now; it holds again "
                        "once each is back within the setpoint"})
        elif lp["status"] == "off":
            out.append({"level": "bad", **of, "says": f"{lp['stock']} is {fmt(lp['value'])}, "
                        f"setpoint {setpoint_text(lp)} ({lp.get('off_by_words')})"})
        elif lp["status"] == "stale":
            does = {"act": "its controllers act on it as it was", "hold": "what it commands is held",
                    "off": "it counts as off"}[lp["on_stale"]]
            out.append({"level": "warn", **of, "says": f"{lp['stock']} was last read {human(lp['stale'])} "
                        f"ago, too long for its sensor: stale ({does}; on-stale: {lp['on_stale']})"})
        elif lp["status"] == "open":
            out.append({"level": "warn", **of, "says": "cannot close: " + "; ".join(lp["gaps"])})
        # a goal with no reading yet is not measurable yet: not a problem, so not here (its row says unmeasured; a
        # sensor whose reads fail is a fault of its own, sensors_failing below)
        if out and out[-1].get("goal") == name:   # its word (SPEC §8), and whether the goal is modelling's (the page groups)
            word = lp.get("word") or first_word(lp)
            out[-1].update(state=word, status=lp["status"], **({"modelling": True} if mod and getattr(
                spec.goals.get(name), "system", None) in mod else {}))
            if word == "correcting" and out[-1]["level"] == "bad":   # missed, and its loop acting: not a fault
                out[-1]["level"] = "warn"
            elif word == "stuck" and out[-1]["level"] == "warn":     # missed, and its loop cannot act: it needs you
                out[-1]["level"] = "bad"
            if lp.get("diagnosis_in"):                  # its suggestion, not yet due
                out[-1]["diagnosis_in"] = lp["diagnosis_in"]
            s_ = lp.get("stuck") or {}
            if word == "stuck" and lp["status"] == "off" and s_.get("says"):   # where its loop stops, one line
                stop = next((x for x in s_.get("steps") or [] if x.get("stuck")), s_)
                out[-1].update(stuck=stop["says"], **({"stuck_link": stop["link"]} if stop.get("link") else {}))
            elif word == "stuck" and lp.get("why"):
                out[-1]["stuck"] = lp["why"]
            elif word == "correcting" and (lp.get("why") or s_.get("says")):   # what is acting on it now
                out[-1]["acting"] = lp.get("why") or s_["says"]
    if model is not None and getattr(model, "spec", None) is not None:   # remotes that do not answer (SPEC §4c)
        from .remote import attention as remote_attention
        out += remote_attention(model.spec)
    if snap.get("faults"):                            # the engine's own: a part of its loop failing, since when, why
        from .faults import rows as fault_rows
        out += fault_rows(snap["faults"])
    for name, a in snap.get("alarms", {}).items():            # each linked to its raising's object (ergostat.alarm)
        out.append({"level": "bad", "what": f"alarm {name}",
                    "link": f"/{a['item']}" if a.get("item") else f"/diagram?view=blocks&around=block/{name}",
                    "says": f"raised since "
                    f"{time.strftime('%H:%M', time.localtime(a['since']))}: {a['watches']} {a['bound']}"})
    from .daemons.supervise import of_daemon
    ds = snap.get("daemons", {})
    for name in dict.fromkeys(k.rpartition("#")[0] or k for k in ds):   # given up, or alarmed in the last hour (§9.7)
        d = of_daemon(ds, name)                       # (a warm one's processes together: one line, a partial give-up said)
        al = d.get("alarm") or {}
        if d.get("state") == "failed" or d.get("failed") or (al and time.time() - al.get("at", 0) < 3600):
            part = f"{d['state']}: " if d.get("processes") else ""
            from .daemons.objects import link as daemon_link
            out.append({"level": "bad", "what": f"daemon {name}", "link": daemon_link(name),   # its object (SPEC §9.7)
                        "says": f"{part}{al.get('why') or d.get('why')} "
                        f"({time.strftime('%H:%M', time.localtime(al.get('at') or time.time()))})"})
    for name, a in snap["agents"].items():
        if a["failing"]:
            note = (a["last"] or {}).get("data", {}).get("note", "failed")
            out.append({"level": "bad", "what": f"agent {name}", "link": _agent_link(name),
                        "says": f"its last run failed ({note})"})
        if a["refused"]:
            out.append({"level": "warn", "what": f"agent {name}", "link": _refused_link(name),
                        "says": f"{a['refused']} lines refused "
                        f"(a part it does not fill, or one of ergostat's own event types: ergostat event --type agent.refused)"})
        if a.get("unread"):
            run = (a.get("last") or {}).get("causedby")      # the run they came from: its object (SPEC §9.1)
            where = f"its runs' logs (its last run: {RUN}/{name}/{run})" if run else "its runs' logs"
            out.append({"level": "warn", "what": f"agent {name}",
                        "link": f"/{RUN}/{name}/{run}" if run else _agent_link(name),
                        "says": f"{a['unread']} lines looked meant for ergostat but "
                        f"could not be read (broken JSON, or naming no part or event); they are in {where}"})
        if a.get("contradicted"):
            n = a["contradicted"]
            out.append({"level": "bad", "what": f"agent {name}", "says": f"{n} claim{'s' if n > 1 else ''} it made "
                        f"contradicted by the record (latest: {a.get('contradicted_latest')}; Items: ergostat.claim)"})
        if a["stale"] and running:
            out.append({"level": "warn", "what": f"agent {name}", "says": f"no recent reading from {', '.join(a['stale'])}"})
    for x in snap.get("sensors_failing", []):         # a part measured by nothing that answers (its newest read failed)
        read = f"last read {human(time.time() - x['last_read'])} ago" if x.get("last_read") else "never read"
        many = x["in_a_row"] >= FAILING_ASKS          # a fault, never a decision: not "for you" (the inbox's alone)
        out.append({"level": "bad", "what": f"sensor {x['sensor']}", "part": x["part"], "sensor": x["sensor"],
                    "says": f"its {'last ' + str(x['in_a_row']) + ' reads' if many else 'last read'} failed: {x['why']} "
                    f"({read}; {x['part'].replace('.', ' ', 1)} is unmeasured)"})
    for m in snap.get("messages", []):               # the owner's words that reached no work (SPEC §12h)
        short = m["id"].split("/", 1)[1]
        text = m["text"] if len(m["text"]) <= 80 else m["text"][:77] + "..."
        out.append({"level": "warn", "what": f"message {short}", "says": f"\u201c{text}\u201d reached no work: {m['why']}. "
                    f"Route it: ergostat messages {short} --about ITEM|PART, or on its page"})
    for x in snap.get("leases", []):                 # dead letters and stalls (SPEC §9.5)
        if x["what"] == "dead":
            last = f"; the last {x['how']}" + (f": {x['why']}" if x.get("why") else "") if x.get("how") else ""
            out.append({"level": "bad", "what": f"item {x['item']}", "says": f"a dead letter after {x.get('attempts')} "
                        f"attempts by {x.get('block')}{last}. Redrive it when its cause is fixed: ergostat lease {x['item']} "
                        f"--redrive"})
        else:
            silent = x.get("silent")
            out.append({"level": "warn", "what": f"item {x['item']}", "says": f"the lease {x.get('block')} held on it "
                        f"expired" + (f": its run was silent {fmt(silent / 60)} min" if silent else "")
                        + "; it went back to be taken again"})
    for c in snap.get("cycles", []):                 # precedence that goes round (SPEC §5a, relations)
        said = ", ".join(c[:6]) + (f" and {len(c) - 6} more" if len(c) > 6 else "")
        out.append({"level": "warn", "what": f"item {c[0]}", "item": c[0],
                    "says": f"a cycle of precedence relations: {said} each wait on another, so none can be ready. "
                    f"Take one of the links away"})
    for x in snap.get("findings", []):               # a kind's latest finding (its `attention:` field, SPEC §5a)
        if x.get("error"):
            out.append({"level": "warn", "what": f"items {x['kind']}", "says": f"its latest {x['field']} could not be "
                        f"read ({x['error']})"})
        else:
            text = x["says"] if len(x["says"]) <= 400 else x["says"][:397] + "..."
            out.append({"level": "warn", "what": f"item {x['item']}", "item": x["item"], "says": text})
    for w in snap.get("quarantined", []):
        out.append({"level": "warn", "what": f"workspace {w['pool']}-{w['slot']}",
                    "says": f"quarantined ({w.get('why') or 'dirty or broken'}): never reused until freed, ergostat "
                    f"workspaces {w['pool']} --free {w['slot']}"})
    if snap.get("reports"):                         # reports upstream waiting for the owner to read (SPEC §12m): one line
        rs = snap["reports"]
        out.append({"level": "warn", "what": "reports upstream", **({"item": rs[0]["id"]} if len(rs) == 1 else {}),
                    "says": (f"{len(rs)} drafted" if len(rs) > 1 else f"\u201c{rs[0]['title'][:70]}\u201d drafted")
                    + " about ergostat itself, scrubbed, for you to read and submit by hand if you choose: ergostat report"})
    for h in snap.get("hints", []):                  # a goal's: the goal named once, as its heading
        goal = f"goal {h['goal']}" if h.get("goal") else None
        out.append({"level": "hint", "what": goal, "goal": h["goal"], "says": h["says"].removeprefix(goal + " ")} if goal
                   else {"level": "hint", "what": f"controller {h['controller']}", "controller": h["controller"], "says": h["says"]})
    for name, r in snap["residuals"].items():
        if r["significant"]:
            out.append({"level": "warn", "what": f"stock {name}", "part": f"stock.{name}",
                        "link": f"/diagram?around=stock/{name}",
                        "says": f"changed {fmt(r['change'])}, the known flows explain "
                        f"{fmt(r['explained'])}: {fmt(r['unexplained'])} unexplained" + (f" ({r['why']})" if r.get("why") else "")})
    from .inbox import entries as en
    asks = [{"level": "warn", "what": e["id"], "link": e["link"], "answer": e["verbs"], "kind": e["kind"],   # waiting on a person
             **{k: e[k] for k in ("fold", "about", "system", "links") if e.get(k)},
             "object": e.get("action") or e.get("block") or "",                         # what the answer is about
             **{k: e[k] for k in ("flow", "unit") if k in e},                    # what a number answered means
             "says": f"{e['summary']}, waiting {human(e['age'])}" + (f" (why: {e['why']})" if e.get("why") else "")
             + (f"; {e['record']}" if e.get("record") else "") + (f". {e['suggest']}" if e.get("suggest") else "")
             + (f". runs: {e['run']}" if e.get("run") else "") + (f". {en.command(e)}" if e["verbs"] else ""),
             "first": e["summary"] + (f" because {by}" if by else ""), "age": human(e["age"]), "run": e.get("run"),
             "entry": {k: e[k] for k in ("id", "kind", "summary", "age", "link", "verbs", "why", "warn", "record",
                                         "suggest", "flow", "unit", "run", "block", "system", "title", "waits",
                                         "details", "links", "buttons") if k in e},
             "cli": en.command(e), "record": e.get("record"), "suggest": e.get("suggest"),
             "more": None if by else e.get("why") or None}         # an action's reason ends its sentence, said once
            for e in snap.get("inbox", []) for by in [e["kind"] == "action" and not e.get("warn") and e.get("why")]]
    out = sorted(out, key=lambda a: LEVELS.get(a["level"], 1))           # problems first, then what waits on a person
    return [a for a in out if a["level"] == "bad"] + asks + [a for a in out if a["level"] != "bad"]


def _agent_link(name: str) -> str:
    """An agent's page (its runs, its daemon's processes: the Agents dashboard's)."""
    from urllib.parse import quote
    return f"/agents/{quote(name, safe='')}"


def _refused_link(name: str) -> str:
    """The lines an agent printed that ergostat refused: its ``agent.refused`` events, on the Events page."""
    from urllib.parse import quote
    return f"/query?source=events&match=agent.refused&item={quote(name, safe='')}"


HOURS = ("h", "hour", "hours", "hr", "hrs")     # (spec/compile.py HOUR_WORDS: a time kept in hours)


def said(x, unit: str | None = "") -> str:
    """A value as a diagram says it beside its setpoint: a time kept in hours as a duration (0.629 hours: 37m), so
    its two sides compare in one unit; else the number, thousands separated (9,357), as the page's tables say it."""
    if x is None or isinstance(x, bool) or not isinstance(x, int | float):
        return fmt(x)
    if (unit or "").strip().lower() in HOURS:
        from .durations import human
        return ("−" if x < 0 else "") + human(abs(x) * 3600.0) if x else "0"
    if abs(x) >= 1000:
        return f"{x:,.0f}"
    return fmt(x)


def fmt(x) -> str:
    if x is None:
        return "?"
    if isinstance(x, float):
        if x == int(x) and abs(x) < 1e9:
            return str(int(x))
        return f"{x:.3g}" if abs(x) < 100 else f"{x:.0f}"
    return str(x)
