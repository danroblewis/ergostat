"""What a system costs, for capacity planning (``GET /api/costs``, the ``costs`` panel on a system's Overview): the
three resources its work consumes, over the window in buckets, each with its top consumers.

- **AI spend**: dollars per hour (a rate), from each run's reported or estimated cost (its ``agent.ran`` /
  ``agent.failed``, ``record.numbers``); the last day's total, and the cap that applies to it: the model's
  ``budget.daily`` (every charged run's), and an internal template's own daily cap (modelling's ``ai-daily``).
- **CPU**: CPU seconds per second, the cores used on average: the runs' process trees (user and system), and each
  daemon's own (``daemon/NAME/cpu``, its group's CPU so far, recorded as it runs: the rise per bucket). A run served by
  a daemon is already in its daemon's, so it is counted there, once.
- **Memory**: the largest peak resident memory of any one run, or daemon, in each bucket (MB): a level.

A system's costs are its blocks' and its subsystems' (by where each block is defined); a subsystem that is ergostat's
own bookkeeping (a template marked ``internal: true``: modelling, upkeep) is drawn as its own line beside the
system's, never hidden, since what it spends is real. Where CPU or memory cannot be read on this platform it says so,
never 0."""

from __future__ import annotations

from . import record
from .sampler import LINUX, MACOS

DAY = 86400.0
RESOURCES = ("usd", "cpu", "memory")
MOST_TOP = 5                       # consumers listed under each resource
MEASURED = LINUX or MACOS          # where a run's and a daemon's CPU and memory are read (costs/sampler.py)
UNMEASURED = "CPU and memory are not measured on this platform (only on Linux and macOS)"


def _group(spec, block_system: str | None, system: str | None) -> str | None:
    """The line a block is drawn on in ``system``'s costs: "" its own (its subsystems' included), an internal
    subsystem's name, or None when the block is not in it."""
    from ..fold import upkeep
    ch = spec.chain(block_system) if spec is not None else []          # innermost first
    if system:
        if system not in ch:
            return None
        ch = ch[:ch.index(system)]
    inner = [s for s in ch if upkeep(spec, s)]
    return inner[-1] if inner else ""                                   # the outermost internal one


def _buckets(since: float, until: float, n: int) -> tuple[float, list[float]]:
    size = (until - since) / n
    return size, [since + (i + 0.5) * size for i in range(n)]


def _at(t: float, since: float, size: float, n: int) -> int | None:
    i = int((t - since) // size)
    return i if 0 <= i < n else None


def _daemon_series(p, name: str, what: str, since: float, until: float) -> list[tuple[float, float]]:
    try:
        return p.measurements.range(f"daemon/{name}/{what}", since, until)
    except Exception:                       # a store that cannot be read: no reading, never 0
        return []


def _caps(spec, groups: set[str]) -> dict[str, dict]:
    """The daily cap on each line: the model's budget.daily on its own (every charged run reserves from it), and an
    internal template's own (modelling's ai-daily)."""
    out: dict[str, dict] = {}
    b = getattr(spec, "budget", None)
    if b is not None and isinstance(getattr(b, "daily", None), int | float):
        out[""] = {"daily": float(b.daily), "by": "budget.daily", "says": "the model's day budget for charged runs"}
    for g in groups - {""}:
        u = (getattr(spec, "uses", None) or {}).get(g) or {}
        v = (u.get("values") or {}).get("ai-daily")
        if isinstance(v, int | float) and not isinstance(v, bool):
            out[g] = {"daily": float(v), "by": f"{g}.ai-daily", "says": f"{g}'s own AI cap a day (ai-daily)"}
    return out


def costs(p, spec, system: str | None, since: float, until: float, n: int = 24, now: float | None = None,
          most: int = MOST_TOP) -> dict:
    """The system's three resources over [since, until] in ``n`` buckets, by line ("" its own, else an internal
    subsystem's name), with the top consumers of each (``most`` of them)."""
    n = max(2, min(int(n), 120))
    now = until if now is None else now
    size, times = _buckets(since, until, n)
    blocks = getattr(spec, "blocks", None) or {}
    line_of = {b: _group(spec, getattr(x, "system", None), system) for b, x in blocks.items()}
    served = {b: str(x.params.get("daemon")) for b, x in blocks.items() if (getattr(x, "params", None) or {}).get("daemon")}

    def line(block: str) -> str | None:
        return line_of.get(block, "" if not system else None)      # a block no longer in the model: the top level's

    usd: dict[str, list[float]] = {}
    cpu: dict[str, list[float]] = {}
    mem: dict[str, list[float | None]] = {}
    top = {"usd": {}, "cpu": {}, "memory": {}}
    seen_lines: set[str] = set()
    for e in record.ended(p, min(since, now - DAY), until):
        r = record.numbers(e)
        g = line(e["item"])
        if g is None:
            continue
        seen_lines.add(g)
        i = _at(r["time"], since, size, n)
        who = (e["item"], g)
        if i is not None:
            if r["cost_usd"] is not None:
                usd.setdefault(g, [0.0] * n)[i] += float(r["cost_usd"])
                top["usd"][who] = top["usd"].get(who, 0.0) + float(r["cost_usd"])
            if r["cpu"] is not None and e["item"] not in served:
                cpu.setdefault(g, [0.0] * n)[i] += float(r["cpu"])
                top["cpu"][who] = top["cpu"].get(who, 0.0) + float(r["cpu"])
            if r["memory"]:
                m = mem.setdefault(g, [None] * n)
                mb = r["memory"] / 1e6
                m[i] = max(m[i] or 0.0, mb)
                top["memory"][who] = max(top["memory"].get(who, 0.0), mb)
    # the daemons: each charged to the line of the blocks it serves (the first), its CPU the rise of its total so far
    for name in sorted(set(served.values())):
        users = sorted(b for b, x in served.items() if x == name)
        g = next((line(b) for b in users if line(b) is not None), None)
        if g is None:
            continue
        who = (f"daemon {name}", g)
        pts = _daemon_series(p, name, "cpu", since - size, until)
        for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
            rise = v1 - v0 if v1 >= v0 else v1                 # restarted: its total began again
            i = _at(t1, since, size, n)
            if i is not None and rise > 0:
                seen_lines.add(g)
                cpu.setdefault(g, [0.0] * n)[i] += rise
                top["cpu"][who] = top["cpu"].get(who, 0.0) + rise
        for t, v in _daemon_series(p, name, "memory", since, until):
            i = _at(t, since, size, n)
            if i is not None and v > 0:
                seen_lines.add(g)
                m = mem.setdefault(g, [None] * n)
                m[i] = max(m[i] or 0.0, v)
                top["memory"][who] = max(top["memory"].get(who, 0.0), v)
    # the last day's spend, each line's, against its cap
    day: dict[str, float] = {}
    for e in record.ended(p, now - DAY, now):
        r = record.numbers(e)
        g = line(e["item"])
        if g is not None and r["cost_usd"] is not None:
            day[g] = day.get(g, 0.0) + float(r["cost_usd"])
    internal = {g for g in line_of.values() if g}
    lines = sorted(seen_lines | internal | {""}, key=lambda g: (g != "", g))
    caps = _caps(spec, set(lines))

    def ranked(k: str, scale: float = 1.0) -> list[dict]:
        rows = sorted(top[k].items(), key=lambda x: -x[1])[:most]
        return [{"who": w, "line": g, "value": round(v * scale, 6)} for (w, g), v in rows if v > 0]

    def series(by: dict, scale: float, fill: float | None) -> dict[str, list]:
        return {g: [None if v is None else round(v * scale, 6) for v in by.get(g, [fill] * n)] for g in lines}
    return {
        "since": since, "until": until, "size": size, "times": times, "lines": lines, "system": system or "",
        "usd": {"per_hour": series(usd, 3600.0 / size, 0.0), "day": {g: round(day.get(g, 0.0), 6) for g in lines},
                "caps": caps, "top": ranked("usd"), "unit": "$/h"},
        "cpu": {"cores": series(cpu, 1.0 / size, 0.0) if MEASURED else {}, "top": ranked("cpu", 1.0 / max(until - since, 1.0)),
                "unit": "cores", "measured": MEASURED, **({} if MEASURED else {"why": UNMEASURED})},
        # a bucket in which nothing ran held none: 0 (measured), so the level is one stepped line
        "memory": {"peak_mb": {g: [v or 0.0 for v in xs] for g, xs in series(mem, 1.0, None).items()} if MEASURED else {},
                   "top": ranked("memory"), "unit": "MB",
                   "measured": MEASURED, **({} if MEASURED else {"why": UNMEASURED})},
        "daemons": sorted(set(served.values())),
    }
