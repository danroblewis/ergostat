"""Sharing a resident's items out between its sessions (docs/proposals/re-entrant-residents.md 3, 4.1): a pure
function, no Claude in it and no record read. Its input is the items now in the block's states (each with its key),
the block's holders (the sessions it has had: each one's key, state, what it holds now and ever held, when it last
changed, its failures in a row), the rules (``sessions:``) and the time; its output is a list of moves, which the
wrapper turns into events on each holder's item:

- ``start``: a new holder for a key (``slot`` its name: ``login``, a second ``login-2``);
- ``again``: an ended holder taken up again (re-entry within ``keep``; or one that ended still holding items, when
  ergostat stopped: taken up again with them, as it was);
- ``assign``: an item given to a holder, with its ``mark`` (``new``, ``back``, ``ended``, ``failed``) and ``from``;
- ``release``: an item let go, and why: ``left`` (it left the states), ``rekeyed`` (its key changed), ``failed`` (its
  holder failed ``FAILS`` turns in a row), ``ended`` (its holder ended holding it, ergostat having stopped, and cannot
  be taken up again);
- ``fail``: a holder given up on (its items released and given out again);
- ``wait``: an item that waits for a holder (``most`` hold items already), and why;
- ``end``: a holder that has held nothing for ``idle``.

Sticky: an item stays with its holder until it leaves the states, its key changes or its holder fails. A holder is
"a holder", not "a session": a person or a program could hold items with no change here."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

FAILS = 3                   # turns failed in a row after which a holder's items are given out again
SLUG_MOST = 24


def slug(value) -> str:
    """A key's value as it goes into an id: lowercase letters, digits and ``-``, at most 24 characters (``Acme
    Inc/EU``: ``acme-inc-eu``); nothing left: ``none``."""
    text = str(value if value is not None else "")
    text = text.removeprefix("ergostat.")       # (a built-in kind's item: ergostat.goal/queue-short → goal-queue-short)
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:SLUG_MOST].strip("-") or "none"


def key_of(by: str, item_id: str, fields: dict) -> str:
    """An item's key: its id (``by: item``), nothing (``by: one``), else its field's value as text (``none`` when it
    has none)."""
    if by == "one":
        return ""
    if by == "item":
        return item_id
    v = (fields or {}).get(by)
    return "none" if v in (None, "", [], {}) else str(v)


@dataclass
class Holder:
    id: str                         # its item (session/desk-login-1a2b3c4d), or new:SLOT for one started here
    key: str                        # the raw key (Acme Inc/EU)
    slot: str                       # its name for the key (acme-inc-eu, acme-inc-eu-2)
    state: str = "running"          # running (live) | ran (ended) | failed
    holds: list = field(default_factory=list)
    held: list = field(default_factory=list)
    since: float = 0.0              # when what it holds last changed (or it started)
    failures: int = 0


@dataclass(frozen=True)
class Rules:
    by: str = "one"
    most: int = 1
    items_each: int = 40
    idle: float | None = None
    keep: float = 7 * 86400.0


def rules_of(r) -> Rules:
    """The Rules of a compiled ``Resident``."""
    return Rules(r.by, r.most, r.items_each, r.idle, r.keep)


def share(items: list[tuple[str, str]], holders: list[Holder], rules: Rules, now: float,
          fresh: set[str] | frozenset = frozenset()) -> tuple[list[dict], list[Holder]]:
    """The moves, and the holders as they stand after them (new ones with ids ``new:SLOT``). ``items``: (id, key) of
    each item in the states, oldest first. ``fresh``: holders that cannot be taken up again (their conversation lost):
    an item they held goes to a new holder, marked ``ended``."""
    hs = [replace(h, holds=list(h.holds), held=list(h.held)) for h in holders]
    now_keys = dict(items)
    moves: list[dict] = []
    gone_from: dict[str, tuple[str, str]] = {}     # item → (why, the holder it came from): failed
    held_now: dict[str, Holder] = {}

    def release(h: Holder, i: str, why: str) -> None:
        h.holds.remove(i)
        h.since = now
        moves.append({"do": "release", "item": i, "holder": h.id, "why": why})

    for h in hs:                                    # ended still holding items: ergostat stopped while it held them
        if h.state != "ran" or not h.holds:
            continue
        if h.id not in fresh and now - h.since <= rules.keep:
            h.state, h.failures = "running", 0      # taken up again with what it held, as it was
            moves.append({"do": "again", "holder": h.id, "key": h.key, "slot": h.slot})
            continue
        for i in list(h.holds):                     # (its since kept: past keep, it is not taken up again)
            h.holds.remove(i)
            moves.append({"do": "release", "item": i, "holder": h.id, "why": "ended"})
            gone_from[i] = ("ended", h.id)

    for h in hs:
        if h.state != "running":
            continue
        if h.failures >= FAILS:
            for i in list(h.holds):
                release(h, i, "failed")
                gone_from[i] = ("failed", h.id)
            h.state = "failed"
            moves.append({"do": "fail", "holder": h.id, "why": f"{h.failures} turns failed in a row"})
            continue
        for i in list(h.holds):
            if i not in now_keys:
                release(h, i, "left")
            elif now_keys[i] != h.key:
                release(h, i, "rekeyed")
            elif i in held_now:                     # (never two holders: the first keeps it)
                release(h, i, "held twice")
            else:
                held_now[i] = h

    def live() -> list[Holder]:
        return [h for h in hs if h.state == "running"]

    def busy() -> int:
        return sum(1 for h in live() if h.holds)

    def room(h: Holder) -> bool:
        return len(h.holds) < rules.items_each and (bool(h.holds) or busy() < rules.most)

    def give(h: Holder, i: str, mark: str, came: str | None = None) -> None:
        h.holds.append(i)
        if i not in h.held:
            h.held.append(i)
        h.since = now
        held_now[i] = h
        moves.append({"do": "assign", "item": i, "holder": h.id, "key": h.key, "mark": mark,
                      **({"from": came} if came else {})})

    for i, key in items:
        if i in held_now:
            continue
        back = [h for h in live() if h.key == key and i in h.held and room(h)]
        if back:
            give(back[0], i, "back")
            continue
        ended = sorted((h for h in hs if h.state == "ran" and h.key == key and i in h.held and h.id not in fresh
                        and now - h.since <= rules.keep), key=lambda h: -h.since)
        if ended and busy() < rules.most:
            h = ended[0]
            h.state, h.since, h.failures = "running", now, 0
            moves.append({"do": "again", "holder": h.id, "key": key, "slot": h.slot})
            give(h, i, "back")
            continue
        why, came = gone_from.get(i, (None, None))
        if came is None:
            prior = sorted((h for h in hs if i in h.held and h.state != "running"), key=lambda h: -h.since)
            if prior:
                why, came = "ended", prior[0].id
        mark = why or "new"
        same = sorted((h for h in live() if h.key == key and room(h)), key=lambda h: (not h.holds, h.slot))
        if same:
            give(same[0], i, mark, came)
            continue
        if busy() < rules.most:
            used = {h.slot for h in live()}
            base = slug(key) if rules.by != "one" else ""
            n, slot = 1, base
            while slot in used:
                n += 1
                slot = f"{base}-{n}" if base else str(n)
            h = Holder(f"new:{slot}", key, slot, "running", [], [], now, 0)
            hs.append(h)
            moves.append({"do": "start", "holder": h.id, "key": key, "slot": slot})
            give(h, i, mark, came)
            continue
        moves.append({"do": "wait", "item": i, "key": key,
                      "why": f"most: {rules.most} sessions hold items" if busy() >= rules.most else
                             f"items-each: {rules.items_each}"})

    if rules.idle is not None:
        for h in live():
            if not h.holds and now - h.since >= rules.idle:
                h.state = "ran"
                moves.append({"do": "end", "holder": h.id, "why": "idle"})
    return moves, hs
