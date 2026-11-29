"""The AI tier's daily cap (SPEC §12e): checked before every call and held through it, in the record (``costs/caps.py``,
scope ``modelling``): ``budget.reserved`` before a call, ``budget.spent`` after it, ``budget.refused`` when the cap stopped
one, each about the block that spent (the modeller, the drafter). An id is charged its settled ``usd``, or its whole
reserve until it is settled, and is dated only by its reservation's time. Held under an ``fcntl`` lock on
``<state>/modelling/ai-spend.lock``; a record that cannot be read means no call (it fails closed). The ledger kept before
(``modelling/ai-spend.jsonl``) is read into the record once and set aside."""

from __future__ import annotations

import json
import os
from pathlib import Path

from ..costs import caps

DAY = caps.DAY
SCOPE = "modelling"


class Capped(Exception):
    """No call: the cap, or a record that cannot be read (``unreadable``); the message says which."""

    def __init__(self, why: str, unreadable: bool = False):
        super().__init__(why)
        self.unreadable = unreadable


def _dir(p) -> Path:
    return Path(p.dir) / "modelling"


def _bad(s: str):
    raise ValueError(f"not a number: {s}")


def _legacy(text: str, now: float) -> list[tuple]:
    """The ledger kept before, as the events it holds: each id reserved within the last day (``{"id", "time",
    "reserved"}``), settled (``{"id", "usd", "estimated"?}``), and each refusal of the day; raises on a row it cannot read."""
    rows = [json.loads(x, parse_constant=_bad) for x in text.split("\n") if x.strip()]
    for n, r in enumerate(rows, 1):
        ok = isinstance(r, dict) and (
            (caps.amount(r.get("refused")) and caps.amount(r.get("reserved"))) if "refused" in r else
            (isinstance(r.get("id"), str) and caps.amount(r.get("time")) and caps.amount(r["reserved"])) if "reserved" in r
            else (isinstance(r.get("id"), str) and caps.amount(r.get("usd"))))
        if not ok:
            raise ValueError(f"ledger line {n}: {json.dumps(r)[:120]}")
    when = {r["id"]: r["time"] for r in rows if "reserved" in r and "refused" not in r}
    out = []
    for r in rows:
        if "refused" in r:
            if r["refused"] > now - DAY:
                out.append((caps.REFUSED, r["refused"], {"reserve": r["reserved"], "why": "the cap (the ledger before)"}))
        elif "reserved" in r:
            if r["time"] > now - DAY:
                out.append((caps.RESERVED, r["time"], {"id": r["id"], "reserve": r["reserved"]}))
        elif when.get(r["id"], 0) > now - DAY:
            out.append((caps.SPENT, when[r["id"]], {"id": r["id"], "usd": r["usd"],
                                                    **({"estimated": True} if r.get("estimated") else {})}))
    return out


def spent(p, now: float | None = None) -> float:
    """The day's spend: each id reserved within the last day, at its settled ``usd`` or else its whole reservation."""
    return caps.spent(p, SCOPE, now)


def held(p, reserved: float, daily: float, by: str | None = None):
    """One call within the cap (``caps.held``): refused (``Capped``) if the day's spend plus ``reserved`` would pass
    ``daily``, else reserved, made (the body appends the call's cost dict to the list it is given) and settled. ``by``:
    the block spending (else ``$ERGOSTAT_BLOCK``, else ``modeller``)."""
    by = by or os.environ.get("ERGOSTAT_BLOCK") or "modeller"
    return caps.held(p, SCOPE, reserved, daily, by, _dir(p) / "ai-spend.lock", lambda w, u=False: Capped(w, u),
                     said=lambda s, d, r: (f"the AI tier has spent ${s:.4f} of its ${d:.2f} today; this call's "
                                           f"${r:.4f} reservation would pass it: no AI call"),
                     legacy=(_dir(p) / "ai-spend.jsonl", _legacy))


def today(p, now: float | None = None) -> dict:
    """For the status line, without the lock: ``{"spent", "refused", "refused_at", "by", "last"}`` (a refusal within
    the day, when and of whom; the latest reservation asked for), or ``{"unreadable": why}``. A ledger kept before and
    not yet read into the record that cannot be read is said unreadable."""
    f = _dir(p) / "ai-spend.jsonl"
    if f.exists():
        try:
            _legacy(f.read_text(encoding="utf-8"), 0.0)
        except (OSError, UnicodeError, ValueError) as e:
            return {"unreadable": f"the AI tier's spend ledger cannot be read ({e}): no AI call"}
    return caps.today(p, SCOPE, now)
