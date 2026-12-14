"""Structure discovery (SPEC §12e, *Discovery*): what the stocks' readings say the model lacks, found by the structure
finder (sdlab's kalman_lna, vendored as a program of its own: ``library/templates/modelling/discover/``) and kept as
items of the built-in materialization ``ergostat.discovery`` (present with ``discover: true``). Every one is **inferred** (invariant 11): a hint from the
data, worth checking, never part of the model. It reaches the model only as any change does: the improver proposes it
(citing ``discovery:<item id>``), ergostat checks it, the judge replays it, and ``accept`` (or the owner) writes it.

The searches (``searches``): the model's own measured stocks (none a template made: modelling's bookkeeping is not the
world) by the system each is in, each system on its own (``groups``: leaves first, the top level last), never two
systems' stocks in one search; a system's at most ``most`` (``FILTER``, 4: kalman_lna's filter runs) a search, those the
model explains worst first (their one-step residuals against their changes, ``residuals.py``). One run of the finder
makes them in turn within its budget (``library/run/modelling.py``, ``turn``). Each request (``_one``): its stocks'
levels on a grid of ``points`` steps at the slowest of their sensors' intervals,
ending now (a bounded window, never the whole record); the model's **boundary** declared (each stock's outside sides,
where the model has a flow from or to outside it or a stock not searched), so kalman_lna puts an outside flow only
where the model has one and what it finds between the stocks is what the model lacks; and up to ``free`` **free
series**: this project's metric series that no part of the model reads (a program's own metric lines, a collector's),
chosen from the newest ``LOOKED`` by how much each moves with the searched stocks' residuals (the largest |r| of a
residual with the series a step before, past ``Z / √n``, the noise band). They go to kalman_lna as ``inputs``, never as
stocks: a free series is a latency, a share or a load, nothing conserved that flows could move in or out of, so it may
only drive a rate (an outside flow of a searched stock reading it, on a side the model declares: such a side may then
be "measured" too).

Too little to learn from: fewer than ``MIN_POINTS`` steps where every searched stock has a reading (kalman_lna's own
filter needs 12, the base strategy it falls back to 20, its output-error refit 50), or no stock read in ``COVERED`` of
the steps: no search, said why.

What is found (``findings``), each one item, the same item when found again (its id a hash of what it relates):

| what | it says | about |
|---|---|---|
| ``flow`` | a flow from one searched stock to another, which the model lacks | both stocks |
| ``driver`` | a stock's outside flow moving with a free series | the stock (and the series by name) |
| ``hidden`` | a stock nobody measures between two that are (the search's; or, ``how: counted``, the running difference of two flows the record counts, by mass balance: ``balances``) | both |
| ``drift`` | a stock's persistent unexplained change, with the flows found | the stock |
| ``limit`` | held at a limit: a stock's flow the search wrote as an expression with a ``min`` (connections in use held at a pool's size while latency rises), with its limit, where it binds and what rises then | the stock (both, a flow between two) |

Each carries its evidence: the log-likelihood the flow gains (``gain``: the one-step changes of its stocks with and
without it, ``run.py``), its rate (``rate``: form and numbers, per step and per hour), the reporting lag and the
search's likelihood, the window, and the run that found it; a flow its gain on each stock (``ends``: it must conserve)
and a driver its gains in each half of the window (``halves``: it must hold), ``doubt``. ``record`` moves them: ``ergostat.discovery.found`` (new, or found
again after it had gone), ``ergostat.discovery.still-found`` (found by this run too: its evidence restated, ``runs`` one more),
``ergostat.discovery.gone`` (a completed search over its stocks did not find it). A search that failed or was cut off moves
nothing."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shlex
import sys
import subprocess
import time
from pathlib import Path

MATERIALIZATION = "ergostat.discovery"  # the built-in materialization of the findings (spec/ir.py: discovery_kind)
BLOCK = "structure-finder"       # the template's block that runs the search
STANDING = ("found", "still-found")
MIN_POINTS = 50                  # steps with every searched stock read: kalman_lna's output-error refit needs 50
COVERED = 0.8                    # the share of the steps a stock must be read in to be searched
LOOKED = 64                      # free series looked at, at most (the newest read)
Z = 2.576                        # a free series is kept past Z / √n (|r| beyond the noise band at 1%)
SEARCH = Path(__file__).resolve().parents[1] / "library" / "templates" / "modelling" / "discover" / "run.py"
GRACE = 30.0                     # seconds past the search's budget before its process is stopped


EXTRA = ("numpy", "scipy", "numba")       # the optional extra ergostat[discover] (pyproject.toml), pinned there
NEEDS_EXTRA = "discover: true needs the discover extra: uv tool install 'ergostat[discover]'"


def search_command() -> list[str]:
    """The vendored search, run by ergostat's own interpreter in a process of its own: nothing installed or fetched
    at runtime (the owner, 2026-12-01); its packages are the extra, installed with ergostat."""
    return [sys.executable, str(SEARCH)]


def missing() -> list[str]:
    """The extra's packages this interpreter lacks: located, never imported (ergostat's core never imports them)."""
    import importlib.util
    return [m for m in EXTRA if importlib.util.find_spec(m) is None]


def needs_extra() -> str | None:
    """What to say when the extra is missing (``check``, the block's run), or None when it is installed."""
    gone = missing()
    return f"{NEEDS_EXTRA} (this ergostat lacks {', '.join(gone)})" if gone else None


def on(spec) -> bool:
    """Whether the model has the structure finder (``use: modelling`` with ``discover: true``)."""
    from ..spec.ir import template_made
    return MATERIALIZATION in spec.items and BLOCK in spec.blocks and template_made(spec.blocks[BLOCK])


# ---- what is searched

def stocks_of(spec) -> list[str]:
    """The model's own measured stocks: read by a sensor on a schedule, and not made by a template."""
    from ..spec.ir import template_made
    return [n for n, st in spec.stocks.items()
            if not template_made(st) and any(read_on(s) for s in st.sensors.values())]


def width(spec, names: list[str]) -> float:
    """A step: the slowest of the stocks' sensors' intervals (each reading then falls in a step of its own), at least
    the record's ten seconds."""
    from .observe import MIN_BUCKET
    every = [s.every or 60.0 for n in names for s in spec.stocks[n].sensors.values() if read_on(s)]
    return max([MIN_BUCKET, *every])


def new_readings(p, spec, points: int, since: float | None, now: float | None = None) -> float:
    """The readings of the searched stocks since the last search (``since``; never further back than the window the
    search reads), on average a stock: what there is new to learn from."""
    now = now or time.time()
    names = stocks_of(spec)
    if not names:
        return 0.0
    start = max(since or 0.0, now - points * width(spec, names))
    counts = [sum(p.measurements.count(s.series, start, now) for s in spec.stocks[n].sensors.values() if read_on(s))
              for n in names]
    return round(min(float(points), sum(counts) / len(counts)), 3)


def _corr(xs: list[float | None], ys: list[float | None]) -> tuple[float, int]:
    pts = [(x, y) for x, y in zip(xs, ys, strict=False) if x is not None and y is not None]
    n = len(pts)
    if n < 3:
        return 0.0, n
    mx, my = sum(x for x, _ in pts) / n, sum(y for _, y in pts) / n
    sxy = sum((x - mx) * (y - my) for x, y in pts)
    sxx, syy = sum((x - mx) ** 2 for x, _ in pts), sum((y - my) ** 2 for _, y in pts)
    return (sxy / math.sqrt(sxx * syy) if sxx > 0 and syy > 0 else 0.0), n


def _held(vals: list[float | None]) -> list[float | None]:
    out, last = [], None
    for v in vals:
        last = v if v is not None else last
        out.append(last)
    return out


FREE_MARKER = "ergostat_sensor"   # freemetrics.MARK: the label naming the sensor that wrote a free series (the owner,
#                                         2026-12-01): only samples carrying it are free series


def _not_free(spec):
    """Which labelled samples are no free series: ergostat's own (``ergostat_*``) and the materializations' item metrics
    (``KIND_items`` and the rest, ``promnames.item_labels``), by their names: the model's materializations' own, and any
    name ending as an item metric does that carries an item metric's labels (a materialization since taken out). And what the
    model's PromQL sensors read (``read_by_queries``): a sample of a metric one reads that agrees with its selector on
    any of the selector's labels is a part of the same quantity (a stock read as ``m{service="api",state="used"}``: its
    ``state="idle"`` is the pool's size less the stock itself, and in the scoring replay it "drove" the stock, 7 false
    findings), never an outside driver; one that agrees on none (another database's latency) is free."""
    from ..promnames import _SUFFIXES, ENGINE, ITEM, word
    sfx = {*_SUFFIXES, *ITEM.values()}
    taken = {f"{word(k)}_{s}" for k in spec.items for s in sfx}
    ends = tuple(f"_{s}" for s in sfx)

    read = read_by_queries(spec)

    def skip(m: dict) -> bool:
        name = str(m.get("__name__", ""))
        return (name.startswith(ENGINE) or name in taken
                or (name.endswith(ends) and bool({"state", "from", "to", "field", "le"} & set(m)))
                or any(not eq or any(m.get(k) == v for k, v in eq.items()) for eq in read.get(name, ())))
    return skip


PROMQL_WORDS = frozenset({"sum", "min", "max", "avg", "count", "stddev", "stdvar", "topk", "bottomk", "quantile",
                          "count_values", "group", "limitk", "limit_ratio", "offset", "bool", "and", "or", "unless",
                          "keep_metric_names"})


def read_by_queries(spec) -> dict[str, list[dict[str, str]]]:
    """The series the model's own PromQL sensors read, as ``{metric name: [its equality matchers, one dict a
    selector]}`` (a bare name: no matchers, every series of it): these a part of the model reads, so they are no free
    series. Without it a stock read as ``sum(m{service="checkout"})`` came back as the free series
    ``m{service="checkout",...}``, and another system's stocks drove this one's (the scoring run, 2026-12-01)."""
    out: dict[str, list[dict[str, str]]] = {}
    for s in spec.sensors():
        q = s.query or {}
        text = str(q.get("promql") or "") if str(q.get("source") or "") == "promql" else ""
        text = re.sub(r"\[[^\]]*\]|\b(by|without|on|ignoring|group_left|group_right)\s*\([^)]*\)", " ", text)
        for m in re.finditer(r"([A-Za-z_:][\w:]*)\s*(\{([^}]*)\})?\s*(\(?)", text):
            name, braces, inner, call = m.group(1), m.group(2), m.group(3) or "", m.group(4)
            if (call and not braces) or name in PROMQL_WORDS:   # (a function, an aggregation, an operator)
                continue
            eq = dict(re.findall(r'([A-Za-z_]\w*)\s*=\s*"([^"]*)"', re.sub(r'([=!]~|!=)\s*"[^"]*"', "", inner)))
            out.setdefault(name, []).append(eq)
    return out


def _named(m: dict) -> str:
    """A sample's series as PromQL writes it: ``name{label="v",...}``."""
    rest = ",".join(f'{k}="{v}"' for k, v in sorted(m.items()) if k != "__name__")
    return f"{m.get('__name__', '')}{{{rest}}}" if rest else str(m.get("__name__", ""))


def _bucketed(pts: list[tuple[float, float]], grid) -> list[float | None]:
    """Readings as each bucket's mean, None where a bucket has none."""
    sums, counts, w = [0.0] * grid.n, [0] * grid.n, grid.width
    for t, v in pts:
        b = min(grid.n - 1, int((t - grid.since) // w)) if w > 0 else 0
        if 0 <= b < grid.n:
            sums[b] += v
            counts[b] += 1
    return [sums[i] / counts[i] if counts[i] else None for i in range(grid.n)]


def free_series(p, spec, grid, resid: dict[str, list[float | None]], most: int) -> tuple[list[dict], str]:
    """Up to ``most`` metrics that are not stocks, by how much each moves with the residuals (each ``{series, name, r,
    with, points}``), strongest first; none past the noise band. Two sources: the model's own measured auxiliaries
    (a load, a latency: named ``auxiliary.NAME``), and the series in the metrics store that no model part declares
    (a sensor's samples written under names and labels of their own: named as PromQL writes them), the ``LOOKED``
    written last, read through the store (``Victoria.labelled``). With them, what was looked at said plainly
    (``said``), above all when there is none."""
    from ..spec.ir import template_made
    if most <= 0 or not resid:
        return [], "none asked for" if most <= 0 else "none: no stock to relate one to"
    aux = [{"series": s.series, "name": f"auxiliary.{n}"} for n, a in spec.auxiliaries.items() if not template_made(a)
           for s in a.sensors.values() if read_on(s)]
    seen = []
    for x in aux:
        vals: list[float | None] = [None] * grid.n
        for b, mean, _t, _v in p.measurements.bucketed(x["series"], grid.since, grid.until, grid.n):
            vals[b] = mean
        seen.append((x, vals))
    try:
        labelled = p.measurements.labelled(grid.since, grid.until, LOOKED, _not_free(spec), FREE_MARKER)
    except Exception:                                   # (a store that cannot list them: the auxiliaries alone)
        labelled = []
    seen += [({"series": _named(m), "name": _named(m), "labels": m}, _bucketed(pts, grid)) for m, pts in labelled]
    out = []
    for x, vals in seen:
        if sum(v is not None for v in vals) < COVERED * grid.n:
            continue
        u = _held(vals)
        best = max(((abs(r), r, k, n) for k, e in resid.items() for r, n in [_corr(e[1:], u[:-1])]), default=None)
        if best is None or best[3] < MIN_POINTS or best[0] < Z / math.sqrt(best[3]):
            continue
        out.append({**x, "r": round(best[1], 3), "with": best[2], "points": best[3], "values": u})
    said = (f"{len(out[:most])} of {len(aux)} measured auxiliaries and {len(labelled)} series no model part declares"
            + ("" if out else ": none moved with the residuals past the noise band"))
    if not labelled:
        said += "; the metrics store holds no series beyond what the model declares"
    if not seen:
        said = ("none: the model has no measured auxiliary, and the metrics store holds no series beyond what the model "
                "declares")
    return sorted(out, key=lambda x: -abs(x["r"]))[:most], said


def read_on(s) -> bool:
    """A sensor whose readings come in by themselves: on a schedule (a command, a query, a count) or pushed by its
    daemon; not by hand."""
    return bool(s.measured or (s.daemon and s.push))


FILTER = 4                       # kalman_lna's filter, and with it its hidden stocks, runs on four stocks or fewer


def height(spec, system: str | None) -> int:
    """How many levels of systems are within ``system``: 0 for a leaf."""
    subs = spec.subsystems(system) if system is not None else []
    return 1 + max(height(spec, s) for s in subs) if subs else 0


def groups(spec, names: list[str]) -> list[tuple[str | None, list[str]]]:
    """The stocks by the system each is in (its own, the innermost), leaves first, then the systems they are within,
    the top level last: each system is searched on its own, never two systems' stocks in one search (two services
    that only move together on shared load are never paired as a flow between them)."""
    by: dict[str | None, list[str]] = {}
    for n in names:
        by.setdefault(spec.stocks[n].system, []).append(n)
    order = sorted(by, key=lambda s: (s is None, height(spec, s) if s is not None else 0, s or ""))
    return [(s, by[s]) for s in order]


def searches(p, points: int = 240, most: int = FILTER, free: int = 4, budget: float = 100.0,
             now: float | None = None) -> tuple[list[tuple[dict, dict]], list[str]]:
    """Every search one run of the finder may make, in order (``groups``: each system's stocks on their own, leaves
    first, the top level last; a system with more than ``most`` read stocks in searches of ``most``, those the model
    explains worst first), each ``(request, info)``; and why a system has none (too little read). Stocks of different
    systems are related only through a free series (each search chooses its own, by its stocks' residuals) or a
    crossing the model declares (a flow between them: an outside side each search's boundary declares)."""
    from . import observe as ob
    from . import residuals as rs
    spec = p.model.spec
    now = now or time.time()
    names = stocks_of(spec)
    if not names:
        return [], ["the model has no measured stock of its own to search"]
    w = width(spec, names)
    g = ob.Grid(now - points * w, now, points)
    data = ob.measured(p, g, spec)
    read = [n for n in names if sum(v is not None for v in data.values.get(f"stock.{n}") or []) >= COVERED * points]
    if not read:
        return [], [f"no stock of the model's own is read in {COVERED:.0%} of the last {points} steps of {w:g} s"]
    try:
        run = rs.residual_run(spec, data)
        resid = {n: rs.residuals(spec, data, run, n) for n in read}
    except Exception:                                    # a model that cannot replay: every stock alike, by name
        resid = {}
    for n in read:                                       # a stock whose flows the model cannot say (none measured, no
        if sum(x is not None for x in resid.get(n) or []) < MIN_POINTS:   # equation): all its change is unexplained
            y = data.values[f"stock.{n}"]
            resid[n] = [None] + [b - a if a is not None and b is not None else None for a, b in zip(y, y[1:], strict=False)]

    def unexplained(n: str) -> float:
        e = [abs(x) for x in resid.get(n) or [] if x is not None]
        y = [v for v in data.values[f"stock.{n}"] if v is not None]
        moved = sum(abs(b - a) for a, b in zip(y, y[1:], strict=False))
        return sum(e) / moved if moved > 0 else 0.0
    out, why = [], []
    most = max(1, int(most))
    for system, group in groups(spec, read):
        worst = sorted(group, key=lambda n: (-unexplained(n), n))
        for k in range(0, len(worst), most):
            chosen = worst[k:k + most]
            req, info = _one(p, spec, g, w, points, data, resid, chosen, free, budget)
            if req is None:
                why.append(f"{f'system {system}' if system else 'the top level'} ({', '.join(chosen)}): {info['why']}")
                continue
            info.update(system=system, key=f"{system or ''}:{','.join(sorted(chosen))}")
            out.append((req, info))
    return out, why


def request(p, points: int = 240, most: int = FILTER, free: int = 4, budget: float = 100.0,
            now: float | None = None) -> tuple[dict | None, dict]:
    """The first search's request and what it was made of (``searches``); ``(None, {"why": ...})`` when there is
    none."""
    got, why = searches(p, points, most, free, budget, now)
    return got[0] if got else (None, {"why": "; ".join(why) or "nothing to search"})


def turn(todo: list[tuple[dict, dict]], after: str | None) -> list[tuple[dict, dict]]:
    """The searches in the order this run makes them: from the one after ``after`` (the key of the last one the
    previous run made) round to it, so that a run its budget stopped short is taken up where it stopped."""
    keys = [i["key"] for _, i in todo]
    if after not in keys:
        return list(todo)
    k = keys.index(after) + 1
    return todo[k:] + todo[:k]


def _one(p, spec, g, w: float, points: int, data, resid: dict, chosen: list[str], free: int,
         budget: float) -> tuple[dict | None, dict]:
    """One search's request and what it was made of (``info``: the stocks, the window, the free series by their
    aliases); ``(None, {"why": ...})`` when there is too little to learn from."""
    levels = {n: data.values[f"stock.{n}"] for n in chosen}
    full = sum(all(levels[n][i] is not None for n in chosen) for i in range(points))
    if full < MIN_POINTS:
        return None, {"why": f"{full} of the last {points} steps have a reading of every stock searched; the search "
                             f"needs {MIN_POINTS}"}
    frees, free_said = free_series(p, spec, g, {n: resid[n] for n in chosen if n in resid}, free)
    alias = {f"free{i + 1}": x["series"] for i, x in enumerate(frees)}
    kinds = ["estimate", "measured"] if frees else ["estimate"]
    boundary = {}
    for n in chosen:
        sides = {}
        for f in spec.flows_of(n):
            if f.target == n and (f.source is None or f.source not in chosen):
                sides["in"] = kinds
            if f.source == n and (f.target is None or f.target not in chosen):
                sides["out"] = kinds
        if sides:
            boundary[n] = sides
    req = {"stocks": [{"id": n, "unit": spec.stocks[n].unit or ""} for n in chosen],
           "run": {"t": list(range(points)), "levels": levels, "boundary": boundary},
           "budget": budget}
    if frees:
        req["inputs"] = {a: x["values"] for a, x in zip(alias, frees, strict=True)}
    # The flows the record counts (events as evidence) stay here, read exactly by their mass balance (``balances``).
    # They are not given to the search: kalman_lna's declared "input" side takes whichever input fits it best, and
    # cannot be told which series is its own (an inflow took its stock's own outflow's counts, which match it on
    # average); that is an sdlab change (docs/research/discovery-scoring.md, section 9).
    known = counted(spec, data, g, chosen)
    info = {"stocks": chosen, "width": w, "since": g.since, "until": g.until, "points": points, "steps": full,
            "free": {a: {k: v for k, v in x.items() if k != "values"} for a, x in zip(alias, frees, strict=True)},
            "free_said": free_said, "counted": {n: {k: v for k, v in x.items() if k != "amounts"} for n, x in known.items()},
            "balances": balances(spec, known, w),
            "boundary": boundary}
    return req, info


# ---- events as evidence: flows the record counts

def counted(spec, data, g, chosen: list[str]) -> dict[str, dict]:
    """Each flow into or out of a searched stock, from or to outside the search, that the record counts move by move
    (``observe.measured``'s ``counted``: items entering or leaving a state, read from the item index; a valve's
    openings): ``{flow: {stock, side, how, amounts}}``, ``amounts`` what it moved in each step of the window: exact,
    not estimated."""
    out: dict[str, dict] = {}
    edges = g.edges()
    for n in chosen:
        for f in spec.flows_of(n):
            side = ("in" if f.target == n and (f.source is None or f.source not in chosen) else
                    "out" if f.source == n and (f.target is None or f.target not in chosen) else None)
            c = data.counted.get(f"flow.{f.name}")
            if side is None or c is None or f.name in out:
                continue
            out[f.name] = {"stock": n, "side": side, "how": data.how.get(f"flow.{f.name}"),
                           "amounts": [c.between(edges[i], edges[i + 1]) for i in range(g.n)]}
    return out


BALANCE_TURNS = 4.0     # a stock between two counted flows turns over at least this many times in the window


def balances(spec, known: dict[str, dict], w: float) -> list[dict]:
    """A stock nobody measures, by mass balance: what one stock's counted outflow sends outside and another's (of its
    unit) counted inflow receives from outside, when the running difference behaves as a stock between them. Its level
    is that difference (``H = H0 + cumsum(out_A - in_B)``), exact up to where it starts; it is a stock between them when
    B's arrivals follow it (``in_B = k H``, the same k throughout: a regression of B's arrivals on the difference a step
    before, past BIC's price over a constant), its start is no lower than keeps it at or above 0, and it turns over
    (``BALANCE_TURNS``). Two flows that only share a load make a difference that wanders, which B's arrivals do not
    follow. Each ``{a, b, out, in, k, h0, gain, points, level: {mean, max, last}, delay_s}``, strongest first."""
    outs = [(f, x) for f, x in known.items() if x["side"] == "out" and spec.flows[f].target is None]
    ins = [(f, x) for f, x in known.items() if x["side"] == "in" and spec.flows[f].source is None]
    found = []
    for fo, xo in outs:
        for fi, xi in ins:
            a, b = xo["stock"], xi["stock"]
            if a == b or (spec.stocks[a].unit or "") != (spec.stocks[b].unit or ""):
                continue
            sent, got = xo["amounts"], xi["amounts"]
            n = len(sent)
            if n < MIN_POINTS or sum(sent) < MIN_POINTS / 2 or sum(got) < MIN_POINTS / 2:
                continue
            c, run = [], 0.0
            for s, r in zip(sent, got, strict=True):
                run += s - r
                c.append(run)
            # in_B(t) = k (H0 + C(t-1)) = k H0 + k C(t-1): least squares on the steps after the first
            xs, ys = c[:-1], got[1:]
            m = len(xs)
            mx, my = sum(xs) / m, sum(ys) / m
            sxx = sum((x - mx) ** 2 for x in xs)
            if sxx <= 0:
                continue
            k = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx
            if k <= 0:
                continue
            i0 = my - k * mx
            h0 = i0 / k
            floor = -min(0.0, min(c))
            if h0 < floor - max(1.0, 0.1 * floor):           # (a start that sends the stock below 0: no such stock)
                continue
            h0 = max(h0, floor)
            sse0 = sum((y - my) ** 2 for y in ys)
            sse1 = sum((y - i0 - k * x) ** 2 for x, y in zip(xs, ys, strict=True))
            gain = 0.5 * m * math.log(max(sse0, 1e-12) / max(sse1, 1e-12))
            level = [h0 + x for x in c]
            mean = sum(level) / n
            turns = sum(got) / mean if mean > 0 else float("inf")
            if gain < math.log(max(m, 2)) / 2 or turns < BALANCE_TURNS:
                continue
            found.append({"a": a, "b": b, "out": fo, "in": fi, "k": round(k, 6), "h0": round(h0, 3),
                          "gain": round(gain, 3), "points": m, "turns": round(turns, 2), "delay_s": round(w / k, 3),
                          "level": {"mean": round(mean, 3), "max": round(max(level), 3), "last": round(level[-1], 3)}})
    return sorted(found, key=lambda x: -x["gain"])


def search(req: dict, command: list[str] | None = None, timeout: float | None = None) -> dict:
    """The search run as a program of its own (``command``: the vendored one by default), the request on its standard
    input, stopped at ``timeout`` (the budget and a grace); its answer, or ``{"error": ...}``."""
    cmd = command or search_command()
    if command is None and (said := needs_extra()):         # the vendored search without its extra: never run
        return {"error": said}
    limit = timeout if timeout is not None else float(req.get("budget") or 100.0) + GRACE
    try:
        got = subprocess.run(cmd, input=json.dumps(req), capture_output=True, text=True, timeout=limit)
    except subprocess.TimeoutExpired:
        return {"error": f"the search did not end within {limit:g} s: stopped"}
    except OSError as e:
        return {"error": f"the search could not start: {e}"}
    line = next((x for x in reversed(got.stdout.splitlines()) if x.strip().startswith("{")), "")
    try:
        out = json.loads(line) if line else {}
    except ValueError:
        out = {}
    if not isinstance(out, dict) or not out:
        return {"error": f"the search printed no answer (exit {got.returncode}): {got.stderr.strip()[-400:]}"}
    return out


# ---- what it found

def item_of(identity: str) -> str:
    return f"{MATERIALIZATION}/{hashlib.sha256(identity.encode()).hexdigest()[:10]}"


def _rate(f: dict, w: float) -> dict:
    """A found rate as the search wrote it (per step), with its numbers per hour too."""
    r = dict(f.get("rate") or {})
    per = 3600.0 / w
    out = {"form": r.get("form"), "per_step": {k: v for k, v in r.items() if k != "form"}}
    if r.get("form") == "proportional" and r.get("k") is not None:
        out["per_hour"] = round(float(r["k"]) * per, 6)
    elif r.get("form") == "constant" and r.get("value") is not None:
        out["per_hour"] = round(float(r["value"]) * per, 6)
    return out


def findings(answer: dict, info: dict, spec, why: list[str] | None = None) -> list[dict]:
    """The answer read against the model: each relationship the model lacks, with its evidence (the module's table);
    what is found but not asked enough of (``doubt``) is not recorded, said in ``why`` when given."""
    w, chosen, alias = float(info["width"]), set(info["stocks"]), info.get("free") or {}
    gains = {(g.get("from"), g.get("to"), tuple(g.get("reads") or ())): g for g in answer.get("gains") or []}
    common = {"inferred": True, "strategy": answer.get("strategy") or "kalman_lna", "nll": answer.get("nll"),
              "lag": answer.get("lag"), "window": {k: info[k] for k in ("since", "until", "points", "width", "steps")}}
    out = []
    hidden = set(answer.get("hidden") or [])
    for f in answer.get("flows") or []:
        a, b = f.get("from"), f.get("to")
        if a in hidden or b in hidden or limited(f):               # (a flow held at a limit: its own kind, below)
            continue
        reads = sorted({x for x in _reads(f) if x in alias})
        g = gains.get((a, b, tuple(reads)), {})
        asked = {k: g[k] for k in ("ends", "halves") if g.get(k) is not None}
        if a in chosen and b in chosen:
            out.append({**common, "identity": f"flow:{a}->{b}", "what": "flow", "about": [f"stock.{a}", f"stock.{b}"],
                        "title": f"{a} → {b}", "gain": g.get("gain"), "rate": _rate(f, w), **asked,
                        "says": f"a flow from {a} to {b} the model lacks: {b} gains about what {a} loses"
                                + (f" ({_rate(f, w).get('per_hour'):.4g} of {a} an hour)" if _rate(f, w).get("per_hour")
                                   is not None else "")})
        elif reads and (a in chosen or b in chosen):
            st, side = (a, "outflow") if a in chosen else (b, "inflow")
            names = [alias[x]["name"] for x in reads]
            out.append({**common, "identity": f"driver:{st}:{side}:{','.join(names)}", "what": "driver",
                        "about": [f"stock.{st}", *(x for x in names if x.startswith("auxiliary."))], "series": names, "title": f"{st} {side} ← {', '.join(names)}",
                        "gain": g.get("gain"), "rate": _rate(f, w), **asked,
                        "says": f"{st}'s {side} moves with {', '.join(names)}, which none of its flows reads"
                                + ("" if all(x.startswith("auxiliary.") for x in names) else
                                   " (a series no part of the model reads: a sensor for it first)")})
    for h in sorted(hidden):
        a, _, b = str(h).partition("~")
        if a not in chosen or b not in chosen:              # (a name of another shape: its ends are its flows')
            a = next((f.get("from") for f in answer.get("flows") or [] if f.get("to") == h and f.get("from") in chosen), None)
            b = next((f.get("to") for f in answer.get("flows") or [] if f.get("from") == h and f.get("to") in chosen), None)
            if a is None or b is None or a == b:
                continue
        leave = next((f for f in answer.get("flows") or [] if f.get("from") == h), None)
        k = float(((leave or {}).get("rate") or {}).get("k") or 0)
        gain = next((float(m.group(1)) for t in (answer.get("kalman") or {}).get("trace") or answer.get("trace") or []
                     for m in [re.search(rf"hidden {re.escape(h)} .*BIC gain (-?[0-9.]+)", str(t))] if m), None)
        out.append({**common, "identity": f"hidden:{a}~{b}", "what": "hidden", "about": [f"stock.{a}", f"stock.{b}"],
                    "title": f"{a} → ? → {b}", "gain": gain / 2 if gain is not None else None,
                    "delay_s": round(w / k, 3) if k > 0 else None,
                    "says": f"a stock nobody measures between {a} and {b}" + (f", holding what passes for about "
                                                                              f"{w / k / 60:.3g} min" if k > 0 else "")})
    for bal in info.get("balances") or []:                 # (events as evidence: counted flows, by mass balance)
        a, b = bal["a"], bal["b"]
        if a not in chosen or b not in chosen or any(x["identity"] == f"hidden:{a}~{b}" for x in out):
            continue
        lv = bal["level"]
        out.append({**common, "identity": f"hidden:{a}~{b}", "what": "hidden", "about": [f"stock.{a}", f"stock.{b}"],
                    "title": f"{a} → ? → {b}", "gain": bal["gain"], "delay_s": bal["delay_s"], "how": "counted",
                    "flows": [f"flow.{bal['out']}", f"flow.{bal['in']}"], "level": lv,
                    "says": f"a stock nobody measures between {a} and {b}: what {bal['out']} counts leaving {a} and "
                            f"{bal['in']} counts arriving in {b} differ by a stock that {b}'s arrivals follow, holding "
                            f"about {lv['mean']:.3g} (at most {lv['max']:.3g}, {lv['last']:.3g} now) for about "
                            f"{bal['delay_s'] / 60:.3g} min each"})
    named = {a: x["name"] for a, x in alias.items()}
    for c in answer.get("limits") or []:
        ends = [x for x in (c.get("from"), c.get("to")) if x in chosen]
        if not ends or c.get("from") in hidden or c.get("to") in hidden:
            continue
        a, b = c.get("from"), c.get("to")
        what = (f"the flow from {a} to {b}" if a in chosen and b in chosen
                else f"{b}'s inflow" if b in chosen else f"{a}'s outflow")
        side = "between" if len(ends) == 2 else "inflow" if b in chosen else "outflow"
        movers = [named.get(x, x) for x in c.get("rises") or []]
        limit = c.get("limit")
        expr = c.get("expr") or ""
        for x, name in sorted(named.items(), key=lambda kv: -len(kv[0])):
            expr = re.sub(rf"(?<![\w~.\-]){re.escape(x)}(?![\w~.\-])", name, expr)
        out.append({**common, "identity": f"limit:{':'.join(ends)}:{side}", "what": "limit",
                    "about": [f"stock.{x}" for x in ends],
                    "series": [named[x] for x in c.get("reads") or [] if x in named],
                    "title": f"{' → '.join(ends)} held at a limit", "gain": c.get("gain"), "ends": c.get("ends"),
                    "limit": limit, "expression": expr, "binds": c.get("binds"), "bound": c.get("bound"),
                    "points": c.get("points"), "rises": movers,
                    "says": f"{what} is held at a limit" + (f" of {limit:g}" if limit is not None else "")
                            + (f" while {', '.join(movers)} rise{'s' if len(movers) == 1 else ''}" if movers else "")
                            + f": it binds on {c.get('bound')} of {c.get('points')} steps ({expr}); what the limit "
                              f"holds back waits, or is turned away, where the model does not say"})
    for n, u in sorted((answer.get("unexplained") or {}).items()):
        if n in chosen and u and u.get("persistent"):
            hr = float(u["drift"]) * 3600.0 / w
            out.append({**common, "identity": f"drift:{n}", "what": "drift", "about": [f"stock.{n}"], "title": f"{n} drifts",
                        "drift_per_hour": round(hr, 6), "wobble": u.get("wobble"),
                        "says": f"{n} changes by {hr:+.4g} an hour that neither the model's flows nor those found explain"})
    steps = int(info.get("steps") or 2)
    kept = []
    for x in out:
        if duplicate(x, spec) is not None:                 # (what the model already has, by structure: none)
            continue
        if (said := doubt(x, steps)) is None:
            kept.append(x)
        elif why is not None:
            why.append(f"{x['title']}: {said}")
    return kept


def worth(x: dict, steps: int) -> bool:
    """Whether a flow or a driver found pays for itself: its log-likelihood gain at least BIC's price of the one number
    it adds (ln n / 2, n the search's steps); one that explains nothing (a measured run's gain 0.0) is no finding."""
    return x.get("gain") is None or x["gain"] >= math.log(max(steps, 2)) / 2


MOVES = 0.25    # a half of the window the flow moves in: at least this share of its amounts' variance over the window
SIZE = 4.0      # the same flow there: its size refitted within this factor of the size found


def doubt(x: dict, steps: int) -> str | None:
    """Why a finding is not recorded, or None. Beyond its gain (``worth``), a flow is asked what a flow is (the scoring
    run's control, docs/research/discovery-scoring.md: with nothing disturbed it still found queued requests "driven
    by" their own p95, and flows between two services up to a gain of 919):
    - a flow between two stocks **conserves**: what one loses the other gains, within noise, so each of its stocks
      gains past BIC's price on its own (``ends``); two that only move together on shared load fit one end and hurt
      the other;
    - a driver **holds**: in each half of the window its amounts move in (``halves``, at least ``MOVES`` of their
      variance), the same flow (its size refitted there positive and within ``SIZE`` of the size found) gains past BIC's
      price there; an effect read as a cause, or a co-movement in one stretch, does not. A half it does not move in (the
      quiet before an outage) says nothing either way.
    A search that gives no such evidence (another ``discover-search``) is asked its gain alone."""
    price = math.log(max(steps, 2)) / 2
    if x["what"] in ("flow", "driver", "limit") and not worth(x, steps):
        return f"its gain {x.get('gain')} is under BIC's price of its number ({price:.3g})"
    if x["what"] == "limit" and not held(x):
        return "it binds on no step, or on every one"
    if x["what"] == "flow" and x.get("ends") is not None:
        lost = {s: v for s, v in x["ends"].items() if v < price}
        if lost:
            return ("it does not conserve: " + ", ".join(f"{s} gains {v:.3g}" for s, v in lost.items())
                    + f" on its own (under {price:.3g}): what one loses the other does not gain")
    if x["what"] == "driver" and x.get("halves") is not None:
        moving = [(i, h) for i, h in enumerate(x["halves"]) if float(h.get("moves") or 0) >= MOVES]
        if not moving:
            return "it does not hold: its amounts move in neither half of the window"
        for i, h in moving:
            k, g, n = h.get("k"), float(h.get("gain") or 0), int(h.get("points") or 2)
            if k is None or not 1 / SIZE <= float(k) <= SIZE or g < math.log(max(n, 2)) / 2:
                return (f"it does not hold: in the {('first', 'second')[min(i, 1)]} half of the window, where it moves, "
                        f"its size refitted is {k if k is None else f'{float(k):.3g}'} times the size found and it gains "
                        f"{g:.3g}")
    return None


def limited(f: dict) -> bool:
    """Whether a flow found is held at a limit: its rate an expression with a ``min`` (kalman_lna's capacity search, its
    tracker, a capped move; ``run.py``'s ``limits`` says its evidence)."""
    return any(r.get("form") == "expr" and "min(" in str(r.get("expr") or "")
               for r in [f.get("rate") or {}, *(f.get("rates") or [])])


def held(x: dict) -> bool:
    """Whether a limit found holds something back: it binds on some steps and not on all (one that never binds is no
    limit, one that always does is a constant)."""
    return int(x.get("bound") or 0) > 0 and float(x.get("binds") or 0.0) < 1.0


def _reads(f: dict) -> list[str]:
    out = []
    for r in [f.get("rate") or {}, *(f.get("rates") or [])]:
        out += [r.get("stock")] + [x.get("stock") for x in r.get("terms") or []]
    return [x for x in out if x]


def standing(p, spec=None) -> list:
    """The findings standing now (found, or found again by the newest search), strongest first."""
    from ..spec import items as its
    spec = spec or p.model.spec
    if MATERIALIZATION not in spec.items:
        return []
    got = [i for i in its.project(p.events, spec, MATERIALIZATION) if i.state in STANDING]
    return sorted(got, key=lambda i: (-(i.fields.get("gain") or 0.0), i.id))


def record(p, found: list[dict], info: dict, run: str | None = None, source: str = BLOCK,
           now: float | None = None) -> dict:
    """Each finding moved as the search says (the module's docstring): ``{found, still, gone}`` counts."""
    from ..spec import items as its
    spec = p.model.spec
    now = now or time.time()
    have = {i.id: i for i in its.project(p.events, spec, MATERIALIZATION)} if MATERIALIZATION in spec.items else {}
    searched = {f"stock.{n}" for n in info.get("stocks") or []}
    moved = {"found": 0, "still": 0, "gone": 0}
    ids = set()
    for x in found:
        iid = item_of(x["identity"])
        ids.add(iid)
        was = have.get(iid)
        data = {**{k: v for k, v in x.items() if k != "identity"}, "identity": x["identity"], "run": run, "seen": now}
        if was is None or was.state not in STANDING:
            p.events.add(f"{MATERIALIZATION}.found", item=iid, source=source, causedby=run, at=now,
                         data={**data, "first_run": run, "first_seen": now, "runs": 1})
            moved["found"] += 1
        else:
            p.events.add(f"{MATERIALIZATION}.still-found", item=iid, source=source, causedby=run, at=now,
                         data={**data, "runs": int(was.fields.get("runs") or 1) + 1})
            moved["still"] += 1
    for iid, it in have.items():
        about = {a for a in it.fields.get("about") or [] if a.startswith("stock.")}
        if iid in ids or it.state not in STANDING or not about or not about <= searched:
            continue
        p.events.add(f"{MATERIALIZATION}.gone", item=iid, source=source, causedby=run, at=now,
                     data={"run": run, "gone_at": now, "why": "the newest search over its stocks did not find it"})
        moved["gone"] += 1
    return moved


def duplicate(x: dict, spec) -> str | None:
    """The part of the model that already says what finding ``x`` says, by structure, never by name (the owner,
    2026-12-01: modelling once drafted one chain four times, sessions-running-2, -3 and -4); None when the model lacks
    it. A flow: a flow from its first stock to its second (or a two-way one between them). A hidden stock: a stock
    already between them, fed from the first and feeding the second. A driver: a flow of its stock that already reads
    its auxiliary (in its equation or its driven-by). A drift says what is unexplained, never a part: none."""
    what = x.get("what")
    ends = [a.removeprefix("stock.") for a in x.get("about") or [] if a.startswith("stock.")]
    flows = list(spec.flows.values())
    if what == "flow" and len(ends) == 2:
        a, b = ends
        got = next((f for f in flows if (f.source, f.target) == (a, b)
                    or (f.two_way and {f.source, f.target} == {a, b})), None)
        return f"flow.{got.name}" if got else None
    if what == "hidden" and len(ends) == 2:
        a, b = ends
        for h in spec.stocks:
            if h not in (a, b) and any(f.source == a and f.target == h for f in flows) \
                    and any(f.source == h and f.target == b for f in flows):
                return f"stock.{h}"
        return None
    if what == "limit" and ends:                           # a flow on that side that the model already holds at a MIN
        side = str(x.get("identity") or "").rpartition(":")[2]
        for f in flows:
            on = ((f.source, f.target) == tuple(ends) if side == "between" else
                  f.target == ends[0] if side == "inflow" else f.source == ends[0])
            if on and f.equation is not None and "min(" in f.equation.text.lower():
                return f"flow.{f.name}"
        return None
    if what == "driver" and ends:
        aux = {s.removeprefix("auxiliary.") for s in x.get("series") or [] if s.startswith("auxiliary.")}
        for f in spec.flows_of(ends[0]) if aux else ():
            refs = {r.split(".", 1)[-1] for r in (f.equation.refs if getattr(f, "equation", None) else [])}
            if aux & (refs | set(getattr(f, "driven_by", None) or [])):
                return f"flow.{f.name}"
    return None


def for_improver(p, spec=None, most: int = 12) -> list[dict]:
    """What the improver's input carries (``discovery``): the standing findings the model does not already have
    (``duplicate``), strongest first, each with its id (to cite as ``discovery:<id>``) and its evidence."""
    spec = spec or p.model.spec
    keep = ("what", "title", "says", "about", "series", "gain", "rate", "delay_s", "how", "flows", "level", "drift_per_hour",
            "limit", "expression",
            "binds", "rises", "runs", "lag", "window",
            "first_seen", "seen")
    return [{"id": i.id, "state": i.state, **{k: i.fields[k] for k in keep if i.fields.get(k) is not None},
             "inferred": True} for i in standing(p, spec) if duplicate(i.fields, spec) is None][:most]


def drawable(p, spec=None) -> list[dict]:
    """What the Dynamics view draws, inferred (``graph.control``): each standing flow and hidden stock the model does
    not already have, with its words: its rate, the reporting lag, the searches that found it."""
    spec = spec or p.model.spec
    if not on(spec):
        return []
    out = []
    for i in standing(p, spec):
        f = i.fields
        if f.get("what") not in ("flow", "hidden") or duplicate(f, spec) is not None:
            continue
        ends = [a.removeprefix("stock.") for a in f.get("about") or [] if a.startswith("stock.")]
        if len(ends) != 2 or not all(e in spec.stocks for e in ends):
            continue
        out.append({"id": i.id, "what": f["what"], "from": ends[0], "to": ends[1], "title": f.get("title") or "",
                    "says": f.get("says") or "", "rate": (f.get("rate") or {}).get("per_hour"),
                    "delay_s": f.get("delay_s"), "lag": f.get("lag"), "runs": int(f.get("runs") or 1),
                    "gain": f.get("gain")})
    return out


def cited(p, iid: str, spec=None):
    """The standing finding ``iid`` (``ergostat.discovery/<hash>``, or the hash alone), or None."""
    from ..spec import items as its
    spec = spec or p.model.spec
    if MATERIALIZATION not in spec.items:
        return None
    iid = iid if iid.startswith(f"{MATERIALIZATION}/") else f"{MATERIALIZATION}/{iid}"
    it = its.one(p.events, spec, iid, MATERIALIZATION)
    return it if it is not None and it.state in STANDING else None


# ---- what the program-rung improver may propose from one

def strong(x: dict) -> bool:
    """Strong: a flow between two model stocks whose log-likelihood gain is at least 4 ln n (n the search's steps):
    eight times what BIC asks of the one number the flow adds (ln n / 2 of log-likelihood a number). Stable: found by
    at least ``STABLE`` searches in a row (each one ``discover-every`` apart at least)."""
    n = int(((x.get("window") or {}).get("steps")) or 0)
    return (x.get("what") == "flow" and n > 1 and x.get("gain") is not None
            and float(x["gain"]) >= 4 * math.log(n) and int(x.get("runs") or 0) >= STABLE)


STABLE = 3


def proposal(x: dict, spec) -> dict | None:
    """A strong, stable flow finding as a structure change: the flow, its equation a share of its source an hour, and
    the share a parameter to estimate (started from the search's number); None when the model has the flow now."""
    a, b = (s.removeprefix("stock.") for s in x["about"])
    if a not in spec.stocks or b not in spec.stocks or duplicate(x, spec) is not None:
        return None
    per_hour = (x.get("rate") or {}).get("per_hour")
    if per_hour is None:
        return None
    name, par = f"{a}-to-{b}", f"share-{a}-to-{b}"
    if name in spec.flows or par in spec.parameters:
        return None
    w = getattr(spec.stocks[a], "where", None)
    file = os.path.relpath(str(w.file), str(spec.root)) if w is not None and getattr(w, "file", None) else None
    at = {"file": file} if file else {}
    return {"kind": "structure", "parts": [f"stock.{a}", f"stock.{b}"], "title": f"a flow from {a} to {b}",
            "edit": [{"add": "flows", "name": name, **at,
                      "set": {"from": a, "to": b, "equation": f"stock.{a} * {par}",
                              "description": f"what {b} gains from {a}, found in the readings by the structure finder"}},
                     {"add": "parameters", "name": par, **at,
                      "set": {"value": round(per_hour, 6), "unit": "1/h", "estimate": True,
                              "description": f"the share of {a} that moves to {b} an hour"}}],
            "reasons": [{"says": x.get("says") or f"a flow from {a} to {b}", "evidence": f"discovery:{x['id']}"}],
            "confidence": 0.5}


def command_of(text: str) -> list[str]:
    """``--search``'s words as a command: empty is the vendored search."""
    return shlex.split(text) if text.strip() else []
