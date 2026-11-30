"""A goal's correction at work, as its page shows it (SPEC §8, *A goal's page*): the allowed region its value must stay
in (the setpoint as a band, floored at 0 for a count), whether its error is closing, what acts on it (each block or
valve's agent with its rung and its recent runs: outcome, what each produced, cost), what measures it (its sensor and
what the stock is measured from), and the steps so far (stuck.py's, as a funnel for a maker of changes).

Read from what the snapshot and /api/loops/NAME already hold, and the last runs of each block acting for it (their
end events, a few each): never a scan of the record."""

from __future__ import annotations

import re

RUNS = 5           # the recent runs shown for each block acting on it


def band(setpoint: str, tolerance: float = 0.0, counted: bool = False) -> dict | None:
    """The allowed region of a setpoint: ``{"lo", "hi"}`` (None: unbounded that way); a count's floor is 0."""
    got = re.match(r"\s*(<=|>=|==|[<>=≤≥])\s*(-?[\d.]+(?:e[-+]?\d+)?)", setpoint or "")
    if not got:
        return None
    op, v = got.group(1), float(got.group(2))
    if op in ("<=", "<", "≤"):
        lo, hi = (0.0 if counted else None), v
    elif op in (">=", ">", "≥"):
        lo, hi = v, None
    else:
        half = (tolerance or 0.0) / 2
        lo, hi = v - half, v + half
    return {"lo": lo, "hi": hi, "op": op, "value": v, "floor": 0.0 if counted else None}


def outside(value: float | None, b: dict | None) -> float | None:
    """How far a value is outside the allowed region (0 inside it)."""
    if value is None or b is None:
        return None
    if b["lo"] is not None and value < b["lo"]:
        return b["lo"] - value
    if b["hi"] is not None and value > b["hi"]:
        return value - b["hi"]
    return 0.0


def trend(points: list, b: dict | None) -> dict | None:
    """Whether the distance outside the allowed region is closing over the window's last part: ``closing``,
    ``widening`` or ``flat``, with how fast (per hour), from a least-squares line over its last quarter (at least
    four points)."""
    pts = [(t, d) for t, v in points or () if (d := outside(v, b)) is not None]
    if len(pts) < 4:
        return None
    pts = pts[-max(4, len(pts) // 4):]
    n = len(pts)
    mt, md = sum(t for t, _ in pts) / n, sum(d for _, d in pts) / n
    var = sum((t - mt) ** 2 for t, _ in pts)
    if var <= 0:
        return None
    slope = sum((t - mt) * (d - md) for t, d in pts) / var * 3600.0     # per hour
    last = pts[-1][1]
    scale = max(abs(md), abs(last), 1e-9)
    word = "met" if last == 0 and md == 0 else "flat" if abs(slope) * ((pts[-1][0] - pts[0][0]) / 3600.0) < 0.05 * scale \
        else "closing" if slope < 0 else "widening"
    return {"word": word, "per_hour": slope, "outside": last, "over": pts[-1][0] - pts[0][0]}   # over: the part read


def acting(p, snap: dict, name: str, until: float) -> list[dict]:
    """What acts for the goal (stuck.actors: its blocks, else its valves' agents), each with its rung and its last
    ``RUNS`` runs: outcome, when, how long, what it produced, cost."""
    from . import stuck
    from .spec import runitems
    m = p.model
    spec = getattr(m, "spec", None)
    lp = snap["loops"].get(name) or {}
    out = []
    for a in stuck.actors(spec, m, name, lp):
        ag = m.agents.get(a)
        evs = p.events.query(n=RUNS, item=a, type="agent.ran,agent.failed", until=until)
        runs = []
        for e in reversed(evs):                              # newest first
            r = runitems.derive(e)
            if r is None:
                continue
            d = r["data"]
            runs.append({"run": r["item"], "outcome": d.get("outcome"), "at": d.get("ended"), "seconds": d.get("seconds"),
                         "produced": d.get("moved") or "", "cost_usd": d.get("cost_usd"), "error": d.get("error")})
        st = (snap.get("agents") or {}).get(a) or {}
        valves = [v.name for v in m.valves.values() if v.agent == a and v.name in (lp.get("valves") or [])]
        out.append({"name": a, "kind": getattr(ag, "kind", None), "rung": getattr(ag, "rung", None),
                    "schedule": getattr(ag, "schedule", "") or "", "valves": valves,
                    "running_since": st.get("running_since"), "failing": bool(st.get("failing")),
                    **({"running_stopped": st["running_stopped"]} if st.get("running_stopped") else {}),
                    **({"stand_in": True} if st.get("stand_in") else {}),   # its free stand-in runs it: no AI is called
                    "runs_in_window": st.get("runs") or 0, "runs": runs,
                    "cost_usd": round(sum(x["cost_usd"] or 0 for x in runs), 4) if any(x["cost_usd"] for x in runs) else None})
    return out


FUNNEL = ("judge", "reviewer", "you", "written")     # a change's way forward: with the judge, the reviewer, you, written


def funnel(stuck_: dict | None) -> list[dict] | None:
    """A maker of changes' steps as a funnel: drafted (every change it made), then how many reached each step forward,
    and those that stopped on the way (sent back, rejected, failed...), from stuck.py's counts."""
    ch = next((s for s in (stuck_ or {}).get("steps") or [] if s.get("step") == "changes"), None)
    if ch is None:
        return None
    counts = {c["what"]: c for c in ch.get("counts") or []}
    made = sum(c["n"] for c in counts.values())
    rows = [{"step": "drafted", "says": "drafted", "n": made}]
    past = {"judge": ("judge", "reviewer", "you", "written"), "reviewer": ("reviewer", "you", "written"),
            "you": ("you", "written"), "written": ("written",)}
    words = {"judge": "judged", "reviewer": "passed the judge", "you": "waiting for you or after", "written": "written"}
    for k in FUNNEL:
        rows.append({"step": k, "says": words[k], "n": sum(counts[x]["n"] for x in past[k] if x in counts),
                     "link": (counts.get(k) or {}).get("link")})
    stopped = [{"step": k, "says": c["says"], "n": c["n"], "link": c.get("link"), "latest": c.get("latest")}
               for k, c in counts.items() if k not in FUNNEL]
    return rows + [{"step": "stopped", "says": "stopped on the way", "n": sum(x["n"] for x in stopped), "parts": stopped}]


def of(p, snap: dict, name: str, lp: dict, points: list) -> dict:
    """What /api/loops/NAME adds for the goal's page: band, trend, acting, measured, funnel."""
    from .sensing import measured_from
    from .state import never_negative
    spec = getattr(p.model, "spec", None)
    counted = never_negative(spec, lp["stock"])
    b = band(lp.get("setpoint") or "", lp.get("tolerance") or 0.0, counted)
    sensors = []
    for s in lp.get("sensors") or []:
        x = p.model.sensors.get(s)
        sensors.append({"name": s, "agent": getattr(x, "agent", None)})
    return {"allowed": b, "counted": counted, "trend": trend(points, b),
            "acting": acting(p, snap, name, snap["at"]),
            "measured_from": measured_from(spec, lp["stock"]) if spec is not None else None,
            "funnel": funnel(lp.get("stuck")), "measured_by": sensors}
