"""Aggregate, not per object (``spec/craft.py``'s ``one-object-stock``, ``trickle-flow``, ``one-object-loop``): what
the record and the extreme-conditions runs say of the parts a model may hold per object, where the structure alone
cannot.

- A stock is **one object's** when its readings never passed 1 over a meaningful span (``MIN_READINGS`` readings over
  ``SPAN`` at least) and no extreme condition pushes it past 1 (``extremes.peaks``, the stock started empty). A stock
  the conditions fill past 1 is **dormant** (empty most of the time, filling when a valve fails): an aggregate that
  waits for its failure, never noted. A stock its sensor pins to one object is noted from its structure; one read by a
  command, a query or a daemon only when the record read nothing but 0 and 1, and both.
- A flow of things (items entering or leaving a state, a valve's openings: counted, never a quantity read) is a
  **trickle** when fewer than ``FEW`` of them pass in its window: its stock's turnover time (the stock's mean
  level over its mean outflow, on the record; else the model's own time constant of the stock) or the time its sensor
  reads the rate over, whichever is longer, an hour at least. A flow that never moved is ``not-exercised``
  (``exercised.py``), not a trickle; a rare flow read over a long enough ``over:`` passes ``FEW`` in it, and is not one.

With no record (or too short a one) only the structure and the extreme conditions are judged, and the notes say the
record was not. Nothing here ever proposes removing a part."""

from __future__ import annotations

import time

from ..durations import human
from ..spec.ir import Spec
from . import observe as ob

FEW = 3.0                  # fewer units than this through a flow in its window: a trickle
MIN_READINGS = 20          # a stock's readings: fewer say nothing either way
SPAN = 3600.0              # nor does less record than this (s)
HOUR = 3600.0
BUDGET = 5.0               # seconds the extreme conditions may take for the stocks noted
_PEAKS: dict = {}          # (model version, stocks) → extremes.peaks: the model's, whatever the record


def _num(v: float) -> str:
    return f"{v:.3g}"


def _readings(data: ob.Data, ref: str) -> list[tuple[float, float]]:
    vals, at = data.values.get(ref) or [], data.at.get(ref) or []
    edges = data.grid.edges()
    return [(at[i] if i < len(at) and at[i] is not None else edges[i], v) for i, v in enumerate(vals) if v is not None]


def peaks(spec: Spec, stocks: list[str]) -> dict[str, dict]:
    if not stocks:
        return {}
    from . import extremes as ex
    from . import version as ver
    key = (ver.version(spec), tuple(sorted(stocks)))
    if key not in _PEAKS:
        try:
            _PEAKS[key] = ex.peaks(spec, list(key[1]), budget=BUDGET)
        except Exception:                              # a model the runs cannot take says nothing here
            _PEAKS[key] = {}
        if len(_PEAKS) > 64:
            _PEAKS.pop(next(iter(_PEAKS)))
    return _PEAKS[key]


def judge(spec: Spec, data: ob.Data | None) -> dict:
    """What ``craft.per_object`` takes: ``{"stocks": {name: {one, opaque, record, extremes}}, "flows": {name: {says,
    units, window, siblings}}}``."""
    from ..spec import craft
    cand = {n: st for n, st in spec.stocks.items() if not craft.ours(n, st) and (craft.pinned(spec, st) or craft.opaque(st))}
    stocks: dict[str, dict] = {}
    for n, st in cand.items():
        pin = craft.pinned(spec, st) is not None
        got = _readings(data, f"stock.{n}") if data is not None else []
        span = got[-1][0] - got[0][0] if len(got) > 1 else 0.0
        if len(got) < MIN_READINGS or span < SPAN:
            if not pin:
                continue                               # what it counts is not in the model, and the record says nothing yet
            stocks[n] = {"one": True, "opaque": False,
                         "record": f"the record: not judged yet ({len(got)} reading{'s' if len(got) != 1 else ''} over "
                                   f"{human(span)}; it takes {MIN_READINGS} over {human(SPAN)})" if got else
                                   "the record: not judged yet (no readings)"}
            continue
        vs = [v for _, v in got]
        top = max(vs)
        if top > 1 + 1e-9:
            stocks[n] = {"one": False, "record": f"read up to {_num(top)}"}
            continue
        if not pin and not ({0.0, 1.0} <= set(vs) and all(v in (0.0, 1.0) for v in vs)):
            continue                                   # a reading between, or never 1: a level, or a quiet one
        stocks[n] = {"one": True, "opaque": not pin,
                     "record": f"the record never read it past 1 ({len(got)} readings over {human(span)})"}
    pk = peaks(spec, list(stocks))
    for n, x in stocks.items():
        if not x["one"]:
            continue
        p = pk.get(n)
        if p is None:
            x["extremes"] = "the extreme-conditions runs: not judged (the model cannot be run)"
            if x.get("opaque"):
                x["one"] = False                       # neither structure nor the runs say it: not said
        elif not p["moved"]:
            x["extremes"] = "no flow moves it in the model, so no extreme condition can push it past 1"
        elif p["peak"] > 1 + 1e-9:
            x["one"], x["extremes"] = False, f"dormant: {p['condition']}, it fills to {_num(p['peak'])}"
        elif p["run"] < p["of"]:
            x["extremes"] = f"the extreme-conditions runs: {p['run']} of {p['of']} run in time, none pushed it past 1"
            if x.get("opaque"):
                x["one"] = False
        else:
            x["extremes"] = f"none of the {p['of']} extreme conditions pushes it past 1 (at most {_num(p['peak'])})"
    return {"stocks": stocks, "flows": trickles(spec, data) if data is not None else {}}


def _window(spec: Spec, name: str) -> float:
    """The time a flow's sensors read its rate over (s): an hour when they say none."""
    return max([s.window for s in spec.flows[name].sensors.values() if s.window] or [HOUR])


def _discrete(spec: Spec, data: ob.Data, name: str) -> bool:
    """A flow of things one can count: its items entering or leaving a state (no ``sum:``), or its valve's openings,
    counted as they moved."""
    ref = f"flow.{name}"
    if not ob.is_counted(data, ref):
        return False
    q = next((s.items for s in spec.flows[name].sensors.values() if s.items), None)
    return (not q.get("sum")) if q else str(data.how.get(ref) or "").startswith("opened by")


def _mean(data: ob.Data, ref: str) -> float | None:
    got = [v for v in data.values.get(ref) or [] if v is not None]
    return sum(got) / len(got) if got else None


def _turnover(spec: Spec, data: ob.Data, stock: str, taus: dict | None) -> float | None:
    """The stock's turnover time (s): its mean level over its mean outflow (else inflow) on the record; else the
    model's own time constant of it."""
    level = _mean(data, f"stock.{stock}")
    outs = [_mean(data, f"flow.{n}") for n, f in spec.flows.items() if f.source == stock]
    ins = [_mean(data, f"flow.{n}") for n, f in spec.flows.items() if f.target == stock]
    through = sum(abs(v) for v in outs if v) or sum(abs(v) for v in ins if v)
    if level is not None and level > 0 and through > 0:
        return level / through * HOUR
    t = (taus or {}).get(f"stock.{stock}")
    return t * HOUR if t else None


def trickles(spec: Spec, data: ob.Data) -> dict[str, dict]:
    """Each measured flow through which fewer than ``FEW`` units pass in its window, on the record."""
    from ..spec import craft
    from . import extremes as ex
    from .exercised import _extent
    lo, hi = _extent(data)
    seen = max(hi - lo, 0.0)                           # the span the record reaches
    taus = None
    out: dict[str, dict] = {}
    for n, f in spec.flows.items():
        ref = f"flow.{n}"
        if craft.ours(n, f) or data.how.get(ref) in (None, "declared", "not measured"):
            continue
        got = [v for v in data.values.get(ref) or [] if v is not None]
        if len(got) < MIN_READINGS or seen <= 0:
            continue
        if not _discrete(spec, data, n):
            continue                                   # a quantity read (GB an hour): no units to count through it
        units = data.counted[ref].total[-1]
        if units <= 0:
            continue                                   # never moved: not exercised (exercised.py), not a trickle
        stock = f.source or f.target
        tau = None
        if stock:
            if taus is None:
                try:
                    taus = ex.time_constants(spec) or {}
                except Exception:
                    taus = {}
            tau = _turnover(spec, data, stock, taus)
        w = max(tau or 0.0, _window(spec, n), HOUR)
        if seen < w:
            continue                                   # less record than one window: not judged yet
        per = units / seen * w
        if per >= FEW:
            continue
        sib = sorted(m for m, x in spec.flows.items() if m != n and not craft.ours(m, x) and stock and
                     ((f.source and x.source == f.source) or (f.target and x.target == f.target)))
        why = (f"{stock}'s turnover time, {human(w)}" if tau and tau >= max(_window(spec, n), HOUR) else
               f"the {human(w)} its sensor reads it over" if _window(spec, n) > HOUR else "an hour")
        out[n] = {"units": per, "window": w, "siblings": sib,
                  "says": f"{_num(per)} {f.unit or 'units'} pass in {why} ({_num(units)} over {human(seen)} of record)"}
    return out


def rejudged(spec: Spec, problems: list, data: ob.Data | None) -> list:
    """``problems`` with the per-object notes said again on the record (``data``; None: none yet) and the extreme
    conditions, in place of the structure's alone."""
    from ..spec import craft
    from ..spec.load import Problem
    keep = [x for x in problems if x.code not in craft.PER_OBJECT]
    if any(x.level == "error" for x in problems):
        return problems
    new: list = []
    craft.per_object(spec, lambda code, msg, where, about: new.append(Problem("note", msg, where, code, about)),
                     judge(spec, data))
    return keep + new


def of_project(p, spec: Spec) -> ob.Data | None:
    """The record on the reference window (the last day) for ``spec``, or None when there is none to read."""
    try:
        if not p.measurements.count():
            return None
        from . import exercised as ex
        return ex.of_project(p, spec, time.time())[0]
    except Exception:                                  # a record that cannot be read says nothing here
        return None
