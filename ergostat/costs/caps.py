"""The daily caps on ergostat's own AI spending beside the day budget (SPEC §9.9): modelling's ``ai-daily`` (the
modeller, the drafter: ``numbers/modeller_spend.py``), the repair loop's ``daily`` (``repair/fix.py``), in the record,
as the day budget is.

Each call within a cap is ``budget.reserved`` before it (``scope``, ``id``, ``reserve``, ``daily``, ``by``) and
``budget.spent`` after it (``scope``, ``id``, ``usd``, ``estimated``); a call the cap stops is ``budget.refused``
(``scope``, ``by``, ``reserve``, ``spent``, ``daily``, ``why``), so "the drafter hit its cap at 14:02" is on the Events
page. Every event's item is who spent (``by``: the block). The day's spend of a scope is the fold of those events: each
id reserved within the last day (or dated after now), at its settled ``usd``, or its whole ``reserve`` until settled;
dated only by its reservation. Under an ``fcntl`` lock (one per scope) the fold is read, the call refused or reserved,
made and settled; a record that cannot be read means no call (it fails closed).

A ledger kept before (``<state>/modelling/ai-spend.jsonl``, ``<state>/repair/spend.jsonl``) is read into the record once,
its last day's rows as the events they would have been, then set aside (``.imported``); one that cannot be read means no
call until it is removed."""

from __future__ import annotations

import contextlib
import fcntl
import math
import time
import uuid
from pathlib import Path

RESERVED, SPENT, REFUSED = "budget.reserved", "budget.spent", "budget.refused"
DAY = 86400.0
SOURCE = "ergostat"


def amount(x) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool) and math.isfinite(x) and x >= 0


def events(p, scope: str, now: float | None = None) -> list[dict]:
    """The scope's events of the last day (and any dated after now), oldest first."""
    now = time.time() if now is None else now
    return [e for e in p.events.query(n=None, type=f"{RESERVED},{SPENT},{REFUSED}", source=SOURCE, since=now - DAY)
            if (e.get("data") or {}).get("scope") == scope]


def spent(p, scope: str, now: float | None = None, got: list[dict] | None = None) -> float:
    """The day's spend of a scope: each id reserved within the last day, at its settled ``usd`` or else its reserve."""
    now = time.time() if now is None else now
    got = events(p, scope, now) if got is None else got
    settled = {e["data"].get("id"): e["data"].get("usd") for e in got if e["type"] == SPENT}
    return round(sum(float(settled[i]) if amount(settled.get(i)) else float(e["data"].get("reserve") or 0.0)
                     for e in got if e["type"] == RESERVED and e["time"] > now - DAY and (i := e["data"].get("id"))), 6)


def today(p, scope: str, now: float | None = None) -> dict:
    """For a status line: ``{"spent", "refused", "refused_at", "by", "last"}`` (the newest refusal within the day, and
    who it stopped; the newest reservation asked for), or ``{"unreadable": why}``."""
    now = time.time() if now is None else now
    try:
        got = events(p, scope, now)
    except Exception as e:
        return {"unreadable": f"the record cannot be read ({type(e).__name__}: {e})"}
    no = [e for e in got if e["type"] == REFUSED]
    asked = [e["data"].get("reserve") for e in got if e["type"] in (RESERVED, REFUSED)]
    return {"spent": spent(p, scope, now, got), "refused": bool(no), "refused_at": no[-1]["time"] if no else None,
            "by": no[-1].get("item") if no else None, "last": asked[-1] if asked else None}


def _imported(p, scope: str, legacy: Path, rows) -> None:
    """A ledger kept before, read into the record once (``rows(text, now)``: the events it holds, as ``(type, at, data)``;
    raises when it cannot be read: then no call, and it stays)."""
    if not legacy.exists():
        return
    now = time.time()
    for t, at, data in rows(legacy.read_text(encoding="utf-8"), now):
        p.events.add(t, item=data.get("by") or scope, source=SOURCE, at=at, data={"scope": scope, **data})
    legacy.replace(legacy.with_name(legacy.name + ".imported"))


@contextlib.contextmanager
def held(p, scope: str, reserve: float, daily: float, by: str, lock: Path, capped, said=None, legacy=None,
         left=None):
    """One call within a scope's cap: under ``lock``, the day's spend read, the call refused (``budget.refused``, then
    ``capped(why)`` raised) if it plus ``reserve`` would pass ``daily``, else reserved, made (the body; it appends the
    call's cost dict, ``{"usd", "estimated"?}``, to the list it is given) and settled, and only then the lock let go. A
    body that raises leaves its whole reservation charged, but for the AI hold's (``held``: settled at its ``usd``). ``said(spent, daily, reserve)``: the refusal's words;
    ``legacy``: ``(path, rows)`` of a ledger kept before (``_imported``). ``capped(why, unreadable=True)`` when the
    record (or that ledger) cannot be read. ``left()``, if given, replaces the scope's own sum: ``(room, why)``, what
    is left of a cap shared with spend outside the scope (modelling's ``ai-daily``) and the words saying which limit
    set it; the call is refused when ``reserve`` is more than ``room``."""
    if not amount(reserve) or reserve <= 0:
        raise capped(f"this call's reservation (${reserve}) is not a positive amount: no AI call")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            if legacy is not None:
                _imported(p, scope, *legacy)
            s = spent(p, scope)
            room, words = left() if left is not None else (daily - s, None)
        except Exception as e:
            raise capped(f"the {scope} spend cannot be read ({type(e).__name__}: {e}): no AI call", True) \
                from None
        if (reserve > room + 1e-9) if left is not None else (s + reserve > daily):
            why = (f"{words}; this call's ${reserve:.4f} reservation would pass it: no AI call" if words else
                   said(s, daily, reserve) if said else (f"{s:.4f} spent of {daily:.2f} today; this call's "
                                                         f"{reserve:.4f} would pass it"))
            with contextlib.suppress(Exception):          # (an unwritable record: refused all the same)
                p.events.add(REFUSED, item=by, source=SOURCE, data={"scope": scope, "by": by, "reserve": reserve,
                                                                    "spent": s, "daily": daily, "why": why})
            raise capped(why)
        i = uuid.uuid4().hex
        try:
            p.events.add(RESERVED, item=by, source=SOURCE, data={"scope": scope, "id": i, "reserve": reserve,
                                                                 "daily": daily, "by": by})
        except Exception as e:
            raise capped(f"the {scope} spend cannot be recorded ({type(e).__name__}: {e}): no AI call",
                         True) from None
        box: list[dict] = []
        try:
            yield box
        except Exception as e:                            # the AI hold (aihold.py): settled at what the call cost
            if not getattr(e, "held", False):
                raise
            p.events.add(SPENT, item=by, source=SOURCE, data={"scope": scope, "id": i, "by": by,
                                                              "usd": float(getattr(e, "usd", 0.0) or 0.0)})
            raise
        got = box[0] if box else {"usd": reserve, "estimated": True}
        usd = got.get("usd")
        p.events.add(SPENT, item=by, source=SOURCE, data={
            "scope": scope, "id": i, "usd": usd if amount(usd) else reserve, "by": by,
            **({"estimated": True} if got.get("estimated") or not amount(usd) else {})})
