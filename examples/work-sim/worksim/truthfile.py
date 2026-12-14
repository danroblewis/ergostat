"""``truth.json``: what a run's world really is, in examples/modelling3-farm's shape, so the modelling e2e scoreboard
(research/materialization-inference/bench/e2e, truth.py) can score modelling on a run later with one more adapter.

The farm's keys, the same meaning: ``what``, ``materializations`` ({kind: {key, states, finished}}), ``stocks`` ({name: words
with "(kind: state)"}), ``flows`` ({name: {from, to, kind, law}}), ``loops`` ({name: {decides, sensor, setpoint, sign,
acts_on, every_s, lag_s, law}}), ``cascades`` and ``decoys``. Added, for the adapter to come (the farm's adapter maps
these by hand): ``families`` on a flow (the recorded event types that count it, ``SOURCE/TYPE``), ``of`` on a stock
({type, state}), ``disturbances`` (inputs no valve controls: each a residual modelling must name) and ``run`` (module,
arm, tier, seed).
"""
from __future__ import annotations

import json
import os

KEYS = ("what", "materializations", "stocks", "flows", "loops", "cascades", "decoys")


def check(t: dict) -> list[str]:
    bad = [f"missing {k}" for k in KEYS if k not in t]
    for n, s in (t.get("stocks") or {}).items():
        if not isinstance(s, str):
            bad.append(f"stock {n}: words, as the farm's")
    for n, f in (t.get("flows") or {}).items():
        for k in ("from", "to", "law"):
            if k not in f:
                bad.append(f"flow {n}: no {k}")
        for s in (f.get("from"), f.get("to")):
            if s is not None and s not in (t.get("stocks") or {}):
                bad.append(f"flow {n}: {s} is not a stock")
    for n, lp in (t.get("loops") or {}).items():
        for k in ("decides", "sensor", "setpoint", "sign", "acts_on", "law"):
            if k not in lp:
                bad.append(f"loop {n}: no {k}")
    return bad


def write(run: str, t: dict) -> str:
    bad = check(t)
    if bad:
        raise ValueError("truth.json: " + "; ".join(bad))
    p = os.path.join(run, "truth.json")
    with open(p, "w") as f:
        json.dump(t, f, indent=1)
    return p
