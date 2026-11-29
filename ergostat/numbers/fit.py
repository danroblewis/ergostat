"""How well the model fits what was measured, as system dynamics measures it (Sterman, "Appropriate
summary statistics for evaluating the historical fit of system dynamics models", *Dynamica*, 1984;
*Business Dynamics*, ch. 21): for each series, and in total,

- **R²**: how much of the measured variation the replay moves with (the squared correlation);
- **MAPE**: the mean absolute error as a share of what was measured, only where no reading is near
  0 (else the mean absolute error as a share of the readings' mean, or of their range when they
  cross 0: a percentage of almost nothing says nothing);
- **Theil's inequality statistics**, which split the mean squared error into where it comes from:
  **U_M**, bias (the replay runs high or low on average), **U_S**, unequal variation (it swings
  more or less than the record) and **U_C**, unequal covariation (it moves at other moments: the
  point-by-point noise a model need not reproduce). They sum to 1. A good fit has its error mostly
  in U_C; a large U_M or U_S with a large error is a systematic error, and is said in words.

Like is compared with like: the model is read through the same measurement as the record
(``observe.py``): a level at its reading's moment, a counted flow by what it moved in each bucket, a
rate a sensor averages over a window by the model's own average over that window.

Two tests, each shown as itself (Homer, "Partial-model testing", 2012):

- the **partial-model test**: each equation against its part's readings with every input as
  measured, no stock integrated: the sharpest test of one equation;
- the **replay**: every stock integrated from its flows. The stocks an equation moves are the
  **model fit**, and they alone make the total and its history; a stock moved only by measured
  flows tests no equation, and is **accounting**: its error is a question about a measurement or a
  missing flow (the residuals), not about the model's equations. A remote's stock (SPEC §4c) is neither:
  it is listed under ``remote`` and left out of the total, whatever replay is compared.

A series is judged only on enough record: ``MIN_POINTS`` points, over at least ``COVER`` of the
slowest time constant the replay met in it. Computed on the reference window (``observe.reference``),
whatever the page shows, and recorded per model version over time as ``ergostat.model.fitted`` events (``record``), each
on the version's ``ergostat.fit/<version>`` object: when the version is first fitted and when its fit moves beyond
noise (``moved``), never every time it is measured. The total and each stock's numbers are top-level fields too
(``nmse``, ``r2``; ``<stock>_nmse``), so a dashboard charts the fit over time from ``item_numbers``."""

from __future__ import annotations

import json
import math
import time

from ..durations import human as dur
from ..spec.ir import Spec
from . import observe as ob
from . import simulate as sim
from . import version as ver

FITTED = "ergostat.model.fitted"  # a version's fit, recorded when it moves beyond noise (on ``ergostat.fit/<version>``)
FIT = "ergostat.fit"
NOISE, NOISE_ABS = 0.05, 0.002   # a fit moves when a number moves more than this share of itself, and this much
HISTORY_FILE = "fit/history.jsonl"   # (where the fit was kept before: read into the record once, then set aside)
MIN_POINTS = 10                  # fewer points than this say too little to judge a fit
COVER = 3.0                      # the record must span this many of the slowest time constant met
NEAR_ZERO = 0.1                  # a reading below this share of the mean |reading| makes MAPE meaningless
LARGE = 0.1                      # an error is large past this share of the readings' size; a share of it past this, worth saying
WORDS = {
    "nmse": ("the scaled error, each stock's mean squared error over its own size (its mean square measured), averaged: "
             "what a calibration minimises, lower is better"),
    "r2": "how much of the measured variation the replay moves with (1: all of it)",
    "mape": "the mean absolute error, as a share of what was measured (where readings reach 0: of their mean, or range)",
    "um": "bias: the replay runs high or low on average",
    "us": "unequal variation: it swings more, or less, than the record",
    "uc": "unequal covariation: it moves at other moments (noise a model need not follow)",
    "partial": "each equation against its readings with every input as measured: the partial-model test",
    "replay": "each equation and stock with every stock integrated from its flows",
    "accounting": "stocks moved only by measured flows: they test no equation; an error here is a measurement's, or a missing flow's",
}


def stats(sim_: list, meas: list) -> dict | None:
    """The fit of one series: n, R², MAPE (or the error's share of the readings' mean or range),
    RMSE, the means, Theil's U_M, U_S, U_C, and what its error says in words."""
    pts = [(s, a) for s, a in zip(sim_, meas, strict=False) if s is not None and a is not None]
    n = len(pts)
    if n < 3:
        return None
    ms = sum(s for s, _ in pts) / n
    ma = sum(a for _, a in pts) / n
    ss = math.sqrt(sum((s - ms) ** 2 for s, _ in pts) / n)
    sa = math.sqrt(sum((a - ma) ** 2 for _, a in pts) / n)
    mse = sum((s - a) ** 2 for s, a in pts) / n
    mae = sum(abs(s - a) for s, a in pts) / n
    flat = 1e-9 * max(abs(ms), abs(ma), 1e-12)       # a spread below this is rounding, not a movement to correlate
    r = (sum((s - ms) * (a - ma) for s, a in pts) / n / (ss * sa)) if ss > flat and sa > flat else None
    still = ss <= flat < sa                          # the replay does not move while the record does: it explains none of it
    size = sum(abs(a) for _, a in pts) / n
    lo, hi = min(a for _, a in pts), max(a for _, a in pts)
    near = lo < 0 < hi or size == 0 or any(abs(a) < NEAR_ZERO * size for _, a in pts)
    out = {"n": n, "r2": 0.0 if still else None if r is None else r * r, "rmse": math.sqrt(mse), "mae": mae,
           "mean_replay": ms, "mean_measured": ma, "sd_replay": ss, "sd_measured": sa, "mse": mse, "um": None, "us": None, "uc": None}
    if still:
        out["still"] = True
    if near:
        base, of = ((size, "mean") if not lo < 0 < hi and size > 0 else (hi - lo, "range"))
        out.update(mape=None, error_share=(mae / base) if base > 0 else None, error_of=of)
    else:
        out.update(mape=sum(abs(s - a) / abs(a) for s, a in pts) / n, error_share=None, error_of=None)
    if mse > 1e-18 and mse > 1e-12 * (ma * ma + sa * sa):
        out["um"] = (ms - ma) ** 2 / mse
        out["us"] = (ss - sa) ** 2 / mse
        out["uc"] = max(0.0, 1.0 - out["um"] - out["us"])          # 2(1 − r)·S_s·S_a / MSE, by its definition
    else:
        out["exact"] = True                                         # no error to split: the replay is the record
    out["skill"] = 1.0 - mse / (sa * sa) if sa > flat else None     # against holding it at its mean: below 0, worse
    out["scale"] = sa * sa + ma * ma                                # for a total across units
    out["nmse"] = mse / (out["scale"] or 1.0)                       # its own scaled error, as the total averages it
    out["says"] = says(out)
    return out


def says(s: dict) -> str:
    """A large error's kind, in words (Sterman 1984): bias, unequal swing, or only timing."""
    if s.get("exact") or s.get("um") is None:
        return ""
    size = max(abs(s["mean_measured"]), s["sd_measured"], 1e-12)
    if s["rmse"] <= LARGE * size:
        return ""
    words = ["does not move, while the record does"] if s.get("still") else []
    if s["um"] > LARGE:
        words.append("runs high" if s["mean_replay"] > s["mean_measured"] else "runs low")
    if s["us"] > LARGE and not s.get("still"):
        words.append("swings more than the record" if s["sd_replay"] > s["sd_measured"] else "swings less than the record")
    if not words:
        words.append("out of step with the record")
    return ", and ".join(words)


def total(per: dict[str, dict]) -> dict | None:
    """Across stocks in different units. First the **payoff**, ``nmse``: each stock's mean squared error
    over its own size (mean square measured), averaged, so no unit outweighs another; what a calibration
    minimises is of this kind, and it is what a total is judged on (Sterman 1984; Oliva 2003). Then
    Theil's shares of it, and R² and MAPE averaged over the stocks (a replay that does not move while
    its record does counts R² 0, never left out: a value that freezes a stock never raises the total)."""
    got = [s for s in per.values() if s and not s.get("too_little")]
    if not got:
        return None
    r2 = [s["r2"] for s in got if s["r2"] is not None]
    mape = [s["mape"] for s in got if s["mape"] is not None]
    scaled = [(s, s["scale"] or 1.0) for s in got]
    mse = sum(s["mse"] / k for s, k in scaled)
    parts = {u: sum((s[u] or 0.0) * s["mse"] / k for s, k in scaled) / mse if mse > 1e-18 else None for u in ("um", "us", "uc")}
    return {"stocks": len(got), "n": sum(s["n"] for s in got), "r2": sum(r2) / len(r2) if r2 else None,
            "mape": sum(mape) / len(mape) if mape else None, "nmse": mse / len(got), **parts}


# ---- the model read through the record's own measurement

def _cumulative(moved: list) -> list[float]:
    c = [0.0]
    for m in moved:
        c.append(c[-1] + (m or 0.0))
    return c


def _at(c: list[float], edges: list[float], t: float) -> float:
    w = (edges[-1] - edges[0]) / (len(edges) - 1)
    x = (t - edges[0]) / w
    i = max(0, min(int(x), len(edges) - 2))
    return c[i] + (c[i + 1] - c[i]) * (x - i)


def pairs(spec: Spec, data: ob.Data, run: sim.Run, ref: str) -> list[tuple[int, float, float]] | None:
    """The model and the record of one part, bucket by bucket, on one basis: (bucket, model, measured).
    None when there is nothing to compare (not measured, or not something this run works out)."""
    meas = data.values.get(ref)
    if meas is None or ref not in run.how or all(v is None for v in meas):
        return None
    g = data.grid
    kind = ref.split(".", 1)[0]
    if kind in ("stock", "auxiliary"):
        at = data.at.get(ref) or []
        exact = run.at_reading.get(ref)
        return [(i, m, a) for i, (t, a) in enumerate(zip(at, meas, strict=False))
                if t is not None and a is not None and
                (m := (exact[i] if exact and exact[i] is not None else None if exact else run.value_at(ref, t))) is not None]
    moved = run.moved.get(ref)
    if moved is None:
        return None
    w_h = g.width / 3600.0
    window = data.window.get(ref, 0.0)
    if ob.is_counted(data, ref) or window <= g.width:
        return [(i, moved[i] / w_h, a) for i, a in enumerate(meas) if a is not None and moved[i] is not None]
    c, edges, times = _cumulative(moved), run.edges, g.times()
    return [(i, (_at(c, edges, times[i]) - _at(c, edges, times[i] - window)) * 3600.0 / window, a)
            for i, a in enumerate(meas) if a is not None and times[i] - window >= g.since]


def _judged(s: dict | None, span_h: float, slowest: float | None) -> dict | None:
    if s is None:
        return None
    if s["n"] < MIN_POINTS:
        s["too_little"] = f"{s['n']} points; at least {MIN_POINTS} are needed"
    elif slowest and span_h < COVER * slowest:
        s["too_little"] = (f"the record spans {dur(span_h * 3600)}, under {COVER:g} of its slowest time constant "
                           f"({dur(slowest * 3600)})")
    return s


def _stats(spec, data, run, ref, slowest: float | None = None) -> dict | None:
    got = pairs(spec, data, run, ref)
    if not got:
        return None
    s = stats([m for _, m, _ in got], [a for _, _, a in got])
    if s is not None:
        span = (data.grid.width * (got[-1][0] - got[0][0] + 1)) / 3600.0
        s = _judged(s, span, slowest)
    return s


def moved_by_equation(spec: Spec, run: sim.Run, stock: str) -> bool:
    return any(run.how.get(f"flow.{f.name}") == "equation" for f in spec.flows_of(stock))


def compare(spec: Spec, data: ob.Data, run: sim.Run, partial: sim.Run | None = None) -> dict:
    """The replay's stocks (the model fit, and accounting), its equations, and the partial test of
    each equation, against the record. A remote's stock is only listed, under ``remote`` (ref → its remote)."""
    from ..remote import remote_of
    stocks, accounting, eqs, part, judged_by, theirs = {}, {}, {}, {}, {}, {}
    for ref in run.how:
        if not ref.startswith("stock."):
            continue
        if (remote := remote_of(spec, ref)) is not None:
            theirs[ref] = remote
            continue
        name = ref[6:]
        tc = run.time_constants.get(ref)
        got = _stats(spec, data, run, ref, tc)
        (stocks if moved_by_equation(spec, run, name) else accounting)[ref] = got
    for ref, how in run.how.items():
        if how != "equation":
            continue
        if ob.from_its_stock(spec, ref):
            f = spec.flows[ref[5:]]
            judged_by[ref] = next((f"stock.{s}" for s in (f.target, f.source) if s), None)
            continue
        tc = run.time_constants.get(ref)
        got = _stats(spec, data, run, ref, tc)
        if got is not None:
            eqs[ref] = got
        if partial is not None and ref in partial.how:
            pg = _stats(spec, data, partial, ref, tc)
            if pg is not None:
                part[ref] = pg
    return {"stocks": stocks, "accounting": accounting, "equations": eqs, "partial": part, "judged_by_stock": judged_by,
            "total": total(stocks) if run.valid else None, "invalid": list(run.invalid), "remote": theirs,
            "span": data.grid.until - data.grid.since}


def worse_than_mean(spec: Spec, fit: dict) -> list[tuple[str, str]]:
    """Each equation whose partial-model test (else its replay) fits worse than holding it at its mean, on enough
    record: (its ref, the finding in words)."""
    out = []
    for ref in sorted({*fit.get("partial", {}), *fit.get("equations", {})}):
        s = fit["partial"].get(ref) or fit["equations"].get(ref)
        if s and not s.get("too_little") and s.get("skill") is not None and s["skill"] < 0:
            kind, _, name = ref.partition(".")
            out.append((ref, f"{kind} {name}: its equation fits its record worse than holding it at its mean (R² "
                             f"{s['r2'] or 0:.2f}, scaled error {s['nmse']:.3g}, its mean squared error {1 - s['skill']:.3g} "
                             f"times its readings' variance, over {s['n']} points): calibrate it, or write it again"))
    return out


def compute(p, snap: dict | None = None, n: int | None = None) -> tuple[ob.Data, sim.Run, dict]:
    """The fit on the reference window (the last day of record), whatever window the page shows;
    ``snap["at"]`` is the moment it looks back from."""
    spec = p.model.spec
    data = ob.measured(p, ob.reference(p, (snap or {}).get("at"), n))
    pl = sim.plan(spec)
    run = sim.replay(spec, data, pl)
    partial = sim.replay(spec, data, sim.plan(spec, integrate=set()))
    return data, run, compare(spec, data, run, partial)


def _slim(s: dict | None) -> dict | None:
    return None if s is None else {k: (round(v, 6) if isinstance(v, float) else v) for k, v in s.items()
                                   if k in ("n", "r2", "mape", "um", "us", "uc", "rmse", "stocks", "exact", "still", "error_share",
                                            "error_of", "says", "too_little", "nmse", "skill")}


def item_of(version: str) -> str:
    return f"{FIT}/{version}"


ROW = ("version", "structure", "window", "total", "stocks")
SAID = ("nmse", "r2", "mape", "rmse", "um", "us", "uc")      # the total's numbers, each a field of its own


def _flat(total: dict | None, stocks: dict) -> dict:
    """The numbers a chart reads, at the top of the event: the total's, and each stock's NMSE and R²."""
    out = {k: v for k, v in (total or {}).items() if k in SAID and isinstance(v, int | float) and not isinstance(v, bool)}
    for r, s in stocks.items():
        for k in ("nmse", "r2"):
            if isinstance((s or {}).get(k), int | float):
                out[f"{r.split('.', 1)[-1]}_{k}"] = s[k]
    return out


def _off(a, b) -> bool:
    if (a is None) != (b is None):
        return True
    return a is not None and abs(a - b) > max(NOISE * max(abs(a), abs(b)), NOISE_ABS)


def moved(was: dict, now: dict) -> bool:
    """Whether a version's fit moved beyond noise since it was last recorded: a stock judged or no longer, too little
    record or enough, or the total's or a stock's NMSE or R² by more than ``NOISE`` of itself (and ``NOISE_ABS``)."""
    def judged(s):
        return {r: bool(x and not x.get("too_little")) for r, x in (s or {}).items()}
    if judged(was.get("stocks")) != judged(now.get("stocks")) or bool(was.get("total")) != bool(now.get("total")):
        return True
    pairs = [((was.get("total") or {}), (now.get("total") or {}))]
    pairs += [((was.get("stocks") or {}).get(r) or {}, s or {}) for r, s in (now.get("stocks") or {}).items()]
    return any(_off(a.get(k), b.get(k)) for a, b in pairs for k in ("nmse", "r2"))


def _imported(p) -> None:
    """The fit history kept before it was in the record (``fit/history.jsonl``): each row written as the event it would
    have been, at its time, once; the file then set aside (``.imported``)."""
    f = p.dir / HISTORY_FILE
    if not f.exists():
        return
    from ..goodmodel import ReadOnlyRecord
    try:
        rows = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    except (OSError, ValueError):
        return
    last: dict[str, dict] = {}
    try:
        for h in rows:
            v = h.get("version")
            if not v or not isinstance(h.get("time"), int | float) or (v in last and not moved(last[v], h)):
                continue
            last[v] = h                                    # (its id its own: read in twice, it is recorded once)
            p.events.add(FITTED, item=item_of(v), source="ergostat", at=h["time"], id=f"fit-history-{v}-{h['time']!r}",
                         data={**{k: h.get(k) for k in ROW}, **_flat(h.get("total"), h.get("stocks") or {})})
        f.replace(f.with_name(f.name + ".imported"))
    except (ReadOnlyRecord, OSError):                      # (a read-only record: read in later)
        return


def history(p, since: float | None = None) -> list[dict]:
    """The fit per model version over time, from the record (``ergostat.model.fitted``): ``{time, version, structure,
    window, total, stocks}``, oldest first."""
    _imported(p)
    return [{"time": e["time"], **{k: (e.get("data") or {}).get(k) for k in ROW}}
            for e in p.events.query(n=None, type=FITTED, since=since)]


def record(p, fit: dict, window: float | None = None, force: bool = False, now: float | None = None) -> dict | None:
    """This version's fit, recorded (``ergostat.model.fitted`` on its ``ergostat.fit/<version>`` object) when it is
    the version's first, or moved beyond noise since its last (``moved``), or forced (an accepted proposal records the
    fit before and after it at once); else None. Each says the span it was fitted over."""
    spec = p.model.spec
    v, st = ver.version(spec), ver.structure(spec)
    entry = {"version": v, "structure": st, "window": fit.get("span", window), "total": _slim(fit["total"]),
             "stocks": {r: _slim(s) for r, s in fit["stocks"].items()}}
    _imported(p)
    last = p.events.query(n=1, type=FITTED, item=item_of(v))
    if last and not force and not moved(last[-1].get("data") or {}, entry):
        return None
    from ..goodmodel import ReadOnlyRecord
    try:
        e = p.events.add(FITTED, item=item_of(v), source="ergostat", at=now,
                         data={**entry, **_flat(entry["total"], entry["stocks"])})
    except ReadOnlyRecord:                                 # (a read of the fit on a read-only record writes nothing)
        return None
    return {"time": e.get("time", now if now is not None else time.time()), **entry}


def versions(p) -> list[dict]:
    """The history, one row per version: when it was first and last fitted, its latest total fit,
    and the span of record that fit covered."""
    rows: dict[str, dict] = {}
    for h in history(p):
        r = rows.setdefault(h["version"], {"version": h["version"], "structure": h.get("structure"), "first": h["time"]})
        r.update(last=h["time"], total=h.get("total"), window=h.get("window"), fits=r.get("fits", 0) + 1)
    return sorted(rows.values(), key=lambda r: r["first"])
