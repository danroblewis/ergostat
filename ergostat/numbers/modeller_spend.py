"""Modelling's one daily cap, ``ai-daily`` (SPEC §12e; the owner, 2026-11-29): every AI call of the template (the
modeller, the drafter, the reviewer, the redesigner and its architecture review) counts against it, and none starts past
it (``left``). Within it, a share (``reviewer.RESERVE``) is kept for the reviewer while it is on, and two optional
limits: ``redesign.daily`` (the redesigner and the reviewer together, when set) and ``draft-budget`` (one drafter
session's most, its reservation).

The modeller's and the drafter's calls are checked before each and held through it, in the record (``costs/caps.py``,
scope ``modelling``): ``budget.reserved`` before a call, ``budget.spent`` after it, ``budget.refused`` when the cap stopped
one, each about the block that spent. The reviewer's and the redesigner's are charged in their own events
(``redesign.spent``) and read here with them. An id is charged its settled ``usd``, or its whole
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


def total(p, now: float | None = None, reviewer: bool = True) -> float:
    """All of modelling's AI spend of the day, against ``ai-daily``: the modeller's and the drafter's (this scope) and the
    redesigner's, its architecture review's and (unless ``reviewer=False``) the reviewer's (``redesign.spent``)."""
    from . import redesign as rd
    return round(spent(p, now) + rd.spent(p, now, reviewer=reviewer), 6)


def reviewing(spec) -> bool:
    """The reviewer is on (the judge has kinds it reviews): its share of ``ai-daily`` is kept for it."""
    from . import reviewer as rv
    return getattr(spec, "improve", None) is not None and bool(rv.kinds(spec))


REDESIGN_SIDE = ("redesigner", "reviewer", "architecture review")


def left(p, daily: float, by: str, sub: float | None = None, keep: bool = True,
         now: float | None = None) -> tuple[float, str]:
    """What is left of ``ai-daily`` (``daily``) for one call of ``by``, and the words saying which limit set it: the cap
    less all of modelling's AI spend; for anyone but the reviewer, less the share kept for it too (``keep``: the
    reviewer is on); for the redesigner and the reviewer, within ``redesign.daily`` (``sub``) when it is set, the
    reviewer's share of it kept as well."""
    from . import redesign as rd
    from . import reviewer as rv
    a = total(p, now)
    out = [(daily - a, f"the {by} is capped: ${a:.2f} of ai-daily's ${daily:.2f} spent today")]
    if keep and by != "reviewer":
        n = total(p, now, reviewer=False)
        out.append((daily * (1 - rv.RESERVE) - n,
                    f"the {by} is capped: ${n:.2f} of ai-daily's ${daily:.2f} spent today, and a quarter of it "
                    f"(${daily * rv.RESERVE:.2f}) is kept for the reviewer"))
    if sub is not None and by in REDESIGN_SIDE:
        r = rd.spent(p, now)
        out.append((sub - r, f"the {by} is capped by redesign.daily: ${r:.2f} of its ${sub:.2f} spent today by the "
                             f"redesigner and the reviewer (within ai-daily's ${daily:.2f})"))
        if keep and by != "reviewer":
            rn = rd.spent(p, now, reviewer=False)
            out.append((sub * (1 - rv.RESERVE) - rn,
                        f"the {by} is capped by redesign.daily: ${rn:.2f} of its ${sub:.2f} spent today, and a quarter "
                        f"of it is kept for the reviewer (within ai-daily's ${daily:.2f})"))
    room, why = min(out, key=lambda x: x[0])
    return round(room, 6), why


def held(p, reserved: float, daily: float, by: str | None = None, keep: bool | None = None):
    """One call within ``ai-daily`` (``caps.held``): refused (``Capped``) if ``reserved`` is more than is left of it
    (``left``: all of modelling's AI spend counted, the reviewer's share kept while it is on), else reserved, made (the
    body appends the call's cost dict to the list it is given) and settled. ``by``: the block spending (else
    ``$ERGOSTAT_BLOCK``, else ``modeller``). ``keep``: whether the reviewer's share is kept (else read from the model)."""
    by = by or os.environ.get("ERGOSTAT_BLOCK") or "modeller"
    if keep is None:
        try:
            keep = reviewing(p.model.spec)
        except Exception:                                  # (no model to read: nothing kept)
            keep = False
    return caps.held(p, SCOPE, reserved, daily, by, _dir(p) / "ai-spend.lock", lambda w, u=False: Capped(w, u),
                     legacy=(_dir(p) / "ai-spend.jsonl", _legacy),
                     left=lambda: left(p, daily, by, keep=keep))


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
