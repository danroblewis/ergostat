"""What check finds, as objects (SPEC §12e, *Findings*): each finding, craft note, goal whose loop has no process and
stock with a significant residual an object of the built-in materialization ``ergostat.finding``, keyed ``CODE@ABOUT``
(``ergostat.finding/no-description@block.x``), so that a stock counting them (``ergostat.model.open-findings``,
``.unidentified-loops``, ``.unexplained``) lists them as its items.

Each says its ``code``, what it is ``about`` (the part), what it ``says`` (check's words), its ``level`` (``finding``,
``craft`` for a craft note, ``note``), ``where`` it is written, its ``source`` (``check``, ``loops``, ``residual``),
``first_seen``, ``resolved_at`` and its modelling ``request`` (that item), when modelling raised one. States: open while
it is found, resolved when it is not, dismissed while the owner has dismissed its request.

``sync`` writes ``ergostat.finding.opened``, ``.changed`` (its words, place or request), ``.resolved`` and
``.dismissed``, each only when the object moved since it was last written, read back from the item index
(``materializations.stored``) under a lock of its own: a sync that finds what it found before writes nothing. It is called
where check's findings are worked out for the record already: the request collector (``requests.sync``) and the
measures (``measures.findings``, ``.loops_unidentified``); a stock's residual where it is recorded
(``state.note_residuals``)."""

from __future__ import annotations

import time
from pathlib import Path

from ..spec.ir import FINDING

FIELDS = ("code", "about", "says", "level", "where", "request")   # a change to one of these is written (.changed)


def key(code: str, about: str | None) -> str:
    return f"{code or 'finding'}@{about or 'model'}"


def item_of(k: str) -> str:
    return f"{FINDING}/{k}"


def _where(w) -> str | None:
    return f"{Path(w.file).name}:{w.line}" if w is not None and getattr(w, "file", None) else None


def of_problems(problems) -> dict[str, dict] | None:
    """Check's problems as findings, by key: every finding and note with a code (a craft note's level ``craft``); None
    when an error is among them (check found no findings then: nothing is resolved by it)."""
    from ..spec.craft import CODES
    if any(x.level == "error" for x in problems):
        return None
    out: dict[str, dict] = {}
    for x in problems:
        if not x.code:
            continue
        lvl = "craft" if x.level == "note" and x.code in CODES else x.level
        out.setdefault(key(x.code, x.about), {"code": x.code, "about": x.about or "model", "says": x.message,
                                              "level": lvl, "where": _where(x.where)})
    return out


def stored(p) -> dict[str, dict]:
    from ..spec import materializations
    return materializations.stored(p, "finding")


def _requests(p) -> dict[str, dict]:
    """The modelling requests of check's findings and notes, by their finding's key."""
    try:
        from . import requests as rq
        have = rq.stored(p)
    except Exception:                                # no request store to read: none is linked
        return {}
    return {key(r.get("code"), r.get("about")): r for r in have.values() if r.get("source") in ("check", "craft")}


def sync(p, source: str, found: dict[str, dict], now: float | None = None, resolve: bool = True,
         requests: bool = False) -> dict:
    """``found`` (key → fields), what ``source`` finds now, written as objects: opened when new or resolved before,
    changed when its words, place or request moved, dismissed while its request is, resolved (with ``resolve``) when no
    longer found. Returns ``{opened, changed, resolved, dismissed}``."""
    from . import proposals as pr
    now = now or time.time()
    moved = {"opened": 0, "changed": 0, "resolved": 0, "dismissed": 0}
    reqs = _requests(p) if requests else {}
    try:
        from . import requests as rq
        rq_item = rq.item_of
    except Exception:
        rq_item = None
    with pr.locked(p, "findings"):
        have = stored(p)
        for k, f in found.items():
            r = reqs.get(k)
            want = {**f, "source": source}
            if requests:
                want["request"] = rq_item(r["id"]) if r and rq_item else None
            x = have.get(k)
            dismissed = bool(r and r.get("state") == "dismissed")
            if x is None or x["state"] == "resolved":
                p.events.add(f"{FINDING}.opened", item=item_of(k), source="ergostat",
                             data={**want, **({"first_seen": now} if x is None else {}), "resolved_at": None})
                moved["opened"] += 1
                x = {**(x or {}), **want, "state": "open"}
            elif any(x.get(a) != want.get(a) for a in FIELDS if a in want):
                p.events.add(f"{FINDING}.changed", item=item_of(k), source="ergostat",
                             data={a: want.get(a) for a in FIELDS if a in want and x.get(a) != want.get(a)})
                moved["changed"] += 1
            if dismissed and x["state"] != "dismissed":
                p.events.add(f"{FINDING}.dismissed", item=item_of(k), source="ergostat",
                             data={"note": r.get("note"), "dismissed_by": r.get("dismissed_by")})
                moved["dismissed"] += 1
            elif not dismissed and x["state"] == "dismissed":     # its request raised again: open again
                p.events.add(f"{FINDING}.opened", item=item_of(k), source="ergostat", data={"resolved_at": None})
                moved["opened"] += 1
        if resolve:
            for k, x in have.items():
                if x.get("source") == source and x["state"] != "resolved" and k not in found:
                    p.events.add(f"{FINDING}.resolved", item=item_of(k), source="ergostat", data={"resolved_at": now})
                    moved["resolved"] += 1
    return moved


def check(p, problems, now: float | None = None, resolve: bool = True) -> dict | None:
    """Check's findings and notes written as objects (source ``check``), each linked to its modelling request."""
    got = of_problems(problems)
    if got is None:
        return None
    return sync(p, "check", got, now, resolve=resolve, requests=True)


def count(found: dict[str, dict], level: str = "finding") -> int:
    return sum(1 for f in found.values() if f.get("level") == level)


def loops(p, goals: list[str], now: float | None = None) -> dict:
    """The goals whose loop closes and whose process the model does not hold, as objects (source ``loops``)."""
    found = {key("unidentified-loop", f"goal.{g}"): {
        "code": "unidentified-loop", "about": f"goal.{g}", "level": "finding", "where": None,
        "says": f"goal {g}: its loop closes, and the model holds no process for it (u to y), declared or identified "
                f"(process:, SPEC §8)"} for g in goals}
    return sync(p, "loops", found, now)


def residual_opened(p, stock: str, r: dict, event: str | None) -> None:
    """A stock's residual became significant (``residual.significant``, written beside it): its object opened."""
    sync(p, "residual", {key("residual", f"stock.{stock}"): residual_fields(stock, r, event)}, resolve=False)


def residual_fields(stock: str, r: dict, event: str | None) -> dict:
    u, c = r.get("unexplained"), r.get("change")
    says = f"stock {stock}: its flows do not explain its change" + (
        f" ({u:+.3g} of {c:+.3g} over the last {r.get('hours') or 1:g} h)" if isinstance(u, (int, float))
        and isinstance(c, (int, float)) else "") + (f": {r['why']}" if r.get("why") else "")
    return {"code": "residual", "about": f"stock.{stock}", "level": "finding", "where": None, "says": says,
            "event": event}


def residual_subsided(p, stock: str, now: float | None = None) -> None:
    """A stock's residual subsided (``residual.subsided``): its object resolved, if it is open."""
    k = key("residual", f"stock.{stock}")
    from . import proposals as pr
    with pr.locked(p, "findings"):
        x = stored(p).get(k)
        if x is not None and x["state"] != "resolved":
            p.events.add(f"{FINDING}.resolved", item=item_of(k), source="ergostat",
                         data={"resolved_at": now or time.time()})
