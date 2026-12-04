"""A drafted observed loop judged on held-out time (SPEC §12e3a; docs/proposals/joint-structure-search.md §14, item 5):
the judge's replay cannot judge a loop (a controller ergostat does not run has no law in the replay), so its own claim
is tested instead, on the record after the change was made: that the controller's decisions follow the stock it senses
as its fit said.

The change carries ``loop`` (``dyndraft.loop_drafts``): the controller's family (its records), its valves' kinds of
event and each one's effect on what it senses, the sensed stock, its lag, and the line its decisions followed before
the change was made, ``action = a + b·level``. On each of its records since (at most ``MOST``): the level the stock's
own sensor read at the lag before it, and its action, the valve events within its ``window`` after it, signed (or the
number its records carry that dyninfer fitted as its decision, ``field``: a staffing level's desired count); a
decision its valves' sources capped (it moved all they held: ``sources``) says nothing of the level and is left out. The fit is
then **held out**: its skill ``1 - SSE/SST`` against the held-out actions' own mean (a controller that ignores the
level). It passes with ``LEAST`` decisions or more and a skill of ``PASS`` or more, the slope the same sign; it fails
with ``GIVE_UP`` decisions and a skill of 0 or less (or the slope reversed); else it waits. An outer loop (a cascade's,
its action the setpoint it hands on) passes once its records go on and is always the owner's to write
(``loop.owner``): its own claim is judged through its inner loop.

The change pipeline verifies a written loop the same way on the record since it was written (``verify``), so a loop
whose decisions stopped following its stock regresses and is reverted by policy (``changepipe.verify``)."""

from __future__ import annotations

from bisect import bisect_left, bisect_right

WINDOW = 10.0          # a valve's event follows its controller's record within this many seconds (dyninfer's)
LEAST = 12             # held-out decisions before a verdict
GIVE_UP = 48           # ... and before a failure
PASS = 0.1             # the held-out skill a loop passes at
MOST = 2000            # records read at most
TIE = 1e-3             # (s) the level a record read: just before the record's own instant (dyninfer's loops.TIE)


def window(loop: dict) -> float:
    """How long after a record its valves' events are its action: the window the fit was made with (``window_s``,
    dyninfer's on the record's own clock), else ``WINDOW`` and at most a tenth of its period (a dispatcher deciding
    every 6 s: the next decision's starts are not this one's)."""
    if loop.get("window_s"):
        return float(loop["window_s"])
    p = float(loop.get("period_s") or 0.0)
    return min(WINDOW, p / 10) if p > 0 else WINDOW


def _series(spec, stock: str) -> str | None:
    st = spec.stocks.get(stock)
    if st is None or not st.sensors:
        return None
    return next(iter(st.sensors.values())).series


def records(p, spec, fam, since: float, until: float | None = None, n: int = MOST) -> list[dict]:
    """The controller's records: its family's events (``[source, type]``), or those of them the model's projection
    reads as its kind (``[source, type, "projection.kind"]``: a family dyninfer told apart by the model's kinds,
    ``record.kinds_of``)."""
    got = p.events.query(n=n if len(fam) == 2 else n * 20, source=fam[0], type=fam[1], since=since, until=until) or []
    if len(fam) == 2:
        return got
    proj, _, kind = str(fam[2]).partition(".")
    k = (spec.items or {}).get(proj)
    if k is None:
        return []
    out = []
    for e in got:
        try:
            ek = k.kind_of(e) if k.reads(e) else None
        except Exception:                            # noqa: BLE001  (an event its fold cannot read: not its kind)
            ek = None
        if ek is not None and ek.name == kind:
            out.append(e)
    return out[:n]


def held_out(p, spec, loop: dict, since: float, until: float) -> dict:
    """The loop's decisions on ``[since, until]``, its fit's held-out skill on them: ``{n, skill, slope, why}``."""
    fam = loop.get("decides")
    fit = loop.get("fit")
    if not isinstance(fam, list) or len(fam) not in (2, 3) or not fit:
        return {"n": 0, "skill": None, "why": "its fit was not kept (an outer loop, or too few decisions before)"}
    a, b = float(fit[0]), float(fit[1])
    ser = _series(spec, str(loop.get("sensor")))
    if ser is None:
        return {"n": 0, "skill": None, "why": f"stock {loop.get('sensor')} has no sensor in the model"}
    lag = float(loop.get("lag_s") or 0.0)
    win = window(loop)
    recs = records(p, spec, fam, since, until)
    marks = []
    for (f, sign) in loop.get("valve_types") or []:
        for e in records(p, spec, list(f), since, until + win, n=MOST * 4):
            marks.append((float(e["time"]), float(sign)))
    marks.sort()
    ts = [t for t, _ in marks]
    pts = p.measurements.range(ser, since - lag - 3600.0, until) or []
    pts = sorted(pts)
    pt = [t for t, _ in pts]
    srcs = []                                        # (its valves' sources: a decision they capped is not judged)
    for s_ in loop.get("sources") or []:
        sr = _series(spec, str(s_))
        got_ = sorted(p.measurements.range(sr, since - 3600.0, until) or []) if sr else []
        if got_:
            srcs.append(([t for t, _ in got_], [v for _, v in got_]))
    xs, ys, capped = [], [], 0
    field = loop.get("field")
    for e in recs:
        t = float(e["time"])
        i = bisect_right(pt, t - lag - TIE)          # (what it read: before the moves stamped with its record)
        if not i:
            continue
        if field:                                    # (its decision a number its records carry: never capped)
            v = _path(e.get("data"), str(field))
            if v is not None:
                xs.append(pts[i - 1][1])
                ys.append(v)
            continue
        lo, hi = bisect_left(ts, t), bisect_right(ts, t + win)
        act = sum(s for _, s in marks[lo:hi])
        if srcs:
            held = sum(vs[k - 1] for tt, vs in srcs for k in [bisect_right(tt, t - TIE)] if k)
            if abs(act) >= held:
                capped += 1
                continue
        xs.append(pts[i - 1][1])
        ys.append(act)
    n = len(xs)
    if n < 2:
        return {"n": n, "skill": None, "why": f"{n} decisions held out"}
    my = sum(ys) / n
    sst = sum((y - my) ** 2 for y in ys)
    sse = sum((y - (a + b * x)) ** 2 for x, y in zip(xs, ys))
    mx = sum(xs) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx > 0 else 0.0
    skill = 1 - sse / sst if sst > 0 else None
    return {"n": n, "skill": None if skill is None else round(skill, 4), "slope": round(slope, 4),
            "fitted_slope": round(b, 4), "capped": capped, "why": None}


def _path(data, path: str) -> float | None:
    """A number at a dotted path of an event's data (dyninfer's ``record.numbers``)."""
    for k in path.split("."):
        if not isinstance(data, dict):
            return None
        data = data.get(k)
    return float(data) if isinstance(data, int | float) and not isinstance(data, bool) else None


def verdict(got: dict, fit_slope: float | None) -> tuple[str | None, str]:
    n, sk = got.get("n") or 0, got.get("skill")
    if sk is None:
        return (None, got.get("why") or "no variation held out yet") if n < GIVE_UP else \
            ("inconclusive", f"{n} decisions held out, and the level it senses did not vary: nothing to judge by")
    same = fit_slope is None or got.get("slope", 0.0) * fit_slope > 0
    said = (f"its decisions on the record held out ({n}) follow the level it senses with skill {sk:g} against a "
            f"controller that ignores it (the slope {got.get('slope')} held out, {fit_slope} before)")
    if n >= LEAST and sk >= PASS and same:
        return "passed", said
    if n >= GIVE_UP and (sk <= 0 or not same):
        return "failed", said
    return None, said + f"; it needs {LEAST if n < LEAST else GIVE_UP} decisions"


def judged(p, x: dict, spec) -> tuple[str | None, str, dict]:
    """A drafted loop judged on the record since it was made: ``(verdict or None to wait, why, evidence)``."""
    import time
    from . import trial as tr
    loop = x.get("loop") or {}
    new = [f for f in (x.get("findings") or {}).get("new") or [] if not f.startswith(("size-unknown", "external-"))]
    if new:
        return "failed", f"check finds what it did not before: {', '.join(new[:4])}", {"new_findings": new}
    try:
        tr.spec_after(p, tr.edits_of(x))
    except tr.TrialError as e:
        return "failed", f"its edit no longer applies ({e})", {}
    since = float(x.get("made") or x.get("created") or time.time())
    if loop.get("outer"):                      # its decisions are a setpoint handed on: its inner loop is judged by
        fam = loop.get("decides")              # its valves; this one passes once its records go on, and is the owner's
        n = len(records(p, spec, fam, since, n=LEAST)) if isinstance(fam, list) else 0
        if n < LEAST:
            return None, f"an outer loop: {n} of its records since it was made, {LEAST} wanted", {"n": n}
        return "passed", (f"an outer loop: its records go on ({n} since it was made), and the inner goal it sets is in "
                          f"the model; whether it is the loop you run is yours to say (its inner loop is judged by its "
                          f"decisions held out)"), {"n": n}
    moved = measured_since(p, spec, str(loop.get("sensor")))
    if moved and moved > since:                # what it senses was measured otherwise before: judged from then on
        since = moved
    got = held_out(p, spec, loop, since, time.time())
    v, why = verdict(got, (loop.get("fit") or [None, None])[1])
    if moved and moved >= since:
        why += f" (held out since {loop.get('sensor')} was last measured anew, {time.time() - moved:.0f}s ago)"
        got["since"] = since
    return v, why, got


def measured_since(p, spec, stock: str) -> float | None:
    """When what ``stock`` reads last changed: the latest change written that touches the stock or the projection its
    sensor counts (``items.NAME``; a projection healed to take a kind of event it missed, so that failed jobs stop
    counting as rendering). Its readings before then measured something else, and judge nothing of a loop on it."""
    st = spec.stocks.get(stock)
    refs = {f"stock.{stock}"} | {f"items.{(s.items or {}).get('kind')}" for s in (st.sensors.values() if st else ())
                                 if (s.items or {}).get("kind")}
    from . import proposals as pr
    at = None
    for y in pr.stored(p).values():
        if y["state"] not in pr.WRITTEN or not y.get("decided"):
            continue
        said = {*(y.get("parts") or []), *((y.get("subject") or {}).get("refs") or []), *str(y.get("target") or "").split(", ")}
        if said & refs:
            at = max(at or 0.0, float(y["decided"]))
    return at


def verify(p, spec, x: dict, since: float, until: float) -> tuple[str | None, str]:
    """A written loop on the record since it was written (the change pipeline's verify): verified, regressed or None."""
    loop = x.get("loop") or {}
    got = held_out(p, spec, loop, since, until)
    v, why = verdict(got, (loop.get("fit") or [None, None])[1])
    return {"passed": "verified", "failed": "regressed"}.get(v or "", None), why
