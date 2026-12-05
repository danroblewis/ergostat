"""What AI work costs, by line of work: measured, a rise noticed, and (with ``budget.feedback``) a cap learned from it
(docs/proposals/cost-feedback.md; SPEC §9.9, *The cost of AI work by line*).

- **A line of work** (``line``): one block's work with one key. A resident whose sessions are keyed by a field
  (``sessions: {by: topic}``) has a line per value of it; every other block is one line, the block alone (``""``).
- **Measured** (``record``): each resident turn and each non-resident AI run writes one sample per measure to
  VictoriaMetrics, ``ergostat_spend{block, line, model, measure, stopped}``: ``usd`` (its cost), its tokens
  (``input``, ``output``, ``cache_read``, ``cache_write``, ``cache_write_1h``), ``items`` (how many it was given) and
  ``session`` (its session as a number, a hash of its id: labels stay bounded by the model, never an id).
- **Noticed** (``check``, once a day): a line's **reference** is fixed when it first holds ``LEAST`` costs over 28 days
  (``ergostat.spend.learned``), and moves only by the owner's rebase. Each day the **recent window** (7 days, widened
  by 7 to at most 28 until it holds ``LEAST`` costs and ``POINTS`` session-days) is compared: its median at least
  ``RISE`` × the reference, and a one-sided sign test of its session-days' medians against it at p < ``ALPHA``. Held on
  each of the last ``HOLD`` days (worked out from the measurements, never remembered): **rising**
  (``ergostat.spend.rose``); its median back under ``BACK`` ×: **steady** (``ergostat.spend.steady``). Every cost is
  priced at today's prices from its tokens, so a price change never reads as a rise.
- **The learned cap** (``feedback: on``): ``min(max-cost, max(floor, k × p95))`` over the last 28 days' costs not
  stopped at a cap, rising at most ×``CAP_RISE`` in 7 days (``ergostat.spend.cap``). A resident turn is capped at it
  (and at its share of the run's reserve: the backstop); a non-resident run reserves it.
- **Stops**: ``STOPS_AT`` or more turns stopped in 7 days is *stopping* (amber); more than 1 in ``BINDING`` of its
  turns, *binding* (``ergostat.spend.stops``): facts, never questions.

The object is the built-in projection ``ergostat.spend``, an item per line (``ergostat.spend/BLOCK[/LINE]``)."""

from __future__ import annotations

import hashlib
import math
import re
import statistics
import time
from pathlib import Path

from . import meter, prices

SPEND = "ergostat.spend"
LEARNED, ROSE, STEADY, REBASED, CAP, STOPS = (f"{SPEND}.{x}" for x in ("learned", "rose", "steady", "rebased", "cap",
                                                                         "stops"))
STATES = ["learning", "steady", "rising"]
METRIC = "ergostat_spend"
TOKENS = meter.FIELDS
DAY = 86400.0
REF_DAYS = 28            # the reference's window, and the learned cap's
LEAST = 30               # costs a window needs
POINTS = 10              # session-days the recent window needs
RISE, BACK = 1.5, 1.2    # the median against the reference: rising at, steady again under
ALPHA = 0.001            # the sign test's level
HOLD = 14                # days the test must hold, each day
WIDEST = 28              # days the recent window may widen to
STOPS_AT, BINDING = 3, 20
K, FLOOR, CAP_RISE = 3.0, 0.25, 1.5
CHECK_EVERY = 20 * 3600.0


def kind():
    from ..spec.ir import ItemKind
    return ItemKind(SPEND, f"{SPEND}/*", list(STATES),
                    {LEARNED: "steady", ROSE: "rising", STEADY: "steady", REBASED: "learning"},
                    ["block", "line", "words", "ratio", "reference", "recent", "cap", "stops", "stopping"], {}, None,
                    "one line of AI work (a block, or one key of a resident's): its cost a turn against its reference, "
                    "whether it is rising, its learned cap and its stops (built in, with budget:)", sealed=True)


# ---- lines and the object

def line_of(b, key: str | None) -> str:
    """The line a resident's session's turn is of: its key, when its sessions are keyed by a field; else the block."""
    r = getattr(b, "resident", None)
    return str(key or "") if r is not None and r.by not in ("one", "item") else ""


def item_id(block: str, line: str = "") -> str:
    slug = re.sub(r"[^a-z0-9._-]+", "-", str(line).lower()).strip("-")[:60] if line else ""
    return f"{SPEND}/{block}" + (f"/{slug}" if slug else "")


def name_of(block: str, line: str = "") -> str:
    return f"{line} ({block})" if line else block


def on(spec) -> bool:
    return getattr(spec, "budget", None) is not None


def feedback(spec) -> dict | None:
    """The learned cap's settings (``budget.feedback``), or None when it is off."""
    b = getattr(spec, "budget", None)
    return getattr(b, "feedback", None) if b is not None else None


def items(p, spec, block: str | None = None) -> list:
    """The lines' items (of one block, or every one)."""
    from ..spec import items as its
    if not on(spec) or SPEND not in spec.items:
        return []
    try:
        _, _, got = its.in_states(p.events, spec, SPEND, None, where={"block": block} if block else None, items=True)
    except Exception:
        return []
    return [i for i in got if block is None or i.fields.get("block") == block]


def learned_cap(p, spec, block: str, line: str = "") -> float | None:
    """The line's learned cap, when ``feedback:`` is on and it has one; else None."""
    if feedback(spec) is None:
        return None
    from ..spec import items as its
    try:
        it = its.one(p.events, spec, item_id(block, line), SPEND)
    except Exception:
        return None
    c = (it.fields.get("cap") if it is not None else None)
    return float(c) if isinstance(c, (int, float)) and not isinstance(c, bool) and c > 0 else None


def turn_cap(p, spec, block: str, line: str, share: float | None) -> float | None:
    """A turn's cap: its share of the run's reserve (the backstop), and the line's learned cap when it has one."""
    caps = [x for x in (share, learned_cap(p, spec, block, line)) if x is not None]
    return min(caps) if caps else None


# ---- measured

def session_number(session: str | None) -> float:
    return float(int(hashlib.sha1(str(session or "").encode()).hexdigest()[:12], 16) % 1_000_000_007)


def record(p, block: str, line: str, model: str | None, usd: float | None, tokens: dict | None, items: int = 0,
           session: str | None = None, stopped: str | None = None, at: float | None = None) -> None:
    """One turn's (or run's) samples. A store away loses them (said by the caller), never the turn."""
    at = time.time() if at is None else at
    base = {"__name__": METRIC, "block": block, "line": line or "", "model": model or "",
            **({"stopped": stopped} if stopped else {})}
    rows = [({**base, "measure": "usd"}, at, float(usd))] if isinstance(usd, (int, float)) and math.isfinite(usd) else []
    rows += [({**base, "measure": k}, at, float((tokens or {}).get(k) or 0)) for k in TOKENS]
    rows += [({**base, "measure": "items"}, at, float(items or 0)),
             ({**base, "measure": "session"}, at, session_number(session))]
    put = getattr(p.measurements, "put", None)
    if put is not None:
        put(rows)


def record_run(p, spec, b, data: dict, at: float) -> None:
    """A non-resident AI run's end (its ``ai`` record) as one cost of its block's line; a resident's runs are its
    turns', recorded by its wrapper."""
    ai = data.get("ai") if isinstance(data.get("ai"), dict) else None
    if not on(spec) or ai is None or getattr(b, "resident", None) is not None:
        return
    toks = ai.get("tokens") or {}
    stopped = "cap" if str(data.get("note") or "").startswith("stopped at its spend cap") else None
    record(p, b.name, "", ai.get("model"), ai.get("cost_usd"), {k: toks.get(k) for k in TOKENS},
           1 if data.get("item") else 0, None, stopped, at)


def read(p, since: float, until: float, block: str | None = None) -> dict[tuple, list[dict]]:
    """The costs of ``[since, until]``, by (block, line): each ``{t, usd, tokens, model, items, session, stopped}``,
    oldest first."""
    rows = p.measurements.labelled_rows(METRIC, since, until, **({"block": block} if block else {}))
    by: dict[tuple, dict] = {}
    for m, pts in rows:
        key = (m.get("block") or "", m.get("line") or "", m.get("model") or "", m.get("stopped") or "")
        for t, v in pts:
            by.setdefault((*key, round(t, 3)), {})[m.get("measure") or ""] = v
    out: dict[tuple, list[dict]] = {}
    for (blk, line, model, stopped, t), x in by.items():
        toks = {k: x.get(k) or 0.0 for k in TOKENS}
        out.setdefault((blk, line), []).append({"t": t, "usd": x.get("usd"), "tokens": toks, "model": model,
                                                "items": x.get("items") or 0.0, "session": x.get("session"),
                                                "stopped": stopped or None})
    for v in out.values():
        v.sort(key=lambda c: c["t"])
    return out


def today(c: dict) -> float | None:
    """A cost at today's prices: its tokens priced by its model now, else what it cost."""
    if any(c["tokens"].values()) and c["model"]:
        got = prices.estimate(c["model"], c["tokens"])
        if got is not None:
            return got
    return c["usd"] if isinstance(c["usd"], (int, float)) else None


# ---- the rule

def sign_p(n: int, above: int) -> float:
    """P(at least ``above`` of ``n`` above, each a coin's toss): the one-sided sign test."""
    if above <= 0:
        return 1.0
    return min(1.0, sum(math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) - n * math.log(2))
                        for i in range(above, n + 1)))


def window(costs: list[dict], end: float) -> tuple[list[dict], int]:
    """The recent window ending at ``end``: 7 days, widened by 7 until it holds LEAST costs and POINTS session-days."""
    days = 7
    while True:
        got = [c for c in costs if end - days * DAY < c["t"] <= end and c.get("price") is not None]
        if (len(got) >= LEAST and len(groups(got)) >= POINTS) or days >= WIDEST:
            return got, days
        days += 7


def groups(costs: list[dict]) -> dict[tuple, list[float]]:
    """Its session-days: each session's costs of one day (a cost with no session: one of its own)."""
    out: dict[tuple, list[float]] = {}
    for i, c in enumerate(costs):
        s = c.get("session")
        out.setdefault((s if s is not None else f"#{i}", int(c["t"] // DAY)), []).append(c["price"])
    return out


def test(costs: list[dict], ref: float, end: float) -> dict | None:
    """The day's test at ``end``: None when the window is too thin, else its numbers and ``holds``."""
    got, days = window(costs, end)
    g = groups(got)
    if len(got) < LEAST or len(g) < POINTS or ref <= 0:
        return None
    med = statistics.median(c["price"] for c in got)
    pts = [statistics.median(v) for v in g.values()]
    above = sum(1 for x in pts if x > ref)
    p = sign_p(len(pts), above)
    return {"median": med, "ratio": med / ref, "above": above, "points": len(pts), "p": p, "days": days,
            "n": len(got), "holds": med >= RISE * ref and p < ALPHA}


def rising(costs: list[dict], ref: float, now: float) -> tuple[bool, dict | None]:
    """Whether the test held on each of the last HOLD days, and today's test."""
    last = None
    for i in range(HOLD - 1, -1, -1):
        t = test(costs, ref, now - i * DAY)
        if t is None or not t["holds"]:
            return False, test(costs, ref, now)
        last = t
    return True, last


def factors(ref_costs: list[dict], recent: list[dict]) -> list[tuple[str, float, float, str]]:
    """What changed between the reference and the recent window, the largest change first: (what, now, then, unit)."""
    def med(cs, f):
        xs = [f(c) for c in cs]
        xs = [x for x in xs if x is not None]
        return statistics.median(xs) if xs else None

    def ctx(c):
        t = c["tokens"]
        return t["input"] + t["cache_read"] + t["cache_write"] or None

    def rewrite(c):
        t = c["tokens"]
        whole = t["input"] + t["cache_read"] + t["cache_write"]
        return t["cache_write"] / whole if whole else None

    out = []
    for what, f, unit in (("context a turn", ctx, "tokens"), ("output a turn", lambda c: c["tokens"]["output"] or None,
                                                              "tokens"),
                          ("cache rewrites", rewrite, "share"), ("items a turn", lambda c: c["items"] or None, "items")):
        a, b = med(recent, f), med(ref_costs, f)
        if a is not None and b and abs(math.log(max(a, 1e-9) / b)) >= math.log(1.1):   # (a tenth or more apart)
            out.append((what, a, b, unit))
    return sorted(out, key=lambda x: -abs(math.log(max(x[1], 1e-9) / max(x[2], 1e-9))))


def _n(x: float, unit: str) -> str:
    if unit == "share":
        return f"{x * 100:.0f}%"
    if unit == "tokens":
        return f"{x / 1000:.0f}k tokens" if x >= 1000 else f"{x:.0f} tokens"
    return f"{x:.1f}"


def usd(x: float | None) -> str:
    return "?" if x is None else f"${x:.2f}" if x >= 0.1 else f"${x:.3f}"


def day(t: float) -> str:
    return time.strftime("%m-%d", time.localtime(t))


def words_rising(name: str, t: dict, ref: float, since: float, until: float, fs) -> str:
    f = "; ".join(f"{w} {_n(a, u)}, {_n(b, u)} when learned" for w, a, b, u in fs[:2])
    return (f"{name}: {usd(t['median'])} a turn over the last {t['days']} days at today's prices, {usd(ref)} when "
            f"learned ({day(since)} to {day(until)}); {t['above']} of {t['points']} session-days above it, for {HOLD} "
            f"days" + (f". {f[0].upper() + f[1:]}." if f else "."))


# ---- the daily check

def _due(p, now: float, force: bool) -> bool:
    f = Path(p.dir) / "spend" / "checked"
    if not force:
        try:
            if now - float(f.read_text()) < CHECK_EVERY:
                return False
        except (OSError, ValueError):
            pass
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"{now:.3f}")
    return True


def check(p, spec, now: float | None = None, force: bool = False) -> list[dict]:
    """Every line checked (once in ``CHECK_EVERY`` unless ``force``): its reference fixed, a rise or its end said, its
    learned cap set, its stops said, each by an event only when it changed. Returns each line's state as worked out."""
    now = time.time() if now is None else now
    if not on(spec) or SPEND not in spec.items or not _due(p, now, force):
        return []
    known = {(i.fields.get("block"), i.fields.get("line") or ""): i for i in items(p, spec)}
    oldest = min([float(i.fields["since"]) for i in known.values() if isinstance(i.fields.get("since"), (int, float))]
                 + [now - (REF_DAYS + HOLD + WIDEST) * DAY])
    got = read(p, max(oldest, now - 180 * DAY), now)
    out = []
    for key in sorted(set(got) | {k for k in known if k[0] in spec.blocks}):
        block, line = key
        if block not in spec.blocks:
            continue
        out.append(check_line(p, spec, block, line, got.get(key) or [], known.get(key), now))
    return out


def _add(p, type: str, block: str, line: str, data: dict, now: float) -> None:
    p.events.add(type, item=item_id(block, line), source="ergostat", at=now,
                 data={"block": block, "line": line, **data})


def check_line(p, spec, block: str, line: str, costs: list[dict], it, now: float) -> dict:
    f = dict(it.fields) if it is not None else {}
    state = it.state if it is not None else None
    name = name_of(block, line)
    for c in costs:
        c["price"] = today(c)
    ok = [c for c in costs if c["price"] is not None]
    ref = f.get("reference") if isinstance(f.get("reference"), (int, float)) and state != "learning" else None
    if ref is None:                                   # learning: fixed once the last 28 days hold LEAST costs
        base = [c for c in ok if c["t"] > now - REF_DAYS * DAY]
        if len(base) >= LEAST:
            ref = statistics.median(c["price"] for c in base)
            since, until = base[0]["t"], base[-1]["t"]
            p95 = _q(sorted(c["price"] for c in base), 0.95)
            _add(p, LEARNED, block, line, {"reference": round(ref, 6), "p95": round(p95, 6), "n": len(base),
                                           "since": since, "until": until, "ratio": 1.0, "recent": round(ref, 6),
                                           "words": f"{name}: {usd(ref)} a turn, learned from {len(base)} costs "
                                                    f"({day(since)} to {day(until)})"}, now)
            state, f = "steady", {**f, "reference": ref, "since": since, "until": until}
        else:
            return {"block": block, "line": line, "state": "learning", "n": len(base)}
    else:                                              # the reference at today's prices, while its window is kept
        kept = [c for c in ok if f.get("since") is not None and f["since"] <= c["t"] <= f["until"]]
        if len(kept) >= LEAST:
            ref = statistics.median(c["price"] for c in kept)
    out = {"block": block, "line": line, "state": state, "reference": ref}
    up, t = rising(ok, ref, now)
    if t is not None:
        out.update(ratio=t["ratio"], recent=t["median"])
    if state != "rising" and up:
        ref_costs = [c for c in ok if f.get("since") is not None and f["since"] <= c["t"] <= f["until"]]
        recent, _ = window(ok, now)
        fs = factors(ref_costs, recent)
        _add(p, ROSE, block, line, {"ratio": round(t["ratio"], 3), "recent": round(t["median"], 6),
                                    "reference": round(ref, 6), "window": t["days"], "above": t["above"],
                                    "points": t["points"], "p": t["p"],
                                    "factors": [{"what": w, "now": a, "then": b, "unit": u} for w, a, b, u in fs],
                                    "words": words_rising(name, t, ref, f["since"], f["until"], fs)}, now)
        out["state"] = "rising"
    elif state == "rising" and t is not None and t["median"] < BACK * ref:
        _add(p, STEADY, block, line, {"ratio": round(t["ratio"], 3), "recent": round(t["median"], 6),
                                      "words": f"{name}: {usd(t['median'])} a turn over the last {t['days']} days, "
                                               f"back within {BACK:g} × its reference ({usd(ref)})"}, now)
        out["state"] = "steady"
    stops(p, block, line, costs, f, now, name)
    fb = feedback(spec)
    if fb is not None:
        out["cap"] = learn_cap(p, spec, block, line, costs, f, now, fb, name)
    return out


def _q(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    i = q * (len(xs) - 1)
    lo, hi = math.floor(i), math.ceil(i)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def stops(p, block: str, line: str, costs: list[dict], f: dict, now: float, name: str) -> None:
    week = [c for c in costs if c["t"] > now - 7 * DAY]
    n = sum(1 for c in week if c["stopped"])
    stopping = n >= STOPS_AT
    binding = stopping and n * BINDING > len(week)
    if bool(f.get("stopping")) == stopping and bool(f.get("binding")) == binding:
        return
    words = (f"{name}: {n} of its {len(week)} turns stopped at its cap in 7 days" + (" (binding: more than 1 in "
                                                                                    f"{BINDING})" if binding else "")
             if stopping else f"{name}: {n} stopped at its cap in 7 days")
    _add(p, STOPS, block, line, {"stops": n, "of": len(week), "stopping": stopping, "binding": binding,
                                 "stops_words": words}, now)


def next_cap(costs: list[dict], was: float | None, fb: dict, backstop: float, now: float) -> tuple[float | None, dict]:
    """The learned cap from the last 28 days' costs not stopped, or None while fewer than ``least``: at least the
    floor, never above the backstop, rising at most ×CAP_RISE from ``was``."""
    base = sorted(c["price"] for c in costs if c["t"] > now - REF_DAYS * DAY and not c["stopped"]
                  and c.get("price") is not None)
    if len(base) < fb.get("least", LEAST):
        return None, {"n": len(base)}
    p95 = _q(base, 0.95)
    want = min(backstop, max(fb.get("floor", FLOOR), fb.get("k", K) * p95))
    limited = was is not None and want > was * CAP_RISE
    return round(min(want, was * CAP_RISE) if limited else want, 6), {"p95": round(p95, 6), "n": len(base),
                                                                       "limited": limited}


def learn_cap(p, spec, block: str, line: str, costs: list[dict], f: dict, now: float, fb: dict, name: str):
    was = f.get("cap") if isinstance(f.get("cap"), (int, float)) else None
    if was is not None and isinstance(f.get("cap_at"), (int, float)) and now - f["cap_at"] < 7 * DAY:
        return was                                    # (once a week at most: its rise is bounded per week)
    backstop = float(spec.budget.max_cost)
    cap, how = next_cap(costs, was, fb, backstop, now)
    if cap is None or (was is not None and abs(cap - was) <= 0.01 * was):
        return was
    k, floor = fb.get("k", K), fb.get("floor", FLOOR)
    why = (f"{k:g} × p95 {usd(how['p95'])} of {how['n']} turns" if cap > floor and cap < backstop else
           f"the floor, {usd(floor)}" if cap <= floor else f"the backstop, max-cost {usd(backstop)}")
    _add(p, CAP, block, line, {"cap": cap, "was": was, "cap_at": now, "k": k, "floor": floor, "backstop": backstop,
                               **how, "cap_words": f"{name}: capped at {usd(cap)} a turn ({why}"
                                                  + (f"; rising at most ×{CAP_RISE:g} a week" if how.get("limited")
                                                     else "") + ")"}, now)
    return cap


_LOOKED: dict[str, float] = {}         # state dir → when (monotonic) it was last looked at
_RUNNING: set[str] = set()


def later(p, spec, every: float = 60.0) -> None:
    """The dispatcher's clock (once a minute): when the day's check is due, it runs on a thread of its own, one at a
    time, its failure said and never raised."""
    import sys
    import threading
    key, mono = str(p.dir), time.monotonic()
    if key in _RUNNING or mono - _LOOKED.get(key, -every - 1) < every:
        return
    _LOOKED[key] = mono
    try:
        if time.time() - float((Path(p.dir) / "spend" / "checked").read_text()) < CHECK_EVERY:
            return
    except (OSError, ValueError):
        pass
    _RUNNING.add(key)

    def go():
        try:
            check(p, spec)
        except Exception as e:
            sys.stderr.write(f"ergostat: the spend check: {type(e).__name__}: {e}\n")
        finally:
            _RUNNING.discard(key)
    threading.Thread(target=go, name="ergostat-spend-check", daemon=True).start()


# ---- for the page and the CLI

def noticed(it) -> bool:
    """A line the owner should see in amber: rising, or stopping."""
    return it is not None and (it.state == "rising" or bool(it.fields.get("stopping")))


def words_of(it) -> str:
    f = it.fields
    w = f.get("words") or name_of(f.get("block") or "", f.get("line") or "")
    more = [x for x in (f.get("stops_words") if f.get("stopping") else None, f.get("cap_words")) if x]
    return "; ".join([str(w).rstrip("."), *(m.split(": ", 1)[-1] for m in more)])


def block_words(p, spec, block: str) -> tuple[list[str], bool, str | None]:
    """A block's lines in words (rising and stopping first), whether any needs the owner's eye, and the short
    exception (``costs more: 2.2× a turn``)."""
    got = sorted(items(p, spec, block), key=lambda i: (not noticed(i), i.id))
    warn = [i for i in got if noticed(i)]
    short = None
    if warn:
        i = warn[0]
        r = i.fields.get("ratio")
        line = i.fields.get("line") or ""
        short = (f"costs more: {r:.1f}× a turn" if i.state == "rising" and isinstance(r, (int, float))
                 else f"stopped at its cap {i.fields.get('stops')} times in 7 days") + (f" ({line})" if line else "")
    return [words_of(i) for i in got], bool(warn), short


def rebase(p, spec, block: str, line: str = "", by: str = "owner") -> None:
    """The owner's rebase: back to learning, its reference fixed again from the next 28 days' costs."""
    _add(p, REBASED, block, line, {"by": by, "reference": None, "ratio": None, "recent": None,
                                   "words": f"{name_of(block, line)}: rebased by the {by}; learning again"},
         time.time())
    f = Path(p.dir) / "spend" / "checked"
    f.unlink(missing_ok=True)


def json_of(it) -> dict:
    return {"line": it.id, "block": it.fields.get("block"), "key": it.fields.get("line") or "", "state": it.state,
            **{k: it.fields.get(k) for k in ("reference", "recent", "ratio", "cap", "stops", "stopping", "binding")},
            "words": words_of(it)}


__all__ = ["SPEND", "check", "record", "record_run", "turn_cap", "learned_cap", "line_of", "block_words", "json_of"]
