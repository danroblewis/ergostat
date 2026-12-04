"""How good a loop design is on its test, in plain words (docs/proposals/designing-loops-step-by-step.md, 4.5): each
score per kind of goal (a ceiling ``<=``, a floor ``>=`` mirrors it, an ``==``), measured on the side that breaks the
goal; a step's verdict against the step before in the same epoch, by fixed amounts (never shares of a number that may
be 0); and the order candidates are ranked by. No hidden weighted cost: the page, the CLI and an AI see the same numbers.

Scores (lower is better for each):

- ``missed``: the share of the test the goal is off, as the engine judges it (setpoint and tolerance);
- ``offset``: just before each change of the test and at its end, the furthest past the band (``==``: |y − r|),
  said "ends a phase N past" (never "settles": it may settle at once and still end the load's phase short);
- ``settles``: after the setpoint's step, how long until within the band for good (None: does not settle);
- ``rebound``: after first reaching the band, the furthest back past it, as a share of the step;
- ``peak``: after the load's step, the furthest past the band; ``recovers``: until within the band for good;
- ``swings``: turns of y bigger than the band after the first step (said when 4 or more; "keeps swinging" when they
  last to the end);
- ``windup``: while the stock the valve takes from is empty (under 1), how much more the command asks than the valve
  does, summed over the test in the stock's unit (an integral winding up: anti-windup's benefit; not tested when the
  valve takes from no stock);
- ``effort``: Σ|Δu| over the test, and the share of it held at the valve's most."""

from __future__ import annotations

from ..durations import human

ORDER = ("missed", "offset", "swings", "rebound", "windup", "effort")
LOWER = ("missed", "offset", "settles", "rebound", "peak", "recovers", "swings", "windup", "effort")
JUDGED = LOWER[:-2]          # the verdict: effort is the order's last word, never what makes a step worse; windup
                             # (what the controller asks past an empty source) decides only when the rest are the same
WORDS = {"missed": "missed", "offset": "offset", "settles": "settles in", "rebound": "rebound", "peak": "peak",
         "recovers": "recovers in", "swings": "swings", "windup": "asks past empty", "effort": "effort"}


def _n(x: float, unit: str = "items") -> str:
    """An amount in y's unit, in words: "1 item", "2.4 items"; a time kept in hours as the duration it is ("38m")."""
    if unit.strip().lower() in ("h", "hour", "hours"):
        return human(x * 3600)
    v = f"{x:.0f}" if abs(x) >= 99.5 else f"{x:.2g}"          # (180 items, never 1.8e+02)
    if unit in ("item", "items"):
        return f"{v} item" if v == "1" else f"{v} items"
    return f"{v} {unit}"


def _past(op: str, y: float, r: float, tol: float) -> float:
    """How far y is past the band on the side that breaks the goal (0 within it)."""
    if op in ("<=", "<"):
        return max(0.0, y - r - tol)
    if op in (">=", ">"):
        return max(0.0, r - tol - y)
    return max(0.0, abs(y - r) - tol)


def _for_good(ts: list[float], past: list[float], i0: int, i1: int) -> float | None:
    """Seconds from ``ts[i0]`` until ``past`` is 0 for good, to ``i1`` (None: it never is)."""
    last_bad = None
    for i in range(i0, i1):
        if past[i] > 1e-9:
            last_bad = i
    if last_bad is None:
        return 0.0
    if last_bad >= i1 - 1:
        return None
    return ts[last_bad + 1] - (ts[i0 - 1] if i0 > 0 else 0.0)


def scores(res) -> dict:
    """``{name: {"value", "said"}}`` and ``valid``; a score not tested says so (value None)."""
    pl = res.plan
    ts, ys, rs, us = res.times, res.series["y"], res.series["r"], res.series["u"]
    n = len(ts)
    if not res.valid:
        return {"valid": {"value": False, "said": "; ".join(res.invalid)}}
    y = [v if v is not None else 0.0 for v in ys]
    past = [_past(pl.op, y[i], rs[i], pl.tolerance) for i in range(n)]
    out: dict = {"valid": {"value": True, "said": "ran to the end"}}
    off = res.off or [0.0] * n
    missed = sum(off) / n if n else 0.0
    side = {"<=": "over its ceiling", "<": "over its ceiling", ">=": "under its floor", ">": "under its floor"}.get(pl.op, "off")
    out["missed"] = {"value": round(missed, 4), "said": f"missed {missed:.0%} of the test ({side})"}
    changes = sorted({m["at"] for m in pl.marks})

    def idx(t: float) -> int:
        return next((i for i, x in enumerate(ts) if x >= t - 1e-6), n)
    ends = [idx(c) - 1 for c in changes if idx(c) - 1 >= 0] + [n - 1]
    # (as missed is judged: while the goal is on, how far past its band; once it is off, how far past its setpoint,
    # since an off goal stays off until back to its setpoint: settling inside the tolerance then still misses)
    off_at = [(abs(y[i] - rs[i]) if pl.op == "==" else _past(pl.op, y[i], rs[i], 0.0 if off[i] else pl.tolerance), off[i])
              for i in ends]
    offset, stays_off = max(off_at) if off_at else (0.0, 0.0)
    word = "over its ceiling" if pl.op in ("<=", "<") else "under its floor" if pl.op in (">=", ">") else "from its setpoint"
    inside = pl.op != "==" and stays_off and pl.tolerance and offset <= pl.tolerance + 1e-9
    out["offset"] = {"value": round(offset, 3),
                     "said": ("settles within its band" if offset < 1e-6 else
                              f"ends a phase {_n(offset, pl.unit)} {word}" + (f" (inside its tolerance of {pl.tolerance:g}, but the "
                                                                f"goal went off and stays off until back to "
                                                                f"{rs[-1]:g})" if inside else ""))}
    sp = [m for m in pl.marks if m["kind"] == "setpoint"]
    load = [m for m in pl.marks if m["kind"] == "load"]
    if sp:
        a = idx(sp[0]["at"])
        b = idx(next((c for c in changes if c > sp[0]["at"]), pl.length + 1))
        s = _for_good(ts, past, a, b)
        out["settles"] = {"value": None if s is None else round(s, 1),
                          "said": "does not settle before the load comes" if s is None else
                          ("settles at once" if s == 0 else f"settles in {human(s)}")}
        step = abs(pl.setpoint[1][1] - pl.setpoint[0][1]) or 1.0
        first = next((i for i in range(a, b) if past[i] <= 1e-9), None)
        rb = max(past[first:b], default=0.0) / step if first is not None else None
        out["rebound"] = {"value": None if rb is None else round(rb, 3),
                          "said": "never reaches its band" if rb is None else
                          ("no rebound" if rb < 1e-6 else f"rebounds {rb:.0%} of the step")}
    else:
        out["settles"] = {"value": None, "said": "not tested (no setpoint step)", "untested": True}
        out["rebound"] = {"value": None, "said": "not tested (no setpoint step)", "untested": True}
    if load:
        a = idx(load[0]["at"])
        b = idx(next((m["at"] for m in load[1:]), pl.length + 1))
        pk = max(past[a:b], default=0.0)
        out["peak"] = {"value": round(pk, 3), "said": "holds through the load" if pk < 1e-6 else f"peaks {_n(pk, pl.unit)} past its band"}
        rc = _for_good(ts, past, a, n)
        out["recovers"] = {"value": None if rc is None else round(rc, 1),
                           "said": "does not recover" if rc is None else ("never leaves its band" if rc == 0 else
                                                                          f"recovers in {human(rc)}")}
    else:
        out["peak"] = {"value": None, "said": "not tested (no input)", "untested": True}
        out["recovers"] = {"value": None, "said": "not tested (no input)", "untested": True}
    band = pl.tolerance or 0.5
    first = idx(changes[0]) if changes else 0
    turns, last_turn, direction = 0, None, 0
    ext = y[first] if first < n else 0.0
    for i in range(first + 1, n):
        if direction == 0:
            if abs(y[i] - ext) > band:
                direction, ext = (1 if y[i] > ext else -1), y[i]
        elif direction * (y[i] - ext) > 0:
            ext = y[i]
        elif abs(y[i] - ext) > band:
            turns, last_turn, direction, ext = turns + 1, i, -direction, y[i]
    keeps = last_turn is not None and last_turn >= n - max(2, n // 8) and turns >= 4
    out["swings"] = {"value": turns if turns >= 4 else 0,
                     "said": (f"keeps swinging ({turns} turns, to the end)" if keeps else
                              f"swings {turns} times, then settles" if turns >= 4 else "never swings"),
                     "keeps": keeps, "turns": turns}
    src = getattr(res, "source", None)
    lv = res.levels.get(src) if src else None
    if not lv:
        out["windup"] = {"value": None, "said": "not tested (the valve takes from no stock)", "untested": True}
    else:
        vs = res.series["v"]
        empty, over = 0, 0.0
        for i in range(1, min(n, len(lv))):
            if lv[i] is not None and lv[i] < 1.0:
                empty += 1
                over += max(0.0, (us[i] or 0.0) - (vs[i] or 0.0)) * (ts[i] - ts[i - 1]) / 3600.0
        out["windup"] = {"value": round(over, 2),
                         "said": (f"{src} never runs empty" if not empty else
                                  f"asks nothing past an empty {src}" if over < 0.05 else
                                  f"asks {_n(over, getattr(res, 'source_unit', None) or 'items')} more than it can take while {src} is empty")}
    du = [abs((us[i] or 0.0) - (us[i - 1] or 0.0)) for i in range(1, n)]
    effort = sum(du)
    at_most = (sum(1 for v in res.series["v"] if v is not None and res.most is not None and v >= res.most - 1e-6) / n
               if res.most is not None else 0.0)
    out["effort"] = {"value": round(effort, 2),
                     "said": f"moves its command {effort:.3g} in all" + (f"; at the valve's most {at_most:.0%} of the time"
                                                                         if at_most else ""), "at_most": round(at_most, 3)}
    return out


def thresholds(res) -> dict:
    pl = res.plan
    small = pl.tolerance / 5 if pl.tolerance else max(abs(pl.r0) * 0.05, 0.05) / 5
    # (missed: more than one reading's share apart is a difference; the test is the same run each time, so a smaller
    # one is the same, and one a reading or more apart is never called the same)
    n = max(1, len(res.times or []))
    return {"missed": 1.0 / n + 1e-9, "offset": small, "peak": small, "settles": pl.every, "recovers": pl.every, "rebound": 0.05,
            "swings": 1, "windup": None, "effort": None}


def _cmp(name: str, a, b, th) -> int:
    """+1 when ``a`` (now) is better than ``b`` (before) by more than its threshold, −1 worse, 0 the same."""
    if a is None and b is None:
        return 0
    if name in ("settles", "recovers", "rebound"):
        if a is None:
            return -1
        if b is None:
            return 1
    if a is None or b is None:
        return 0
    if name in ("effort", "windup"):             # (by a tenth of the larger; windup by an item at least)
        big = max(abs(a), abs(b))
        if big == 0 or abs(a - b) <= 0.1 * big or (name == "windup" and abs(a - b) <= 1.0):
            return 0
        return 1 if a < b else -1
    if abs(a - b) <= th + 1e-12:
        return 0
    return 1 if a < b else -1


def verdict(now: dict, before: dict | None, res) -> tuple[str, str]:
    """(better | worse | mixed | the same, in words) of ``now`` against ``before`` (scores of the same epoch)."""
    if before is None:
        return "", ""
    if not (now.get("valid") or {}).get("value", True):
        return "worse", "worse: " + now["valid"]["said"]
    if not (before.get("valid") or {}).get("value", True):
        return "better", "better: it runs to the end now"
    th = thresholds(res)
    up, down = [], []
    for k in JUDGED:
        a, b = (now.get(k) or {}).get("value"), (before.get(k) or {}).get("value")
        c = _cmp(k, a, b, th.get(k) or 0.0)
        if c > 0:
            up.append(k)
        elif c < 0:
            down.append(k)
    if "swings" in down:                               # (a loop that starts swinging: said first, never cut off)
        down = ["swings"] + [k for k in down if k != "swings"]
    wa, wb = (now.get("windup") or {}).get("value"), (before.get("windup") or {}).get("value")
    wc = _cmp("windup", wa, wb, 0.0)
    wsaid = (f"{now['windup']['said']} (was {_n(wb, res.plan.unit)})" if wc else "")
    if up and not down:
        return "better", "better: " + "; ".join(now[k]["said"] for k in up[:3])
    if down and not up:
        return "worse", ("worse: " + "; ".join(now[k]["said"] for k in down[:3])
                         + (f" (though it {wsaid})" if wc > 0 else ""))
    if up and down:
        return "mixed", ("mixed: " + "; ".join(now[k]["said"] for k in up[:2]) + ", but " +
                         "; ".join(now[k]["said"] for k in down[:2]))
    a, b = (now.get("missed") or {}).get("value"), (before.get("missed") or {}).get("value")
    nums = f" (missed {a:.0%}, was {b:.0%})" if a is not None and b is not None else ""
    if wc:                     # (the same on y: what the controller asks while the valve's source is empty decides)
        return ("better" if wc > 0 else "worse"), (f"{'better' if wc > 0 else 'worse'}: the same on the test{nums}, "
                                                   f"but it {wsaid}")
    return "the same", "the same, as far as the test can tell" + nums


def key(s: dict) -> tuple:
    """The order candidates are ranked by: missed, then offset, then swings, then rebound, then effort (lower first; a
    run that is not valid last)."""
    if not (s.get("valid") or {}).get("value", True):
        return (1,)
    out = [0]
    for k in ORDER:
        v = (s.get(k) or {}).get("value")
        out.append(float("inf") if v is None else v)
    return tuple(out)


def better_than(a: dict, b: dict, res) -> bool:
    """Whether ``a`` beats ``b`` in the order, by more than a threshold on the first score that differs."""
    if not (a.get("valid") or {}).get("value", True):
        return False
    if not (b.get("valid") or {}).get("value", True):
        return True
    th = thresholds(res)
    for k in ORDER:
        c = _cmp(k, (a.get(k) or {}).get("value"), (b.get(k) or {}).get("value"), th.get(k) or 0.0)
        if c:
            return c > 0
    return False


def table(now: dict, before: dict | None) -> list[dict]:
    """A row per score: ``score``, ``now``, ``before``, ``said``, ``better`` (the S2 rows of ``simulate | scores``)."""
    rows = []
    for k in LOWER:
        x = now.get(k)
        if x is None or (k == "windup" and x.get("untested")):      # (a valve filling from outside: never empty)
            continue
        b = (before or {}).get(k) or {}
        rows.append({"score": WORDS[k], "now": x.get("value"), "said": x.get("said"), "before": b.get("said"),
                     "before_value": b.get("value")})
    return rows
