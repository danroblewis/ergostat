"""Blocks started by an event (SPEC §9.3, *Started by an event*): ``on: {event: TYPE, where: {...}, emits: [...]}`` on a
``program`` or ``ai`` block runs it once for each recorded event of that type (a type, a list of them, or ``prefix.*``)
whose data matches ``where``, in the record's order, one run at a time.

- **Woken by the write.** The engine's loop wakes when the record is written (``notify.py``) and looks here
  (``Triggers.look``): no clock of its own. The record is the queue: each block keeps the ``seq`` of the last event it
  looked at, and resumes after the event its last run (or answered ask) was for when ergostat starts again.
- **Its cause.** The run's ``agent.started`` is caused by (``causedby``) the event, so what the run prints names it; the
  run is given it (``"trigger": "event"``, ``event``, ``ERGOSTAT_EVENT``).
- **No loops, by design.** ``emits:`` is the block's declared output set: ``check`` refuses a cycle of any length in
  the graph of who triggers whom, and a run's event lines (or ``event --add``) of a type it did not declare are refused.
- **A budget carried on the record.** Every run's ``agent.started`` carries its ``depth`` (the triggered runs in a row
  that led to it) and ``chain``, inherited from what caused it, whatever started it (an event, an item it takes, a
  command), read by exact, indexed lookups of its causes (``HOPS`` at most), never a scan; a cause not found is
  ``unknown``. At ``DEPTH`` a triggered block starts no more. A goal's crossing (``loop.*``) begins a fresh chain: a
  control loop closes through a measurement, which paces it.
- **A breaker per block.** More than ``most:`` triggered runs a minute (60) trips it: ``trigger.tripped``, an inbox
  entry, and no more runs from events until the owner resets it (the inbox, or ``ergostat block NAME --reset``).
- **Advise holds.** In ``mode: advise`` each event is asked about first (``block.advised``), and runs only when that ask
  is approved (an answer names its ask); restarted, the ask stands, not asked again.
- **Too old.** Events older than ``max-age:`` (1h) when looked at are passed over, recorded (``trigger.skipped``).
- **Gated** like any machine block: while what commands it (``goal:``, ``in: block.x``) is off, its events wait."""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from types import SimpleNamespace

import difflib

from ..runner import OWN_TYPES
from .emit import types_of
from .ir import Trigger
from .items import matches

TRIGGER_KEYS = {"event", "where", "emits", "max-age", "most", "missed", "after", "backoff",
                "stock", "auxiliary", "rises-by", "falls-by", "crosses", "direction", "until", "deadband", "at-most"}
LEVEL_KEYS = {"stock", "auxiliary", "rises-by", "falls-by", "crosses", "direction", "until", "deadband", "at-most"}
TYPE = re.compile(r"^[a-z0-9][a-z0-9_-]*(\.[a-z0-9][a-z0-9_-]*)*(\.\*)?$")
OWN = (*OWN_TYPES, "block.", "person.")   # ergostat's own record: no block says these, none starts one
# the owner's own looks and words on the page (savedqueries.py): ergostat records them, no block says them, and a block
# may be started by them (the owner, 2026-12-05: "some agents just receive those events")
HEARD = ("ergostat.remark.said", "ergostat.query.looked")
DEPTH = 8              # the most triggered runs in a row, each caused by the one before
HOPS = 4               # how many causes back an event's run is looked for (an exact id lookup each)
WINDOW = 1000          # the most of the record's events one look reads for one block (the rest at the next)
LIMIT = 100            # the most matching events one look takes for one block (the rest at the next)
MAX_AGE = 3600.0       # events older than this when looked at are passed over (on.max-age)
MOST = 60              # triggered runs a minute that trip a block's breaker (on.most)
CHAIN = 16             # the blocks kept in a run's chain (the newest)
HEARTBEAT = 3600.0     # a send-on-delta trigger's at-most: when none is written (at-most: never: none)
BACKOFF = (2.0, 3600.0)   # backoff: its factor and cap when not written
PENDING = 1000         # the most delayed runs a block keeps waiting (the rest of its events wait in the record)
SOURCE = "ergostat"


def compile_on(c, m, what: str) -> Trigger | None:
    raw = m.get("on")
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = {"event": raw}
    elif not isinstance(raw, dict):
        c.err(f"{what}.on: a map: event: (the type that starts it, ticket.opened), where: (its data matches) and emits: "
              f"(the types its runs say)", m.at("on"), "not-a-map")
        return None
    else:
        c.keys(raw, TRIGGER_KEYS, f"{what}.on")
    if any(k in raw for k in ("stock", "auxiliary")):
        return compile_level(c, m, raw, what)
    if bad := sorted(k for k in LEVEL_KEYS if k in raw):
        c.err(f"{what}.on.{bad[0]}: a level trigger's (with stock: or auxiliary:, in place of event:)", m.at("on"),
              "bad-trigger")
        return None
    missed = raw.get("missed")
    if missed is not None:                       # a goal's miss (its loop.off): an emit block's (spec/emitblock.py)
        if raw.get("event") is not None or not isinstance(missed, str):
            c.err(f"{what}.on.missed: a goal's name, in place of event: (started by each of its misses)", m.at("on"),
                  "bad-trigger")
            return None
        raw = {**raw, "event": "loop.off"}
    em = m.get("emit")
    if raw.get("emits") is None and isinstance(em, dict) and isinstance(em.get("event"), str):
        raw = {**raw, "emits": [em["event"]]}    # an emit block says its one type: its emits, unwritten
    types, emits = _types(raw.get("event")), _types(raw.get("emits", []), empty=True)
    if types is None or emits is None:
        c.err(f"{what}.on.{'event' if types is None else 'emits'}: an event type (lowercase words joined by dots: "
              f"ticket.opened), a list of them, or a prefix (ticket.*)", m.at("on"), "bad-type")
        return None
    where = raw.get("where") or {}
    if not isinstance(where, dict):
        c.err(f"{what}.on.where: a map of field: value (or a list of values), matched against the event's data",
              m.at("on"), "not-a-map")
        where = {}
    if where and hasattr(m.get("on"), "at"):
        c.where_values(where, raw["where"], f"{what}.on", what.replace(" ", ".", 1))
    age = c.duration(m.get("on"), "max-age", f"{what}.on", MAX_AGE) if hasattr(m.get("on"), "at") else MAX_AGE
    most = raw.get("most", MOST)
    if not isinstance(most, int) or isinstance(most, bool) or most < 1:
        c.err(f"{what}.on.most: how many runs a minute trip its breaker (a whole number, 1 or more)", m.at("on"),
              "bad-number")
        most = MOST
    if not emits and raw.get("emits") is None:          # (emits: [] says its runs print none: nothing to say)
        from .load import Problem
        c.problems.append(Problem("finding", f"{what}.on: no emits: (the event types its runs say), so every event line "
                                  f"it prints is refused; list them, or emits: [] when it prints none",
                                  m.at("on"), "trigger-no-emits"))
    after, backoff = _after(c, m, raw, what)
    return Trigger(types, dict(where), emits, age, most, goal=missed, after=after, backoff=backoff)


def _dur(c, m, raw: dict, key: str, what: str, default=None):
    """A duration in ``on:`` (the map as written, for its place), or ``default``."""
    if raw.get(key) is None:
        return default
    if hasattr(m.get("on"), "at"):
        return c.duration(m.get("on"), key, f"{what}.on", default)
    from ..durations import DurationError, parse_duration
    try:
        return parse_duration(raw[key], f"{what}.on.{key}")
    except DurationError as e:
        c.err(f"{e} (like 30s, 5m, 2h)", m.at("on"), "bad-duration")
        return default


def _after(c, m, raw: dict, what: str) -> tuple[float | None, tuple | None]:
    """``after: D`` (a delay, dead time) and ``backoff: {factor: F, cap: C}`` (its growth for the same item again)."""
    after = _dur(c, m, raw, "after", what)
    if after is not None and after <= 0:
        c.err(f"{what}.on.after: a wait above 0 (2m): each event's run starts that long after it", m.at("on"),
              "bad-duration")
        after = None
    bo = raw.get("backoff")
    if bo is None:
        return after, None
    if after is None:
        c.err(f"{what}.on.backoff: grows the wait of after:, so it needs after: (on: {{event: T, after: 1m, backoff: "
              f"{{factor: 2, cap: 1h}}}})", m.at("on"), "bad-trigger")
        return after, None
    if isinstance(bo, bool) or isinstance(bo, int | float):
        bo = {"factor": bo} if not isinstance(bo, bool) else ({} if bo else None)
    if bo is None:
        return after, None
    if not isinstance(bo, dict) or set(bo) - {"factor", "cap"}:
        c.err(f"{what}.on.backoff: a map, factor: (the wait multiplied by it each time, above 1: 2) and cap: (the "
              f"longest wait: 1h)", m.at("on"), "bad-trigger")
        return after, None
    f = bo.get("factor", BACKOFF[0])
    if isinstance(f, bool) or not isinstance(f, int | float) or f <= 1:
        c.err(f"{what}.on.backoff.factor: a number above 1 (2: the wait doubled each time)", m.at("on"), "bad-number")
        f = BACKOFF[0]
    cap = BACKOFF[1]
    if bo.get("cap") is not None:
        from ..durations import DurationError, parse_duration
        try:
            cap = parse_duration(bo["cap"], f"{what}.on.backoff.cap")
        except DurationError as e:
            c.err(f"{e} (like 30m, 1h)", m.at("on"), "bad-duration")
    if cap < after:
        c.err(f"{what}.on.backoff.cap: at least after: ({after:g}s): the longest wait", m.at("on"), "bad-duration")
        cap = after
    return after, (float(f), float(cap))


def compile_level(c, m, raw: dict, what: str) -> Trigger | None:
    """``on: {stock: S, rises-by: N}`` and the rest (SPEC §9.3, *Started by a level*): a level trigger."""
    from .ir import Level, Ref
    for k in ("event", "missed", "where", "max-age", "after", "backoff"):
        if raw.get(k) is not None:
            c.err(f"{what}.on.{k}: an event trigger's; a level trigger (stock: or auxiliary:) runs on the level, not "
                  f"on events", m.at("on"), "bad-trigger")
            return None
    if ("stock" in raw) == ("auxiliary" in raw):
        c.err(f"{what}.on: one of stock: or auxiliary: (the level it watches), not both", m.at("on"), "bad-trigger")
        return None
    kind = "stock" if "stock" in raw else "auxiliary"
    name = raw[kind]
    if not isinstance(name, str) or not name or Ref.parse(f"{kind}.{name}") is None:
        c.err(f"{what}.on.{kind}: the name of a {kind}", m.at("on"), "bad-ref")
        return None
    forms = [k for k in ("rises-by", "falls-by", "crosses") if raw.get(k) is not None]
    if len(forms) != 1:
        c.err(f"{what}.on: one of rises-by: N, falls-by: N (moved that much since its last run began) or crosses: "
              f"LEVEL with direction: (passed that level)", m.at("on"), "bad-trigger")
        return None
    form = forms[0]
    v = raw[form]
    if isinstance(v, bool) or not isinstance(v, int | float) or (form != "crosses" and v <= 0):
        c.err(f"{what}.on.{form}: a number" + (" above 0" if form != "crosses" else ""), m.at("on"), "bad-number")
        return None
    emits = _types(raw.get("emits", []), empty=True)
    if emits is None:
        c.err(f"{what}.on.emits: an event type (lowercase words joined by dots: ticket.opened), a list of them, or a "
              f"prefix (ticket.*)", m.at("on"), "bad-type")
        return None
    most = raw.get("most", MOST)
    if not isinstance(most, int) or isinstance(most, bool) or most < 1:
        c.err(f"{what}.on.most: how many runs a minute trip its breaker (a whole number, 1 or more)", m.at("on"),
              "bad-number")
        most = MOST
    if raw.get("at-most") == "never":
        beat = None
    else:
        beat = _dur(c, m, raw, "at-most", what, HEARTBEAT if form != "crosses" else None)
        if beat is not None and beat <= 0:
            c.err(f"{what}.on.at-most: a wait above 0 (10m), or never", m.at("on"), "bad-duration")
            beat = HEARTBEAT
    lv = Level(Ref(kind, name), "up" if form == "rises-by" else "down" if form == "falls-by" else "", at_most=beat)
    if form != "crosses":
        for k in ("direction", "until", "deadband"):
            if raw.get(k) is not None:
                c.err(f"{what}.on.{k}: a crossing's (crosses: LEVEL); {form} says its direction", m.at("on"),
                      "bad-trigger")
        lv.by = float(v)
    else:
        lv.crosses = float(v)
        d = raw.get("direction")
        if d not in ("up", "down"):
            c.err(f"{what}.on.direction: up (rising past the level) or down (falling past it)", m.at("on"),
                  "bad-trigger")
            return None
        lv.direction = d
        until, band = raw.get("until"), raw.get("deadband")
        if until is not None and band is not None:
            c.err(f"{what}.on: until: or deadband:, not both (each says where it is re-armed)", m.at("on"),
                  "bad-trigger")
            return None
        if until is None and band is None:
            c.err(f"{what}.on.crosses: a crossing needs hysteresis, or a level that wavers about it runs it at each "
                  f"wave (chattering): until: (re-armed once back past it) or deadband: D (back past the level by D; "
                  f"deadband: 0 when it cannot waver)", m.at("on"), "trigger-chatters")
            return None
        for k, x in (("until", until), ("deadband", band)):
            if x is not None and (isinstance(x, bool) or not isinstance(x, int | float) or (k == "deadband" and x < 0)):
                c.err(f"{what}.on.{k}: a number" + (" (0 or more)" if k == "deadband" else ""), m.at("on"), "bad-number")
                return None
        sign = 1 if d == "up" else -1
        lv.until = float(until) if until is not None else lv.crosses - sign * float(band)
        if sign * (lv.until - lv.crosses) > 0:
            c.err(f"{what}.on.until: below the level for a crossing up ({lv.until:g} > {lv.crosses:g}), above it for "
                  f"one down: where it is re-armed, back past it", m.at("on"), "bad-trigger")
            return None
    if not emits and raw.get("emits") is None:          # (emits: [] says its runs print none: nothing to say)
        from .load import Problem
        c.problems.append(Problem("finding", f"{what}.on: no emits: (the event types its runs say), so every event line "
                                  f"it prints is refused; list them, or emits: [] when it prints none",
                                  m.at("on"), "trigger-no-emits"))
    return Trigger([], {}, emits, MAX_AGE, most, level=lv)


def _types(v, empty: bool = False) -> list[str] | None:
    v = [v] if isinstance(v, str) else v
    if not isinstance(v, list) or (not v and not empty) or not all(isinstance(t, str) and TYPE.match(t) for t in v):
        return None
    return [str(t) for t in v]


def overlap(a: str, b: str) -> bool:
    """Whether two types (each exact, or a prefix ending in ``.*``) can name the same event."""
    pa, pb = a.endswith(".*"), b.endswith(".*")
    if pa and pb:
        return a[:-1].startswith(b[:-1]) or b[:-1].startswith(a[:-1])
    if pa or pb:
        p, t = (a, b) if pa else (b, a)
        return t.startswith(p[:-1])
    return a == b


def check(c, spec) -> None:
    """A block started by events runs a program or a prompt, is started by them alone (not by every:, cron: or items it
    takes), on types ergostat does not write itself; and no chain of such blocks leads back to where it began."""
    for b in spec.blocks.values():
        if b.on is None:
            continue
        what = f"block {b.name}.on"
        if b.type not in ("program", "ai", "emit"):
            c.err(f"{what}: only a program, an ai or an emit block is started by an event", b.where, "bad-trigger")
        elif (b.every and getattr(b, "resident", None) is None) or b.cron or b.takes:   # (a resident's every: is its
            #                                                         heartbeat: a turn on what stays unhandled)
            c.err(f"{what}: a block started by an event is started by it alone, not also by "
                  f"{'takes:' if b.takes else 'every: or cron:'}", b.where, "bad-trigger")
        elif b.on.goal is not None and b.params.get("emit") is None:
            c.err(f"{what}.missed: only a block that says an event (type: emit) is started by a goal's miss; a program or "
                  f"an ai block names the goal (goal: {b.on.goal}) and runs while it is missed", b.where, "bad-trigger")
        elif b.on.goal is not None and b.on.goal not in spec.goals:
            c.err(f"{what}.missed: {b.on.goal!r} is not a goal" + c.suggest(b.on.goal, spec.goals), b.where,
                  "unknown-ref")
        elif b.on.level is not None and b.on.level.of.name not in getattr(spec, f"{'stocks' if b.on.level.of.kind == 'stock' else 'auxiliaries'}"):
            table = spec.stocks if b.on.level.of.kind == "stock" else spec.auxiliaries
            c.err(f"{what}.{b.on.level.of.kind}: {b.on.level.of.name!r} is not a {b.on.level.of.kind}"
                  + c.suggest(b.on.level.of.name, table), b.where, "unknown-ref")
        elif (b.on.level is not None or b.on.after) and b.mode == "advise":
            c.err(f"{what}: an advised block is asked about each event as it comes; a level trigger or after: is not "
                  f"advised (gate it with goal: instead)", b.where, "bad-trigger")
        elif own := [t for t in [x for x in (b.on.events if b.on.goal is None else []) if x not in HEARD] + b.on.emits
                     if any(overlap(t, x + "*") for x in OWN)]:
            c.err(f"{what}: {', '.join(own)} is ergostat's own record ({', '.join(x + '*' for x in OWN)}): no block says "
                  f"it, so none is started by it (start it on an event a block says, named in that block's emits:)", b.where,
                  "bad-trigger")
        else:
            continue
        b.on = None
    emitted = {t for k in (getattr(spec, "items", None) or {}).values() for t in types_of(k)}
    for b in spec.blocks.values():                   # a type a materialization publishes (emit:) exists; one a letter off
        if b.on is None or not emitted:              # it is a typo (SPEC §5a, *Emitted events*)
            continue
        for t in b.on.events:
            if t in emitted or any(overlap(t, x) for x in emitted):
                continue
            near = difflib.get_close_matches(t, sorted(emitted), n=1, cutoff=0.8)
            if near:
                from .load import Problem
                c.problems.append(Problem("finding", f"block {b.name}.on: {t} is published by no materialization: did you "
                                          f"mean {near[0]} (its emit:)?", b.where, "unknown-event"))
    for cycle in loops(spec):
        c.err(f"block {cycle[0]}.on: its runs start themselves again, {' → '.join(cycle)} (each emits: a type the next "
              f"is on:); break the loop, or narrow a type", spec.blocks[cycle[0]].where, "trigger-loop")
        for n in cycle:
            spec.blocks[n].on = None


def loops(spec) -> list[list[str]]:
    """The cycles in the graph of blocks started by events (an edge from each to those its ``emits:`` can start;
    ``where:`` is not read, so any that might), one for each strongly connected part that has one, of any length."""
    on = {n: b.on for n, b in spec.blocks.items() if b.on is not None}
    starts = {n: t.events if t.level is None else sorted(fed_types(spec, t.level.of, t.level.direction) or ())
              for n, t in on.items()}
    nxt = {a: [b for b in on if any(overlap(x, y) for x in on[a].emits for y in starts[b])] for a in on}
    colour: dict[str, int] = {}                  # 1: on the path; 2: done
    out: list[list[str]] = []
    for root in on:
        if root in colour:
            continue
        path, stack = [root], [iter(nxt[root])]
        colour[root] = 1
        while stack:
            n = next(stack[-1], None)
            if n is None:
                colour[path.pop()] = 2
                stack.pop()
            elif colour.get(n) == 1:
                out.append(path[path.index(n):] + [n])
            elif n not in colour:
                colour[n] = 1
                path.append(n)
                stack.append(iter(nxt[n]))
    return out


def counted(spec, r) -> list:
    """The item sensors (``sensor: {materialization: ...}``) that count a stock or an auxiliary from events: read again as
    the record is written (engine ``_begin``), so a level on it moves as the events arrive, not at its every:."""
    table = spec.stocks if r.kind == "stock" else spec.auxiliaries if r.kind == "auxiliary" else {}
    x = table.get(r.name)
    return [s for s in (getattr(x, "sensors", None) or {}).values() if getattr(s, "items", None) is not None]


def fed_types(spec, r, direction: str | None = None, seen: frozenset = frozenset()) -> set[str] | None:
    """The event types that move a level counted from events the way it is watched (``up``: those that put an item in a
    state it counts, or make one; ``down``: those that take one out; None: either), each named literally by its
    materialization (``on:``, or ``type == 'x'`` in a kind of event's ``when``), through an auxiliary's equation too (either
    way: its sign is not read). None when none is known (a polled level, or a materialization that names none): no edge in
    the trigger graph, its runs bounded by the depth and the breaker alone."""
    out: set[str] = set()
    for s in counted(spec, r):
        out |= _moving(spec, s.items, direction)
    x = spec.auxiliaries.get(r.name) if r.kind == "auxiliary" else None
    eq = getattr(x, "equation", None)
    for t in (getattr(eq, "refs", None) or ()) if str(r) not in seen else ():
        from .ir import Ref
        q = Ref.parse(t)
        if q is not None and q.kind in ("stock", "auxiliary"):
            out |= fed_types(spec, Ref(q.kind, q.name), None, seen | {str(r)}) or set()
    return out or None


SETS = re.compile(r"set\(\s*['\"]([^'\"]+)['\"]\s*\)")
NAMED = re.compile(r"type\s*==\s*['\"]([^'\"]+)['\"]")


def _moving(spec, q: dict, direction: str | None) -> set[str]:
    """The types one item sensor's count is moved by, the way asked: by the state each sets (a count in some states), or
    any (a count in any state, a rate)."""
    from ..modelquery.rows import _said
    kind = (getattr(spec, "items", None) or {}).get(q.get("kind"))
    if kind is None:
        return set()
    states = set(q.get("state") or ()) if not (q.get("entering") or q.get("leaving")) else set()
    moves: list[tuple[str, str | None]] = list(kind.on.items()) if kind.handlers is None else []
    for ev in kind.kinds if kind.handlers is not None else ():
        st = ev.fields.get("state")
        to = SETS.search(_said(st)) if st is not None else None
        for t in NAMED.findall(_said(ev.when) if ev.when is not None else ""):
            moves.append((t, to.group(1) if to else None))
    out = set()
    for t, to in moves:
        if not TYPE.match(t):
            continue
        if direction is None or not states:
            out.add(t)
        elif (to in states if to is not None else True) == (direction == "up"):
            out.add(t)                               # (a type setting no state may make an item: up, to be safe)
    return out


def declared(b, t: str) -> bool:
    """Whether a block started by events may say an event of type ``t`` (its ``emits:``)."""
    return any(overlap(t, e) for e in b.on.emits)


def block_of(events, run: str | None) -> str | None:
    """The block whose run this is: read from the run's own ``agent.started`` (by its exact id), never from what the
    caller says of itself."""
    ev = events.get(run) if run else None
    return ev["item"] if ev and ev.get("id") == run and ev.get("type") == "agent.started" else None


def own(events, block: str) -> bool:
    """Whether this process is a run of ``block`` (``ERGOSTAT_RUN``): one that may not answer for it (SPEC §9.3)."""
    import os
    return block_of(events, os.environ.get("ERGOSTAT_RUN")) == block


def undeclared(spec, block: str | None, types) -> str | None:
    """Why a run of ``block`` may not record these types (``event --add`` from a run, SPEC §9.3), or None."""
    b = spec.blocks.get(block or "") if spec is not None else None
    bad = [t for t in types if b is not None and b.on is not None and not declared(b, str(t))]
    return f"{', '.join(bad)} is not among what {block} emits: (on.emits: {b.on.emits or 'none'})" if bad else None


class Triggers:
    """The blocks started by events, looked at each time the engine's loop wakes."""

    def __init__(self, eng):
        self.e = eng
        self.at: dict[str, int] = {}             # block → the seq of the last event it looked at
        self.asked: dict[str, dict] = {}         # advised block → its ask: the event, its lineage, seq, approved
        self.lines: dict[str, tuple] = {}        # event id → (depth, chain, known) of what led to it (looked up once)
        self.recent: dict[str, deque] = {}       # block → when its latest triggered runs started (its breaker)
        self.tripped: set[str] = set()
        self.pending: dict[str, list] = {}       # block with after: → its delayed runs waiting: [due, seq, event, delay]
        self.tries: dict[tuple, tuple] = {}      # (block, the event's item) → (its attempt, its due): backoff:
        self.rat: dict[str, int] = {}            # resident block → the seq its own wakes were looked for up to
        self.rwaiting: dict[str, dict] = {}      # resident block → a wake that came while it ran (it runs after)
        self.lv: dict[str, dict] = {}            # block with a level trigger → base, armed, at (its last run began)
        self.top = -1
        self.clock = time.time                   # (a test's own clock)
        self.lock = threading.Lock()             # the loop looks; answers and resets come from another thread

    def look(self) -> None:
        with self.lock:
            self._look()
            self._residents()

    # ---- a resident's own wakes: the owner's message routed to it, the Inbox's answer to its question

    WAKES = "ergostat.message.routed,ergostat.resident.answered"

    def _residents(self) -> None:
        """A resident (``resident:``) is woken by the owner's words as by its triggers: a message routed to it, or an
        answer to its ask, starts a run (``chat``, ``answer``) once it is not running or gated; what else waits is
        given in the same turn. Looked for only when the record grew or one is waiting."""
        e = self.e
        rs = [b for b in e.spec.blocks.values() if getattr(b, "resident", None) is not None and b.machine
              and e.own(f"block.{b.name}")]
        if not rs:
            return
        top = e.p.events.last_seq()
        for b in rs:
            at = self.rat.get(b.name)
            if at is None:                       # from its last run's start: what came while it was stopped wakes it
                last = e.p.events.query(n=1, item=b.name, type="agent.started")
                at = self.rat[b.name] = last[0]["seq"] if last else top
            if at >= top and b.name not in self.rwaiting:
                continue
            if self._gated(b):
                if at < top:
                    hit = self._resident_hit(b, at, top)
                    self.rat[b.name] = top
                    if hit is not None:
                        self.rwaiting[b.name] = hit
                continue
            hit = self.rwaiting.pop(b.name, None) or (self._resident_hit(b, at, top) if at < top else None)
            self.rat[b.name] = top
            if hit is not None and hit["type"] == "ergostat.message.routed" and not self._still_routed(hit.get("item")):
                hit = None                       # (the turn under way when it came took it)
            if hit is None:
                continue
            if b.on is not None and self.trip(b):
                self.rwaiting[b.name] = hit
                continue
            why = "chat" if hit["type"] == "ergostat.message.routed" else "answer"
            if self.e.start(b, why, extra={"event": dict(hit)}, cause=hit["id"]):
                self.recent.setdefault(b.name, deque()).append(self.clock())
            else:
                self.rwaiting[b.name] = hit

    def _resident_hit(self, b, at: int, top: int) -> dict | None:
        from ..resident import home, item_of
        mine = item_of(home(b))
        got = None
        for ev in self.e.p.events.query(n=None, type=self.WAKES, after_seq=at, before_seq=top + 1):
            d = ev.get("data") or {}
            if ev["type"] == "ergostat.resident.answered" and ev.get("item") == mine \
                    and (d.get("block") or b.name) == b.name:          # (a shared session's: the block it asked for)
                got = ev
            elif ev["type"] == "ergostat.message.routed" and any(
                    isinstance(t, dict) and t.get("block") == b.name and not t.get("finished")
                    for t in d.get("routed_to") or []) and self._still_routed(ev.get("item")):
                got = ev
        return got

    def _still_routed(self, mid) -> bool:
        """A message still waiting to be delivered (a turn under way when it came may have taken it already)."""
        from ..messages import record
        try:
            m = record.get(self.e.p, str(mid or ""))
        except Exception:
            return True
        return m is None or m.get("state") == "routed"

    def _look(self) -> None:
        e = self.e
        spec = e.spec                            # (its shard's blocks only: SPEC §9.8)
        blocks = [b for b in spec.blocks.values() if b.on is not None and b.on.level is None and b.machine
                  and e.own(f"block.{b.name}", spec)]
        if not blocks:
            return
        top = e.p.events.last_seq()
        if top == self.top:
            return                               # nothing new written since the last look
        self.top = top
        for b in blocks:
            if b.name not in self.at:
                self.at[b.name] = self.resume_delayed(b, top) if b.on.after else self.resume(b, top)
            ask = self.asked.get(b.name)
            if ask and b.mode != "advise":
                del self.asked[b.name]           # (no longer advised: what it asked about runs now)
            elif ask:
                if ask["approved"]:
                    self.approved(b, ask)        # approved, and not started yet: again
                continue                         # waiting for its ask's answer
            at = self.at[b.name]
            cmd, _ = e.command_of(b)
            if at >= top or (b.name in self.tripped and not b.on.after):
                continue
            if b.on.after:
                pass                             # (delayed: put on the record now; the gates are read as it falls due)
            elif b.name in e.running or b.name in e.held or e.stop.is_set() or (cmd is not None and not cmd):
                self.top = -1                    # running, or gated off: its events wait for the next look
                continue
            end, old, now, n = min(top, at + WINDOW), [], self.clock(), 0
            batch: list = []                     # a resident's: every event waiting, one run (resident/)
            for ev in e.p.events.query(n=None, type=",".join(b.on.events), item=b.on.goal, after_seq=at,
                                       before_seq=end + 1):
                if not matches(SimpleNamespace(fields=ev.get("data") or {}), b.on.where):
                    continue
                n += 1
                if n > LIMIT:
                    end = ev["seq"] - 1
                    break
                if ev["time"] < now - b.on.max_age:
                    old.append(ev["seq"])        # too old to act on: passed over, and said
                    continue
                line = self.lineage(ev.get("causedby"))
                if line[0] >= DEPTH:
                    self.stopped(b, ev, line)
                    continue
                if b.on.after:
                    if not self.delay(b, ev):
                        end = ev["seq"] - 1          # (as many waiting as it keeps: the rest wait in the record)
                        break
                    continue
                if getattr(b, "resident", None) is not None and b.mode != "advise":
                    batch.append((ev, line))     # (taken together below, as one run)
                    continue
                if self.trip(b):
                    end = ev["seq"] - 1
                elif b.mode == "advise":
                    self.ask(b, ev, line)
                    end = ev["seq"] - 1
                else:
                    end = ev["seq"] if self.run(b, ev, line, "event") else ev["seq"] - 1
                break
            if batch:                            # a resident: what waited since its last run, as one turn
                ev, line = batch[-1]
                if self.trip(b):
                    end = batch[0][0]["seq"] - 1
                elif not self.run(b, ev, line, "event", {"events": [dict(x) for x, _ in batch]}):
                    end = batch[0][0]["seq"] - 1
            if old:
                e.p.events.add("trigger.skipped", item=b.name, source=SOURCE,
                               data={"events": len(old), "first": old[0], "last": old[-1], "max_age": b.on.max_age})
                e.say(f"{b.name}: {len(old)} event(s) older than its max-age passed over")
            self.at[b.name] = end
            if end < top:
                self.top = -1                    # more to look at: the next look reads on

    # ---- after: (a delay) and the level triggers, looked at on each round of the engine's loop

    def timed(self) -> None:
        """The delayed runs fallen due, and the level triggers: each round of the loop (it wakes at least every 0.2 s,
        and at once on a write to the record or a pass). Nothing here runs a block that nothing moved: a delay runs only
        for an event it put on the record, a level trigger only on a move of its level (or its heartbeat, when it moved
        at all)."""
        with self.lock:
            self._due()
            self._levels()

    def _gated(self, b) -> bool:
        e = self.e
        cmd, _ = e.command_of(b)
        return b.name in e.running or b.name in e.held or e.stop.is_set() or (cmd is not None and not cmd) \
            or b.name in self.tripped

    def delay(self, b, ev: dict) -> bool:
        """One event's run, put off by ``after:`` (grown by ``backoff:`` for its item again), kept on the record
        (``trigger.delayed``: when it falls due) so a restart resumes it. False: as many wait as it keeps."""
        q = self.pending.setdefault(b.name, [])
        if len(q) >= PENDING:
            return False
        key = str(ev.get("item") or ev["type"])
        wait, attempt = float(b.on.after), 1
        if b.on.backoff:
            f, cap = b.on.backoff
            prev = self.tries.get((b.name, key))
            if prev is not None and ev["time"] - prev[1] <= cap:
                attempt = prev[0] + 1            # the same item again, within its cap of its last: longer
            wait = min(wait * f ** (attempt - 1), cap)
            if len(self.tries) > 10000:
                self.tries = {k: v for k, v in self.tries.items() if v[1] > ev["time"] - cap}
            self.tries[(b.name, key)] = (attempt, ev["time"] + wait)
        due = float(ev["time"]) + wait
        d = {"after": wait, "due": due, **({"attempt": attempt, "key": key} if b.on.backoff else {})}
        self.e.p.events.add("trigger.delayed", item=b.name, source=SOURCE, causedby=ev["id"],
                            data={"event": ev["id"], "event_type": ev["type"], "event_seq": ev["seq"], **d})
        q.append([due, ev["seq"], ev, d])
        return True

    def _due(self) -> None:
        e, now = self.e, self.clock()
        for name, q in list(self.pending.items()):
            b = e.spec.blocks.get(name)
            if b is None or b.on is None or not b.on.after or not b.machine:
                del self.pending[name]           # (gone from the model, or no longer delayed: what waited goes)
                continue
            if not q:
                continue
            q.sort(key=lambda x: (x[0], x[1]))
            due, _, ev, d = q[0]
            if due > now or self._gated(b) or not e.own(f"block.{b.name}"):
                continue
            line = self.lineage(ev.get("causedby"))
            if line[0] >= DEPTH:
                self.stopped(b, ev, line)
                q.pop(0)
                continue
            if self.trip(b):
                continue
            if self.run(b, ev, line, "delay", {"delay": d}):
                q.pop(0)

    def resume_delayed(self, b, top: int) -> int:
        """Where a delayed block's events are read from when ergostat starts, and its delayed runs not yet run: from its
        ``trigger.delayed`` (each event put off) and its runs' ``agent.started`` (each one run), read back."""
        after = self.resume(b, top)
        got = self.e.p.events.query(n=PENDING, item=b.name, type="trigger.delayed")
        if not got:
            return after
        ran = {(x.get("data") or {}).get("event_seq")
               for x in self.e.p.events.query(n=2 * PENDING, item=b.name, type="agent.started")}
        q, cur = self.pending.setdefault(b.name, []), -1
        for x in got:
            d = x.get("data") or {}
            seq = d.get("event_seq")
            if not isinstance(seq, int):
                continue
            cur = max(cur, seq)
            if d.get("key") is not None and d.get("attempt") is not None:
                self.tries[(b.name, str(d["key"]))] = (int(d["attempt"]), float(d.get("due") or 0))
            if seq in ran or any(y[1] == seq for y in q):
                continue
            ev = self.e.p.events.get(d.get("event") or "")
            if ev is not None and ev.get("id") == d.get("event"):
                q.append([float(d.get("due") or 0), seq, ev, {k: d[k] for k in ("after", "due", "attempt", "key")
                                                              if k in d}])
        return max(cur, after if after != top else -1) if cur >= 0 else after

    def _levels(self) -> None:
        e, now = self.e, self.clock()
        from ..library import bounds
        for b in e.spec.blocks.values():
            lv = b.on.level if b.on is not None else None
            if lv is None or not b.machine or not e.own(f"block.{b.name}"):
                continue
            v = e.get(lv.of)
            if v is None:
                continue                         # not measured yet: nothing to move from
            st = self.lv.get(b.name)
            if st is None:
                st = self.lv[b.name] = self.level_resume(b, v, now)
            sign = 1.0 if lv.direction == "up" else -1.0
            why = None
            if lv.by is not None:
                if sign * (v - st["base"]) >= lv.by:
                    why = "level"
                elif lv.at_most is not None and now - st["at"] >= lv.at_most and v != st["base"]:
                    why = "heartbeat"
            else:
                past = sign * (v - lv.crosses) >= 0
                if not st["armed"] and sign * (v - lv.until) <= 0 and not (lv.until == lv.crosses and past):
                    st["armed"] = True           # back past its re-arm point: the next crossing runs it
                if st["armed"] and past:
                    why = "level"
                elif not st["armed"] and past and lv.at_most is not None and now - st["at"] >= lv.at_most:
                    why = "heartbeat"            # still past it, that long after its run: again
            if why is None or self._gated(b):
                continue
            if bounds.untrusted_block(e.spec, b.name, b.untrusted) and now - st["at"] < bounds.UNTRUSTED_EVERY:
                continue                         # an untrusted library's: never more often than its floor
            cause, line = self.level_cause(b)
            info = {"of": str(lv.of), "value": v, "from": st["base"], "why": why}
            if line[0] >= DEPTH:
                e.p.events.add("trigger.stopped", item=b.name, source=SOURCE, causedby=cause,
                               data={"level": info, "chain": line[1], "depth": line[0], "most": DEPTH})
                e.say(f"{b.name}: not started by {lv.of} at {v:g}: {line[0]} triggered runs in a row led to it "
                      f"({' → '.join(line[1])}), {DEPTH} at most")
                st.update(base=v, armed=False if lv.crosses is not None else st["armed"], at=now)
                continue
            if self.trip(b):
                continue
            depth, chain, known = line
            lin = {"depth": depth + 1, "chain": [*chain, b.name][-CHAIN:], **({} if known else {"unknown": True})}
            if e.start(b, why, extra={"level": info, "lineage": lin}, cause=cause):
                self.recent.setdefault(b.name, deque()).append(self.clock())
                st.update(base=v, at=now, armed=False if lv.crosses is not None else st["armed"])

    def level_resume(self, b, v: float, now: float) -> dict:
        """A level trigger's state when ergostat starts: from its newest run's ``agent.started`` (the level it ran at,
        when), else from now (a crossing armed: a level already past it when first seen runs it once)."""
        last = self.resume_tripped(b)
        if last is not None and isinstance((last.get("data") or {}).get("level"), dict):
            d = last["data"]["level"]
            base = d.get("value")
            return {"base": float(base) if isinstance(base, int | float) else v, "at": float(last["time"]),
                    "armed": False}
        return {"base": v, "at": now, "armed": True}

    def resume_tripped(self, b) -> dict | None:
        last = self.e.p.events.query(n=1, item=b.name, type="trigger.tripped,trigger.reset")
        if last and last[0]["type"] == "trigger.tripped":
            self.tripped.add(b.name)
        run = self.e.p.events.query(n=1, item=b.name, type="agent.started")
        return run[0] if run else None

    def level_cause(self, b) -> tuple[str | None, tuple]:
        """What a level run is caused by, and the line of runs that led to it: the newest event of the types its
        level is counted from (by an indexed lookup), so a loop through its own count is counted, as an event
        trigger's is; a polled level, or one whose types are not known, begins afresh, as a measurement does (the
        breaker still holds)."""
        kept = self.e.spec.lookups().kept
        k = f"triggers.fed.{b.name}"
        if k not in kept:
            kept[k] = sorted(fed_types(self.e.spec, b.on.level.of, b.on.level.direction) or ())
        types = kept[k]
        if not types:
            return None, (0, [], True)
        got = self.e.p.events.query(n=1, type=",".join(types))
        if not got:
            return None, (0, [], True)
        return got[0]["id"], self.lineage(got[0].get("causedby"))

    def run(self, b, ev: dict, line: tuple, why: str, more: dict | None = None) -> bool:
        depth, chain, known = line
        lin = {"depth": depth + 1, "chain": [*chain, b.name][-CHAIN:], **({} if known else {"unknown": True})}
        if not self.e.start(b, why, extra={"event": dict(ev), "lineage": lin, **(more or {})}, cause=ev["id"]):
            return False
        self.recent.setdefault(b.name, deque()).append(self.clock())
        return True

    def lineage(self, cid: str | None) -> tuple[int, list, bool]:
        """(depth, chain, known) of what led to an event caused by ``cid``: from the run among its causes (its
        ``agent.started`` carries them), found by an exact id lookup of each, ``HOPS`` at most; a goal's crossing begins
        afresh; a cause not found, or too far back, is not known (its depth counted 0, the breaker still holds)."""
        ids, got = [], (0, [], True)
        while cid:
            if len(ids) >= HOPS:
                got = (0, [], False)             # too far back: not known
                break
            if cid in self.lines:
                got = self.lines[cid]
                break
            c = self.e.p.events.get(cid)
            if c is None:
                got = (0, [], False)
                break
            ids.append(cid)
            d = c.get("data") or {}
            if c.get("type") == "agent.started":
                got = (int(d.get("depth") or 0), list(d.get("chain") or []), not d.get("unknown"))
                break
            if str(c.get("type")).startswith("loop."):
                break                            # a goal's crossing: a control loop, paced by its readings
            cid = c.get("causedby")
        if len(self.lines) > 10000:
            self.lines.clear()
        for i in ids:
            self.lines[i] = got
        return got

    def of_run(self, b, ctx: dict, cause: str | None) -> dict:
        """What a run's ``agent.started`` carries of what led to it (SPEC §9.3): given, for a run started by an event;
        else inherited from its cause, whatever started it."""
        if isinstance(ctx.get("lineage"), dict):
            return ctx["lineage"]
        if not cause:
            return {}
        depth, chain, known = self.lineage(cause)
        return {"depth": depth, "chain": [*chain, b.name][-CHAIN:], **({} if known else {"unknown": True})}

    def trip(self, b) -> bool:
        """Its breaker: tripped by more than ``most`` triggered runs in a minute, recorded and asked about once."""
        q = self.recent.setdefault(b.name, deque())
        while q and q[0] < self.clock() - 60.0:
            q.popleft()
        if len(q) < b.on.most:
            return False
        self.tripped.add(b.name)
        self.e.p.events.add("trigger.tripped", item=b.name, source=SOURCE, data={"runs": len(q), "most": b.on.most,
                                                                                  "window": 60.0})
        self.e.say(f"{b.name}: {len(q)} runs from events in a minute: its breaker tripped; no more until it is reset "
                   f"(ergostat block {b.name} --reset, or the inbox)")
        return True

    def reset(self, name: str) -> None:
        with self.lock:
            self.tripped.discard(name)
            self.recent.pop(name, None)
            self.top = -1
        self.e.wake.set()

    def stopped(self, b, ev: dict, line: tuple) -> None:
        self.e.p.events.add("trigger.stopped", item=b.name, source=SOURCE, causedby=ev["id"],
                            data={"event": ev["id"], "chain": line[1], "depth": line[0], "most": DEPTH})
        self.e.say(f"{b.name}: not started by {ev['type']} ({ev['id'][:8]}): {line[0]} triggered runs in a row led "
                   f"to it ({' → '.join(line[1])}), {DEPTH} at most")

    def ask(self, b, ev: dict, line: tuple) -> None:
        got = self.e.p.events.add("block.advised", item=b.name, source=SOURCE, causedby=ev["id"],
                                  data={"event": ev["id"], "event_type": ev["type"], "event_seq": ev["seq"],
                                        "how": f"ergostat block {b.name} --approve"})
        self.asked[b.name] = {"event": ev, "line": line, "seq": got["seq"], "approved": False}
        self.e.say(f"{b.name}: advised, waiting for approval (event {ev['type']} {ev['id'][:8]})")

    def answered(self, b, approved: bool, ask: int | None) -> None:
        """The owner's answer to its ask (``ask``: the seq of the ``block.advised`` it answers; another is stale and
        changes nothing): approved, it runs on that event (and keeps trying until it starts); denied, the next."""
        with self.lock:
            got = self.asked.get(b.name)
            if got is None or ask != got["seq"]:
                self.e.say(f"{b.name}: an answer to an ask that is not waiting ({ask}); nothing changes")
                return
            if approved:
                got["approved"] = True
                self.approved(b, got)
            else:
                del self.asked[b.name]
                self.at[b.name], self.top = got["event"]["seq"], -1
        self.e.wake.set()

    def approved(self, b, got: dict) -> None:
        if self.run(b, got["event"], got["line"], "approved"):
            del self.asked[b.name]
            self.at[b.name], self.top = got["event"]["seq"], -1
        else:
            self.top = -1                        # (it could not start now: the next look tries again)

    def resume(self, b, top: int) -> int:
        """Where a block's events are read from when ergostat starts: after the event its newest run (or denied ask) was
        for; an ask not answered stands (not asked again), and one approved and never run runs; else from now. Its
        breaker stays tripped until reset."""
        last = self.e.p.events.query(n=1, item=b.name, type="trigger.tripped,trigger.reset")
        if last and last[0]["type"] == "trigger.tripped":
            self.tripped.add(b.name)
        answers: dict = {}
        for x in reversed(self.e.p.events.query(n=50, item=b.name,
                                                type="agent.started,block.advised,block.approved,block.denied")):
            d = x.get("data") or {}
            if x["type"] in ("block.approved", "block.denied"):
                answers.setdefault(d.get("ask"), x["type"])
                continue
            if not isinstance(d.get("event_seq"), int):
                continue
            if x["type"] == "agent.started":
                return d["event_seq"]
            said = answers.get(x["seq"])
            ev = self.e.p.events.get(d.get("event") or "") if said != "block.denied" else None
            if ev is None:
                return d["event_seq"]            # denied (or its event is gone): the next
            self.asked[b.name] = {"event": ev, "line": self.lineage(ev.get("causedby")), "seq": x["seq"],
                                  "approved": said == "block.approved"}
            return d["event_seq"] - 1
        return top
