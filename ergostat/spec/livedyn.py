"""The model's equations worked out live, as the engine runs (SPEC §7b, *Live equations*; docs/proposals/live-equations.md).

At each pass the engine (``Engine.evaluate``) moves this on to the pass's time:

- every flow and auxiliary with an ``equation:`` whose parameters all have values, and which no sensor reads (and no
  block sets), is worked out at the moment's values: its inputs are the parts' signals (a sensor's reading, a declared
  rate, a block's output, another equation's value, a live stock), held over the step;
- every stock with no sensor, whose flows all have a value (an equation, a sensor, a declared rate), is **integrated
  live** from its flows over the wall-clock time since the last pass (in hours, the model's time), from its ``initial``
  (else 0), or from the value it last had (its ``live/stock.NAME`` series) after a restart;
- the delays (``SMOOTH``, ``DELAY1``, ...) keep their hidden stocks between passes; they start in equilibrium with
  their input when the engine starts (they are not kept across a restart).

The arithmetic is the replay's (``numbers/simulate.py``'s ``Stepper``): a step a quarter of the fastest time constant at
the operating point, a stock faster than that settled implicitly, a fast delay stepped within the step.

A sensor's reading always wins: a part with a sensor is what was read, and its equation is judged against it by the
replay (``numbers/residuals.py``), as before. Each live value is a signal like a reading (``auxiliary.NAME``), so a goal
is judged on it and a block reads it, and it is kept in the metrics store as ``live/KIND.NAME`` (at most every
``RECORD_EVERY`` seconds, and whenever it moves by more than a hundredth) for the page and a restart."""

from __future__ import annotations

import math

from ..numbers import simulate
from . import equation as eq
from .ir import Spec

RECORD_EVERY = 15.0        # seconds between rows of a live value that keeps moving
MOVED = 0.01               # ... a row at once when it moves by more than this share (or by this much near 0)


def series(ref: str) -> str:
    """The metrics series a live value is kept in: ``live/auxiliary.x``."""
    return f"live/{ref}"


def _sensed(spec: Spec, kind: str, name: str) -> bool:
    t = spec.measured(kind).get(name)
    if t is None:
        return False
    if t.sensors:
        return True
    return kind == "auxiliary" and spec.setter_of(name) is not None


def plan_of(spec: Spec) -> tuple[simulate.Plan, list[str]] | None:
    """The live plan: the equations to work out (those of unsensed parts whose parameters have values), and the stocks
    to integrate (unsensed, every flow with a value). None: nothing in the model is live. Kept once a model."""
    kept = spec.lookups().kept
    if "livedyn.plan" in kept:
        return kept["livedyn.plan"]
    given = {f"flow.{n}" for n, f in spec.flows.items() if f.equation and _sensed(spec, "flow", n)}
    given |= {f"auxiliary.{n}" for n, a in spec.auxiliaries.items() if a.equation and _sensed(spec, "auxiliary", n)}
    got = None
    if any(f.equation for f in spec.flows.values()) or any(a.equation for a in spec.auxiliaries.values()):
        try:
            pl = simulate.plan(spec, given=given)
        except Exception:                                   # noqa: BLE001 (its equations cannot run: nothing is live)
            pl = None
        if pl is not None:
            stocks = [s for s in pl.integrate if not spec.stocks[s].sensors and s not in pl.remote
                      and all(f"flow.{f.name}" in pl.eqs or spec.flows[f.name].sensors or spec.flows[f.name].rate is not None
                              for f in spec.flows_of(s))]
            if pl.eqs or stocks:
                got = (pl, stocks)
    kept["livedyn.plan"] = got
    return got


def live_parts(spec: Spec) -> set[str]:
    """The parts ergostat works out live (``stock.x``, ``flow.x``, ``auxiliary.x``): a goal on one can be judged though no
    sensor reads it."""
    got = plan_of(spec)
    if got is None:
        return set()
    pl, stocks = got
    return set(pl.eqs) | {f"stock.{s}" for s in stocks}


class Live:
    """The live equations and stocks of one model, stepped by the engine's passes."""

    def __init__(self, spec: Spec, restore=None, carry: Live | None = None):
        """``restore(series)``: the newest (time, value) kept of a series, or None (a stock's value after a restart).
        ``carry``: the ``Live`` of the model before a swap: its stocks' values and its time go on."""
        self.spec = spec
        got = plan_of(spec)
        self.pl, self.stocks = got if got is not None else (None, [])
        self.t: float | None = carry.t if carry is not None else None
        self.state: dict[str, float] = {}
        self.recorded: dict[str, tuple[float, float]] = {}
        if carry is not None:
            self.recorded = dict(carry.recorded)
        for s in self.stocks:
            v = carry.state.get(s) if carry is not None else None
            if v is None and restore is not None:
                try:
                    r = restore(series(f"stock.{s}"))
                except Exception:                           # noqa: BLE001 (a store with none kept)
                    r = None
                v = r[1] if r else None
            if v is None:
                v = spec.stocks[s].initial if spec.stocks[s].initial is not None else 0.0
            self.state[s] = float(v)
        self.st = simulate.Stepper(self.pl, self.stocks) if self.pl is not None else None
        if self.st is not None:
            self.reads = sorted({r for c in self.pl.eqs.values() for r in eq.refs(c.tree)} - set(self.pl.eqs))
            self.flows = sorted({f for s in self.stocks for f in (*self.pl.flows_in[s], *self.pl.flows_out[s])}
                                - set(self.pl.eqs))

    def __bool__(self) -> bool:
        return self.st is not None

    def _inputs(self, sig: dict) -> set[str]:
        """The parts the equations read, and the measured flows of the live stocks, from the signals (a live stock from
        its own state). Returns the equations and flows not known now: one reading a part with no value yet (taken as
        0 in the arithmetic, never shown)."""
        V, missing = self.st.V, set()
        for r in self.reads:
            if r.startswith("stock.") and r[6:] in self.state:
                V[r] = self.state[r[6:]]
                continue
            v = sig.get(r)
            if isinstance(v, int | float) and not isinstance(v, bool):
                V[r] = float(v)
            else:
                V[r], _ = 0.0, missing.add(r)
        for f in self.flows:
            v = sig.get(f)
            if isinstance(v, int | float) and not isinstance(v, bool):
                V[f] = float(v)
            else:
                V[f], _ = 0.0, missing.add(f)
        for r in self.pl.order:                             # (in order: what an unknown one feeds is unknown)
            if any(x in missing for x in eq.refs(self.pl.eqs[r].tree)):
                missing.add(r)
        return missing

    def step(self, now: float, sig: dict) -> dict[str, float]:
        """Moved on to ``now`` (seconds): the stocks integrated over the time since the last step, every equation worked
        out at the values now. Returns each live part's value known now (``stock.x``, ``flow.x``, ``auxiliary.x``)."""
        if self.st is None:
            return {}
        st = self.st
        missing = self._inputs(sig)
        held = any(f in missing for s in self.stocks for f in (*self.pl.flows_in[s], *self.pl.flows_out[s]))
        dt = 0.0 if self.t is None else max(0.0, (now - self.t) / 3600.0)
        self.t = now if self.t is None else max(self.t, now)
        try:
            if dt > 0 and self.stocks and not held:
                rate = st.rates(self.state)
                n = min(max(1, math.ceil(dt * rate * simulate.QUARTER)), simulate.MAX_SUBSTEPS)
                h = dt / n
                for _ in range(n):
                    for s in self.stocks:                   # (an equation reading a stock reads it as it is moved)
                        st.V[f"stock.{s}"] = self.state[s]
                    st.evaluate(h)
                    st.step(self.state, h)
                for s in self.stocks:
                    st.V[f"stock.{s}"] = self.state[s]
                st.evaluate()
            elif dt > 0:
                st.evaluate(dt)
                st.step(dict.fromkeys(self.stocks), dt)      # (its delays' stages move on; a held stock stays)
                st.evaluate()
            else:
                st.evaluate()
        except Exception:                                   # noqa: BLE001 (one bad step never stops the engine's pass)
            return {}
        out = {r: st.V[r] for r in self.pl.eqs if r not in missing and math.isfinite(st.V.get(r, math.nan))}
        out |= {f"stock.{s}": v for s, v in self.state.items() if math.isfinite(v)}
        return out

    def rows(self, now: float, values: dict[str, float]) -> list[tuple[str, float, float]]:
        """The rows to keep of these values now: a value moved by more than ``MOVED``, or still moving after
        ``RECORD_EVERY`` seconds."""
        out = []
        for r, v in values.items():
            last = self.recorded.get(r)
            if last is not None:
                t0, v0 = last
                if v == v0:
                    continue
                if abs(v - v0) <= MOVED * max(abs(v0), 1.0) and now - t0 < RECORD_EVERY:
                    continue
            self.recorded[r] = (now, v)
            out.append((series(r), now, v))
        return out
