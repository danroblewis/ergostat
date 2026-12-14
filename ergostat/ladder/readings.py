"""A role's readings on the ladder (docs/bible/proposals/ladder-moves.md §6): agreement over the last N sampled,
what was skipped, approvals and corrections, the actions held, cost, and its moves; folded from the role's own
``ladder.*`` events (its object's, by item: read once, then only from the last seq; from the item index's marks when
the record has one: never a scan of the record).
And its outcomes: the share of a span its goals were met, against the span before."""

from __future__ import annotations

import threading
import time
from collections import deque

from ..spec import materializations
from . import core

N = 50                       # agreement is said over the last N sampled
_CACHE: dict = {}
_LOCK = threading.Lock()


def blank() -> dict:
    return {"seq": 0, "phase": None, "since": None, "window": deque(maxlen=N), "compared": 0, "agreed": 0,
            "compared_all": 0, "skipped": {}, "decided": 0, "approved": {}, "corrected": 0, "held": {},
            "cost": {"candidate": [0.0, 0], "incumbent": [0.0, 0]}, "moves": [], "dismissed_at": None,
            "dismissed_to": None, "dismissed_time": None, "alone": None, "last": None, "first": None, "fields": {}, "made": {},
            "draft": None, "tried": None, "draft_dismissed": None}


def step(s: dict, e: dict) -> None:
    """One event folded into the role's state."""
    d, what, t = e.get("data") or {}, e["type"].rsplit(".", 1)[1], e["time"]
    s["seq"] = max(s["seq"], int(e.get("seq") or 0))
    s["last"], s["first"] = t, s["first"] if s["first"] is not None else t
    if what == "drafted":                                     # a candidate drafted for it, waiting for an answer
        s["draft"] = {**d, "time": t, "seq": e.get("seq")}
        return
    if what == "tried":                                       # a draft that did not agree well enough
        s["tried"] = {**d, "time": t}
        return
    if what == "dismissed" and (d.get("to") or {}).get("draft"):
        s["draft"], s["draft_dismissed"] = None, t
        return
    if what in ("moved", "returned"):
        s["draft"] = None
        s["moves"].append({"time": t, "kind": what, "from": d.get("from"), "to": d.get("to"), "why": d.get("why"),
                           "by": e.get("source")})
        s["phase"], s["since"] = (d.get("to") or {}).get("phase"), t
        s["alone"] = ({"since": t, "from": d.get("from"), "was": d.get("was")} if s["phase"] == "alone" else None)
        s["window"].clear()
        s.update(compared=0, agreed=0, skipped={}, decided=0, approved={}, corrected=0, held={},
                 cost={"candidate": [0.0, 0], "incumbent": [0.0, 0]}, fields={}, made={})
        return
    if what == "dismissed":
        s["dismissed_at"], s["dismissed_to"], s["dismissed_time"] = s["compared_all"], d.get("to"), t
        return
    ph = d.get("phase")
    if ph and ph != s["phase"] and what in ("decided", "skipped"):   # the phase changed by hand: counted afresh
        s["phase"], s["since"] = ph, t
        s["window"].clear()
        s.update(compared=0, agreed=0, skipped={}, decided=0, approved={}, corrected=0, fields={}, made={})
    if what == "decided":
        s["decided"] += 1
        if d.get("cost") is not None:
            c = s["cost"]["candidate"]
            c[0], c[1] = c[0] + float(d["cost"]), c[1] + 1
        if d.get("held"):
            s["held"][str(d.get("about"))] = {"about": d.get("about"), "decision": d.get("decision"),
                                              "time": t, "seq": e.get("seq"), "run": d.get("run")}
    elif what == "skipped":
        why = str(d.get("why") or "").split(":", 1)[0]
        s["skipped"][why] = s["skipped"].get(why, 0) + 1
    elif what == "compared":
        ok = bool(d.get("agree"))
        s["window"].append(ok)
        s["compared"] += 1
        s["compared_all"] += 1
        s["agreed"] += ok
        inc = d.get("incumbent") or {}
        if inc.get("cost") is not None:
            c = s["cost"]["incumbent"]
            c[0], c[1] = c[0] + float(inc["cost"]), c[1] + 1
        made(s, d.get("effects") or {})
        h = s["held"].get(str(d.get("about")))
        if h is not None and not ok:
            h["incumbent"] = inc.get("decision")
    elif what in ("approved", "corrected"):
        if what == "approved":
            by = "sample" if e.get("source") == "sample" else "checked"
            s["approved"][by] = s["approved"].get(by, 0) + 1
        else:
            s["corrected"] += 1
        s["held"].pop(str(d.get("about")), None)


def made(s: dict, eff: dict) -> None:
    """What the runs made, agreement kept per field (``MATERIALIZATION.FIELD``: how often the candidate's fold of it
    matched) and per part (items, drafts, actions), over the phase (effects.py)."""
    for f, kn in (eff.get("fields") or {}).items():
        c = s["fields"].setdefault(f, [0, 0])
        c[0], c[1] = c[0] + int(kn[0]), c[1] + int(kn[1])
    for part in ("items", "drafts"):
        if part in eff:
            c = s["made"].setdefault(part, [0, 0])
            c[0], c[1] = c[0] + int(eff[part][0]), c[1] + int(eff[part][1])
    if "actions" in eff:
        c = s["made"].setdefault("actions", [0, 0])
        c[0], c[1] = c[0] + bool(eff["actions"]), c[1] + 1


def by_field(s: dict) -> dict:
    """Agreement per field, and said: "ticket.key always agreed (50); ticket.title 41 of 50"."""
    fields = {f: {"agreed": k, "n": n} for f, (k, n) in sorted(s["fields"].items())}
    words = [f"{f} always agreed ({x['n']})" if x["agreed"] == x["n"] else f"{f} {x['agreed']} of {x['n']}"
             for f, x in fields.items()]
    return {"fields": fields, "said": "; ".join(words)}


def fold(p, role: str) -> dict:
    """The role's state now: its events read once, then only those after the last seq read (a role with none read
    again only from there: a block never moved costs one look at the newest events)."""
    key = (str(p.dir), role)
    with _LOCK:
        top = p.events.last_seq() or 0
        s = _CACHE.get(key)
        if s is None or s["seq"] > top:                                 # (a record replaced under us: again)
            s = _CACHE[key] = blank()
        for e in materializations.query(p, "ladder.*", n=None, item=core.item_of(role), after_seq=s["seq"] or None):
            step(s, e)
        s["seq"] = max(s["seq"], top)
        return s


def forget() -> None:
    with _LOCK:
        _CACHE.clear()


def agreement(s: dict, last: int | None = None) -> dict:
    """Agreed of compared over the last ``last`` (N) sampled, said with N."""
    w = list(s["window"])[-(last or N):]
    k, n = sum(w), len(w)
    skipped = sum(s["skipped"].values())
    return {"agreed": k, "n": n, "share": (k / n) if n else None,
            "said": (f"matched {k} of the {n} sampled" + (f" ({skipped} skipped)" if skipped else "")) if n
            else "nothing compared yet"}


def goals_of(spec, role: str) -> list[str]:
    """The goals a role answers to: those it reads, else those on the stocks its flows move."""
    b = spec.blocks.get(role)
    if b is None:
        return []
    got = [r.name for r in b.reads() if r.kind == "goal"]
    if got:
        return sorted(set(got))
    flows = {r.name for r in b.targets() if r.kind == "flow"}
    stocks = {x for f in flows if f in spec.flows for x in (spec.flows[f].source, spec.flows[f].target) if x}
    return sorted(g for g, x in spec.goals.items() if (x.of.kind == "stock" and x.of.name in stocks)
                  or (x.of.kind == "flow" and x.of.name in flows))


def met_share(p, goal: str, since: float, until: float) -> float | None:
    """The share of [since, until) the goal was met, from its crossings (``loop.off``, ``loop.holding``) and its state
    at ``since``; None when nothing says (no crossing ever)."""
    if until <= since:
        return None
    before = p.events.query(n=1, item=goal, type="loop.off,loop.holding", until=since)
    state = before[-1]["type"] == "loop.holding" if before else None
    t, met, known = since, 0.0, 0.0
    for e in p.events.query(n=None, item=goal, type="loop.off,loop.holding", since=since, until=until):
        if state is not None:
            known += e["time"] - t
            met += (e["time"] - t) if state else 0.0
        state, t = e["type"] == "loop.holding", e["time"]
    if state is not None:
        known += until - t
        met += (until - t) if state else 0.0
    return met / known if known > 0 else None


def outcomes(p, spec, role: str, since: float | None, now: float | None = None) -> dict:
    """The goals' met share since the phase began, against the same span before it (each goal's, and the least)."""
    now = time.time() if now is None else now
    gs = goals_of(spec, role)
    if since is None or not gs:
        return {"goals": gs, "now": None, "before": None, "said": "no goal to judge it by" if not gs else "not begun"}
    span = now - since
    nows = [x for g in gs if (x := met_share(p, g, since, now)) is not None]
    befores = [x for g in gs if (x := met_share(p, g, since - span, since)) is not None]
    a, b = (min(nows) if nows else None), (min(befores) if befores else None)
    pct = lambda x: "not known" if x is None else f"{100 * x:.0f}%"          # noqa: E731
    return {"goals": gs, "now": a, "before": b,
            "said": f"goals met {pct(a)} of the time since, {pct(b)} before"}


def readings(p, spec, role: str, now: float | None = None) -> dict:
    """Everything the page, the Inbox and the CLI say of a role's move."""
    from ..claims.record import rung_of
    s = fold(p, role)
    b = spec.blocks.get(role)
    mv = getattr(b, "moving", None) if b is not None else None
    cand = mv.to if mv else None
    cost = {k: (v[0] / v[1] if v[1] else None) for k, v in s["cost"].items()}
    return {"role": role, "rung": rung_of(spec, role) if b is not None else "retired",
            "candidate": cand, "candidate_rung": ("retired" if cand == "retired" else rung_of(spec, cand)) if cand
            else None, "phase": mv.phase if mv else "alone", "sample": mv.sample if mv else None,
            "agreement": agreement(s), "compared": s["compared"], "skipped": dict(s["skipped"]),
            "decided": s["decided"], "approved": dict(s["approved"]), "corrected": s["corrected"],
            "held": list(s["held"].values()), "cost": cost, "since": s["since"],
            "fields": by_field(s), "made": {k: {"agreed": v[0], "n": v[1]} for k, v in s["made"].items()},
            "outcomes": outcomes(p, spec, role, s["since"] or s["first"], now), "moves": list(s["moves"])}


def agreement_series(p, role: str, gr) -> list[float | None]:
    """Agreement over time: at the end of each bucket of the grid ``gr``, the share agreed of the last N compared (as
    ``agreement`` says it then; a move begins it afresh), None before anything was compared. Read from the role's own
    events by item: the newest N before the window and those in it, never a scan of the record."""
    item, types = core.item_of(role), "ladder.compared,ladder.moved,ladder.returned"
    before = p.events.query(n=N, item=item, type=types, until=gr.since)
    seen = {e["id"] for e in before}
    inside = [e for e in p.events.query(n=None, item=item, type=types, since=gr.since, until=gr.until)
              if e["id"] not in seen]
    window: deque = deque(maxlen=N)

    def fold_one(e):
        if e["type"] == "ladder.compared":
            window.append(bool((e.get("data") or {}).get("agree")))
        else:
            window.clear()
    for e in before:
        fold_one(e)
    out: list[float | None] = []
    i = 0
    for b in range(gr.n):
        end = min(gr.until, gr.start + (b + 1) * gr.step)
        while i < len(inside) and inside[i]["time"] <= end:
            fold_one(inside[i])
            i += 1
        out.append(sum(window) / len(window) if window else None)
    return out
