"""The layered baseline's stage 2 as a method's dynamics (``dynscore``'s format): each materialization's states as stocks, its
transitions as flows, each flow's law fitted by ``ergostat/numbers/lsqdynamics.py`` (modelling_least_squares stage 2,
unchanged) on the training record, and a predictor that steps those laws ahead. No loops: stage 2 has none.

- ``series(materializations, events)``: the stocks and flows of the materializations' members over the events (a stock
  ``MATERIALIZATION:STATE``: its objects in the state; a flow ``MATERIALIZATION:A->B``: their moves; ``A`` None, first seen).
- ``layered(materializations, events, cut)``: those, the laws fitted on the moves up to ``cut``, and ``predict``.
- ``on_true_materializations(events, truth)``: stage 2 given the answer key's materializations (an upper bound for stage 2 on
  any materializations a method could infer).

Standard library only (lsqdynamics is); run from the repository so ``ergostat`` imports (``python3`` works, no ``uv``).
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def _ld():
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from ergostat.numbers import lsqdynamics
    return lsqdynamics


def moves_of(materialization: dict, when: dict) -> dict:
    """Each object's moves ``[{time, from, to}]`` in time order, from the materialization's members."""
    seen: dict = {}
    for eid, objs in (materialization.get("members") or {}).items():
        t = when.get(eid)
        if t is None:
            continue
        for o, s in (objs or {}).items():
            if s is not None:
                seen.setdefault(str(o), []).append((float(t), str(s)))
    out = {}
    for o, xs in seen.items():
        xs.sort()
        ms, prev = [], None
        for t, s in xs:
            if s != prev:
                ms.append({"time": t, "from": prev, "to": s})
                prev = s
        out[o] = ms
    return out


def series(materializations: list[dict], events: list[dict]) -> dict:
    when = {e["id"]: float(e["time"]) for e in events}
    stocks, flows, moves = {}, {}, {}
    for p in materializations:
        mv = moves_of(p, when)
        if len({m["to"] for ms in mv.values() for m in ms}) < 2:
            continue
        name = str(p.get("name"))
        moves[name] = mv
        delta: dict = {}
        for ms in mv.values():
            for m in ms:
                if m["from"] is not None:
                    delta.setdefault(m["from"], []).append((m["time"], -1))
                delta.setdefault(m["to"], []).append((m["time"], +1))
                f = f"{name}:{m['from'] or '(new)'}->{m['to']}"
                flows.setdefault(f, {"from": None if m["from"] is None else f"{name}:{m['from']}",
                                     "to": f"{name}:{m['to']}", "moves": []})["moves"].append(m["time"])
        for s, ds in delta.items():
            ds.sort()
            lv, pts = 0, [[ds[0][0] - 1.0, 0]]
            for t, d in ds:
                lv += d
                pts.append([t, lv])
            stocks[f"{name}:{s}"] = {"levels": pts}
    return {"stocks": stocks, "flows": flows, "moves": moves}


def level_at(points: list, t: float) -> float:
    v = 0.0
    for p in points:
        if p[0] > t:
            break
        v = p[1]
    return v


def layered(materializations: list[dict], events: list[dict], cut: float | None = None) -> dict:
    """Stage 2 on these materializations: ``series``, each materialization's laws fitted on its moves up to ``cut`` (all when
    None), and ``predict`` stepping them (an inflow from outside at its fitted constant rate: tomorrow's arrivals are
    not known; an outflow never more than is there)."""
    ld = _ld()
    sr = series(materializations, events)
    laws: dict = {}                      # flow name -> (from stock, to stock, per_hour, {stock: k_per_hour})
    fitted = {}
    for name, mv in sr["moves"].items():
        train = [[m for m in ms if cut is None or m["time"] <= cut] for ms in mv.values()]
        train = [ms for ms in train if ms]
        try:
            d = ld.dynamics(train)
        except Exception:                # noqa: BLE001  (too little to fit: no laws, persistence)
            d = None
        if not d:
            continue
        fitted[name] = {"order": d["order"], "skill": d["held_out"]["skill"], "flows": len(d["flows"])}
        for f in d["flows"]:
            fn = f"{name}:{f['from'] or '(new)'}->{f['to']}"
            laws[fn] = (None if f["from"] is None else f"{name}:{f['from']}", f"{name}:{f['to']}", f["per_hour"],
                        {f"{name}:{s}": k for s, k in f["k_per_hour"].items()})
    stocks = sr["stocks"]

    def predict(t_end: float, h: int, step: float) -> dict:
        lv = {s: level_at(x["levels"], t_end) for s, x in stocks.items()}
        out = {s: [] for s in stocks}
        dt = step / 3600.0
        for _ in range(h):
            moved = {}
            for f, (a, b, c, ks) in laws.items():
                r = max(0.0, (c + sum(k * lv.get(s, 0.0) for s, k in ks.items())) * dt)
                moved[f] = r
            take: dict = {}
            for f, (a, b, _, _) in laws.items():
                if a is not None:
                    take[a] = take.get(a, 0.0) + moved[f]
            for f, (a, b, _, _) in laws.items():
                if a is not None and take[a] > lv.get(a, 0.0):
                    moved[f] *= max(0.0, lv.get(a, 0.0)) / take[a] if take[a] > 0 else 0.0
            for f, (a, b, _, _) in laws.items():
                if a is not None:
                    lv[a] = lv.get(a, 0.0) - moved[f]
                lv[b] = lv.get(b, 0.0) + moved[f]
            for s in stocks:
                out[s].append(lv.get(s, 0.0))
        return out
    return {"stocks": stocks, "flows": sr["flows"], "loops": {}, "predict": predict, "fitted": fitted}


def true_materializations(events: list[dict], truth: dict) -> list[dict]:
    """The answer key's materializations over ``events`` (as ``bench.oracle_for``)."""
    out: dict = {}
    for e in events:
        for t, o, s in truth.get(e["id"], []):
            out.setdefault(t, {}).setdefault(e["id"], {})[str(o)] = s
    return [{"name": t, "members": m} for t, m in out.items()]


def on_true_materializations(events: list[dict], truth: dict, cut: float | None = None) -> dict:
    return layered(true_materializations(events, truth), events, cut)
