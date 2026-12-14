"""modelling3 (docs/MODELLING3.md) as a benchmark method: what it would draft into the model, scored. modelling2's
materializations (the same as ``methods.modelling2``: the materialization columns are modelling2's), dyninfer on them
(``methods_dynamics``: stage 1), then ``ergostat/numbers/dyndraft`` turns the result into the changes the model can
express, and ``DYNAMICS`` keeps only what those drafts say:

- a materialization's count stocks and their flows, as drafted (clouds for finished states);
- a carried quantity's stock and its flows (a quantity read off a gauge is unexpressed: left out);
- a loop drafted (or waiting only for the stocks and flows drafted beside it), with the setpoint the draft writes;
  one unexpressed (no setpoint found, no valve the materializations hold) left out;
- the predictor is stage 1's (a drafted law is a subset of dyninfer's; the forecast columns are not the drafts').

So each dynamics column against stage 1's is what drafting costs: what dyninfer found that the model cannot hold yet.

    uv run python compare.py run --methods methods_modelling3:run --suites dyn-tuning --budget 60

Reads no answer key. Needs ergostat importable (``uv run``)."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DYNAMICS = None
DRAFTS = None                   # the last run's drafts (what, says, unexpressed), for a caller that wants them


def _spec():
    import tempfile

    from ergostat import model as mdl
    with tempfile.TemporaryDirectory(prefix="m3bench-") as tmp:
        (Path(tmp) / "ergostat.yaml").write_text("name: m3bench\n")
        return mdl.load(Path(tmp)).spec


def drafted(m: dict, drafts: list[dict]) -> dict:
    """dyninfer's bench dict cut to what the drafts express (see the module's words)."""
    from ergostat.numbers import dyninfer
    full = dyninfer.bench(m)
    keep_stocks: set = set()
    keep_flows: set = set()
    for d in drafts:
        if d["what"] == "stocks" and d.get("raw") is not None:
            proj = d["materialization"]
            keep_stocks |= {n for n, s in m["stocks"].items() if (s.get("of") or {}).get("materialization") == proj
                            and s.get("kind") == "count"}
            keep_flows |= {n for n, f in m["flows"].items() if f.get("materialization") == proj and f.get("kind") == "count"}
        if d["what"] == "quantity" and d.get("raw") is not None:
            keep_stocks |= {n for n, s in m["stocks"].items() if s.get("kind") == "quantity"
                            and (s.get("of") or {}).get("materialization")}
            keep_flows |= {n for n, f in m["flows"].items() if f.get("kind") == "quantity"
                           and (f.get("to") in keep_stocks or f.get("from") in keep_stocks)}
    loops = {}
    by_decides = {d["decides"]: d for d in drafts if d["what"] == "loop"}
    for n, x in full["loops"].items():
        d = by_decides.get(m["loops"][n]["decides"])
        if d is None or (d.get("raw") is None and not d.get("waits")):
            continue
        sp = x["setpoint"] if isinstance(x.get("setpoint"), dict) else d.get("setpoint")
        loops[n] = {**x, "setpoint": sp}
    return {"stocks": {n: v for n, v in full["stocks"].items() if n in keep_stocks},
            "flows": {n: v for n, v in full["flows"].items() if n in keep_flows},
            "loops": loops, "predict": full["predict"], "bits": full["bits"]}


def run(events: list[dict], apply_to: list[dict] | None = None, log=None) -> list[dict]:
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods_dynamics as md
    from ergostat.numbers import dyndraft

    global DYNAMICS, DRAFTS
    say = log or (lambda *a: None)
    out = md.run(events, apply_to, log=log)
    m = md.MODEL
    drafts = dyndraft.drafts(m, _spec())
    DRAFTS = [{k: d.get(k) for k in ("what", "says", "unexpressed", "waits")} for d in drafts]
    DYNAMICS = drafted(m, drafts)
    say(f"modelling3: {sum(1 for d in drafts if d.get('raw') or d.get('waits'))} of {len(drafts)} drafts expressible; "
        f"{len(DYNAMICS['stocks'])} stocks, {len(DYNAMICS['flows'])} flows, {len(DYNAMICS['loops'])} loops drafted")
    return out


def run_search(events: list[dict], apply_to: list[dict] | None = None, log=None, budget_s: float = 60.0,
               seed: int = 0) -> list[dict]:
    """modelling3 as its structure finder runs now: the joint structure search (``methods_search``: modelling2's
    materializations improved with the dynamics by one score, within ``budget_s``), then dyndraft's drafts of the model it
    realised, scored as ``run``'s are."""
    for d in (str(REPO), str(HERE)):
        if d not in sys.path:
            sys.path.insert(0, d)
    import methods_search as ms
    from ergostat.numbers import dyndraft
    global DYNAMICS, DRAFTS
    say = log or (lambda *a: None)
    out = ms.run(events, apply_to, log=log, budget_s=budget_s, seed=seed)
    m = ms.MODEL
    drafts = dyndraft.drafts(m, _spec())
    DRAFTS = [{k: d.get(k) for k in ("what", "says", "unexpressed", "waits")} for d in drafts]
    DYNAMICS = drafted(m, drafts)
    say(f"modelling3 (search): {len(DYNAMICS['stocks'])} stocks, {len(DYNAMICS['flows'])} flows, "
        f"{len(DYNAMICS['loops'])} loops drafted")
    return out


METHODS = {"modelling3": run, "modelling3-search": run_search}
