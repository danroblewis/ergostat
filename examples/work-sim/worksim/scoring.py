"""The one scorer's output: ``score.json`` beside the run, and the same numbers as ``score.*`` events at the run's end in
its recording, so a scoreboard is an ergostat dashboard over ``score.*`` (one series a metric, labelled by module,
arm, tier and seed).

A module grades its own world (what "correct" means differs); this turns any score dict into the shared form: a
number or a bool is one event; "7/12" is one event with ``value`` 7 and ``of`` 12; a nested dict is flattened with
dots; a list counts its length (``canary_leaks``: 0 is good).
"""
from __future__ import annotations

import json
import os
import re

FRACTION = re.compile(r"^(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)$")


def flatten(score: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in score.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        elif isinstance(v, bool):
            out[key] = {"value": 1.0 if v else 0.0}
        elif isinstance(v, (int, float)):
            out[key] = {"value": float(v)}
        elif isinstance(v, str) and FRACTION.match(v):
            a, b = FRACTION.match(v).groups()
            out[key] = {"value": float(a), "of": float(b)}
        elif isinstance(v, list):
            out[key] = {"value": float(len(v))}
    return out


def emit(rec, score: dict, labels: dict, skip=("seed",)) -> int:
    """Write ``score.json`` and record ``score.<metric>`` events; returns how many."""
    with open(os.path.join(rec.run, "score.json"), "w") as f:
        json.dump(score, f, indent=1)
    n = 0
    for k, v in flatten(score).items():
        if k in skip or k.startswith(("per_", "run")):
            continue
        name = re.sub(r"[^a-z0-9_.]+", "_", k.lower()).strip("_.")
        rec.emit(f"score.{name}", None, {**labels, **v}, source="score")
        n += 1
    return n
