"""Stocks and flows from an inferred materialization, fitted by least squares (modelling_least_squares stage 2,
docs/MODELLING_LEAST_SQUARES.md): its states as stocks, its transitions as flows, the flows' rates as linear functions
of the stocks (first-order dynamics), each fitted from normal equations kept as sums (``numbers/leastsq.Normal``) and
tested on held-out time.

From the moves of a materialization's objects (each ``{time, from, to}``, as ``spec/items.fold`` makes them) over a window
of the sample, cut into bins of equal time (each a third of the median time an object stays in a state, 24 to 400 of
them):

- ``stock[s][t]``: the objects in state ``s`` at the end of bin ``t``; ``flow[a→b][t]``: the moves from ``a`` to ``b``
  in bin ``t``; ``a`` None is an object first seen (born, or first seen mid-life: an inflow from outside).
- **The balance** (``balance``): ``stock(t) − stock(t−1) = Σ inflows − Σ outflows`` fitted by least squares over the
  structure's flows (the flows carrying ``KEEP`` of a state's moves or more; the rest left out of the structure). Its
  coefficients are +1 and −1 and its R² 1 when the kept flows account for the stocks; what is left is the share the
  rare transitions (and objects leaving the sample) carry, a residual shown, never dropped (invariant 7).
- **The dynamics** (``fit``): each flow's count in a bin as a linear function of the stocks at the end of the bin
  before, by capacity: ``order 1``, first-order: a constant and its own source stock (``a → b`` at ``c + k·stock[a]``:
  an outflow in proportion to what is there, mean residence ``1/k`` bins; an inflow from outside at a constant rate);
  ``order 2``, a constant and every stock. The bins are split in time: the first ``FIT`` fitted, the next ``SELECT``
  judge the order (raised only while first-order predicts them no better than persistence, and kept only when it
  predicts them better: the regulator on capacity), the last held out and only reported.
- **Held out** (``held_out``): the stocks simulated from the last fitted bin's on, each step's flows from the law and the
  simulated stocks (an outflow never more than is there), the inflows from outside as seen (a measured input: the
  arrivals are the world's, a disturbance; their constant law is reported, not used to predict), against the stocks seen, and against persistence (the stocks
  held where they were) and one-step-ahead (each bin's flows from the stocks seen before it). ``skill`` is
  ``1 − SSE(model) / SSE(persistence)`` of the simulation over the states objects leave (a state none leaves only
  accumulates: left out of the skill, kept in the series): above 0 the fitted dynamics predict held-out time better than
  saying nothing changes.

Standard library only (the solves are a few rows: ``leastsq.solve``)."""

from __future__ import annotations

import math

from .leastsq import Normal, dot, solve

BINS = (24, 400)          # the bins of equal time the window is cut into, at least and at most: as many as make a bin a
STEP = 3                  # STEP-th of the median time an object stays in a state (a first-order law stepped by Euler is
                          # right only while a bin is short beside the time constant)
FIT = 0.6                 # the share of the bins fitted
SELECT = 0.2              # ... the next share choosing the order; the rest held out, reported only
KEEP = 0.05               # a transition carrying this share of its source state's moves (or of the births) or more is a flow
LEAST_OBJECTS = 5         # objects a materialization needs before its dynamics are fitted
RIDGE = 1e-3              # a little ridge: a stock that never moves in the fit leaves a singular column


def stay(moves: list[list[dict]]) -> float | None:
    """The median time an object stays in a state before it moves on (its moves' gaps)."""
    gaps = sorted(float(b["time"]) - float(a["time"]) for obj in moves
                  for a, b in zip(sorted(obj, key=lambda m: m["time"]), sorted(obj, key=lambda m: m["time"])[1:])
                  if a.get("time") is not None and b.get("time") is not None and b["time"] > a["time"])
    return gaps[len(gaps) // 2] if gaps else None


def series(moves: list[list[dict]], bins: int | None = None) -> dict | None:
    """The stocks and flows of the objects' moves, binned (``bins`` None: a bin a ``STEP``-th of the median stay, within
    ``BINS``). None with too few objects or no time."""
    ms = [m for obj in moves for m in obj if m.get("time") is not None]
    if len(moves) < LEAST_OBJECTS or len(ms) < 2:
        return None
    t0 = min(float(m["time"]) for m in ms)
    t1 = max(float(m["time"]) for m in ms)
    if t1 <= t0:
        return None
    if bins is None:
        m = stay(moves)
        bins = int(max(BINS[0], min(BINS[1], (t1 - t0) / (m / STEP)))) if m else BINS[0]
    width = (t1 - t0) / bins
    states = sorted({str(m["to"]) for m in ms if m.get("to") is not None})
    flow: dict = {}
    for m in ms:
        b = min(bins - 1, int((float(m["time"]) - t0) / width))
        a = None if m.get("from") is None else str(m["from"])
        to = None if m.get("to") is None else str(m["to"])
        if a == to or to is None:
            continue
        flow.setdefault((a, to), [0] * bins)[b] += 1
    stock = {s: [0] * bins for s in states}
    level = {s: 0 for s in states}
    for t in range(bins):
        for (a, b), xs in flow.items():
            if a is not None:
                level[a] -= xs[t]
            level[b] += xs[t]
        for s in states:
            stock[s][t] = level[s]
    return {"t0": t0, "width": width, "bins": bins, "states": states, "stock": stock, "flow": flow}


def structure(sr: dict) -> list[tuple]:
    """The flows kept: each carrying ``KEEP`` of its source's moves (births: of all births) or more."""
    out_of: dict = {}
    for (a, b), xs in sr["flow"].items():
        out_of[a] = out_of.get(a, 0) + sum(xs)
    return sorted((f for f, xs in sr["flow"].items() if sum(xs) >= KEEP * max(1, out_of[f[0]]) and sum(xs) > 0),
                  key=lambda f: (str(f[0]), f[1]))


def balance(sr: dict, flows: list[tuple]) -> dict:
    """``Δstock[s] = Σ β·flow`` per state over the kept flows touching it, fitted by least squares: β (+1 in, −1 out
    when the flows account for the stock), R² and the residual share (what the left-out transitions carry)."""
    out = {}
    for s in sr["states"]:
        mine = [f for f in flows if s in f]
        if not mine:
            continue
        n = Normal(len(mine))
        ys = []
        for t in range(1, sr["bins"]):
            x = [float(sr["flow"][f][t]) for f in mine]
            y = float(sr["stock"][s][t] - sr["stock"][s][t - 1])
            n.add(x, y)
            ys.append(y)
        a, b = n.corner(1)
        w = solve(a, b, RIDGE)
        sse = n.sse(w, 1)
        mean = sum(ys) / len(ys)
        sst = sum((y - mean) ** 2 for y in ys)
        out[s] = {"beta": {f"{f[0] or '(new)'}->{f[1]}": round(v, 3) for f, v in zip(mine, w[1:])},
                  "r2": round(1 - sse / sst, 4) if sst > 0 else 1.0,
                  "residual": round(math.sqrt(sse / len(ys)), 4)}
    return out


def _regressors(sr: dict, f: tuple, order: int, t: int, stock=None) -> list[float]:
    st = stock or sr["stock"]
    if order <= 1:
        return [float(st[f[0]][t - 1])] if f[0] is not None else []
    return [float(st[s][t - 1]) for s in sr["states"]]


def _fit_one(sr: dict, f: tuple, order: int, lo: int, hi: int) -> list[float]:
    """The law's weights ``[c, k...]``: at order 1 an outflow is proportional to its source (``c`` held at 0: nothing
    leaves an empty state), an inflow from outside a constant; at order 2 a constant and every stock."""
    k = len(_regressors(sr, f, order, 1))
    n = Normal(k)
    for t in range(max(1, lo), hi):
        n.add(_regressors(sr, f, order, t), float(sr["flow"][f][t]))
    a, b = n.corner(1)
    if order <= 1 and f[0] is not None:
        return [0.0, *solve([r[1:] for r in a[1:]], b[1:], RIDGE, free=0)]
    return solve(a, b, RIDGE)


def _rate(sr, f, order, w, t, stock) -> float:
    return max(0.0, dot(w, [1.0, *_regressors(sr, f, order, t, stock)]))


def simulate(sr: dict, flows: list[tuple], laws: dict, lo: int, hi: int) -> dict:
    """The stocks from the end of bin ``lo − 1`` on, to ``hi``: each step's flows from the laws and the simulated
    stocks, an outflow never more than its source holds."""
    sim = {s: list(sr["stock"][s]) for s in sr["states"]}
    for t in range(lo, hi):
        level = {s: sim[s][t - 1] for s in sr["states"]}
        moved = {}
        for f in flows:
            order, w = laws[f]
            # an inflow from outside is a measured input (a disturbance, invariant 7): as seen, never predicted
            moved[f] = float(sr["flow"][f][t]) if f[0] is None else _rate(sr, f, order, w, t, sim)
        out = {}
        for f, v in moved.items():
            if f[0] is not None:
                out[f[0]] = out.get(f[0], 0.0) + v
        for f, v in moved.items():                   # an outflow scaled down to what is there
            if f[0] is not None and out[f[0]] > level[f[0]] > 0:
                moved[f] = v * level[f[0]] / out[f[0]]
            elif f[0] is not None and level[f[0]] <= 0:
                moved[f] = 0.0
        for s in sr["states"]:
            sim[s][t] = level[s]
        for f, v in moved.items():
            if f[0] is not None:
                sim[f[0]][t] -= v
            sim[f[1]][t] += v
    return sim


def _sse(sr, sim, states, lo, hi) -> float:
    return sum((sim[s][t] - sr["stock"][s][t]) ** 2 for s in states for t in range(lo, hi))


def fit(sr: dict, top: int = 2) -> dict:
    """The structure's flows, each law fitted on the first ``FIT`` of the bins at order 1 (first-order) and simulated over
    the next ``SELECT``; the regulator on capacity: only while that misses its goal (no better than persistence there)
    is the order raised, and kept only when it predicts them better. The chosen laws refitted on both, the rest held
    out (``held_out``)."""
    flows = structure(sr)
    n = sr["bins"]
    a, b = max(2, int(n * FIT)), max(3, int(n * (FIT + SELECT)))
    leave = [s for s in sr["states"] if any(f[0] == s for f in flows)]   # states objects leave
    persist = sum((sr["stock"][s][a - 1] - sr["stock"][s][t]) ** 2 for s in leave for t in range(a, b))
    tried = {}
    order = 1
    for o in range(1, top + 1):
        laws = {f: (o, _fit_one(sr, f, o, 1, a)) for f in flows}
        tried[o] = _sse(sr, simulate(sr, flows, laws, a, b), leave, a, b)
        if o > 1 and tried[o] < tried[order] * 0.95:
            order = o
        if tried[order] <= persist:                   # on goal: no more capacity
            break
    laws = {f: (order, _fit_one(sr, f, order, 1, b)) for f in flows}
    return {"flows": flows, "laws": laws, "order": order, "select_sse": {k: round(v, 3) for k, v in tried.items()},
            "select_persistence": round(persist, 3), "leave": leave, "split": (a, b),
            "exhausted": tried[order] > persist}     # (the top order and still no better than persistence: said)


def held_out(sr: dict, got: dict) -> dict:
    """The fitted dynamics against the held-out bins: simulated from the last fitted bin, and one step ahead, each
    against persistence (the stocks held where they were); ``skill`` the simulation's ``1 − SSE/SSE(persistence)``
    over the states objects leave."""
    flows, laws, leave = got["flows"], got["laws"], got["leave"]
    _, b = got["split"]
    n = sr["bins"]
    sim = simulate(sr, flows, laws, b, n)
    persist = {s: [sr["stock"][s][b - 1]] * n for s in sr["states"]}
    sse = _sse(sr, sim, leave, b, n)
    base = sum((persist[s][t] - sr["stock"][s][t]) ** 2 for s in leave for t in range(b, n))
    one = base1 = 0.0
    for t in range(b, n):
        for s in leave:
            pred = sr["stock"][s][t - 1]
            for f in flows:
                v = float(sr["flow"][f][t]) if f[0] is None else _rate(sr, f, laws[f][0], laws[f][1], t, sr["stock"])
                pred += v if f[1] == s else -v if f[0] == s else 0.0
            one += (pred - sr["stock"][s][t]) ** 2
            base1 += (sr["stock"][s][t - 1] - sr["stock"][s][t]) ** 2
    scale = max(1.0, sum(abs(sr["stock"][s][t]) for s in leave for t in range(b, n)) / max(1, len(leave) * (n - b)))
    rmse = math.sqrt(sse / max(1, len(leave) * (n - b)))
    return {"bins": n - b, "skill": round(1 - sse / base, 4) if base > 0 else None,
            "one_step_skill": round(1 - one / base1, 4) if base1 > 0 else None,
            "nrmse": round(rmse / scale, 4),
            "persistence_nrmse": round(math.sqrt(base / max(1, len(leave) * (n - b))) / scale, 4)}


def dynamics(moves: list[list[dict]], bins: int | None = None, top: int = 2) -> dict | None:
    """A materialization's stocks and flows fitted and held out: see the module's docstring. None when too few objects."""
    sr = series(moves, bins)
    if sr is None:
        return None
    got = fit(sr, top)
    if not got["flows"]:
        return None
    per_hour = 3600.0 / sr["width"]
    laws = []
    for f in got["flows"]:
        order, w = got["laws"][f]
        regs = ([f[0]] if f[0] is not None else []) if order <= 1 else list(sr["states"])
        laws.append({"from": f[0], "to": f[1], "moves": sum(sr["flow"][f]), "order": order,
                     "per_hour": round(w[0] * per_hour, 4),
                     "k_per_hour": {s: round(v * per_hour, 6) for s, v in zip(regs, w[1:])}})
    return {"states": sr["states"], "bins": sr["bins"], "bin_s": round(sr["width"], 3), "order": got["order"],
            "select_sse": got["select_sse"], "select_persistence": got["select_persistence"],
            "exhausted": got["exhausted"], "flows": laws, "balance": balance(sr, got["flows"]),
            "held_out": held_out(sr, got)}


def _id(name: str, s: str) -> str:
    from .projflows import stock_id
    return stock_id(name, s)


def proposal(name: str, dyn: dict, spec, item: str, by: str = "modelling_least_squares", gated: bool = True,
             said: str | None = None, evidence: str | None = None) -> dict | None:
    """The fitted stocks and flows as a structure change for the judge (modelling_least_squares stage 2): each state's
    stock the model lacks (measured from the materialization), each kept flow the model lacks, an outflow with its fitted law
    as its equation (per hour) and every flow measured as the objects entering its target state; arrivals from outside
    stay measured inputs (no equation). The judge replays it on the record after it against persistence
    (``judge.baseline``). None when its held-out skill is not above 0 (no better than persistence) or the model has it
    all already. ``item``: the candidate's item, its evidence (``dynamics:ITEM``).

    modelling3 (``numbers/dyndraft.py``) drafts dyninfer's stocks and flows through it too, with ``by`` its name, and a
    flow may then say more: ``to`` None with ``into`` the finished state it enters (an outflow into a cloud, measured as
    the objects entering that state), ``sum`` a field its objects carry (a quantity's flow: the field summed over the
    objects moving, ``sum:``), ``measured_from`` the state it leaves where its target has several sources (its sensor's
    ``from:``), ``description``, and ``k_per_hour`` keyed by ``stock.NAME`` (a law reading another materialization's stock).
    ``gated`` False drafts the structure whatever its skill: its flows measured where no law beat persistence (what
    conserves is judged by the replay, against persistence, as any draft's), ``said`` is the reason given and
    ``evidence`` what it cites (``structure:ITEM``, modelling3's object) in place of ``dynamics:ITEM``."""
    skill = (dyn.get("held_out") or {}).get("skill")
    if gated and (not isinstance(skill, int | float) or skill <= 0):
        return None
    stocks = [{"name": _id(name, s), "set": {
        "unit": dyn.get("unit") or "objects",
        "description": f"{name}'s objects in {s} (inferred by {by} from the materialization's states over time)",
        "sensor": {"materialization": name, "state": (dyn.get("phases") or {}).get(s) or s}}}
        for s in dyn["states"] if _id(name, s) not in spec.stocks]

    def term(s, v):
        return f"{v:g} * {s}" if str(s).startswith("stock.") else f"{v:g} * stock.{_id(name, s)}"
    flows = []
    for f in dyn["flows"]:
        into = f["to"] if f["to"] is not None else f.get("into")
        nm = _id(name, f"{f['from'] or 'new'}-to-{into}" + (f"-{f['via']}" if f.get("via") else ""))
        if nm in spec.flows or into is None:
            continue
        sensor = {"materialization": name, "entering": f.get("entering") or into, "over": "1h"}
        if f.get("measured_from"):
            sensor["from"] = f["measured_from"]
        if f.get("sum"):
            sensor["sum"] = f["sum"]
        body = {**({"to": _id(name, f["to"])} if f["to"] is not None else {}), "description": f.get("description") or (
            f"{name}'s objects moving from {f['from']} to {into}" if f["from"] else
            f"{name}'s objects arriving in {into} (from outside: measured, a disturbance)"),
            "sensor": sensor}
        if f["from"]:
            body["from"] = _id(name, f["from"])
            terms = [term(s, v) for s, v in (f.get("k_per_hour") or {}).items() if v]
            if f.get("per_hour"):
                terms.insert(0, f"{f['per_hour']:g}")
            if terms or not f.get("measured"):
                body["equation"] = " + ".join(terms) or "0"
                if (f.get("per_hour") or 0) < 0 or any(v < 0 for v in (f.get("k_per_hour") or {}).values()):
                    body["equation"] = f"MAX(0, {body['equation']})"   # one way: a fitted line below 0 never runs it back
        flows.append({"name": nm, "set": body})
    if not flows:
        return None
    edit = []
    if stocks:                                   # (one edit a section: two would each start a section of their own)
        edit.append({"add": "stocks", **stocks[0], **({"more": stocks[1:]} if stocks[1:] else {})})
    edit.append({"add": "flows", **flows[0], **({"more": flows[1:]} if flows[1:] else {})})
    parts = [f"stock.{_id(name, s)}" for s in dyn["states"]]
    fitted = "fitted by least squares" if by == "modelling_least_squares" else f"inferred by {by}"
    return {"kind": "structure", "parts": parts, "title": f"{name}'s stocks and flows, {fitted}",
            "edit": edit, "reasons": [{"says": said if said is not None else (
                f"{name}'s states as stocks and its transitions as flows, each outflow's law fitted by least squares, "
                f"predict held-out time better than persistence (skill {skill:g})" if isinstance(skill, int | float)
                else f"{name}'s states as stocks and its transitions as flows that conserve them, measured"),
                                       "evidence": evidence or f"dynamics:{item}"}],
            "confidence": 0.5, "dynamics": {"by": by, "materialization": name, "skill": skill}}


def yaml_of(name: str, dyn: dict) -> str:
    """A draft of the materialization's stocks and flows as the owner would write them, each flow's fitted law its equation
    (per hour), marked inferred: shown on the candidate (``proposal`` is the same, as a change for the judge)."""
    def ident(s):
        return _id(name, s)                      # the names its proposal gives them (``proposal``)
    lines = ["# inferred: modelling_least_squares stage 2 (a draft; held-out skill "
             f"{dyn['held_out'].get('skill')})", "stocks:"]
    for s in dyn["states"]:
        lines += [f"  {ident(s)}:", f"    sensor: {{materialization: {name}, state: {s}}}"]
    lines.append("flows:")
    for f in dyn["flows"]:
        nm = ident(f"{f['from'] or 'new'}-to-{f['to']}")
        terms = [f"{f['per_hour']:g}"] + [f"{v:g} * stock.{ident(s)}" for s, v in f["k_per_hour"].items()]
        lines += [f"  {nm}:"] + ([f"    from: {ident(f['from'])}"] if f["from"] else []) + [
            f"    to: {ident(f['to'])}", f"    equation: {' + '.join(terms)}",
            f"    sensor: {{materialization: {name}, entering: {f['to']}, over: 1h}}"]
    return "\n".join(lines) + "\n"
