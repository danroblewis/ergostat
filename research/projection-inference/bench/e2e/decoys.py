"""Decoy streams: a case's recording with an open-loop controller injected that looks like a loop and is none
(research-dyn's ``decoy.py``, insight wave2-4). Its decisions (``ops/plan.decision``) open batches
(``ops/batch.opened``, closed later), so the record holds a controller, its valve and a stock it moves, but nothing it
decides on is fed back from what it moves:

- ``sched``: a daily schedule (a sine over the day, plus noise): it senses its own batches, so a closure test passes
  it and only a timing null can reject it;
- ``ar``: a random walk (AR(1) about 3): neither;
- ``ff``: feedforward on the case's disturbance (its arrivals over the last five periods): strongly predictive, so a
  timing null passes it and only closure can reject it.

The judge's tests were designed against those three (the falsify review), so three more kinds, none of which any
test was designed or tuned on, are held out from them (``HELD``: read after a judge change, never tuned on):

- ``stale``: a planner that forecasts from the past: the disturbance's arrivals over five periods a day ago (the farm:
  a quarter of its record ago), as a staffing forecast made from yesterday's same hour is. Neither a timing null of
  shifts within a day nor a reading of the present tells it from a controller by its timing alone;
- ``burst``: maintenance windows: off most of the time, then on at a high level for a stretch (a two-state Markov
  switch, a long dwell off and a short one on), not a random walk's drift;
- ``mirror``: a report of what a true controller did: its decisions follow the case's first controller's own records
  (their first number that moves, summed over the last three periods, a period late), so they follow that
  controller's sensor through it, while its batches feed nothing back.

The case's truth is kept and the decoy's family added to its ``decoys``, so any loop deciding it is false by
construction (``parts.decoy_families``). Standard library only."""

from __future__ import annotations

import math
import random
from bisect import bisect_left

KINDS = ("sched", "ar", "ff", "stale", "burst", "mirror")
HELD = ("stale", "burst", "mirror")      # the kinds no judge test was designed on
FAMILY = "ops/plan.decision"
DAY = 86400.0


def inject(lines: list[dict], kind: str, seed: int, dist_times: list[float], period: float, cycle: float,
           mirror: list[tuple[float, float]] | None = None) -> list[dict]:
    """``lines`` (a recording's ``{at, event, source, data}``, sorted) with the decoy's decisions and batches added.
    ``mirror``: a true controller's ``(time, number)`` records (``mirror``'s)."""
    if kind not in KINDS:
        raise ValueError(f"decoy {kind!r}: one of {', '.join(KINDS)}")
    rng = random.Random(f"decoy/{kind}/{seed}")
    t0, t1 = lines[0]["at"], lines[-1]["at"]
    dist = sorted(dist_times)
    out = list(lines)
    n, level, t = 0, 3.0, t0 + 120.0
    on = False
    ago = min(DAY, (t1 - t0) / 4.0)
    mt = [x[0] for x in mirror or []]
    mv = [x[1] for x in mirror or []]
    mscale = None
    if kind == "mirror":
        if not mt:
            raise ValueError("decoy mirror: no controller's records to mirror")
        per = [sum(mv[bisect_left(mt, u - 3 * period):bisect_left(mt, u)])
               for u in [t0 + 120.0 + i * period for i in range(int((t1 - t0) / period))]]
        mean = sum(abs(v) for v in per) / max(1, len(per))
        mscale = 3.0 / mean if mean > 0 else 1.0
    while t < t1:
        if kind == "stale":                                # the arrivals over five periods, ``ago`` before
            a, b = bisect_left(dist, t - ago - 5 * period), bisect_left(dist, t - ago)
            level = (b - a) / 4.0 * (300.0 / (5 * period))
            k = max(0, round(level))
        elif kind == "burst":                              # off ~20 periods, on ~5, at 6
            on = (rng.random() > 1 / 5.0) if on else (rng.random() < 1 / 20.0)
            level = 6.0 if on else 0.5
            k = max(0, round(level + rng.gauss(0, 0.5)))
        elif kind == "mirror":                             # the controller's numbers over 3 periods, a period late
            a, b = bisect_left(mt, t - 4 * period), bisect_left(mt, t - period)
            level = abs(sum(mv[a:b])) * mscale
            k = max(0, round(level))
        elif kind == "ar":
            level = 3.0 + 0.97 * (level - 3.0) + rng.gauss(0, 0.6)
            k = max(0, round(level))
        elif kind == "sched":
            level = 3.0 * (1.0 + 0.6 * math.sin(2 * math.pi * ((t - t0) / cycle - 0.3)))
            k = max(0, round(level + rng.gauss(0, 0.5)))
        else:                                              # ff: the disturbance's arrivals over the last 5 periods
            a, b = bisect_left(dist, t - 5 * period), bisect_left(dist, t)
            level = (b - a) / 4.0 * (300.0 / (5 * period))
            k = max(0, round(level))
        out.append({"at": round(t, 3), "event": "plan.decision", "source": "ops",
                    "data": {"level": round(level, 3), "opened": k}})
        for _ in range(k):
            b = f"b{n:07d}"
            n += 1
            ts = t + rng.uniform(0.2, 2.0)
            out.append({"at": round(ts, 3), "event": "batch.opened", "source": "ops", "data": {"batch": b}})
            tc = ts + rng.expovariate(1 / (6 * period))
            if tc < t1:
                out.append({"at": round(tc, 3), "event": "batch.closed", "source": "ops", "data": {"batch": b}})
        t += period
    out.sort(key=lambda r: r["at"])
    return out


def disturbance(case, seed: int) -> tuple[str, str]:
    """The family of the case's disturbance (its arrivals): what an ``ff`` decoy feeds forward on."""
    if case.kind != "dyn":
        return ("farm-feed", "job.submitted")
    import dyngen
    _, _, td = dyngen.make(case.dyn, seed, case.events)
    for x in td["flows"].values():
        if x["kind"] == "disturbance" and "/" in x["rate_source"]:
            src, typ = x["rate_source"].split(" ")[0].split("/", 1)
            return (src, typ)
    raise ValueError(f"{case.name}: no disturbance to feed forward on")


def add_to_truth(truth: dict, kind: str) -> dict:
    """The case's truth with the decoy said: its decisions a decoy family (a loop on it is false)."""
    return {**truth, "decoys": {**(truth.get("decoys") or {}),
                                f"injected-{kind}": {"family": FAMILY, "field": "level", "injected": kind}}}


def controller_records(lines: list[dict], truth: dict) -> list[tuple[float, float]]:
    """The case's first true controller's records as ``(time, number)``: its family (``decides``, a ``*`` source any),
    the first numeric field of its data that takes more than one value."""
    for lp in (truth.get("loops") or {}).values():
        fam = str(lp.get("decides") or "")
        if "/" not in fam:
            continue
        src, typ = fam.split("/", 1)
        rows = [r for r in lines if r.get("event") == typ and (src == "*" or r.get("source") == src)]
        fields: dict = {}
        for r in rows:
            for k_, v in (r.get("data") or {}).items():
                if isinstance(v, int | float) and not isinstance(v, bool):
                    fields.setdefault(k_, []).append((r["at"], float(v)))
        for k_, pts in fields.items():
            if len({v for _, v in pts}) > 1:
                return sorted(pts)
        if rows:
            return [(r["at"], 1.0) for r in rows]
    return []


def make(lines: list[dict], case, kind: str, seed: int, truth: dict | None = None) -> list[dict]:
    """A case's recording (sorted lines) with a decoy of ``kind`` injected: the farm's period a minute and its cycle
    the record, a dyngen case's five minutes and a day. ``truth``: the case's (``mirror`` reads its controller)."""
    lines = sorted(lines, key=lambda r: r["at"])
    src, typ = disturbance(case, seed)
    dist = [r["at"] for r in lines if (r.get("source"), r.get("event")) == (src, typ)]
    farm = case.kind == "farm"
    period = 60.0 if farm else 300.0
    cycle = (lines[-1]["at"] - lines[0]["at"]) if farm else DAY
    mirror = controller_records(lines, truth or {}) if kind == "mirror" else None
    return inject(lines, kind, seed, dist, period, cycle, mirror)
