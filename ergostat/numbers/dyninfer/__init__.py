"""dyninfer: the stocks, flows, control loops and cascades of a system, inferred layer on layer from its materializations
and its event record. It is stage 1 of the joint structure search (docs/proposals/joint-structure-search.md, section
14), the layered baseline: what the joint search (stage 3) must beat, made as good as inference one layer at a time can
honestly be. Standard library only at runtime.

    materializations -> stocks and flows (``structure``) -> loops and cascades (``loops``) -> laws and a predictor
    (``laws``) -> the joint score in bits (``bits``)

- **stocks**: each state of a materialization that its objects leave (a count); a quantity read off a gauge (a sum of other
  events' fields: units in, shipped and adjusted out) or carried by objects (units on open purchases), owner's
  decision 6; a state no object leaves is the cloud; a state its objects pass in under a minute is no stock; a gauge
  of a sum of stocks is an auxiliary, not a stock; a stock that fills only when something fails is dormant, kept.
- **flows**: each transition, each quantity term, the clouds explicit; the stocks conserve by construction, and what a
  gauge says beyond its flows is its residual, measured (invariant 7).
- **loops**: a controller (a record its valves follow) whose decisions follow a stock at a lag, out of sample, the
  sign holding in both halves of the record; its sensor may be what a reading tracks (owner's decision 7); each loop
  a claim put to two tests before it is said (``claims``): closure and a timing null. **cascades**: an outer controller whose decision an inner one is handed as its setpoint.
- **laws**: each flow's law across materializations, the stocks run forward, calibrated against persistence.
- **bits**: held-out code length plus structure (owner's decision 1), ``b_loop`` the survivorship prior (decision 2:
  tuned on the bench, overridable here per system).

Everything it infers is marked ``inferred: True`` with its evidence (invariant 11). It reads values, never a field's
name for its meaning, so it infers the same name-blind. Its cost is linear in the events it reads; what it fits is
bounded (``laws.MOST`` steps, ``bits.MOST_STEPS``)."""

from __future__ import annotations

from . import bits as bt
from . import claims
from . import laws
from . import loops as lps
from . import structure
from .record import Record


def infer(events: list[dict], materializations: list[dict], cut: float | None = None, b_loop: float | None = None,
          b_cascade: float | None = None) -> dict:
    """The dynamics of ``events`` given ``materializations`` (``{"name", "members": {event id: {object: state}}}``), learnt
    from the events up to ``cut`` (None: all of them) and observed over all of them: ``{"stocks", "flows", "readings",
    "loops", "controllers", "handed", "transient", "predict", "bits", "record"}``. ``b_loop`` and ``b_cascade``
    override the bits' survivorship prior for this system."""
    rec = Record(events, materializations, cut)
    m = structure.build(rec)
    m["record"] = rec
    lps.infer(rec, m)
    step = bt.step_for(rec)
    laws.drivers(rec, m, step)
    lps.orient(rec, m, step)
    claims.judge(m)
    m["predict"] = laws.predictor(rec, m)
    m["bits"] = bt.score(rec, m, b_loop=bt.B_LOOP if b_loop is None else b_loop,
                         b_cascade=bt.B_CASCADE if b_cascade is None else b_cascade)
    return m


def bench(m: dict) -> dict:
    """The inferred dynamics in the bench's format (research/materialization-inference/bench/dynscore.py)."""
    stocks = {n: {"levels": s["series"].levels()} for n, s in m["stocks"].items()}
    flows = {n: {"from": f["from"], "to": f["to"],
                 "moves": [[t, q] for t, q in zip(f["times"], f["qty"])] if f.get("qty") else list(f["times"])}
             for n, f in m["flows"].items()}
    loops = {n: {"sensor": x["sensor"], "setpoint": x["setpoint"], "acts_on": list(x["acts_on"]), "sign": x["sign"],
                 "lag_s": x["lag_s"]} for n, x in m.get("loops", {}).items()}
    return {"stocks": stocks, "flows": flows, "loops": loops, "predict": m.get("predict"),
            "bits": (m.get("bits") or {}).get("total")}
