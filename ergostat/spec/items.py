"""Items (SPEC §5a): the record materialized into things with an id, a kind, a state and fields.

An item is every event about one id (``github/pull_request/4231``), replayed in order: each event is
a changeset folded into the item's document, its ``fields`` (a JSON Patch, a whole new document, or
``data`` folded by the kind's rules: ``changes``), and every change is kept, per path, with the
event that made it (``history``). An event whose type the kind maps to a state moves the item to
that state. An item starts in its kind's first state. Ids have a
``/`` in them; ergostat's own events, which are about parts (``inbox-short``), never do, so the two
never mix.

A stock may be measured by counting items (in some states, matching some fields), and a flow by
the rate at which items enter or leave a state: the record is the instrument."""

from __future__ import annotations

import copy
import json
import time
from dataclasses import dataclass, field

from .. import operating
from ..leases import PREFIX as LEASE_PREFIX
from ..leases import fold as lease_fold
from ..operating import KIND as OPERATING
from .changes import fold_event, form_of
from .handlers import Every, apply_event, own_time
from .ir import DEAD, LEASED, ItemKind, Sensor, Spec

REOPENED = "ergostat.item.reopened"   # any item moved back, by ergostat, to a state its data names (SPEC §12h)
JOINED = "ergostat.item.joined"       # a parent moved on by its kind's join: to the state its data names (SPEC §5a)
TRANSCRIPT_TYPES = "claude.*"     # a Claude Code transcript, line by line (transcripts.py): left out unless asked for
SNAPSHOT = "ergostat.item.snapshot"    # an item's older events, folded into one (rollup.py): its document as a set
LISTED = 500                           # the most items one listing carries; page through with offset
TEXT_MOST = 65_536                     # characters of an item's text a search reads (text_of): words past them are not
SEARCH_WORDS = 8                       # the most words one search may hold


@dataclass
class Item:
    id: str
    kind: str | None
    state: str | None = None
    fields: dict = field(default_factory=dict)
    first: float = 0.0
    last: float = 0.0
    entered: float = 0.0             # when it came into its state
    n: int = 0
    latest: str = ""                 # the latest event's type
    moves: list[dict] = field(default_factory=list)   # {time, from, to, event, type}
    changes: list[dict] = field(default_factory=list)  # {time, event, type, form, op, path, before, after, rule}, when kept
    refused: list[dict] = field(default_factory=list)  # {time, event, type, form, why}: changesets that did not apply
    rolled: int = 0                  # a transcript's lines rolled into its snapshot, when they are not folded
    acc: dict = field(default_factory=dict)   # field -> its aggregate's running state (changes.aggregate): never shown
    late: list[dict] = field(default_factory=list)   # states delivered late (older than its state): placed by passed()
    redone: bool = False             # a late state placed among its moves: its moves before this fold changed

    def as_dict(self, moves: bool = False, history: bool = False) -> dict:
        d = {"id": self.id, "materialization": self.kind, "state": self.state, "fields": self.fields, "first": self.first,
             "last": self.last, "entered": self.entered, "events": self.n, "latest": self.latest}
        if moves:
            d["moves"] = self.moves
        if history:
            d["history"] = self.history()
            d["refused"] = self.refused
        return d

    def history(self, path: str | None = None) -> dict[str, list[dict]]:
        """Each field's changes, oldest first, keyed by the field (a change deeper in it, at its own
        path, is the field's too); ``""`` for changes to the whole document."""
        out: dict[str, list[dict]] = {}
        for c in self.changes:
            top = field_of(c["path"])
            if path is None or top == path:
                out.setdefault(top, []).append(c)
        return out


def field_of(path: str) -> str:
    """The top-level field a JSON Pointer is in."""
    if not path:
        return ""
    return path[1:].split("/", 1)[0].replace("~1", "/").replace("~0", "~")


def materializations_of(spec: Spec, id: str, open: bool = False) -> list[ItemKind]:
    """Every materialization that matches ``id`` (SPEC §5a): each folds its events into an item of its own. An event has no
    materialization; a materialization is a way of looking at a set of events. ``open``: and those whose items no id glob tells
    (``ItemKind.open``), which may have it."""
    return [k for k in (getattr(spec, "items", None) or {}).values() if k.matches(id) or (open and k.open)]


def materialization(spec: Spec, id: str, name: str | None = None) -> ItemKind | None:
    """The materialization ``name`` when it matches ``id`` (else None). With no name, for a caller with no materialization in
    its context (a part of ergostat reading an item of its own by id): the first in the model's order that matches.
    Whatever acts on a materialization's items names the materialization (a block's ``takes:``, a sensor's, a relation's)."""
    if name is not None:
        k = (getattr(spec, "items", None) or {}).get(name)
        return k if k is not None and (k.open or k.matches(id)) else None
    return next(iter(materializations_of(spec, id)), None)


def materialization_holding(events, spec: Spec, id: str) -> ItemKind | None:
    """The materialization of item ``id`` for a caller that has only the id (a model query's ``item I``): ``materialization``'s,
    else the first materialization keyed by its events' data (no id glob tells its items: ``ItemKind.open``) whose items the
    item index holds ``id`` among. An object a workbench materialization keys (``i-0abc``) has no prefix that names it."""
    k = materialization(spec, id, None)
    if k is not None:
        return k
    opened = [k for k in (getattr(spec, "items", None) or {}).values() if k.open]
    ix = _index(events, spec, False) if opened else None
    if ix is None:
        return None
    with ix.snapshot():
        return next((k for k in opened if ix.known(k.name) != -1 and ix.items(k.name, ids=[id], moves=False)), None)


def routes(spec: Spec, e: dict, left: list | None = None, every: list | None = None) -> list[tuple]:
    """Every (materialization, item) event ``e`` folds into (SPEC §5a): each materialization that reads it (``match:``), into the
    item its ``key:`` names; ``(None, id)`` when none reads it and it is about an item (an id with a ``/``). ``left``:
    each materialization that reads it and no kind of event of which takes it (its remainder) is added to it. ``every``:
    each materialization it is a broadcast of (``every()`` in its key: no item named, every one it reaches) is added to it,
    for the caller to fold into the items it knows."""
    out, read = [], False
    from .runitems import MARK, RUN
    if str(e.get("item") or "").startswith(RUN + "/"):     # a run's: only what is derived from its block's events
        k = (getattr(spec, "items", None) or {}).get(RUN)
        return [(k, e["item"])] if k is not None and e.get(MARK) else []
    from . import episodeitems as eps
    if str(e.get("item") or "").startswith(eps.EPISODE + "/"):   # an episode's: only what is derived (episodeitems.py)
        k = (getattr(spec, "items", None) or {}).get(eps.EPISODE)
        return [(k, e["item"])] if k is not None and e.get(eps.MARK) else []
    from . import modelitems
    if (own := modelitems.ours(e.get("item"))) is not None:  # a goal's or agent's: only its readings (modelitems.py)
        k = (getattr(spec, "items", None) or {}).get(own)
        return [(k, e["item"])] if k is not None and e.get(modelitems.MARK) else []
    for k in (getattr(spec, "items", None) or {}).values():
        if k.reads(e):
            read = True
            keys = k.keys_of(e)
            for key in keys:
                out.append((k, key))
            if isinstance(keys, Every):
                if every is not None:
                    every.append(k)
                continue
            if not keys and left is not None and k.left_over(e):
                left.append(k)
    if not read and "/" in str(e.get("item") or "") and not str(e.get("source") or "").startswith("materialization:"):
        out.append((None, e["item"]))
    return out


def reads_all(spec: Spec) -> bool:
    """Whether some materialization keys its items by something other than the events' own item: the record's every event
    is read for it, not only those about an item."""
    return any(not k.by_item for k in (getattr(spec, "items", None) or {}).values())


def events_for(events, k: ItemKind | None, id: str, until: float | None = None, skip=(), spec=None) -> list[dict]:
    """The events materialization ``k`` folds into its item ``id`` (``None``: every event about the id), oldest first.
    ``spec``: the model, for a goal's or agent's readings (what it says of them)."""
    from .runitems import RUN, events_of
    if k is not None and k.name == RUN:                      # a run's: derived from its block's events (runitems.py)
        return events_of(events, id, until)
    from . import episodeitems as eps
    if k is not None and k.name == eps.EPISODE:              # an episode's: its one event, derived (episodeitems.py)
        return eps.events_of(events, id, until)
    from . import modelitems
    if k is not None and k.name in (modelitems.GOAL, modelitems.AGENT):   # a goal's or agent's (modelitems.py)
        return modelitems.events_of(events, spec, id, until)
    if k is None or k.by_item:
        evs = events.query(n=None, item=id, until=until, skip=skip)
        return evs if k is None or (k.query is None and k.handlers is None) else \
            [e for e in evs if k.reads(e) and id in k.keys_of(e)]
    ix = _index(events, spec, asks_transcript([k])) if spec is not None else None
    if ix is not None:                     # its events through the item index (each by its id): never the record whole
        with ix.snapshot():
            ids = ix.event_ids(k.name, id)
        if ids is not None:
            by = events.get_many(ids) if hasattr(events, "get_many") else {i: events.get(i) for i in ids}
            got = [by[i] for i in ids if by.get(i) is not None]          # (in the record's order, as the index keeps them)
            return [e for e in got if (until is None or e["time"] <= until) and not _skipped(e["type"], skip)]
    return [e for e in events.query(n=None, until=until, skip=skip) if k.reads(e) and id in k.keys_of(e)]


def _skipped(type_: str, skip) -> bool:
    """Whether ``events.query``'s ``skip`` leaves an event of this type out (a type, or a prefix ending ``*``)."""
    import fnmatch
    return any(fnmatch.fnmatchcase(type_, s) for s in skip or ())


def rollup_of(e: dict, kind: str | None) -> tuple[dict, dict]:
    """A snapshot's roll-up and document for materialization ``kind``: an id several materializations fold keeps each one's fold
    (``rollup.materializations``, beside the first's, at its top)."""
    r = (e.get("data") or {}).get("rollup") or {}
    mine = (r.get("materializations") or {}).get(kind) if kind else None
    return (mine, mine.get("set") or {}) if mine is not None else (r, e.get("set") or {})


def _for(e: dict, key: str, kind) -> bool:
    """Whether ergostat's move of an item (``reopened``, ``joined``) is this materialization's: it names the materialization it
    moves (``materialization``), and the others that see the id stay where they are; one naming none moves each."""
    d = (e.get("data") or {}).get(key) if isinstance(e.get("data"), dict) else None
    named = d.get("materialization") if isinstance(d, dict) else None
    return named is None or named == kind.name


def restore(it: Item, e: dict, history: bool = False, transcript: bool = True) -> None:
    """A snapshot (``rollup.py``): the item as it stood after every event it replaced (it takes the
    place of all of them, so it is the first thing folded). Its document is a ``set``, the whole
    document at once; the rest of what the fold keeps (state, moves, counts, what was refused, each
    field's history summarised) is in its ``rollup``. Where a transcript's lines were rolled up too,
    the fold with them is kept beside the one without (``rollup.transcript``), and a fold that reads
    a transcript takes that one."""
    r, doc = rollup_of(e, it.kind)
    lines = ((e.get("data") or {}).get("rollup") or {}).get("lines", 0)
    if transcript and r.get("transcript"):
        r = r["transcript"]
        doc = r.get("set") or {}
    it.fields = copy.deepcopy(doc)
    it.moves = [dict(m) for m in r.get("moves") or []]
    it.state, it.entered = r.get("state"), r.get("entered", e["time"])
    it.first, it.last = r.get("first", e["time"]), r.get("last", e["time"])
    it.n, it.latest = r.get("n", 1), r.get("latest", e["type"])
    it.refused = [dict(x) for x in r.get("refused") or []]
    it.rolled = 0 if transcript else lines
    it.acc = copy.deepcopy(r.get("acc") or {})      # its aggregates' running state, so they go on as they were
    if history:
        for f, h in (r.get("fields") or {}).items():
            it.changes.append({"time": h["last"]["time"], "event": e["id"], "type": SNAPSHOT, "form": "set", "op": "rolled up",
                               "path": "/" + f.replace("~", "~0").replace("/", "~1") if f else "", "before": None,
                               "after": it.fields.get(f), "count": h["changes"], "first": h["first"], "last": h["last"]})


def taken_from(it: Item) -> str | None:
    """The state a leased item was taken from (its lease's ``back``), None when it is not ``leased``: a move out of the
    lease's hold is recorded from it too (``back`` on the move, SPEC §9.5), and a ``from:`` reads it."""
    if it.state != LEASED:
        return None
    lease = it.fields.get("lease")
    back = lease.get("back") if isinstance(lease, dict) else None
    return back if isinstance(back, str) and back != LEASED else None


def moves_as_from(it: Item, e: dict) -> str | None:
    """The state a ``moves-from:`` guard reads ``e`` as moving ``it`` out of, when ``it`` is leased: the state it was
    taken at, for an event its lease's run caused or no run did (a person's, a webhook's); None for one another run
    caused (an item being worked is not another run's to move: repair's ``superseded`` of a failure being fixed)."""
    run = e.get("causedby")
    if run:
        lease = it.fields.get("lease")
        if not isinstance(lease, dict) or run != lease.get("holder"):
            return None
    return taken_from(it)


def _move(it: Item, at: float, to: str, e: dict) -> dict:
    """A move of ``it`` to ``to`` by event ``e``: from its state, and, out of a lease's hold, the state it was taken
    from (``back``: a flow ``entering: S, from: P`` counts an item taken at P and moved on to S)."""
    m = {"time": at, "from": it.state, "to": to, "event": e["id"], "type": e["type"], "source": e.get("source")}
    back = taken_from(it)
    if back is not None and to != LEASED:
        m["back"] = back
    return m


def fold(id: str, events: list[dict], kind: ItemKind | None, history: bool = False, it: Item | None = None,
         transcript: bool = True) -> Item:
    """One item from its events, oldest first: each event's changeset folded into its fields in
    turn, and, with ``history``, every change kept (or ``it``, folded further with what came after).
    ``transcript``: whether these events include its transcript's lines (a snapshot holds both folds)."""
    it = it or Item(id, kind.name if kind else None)
    rules = kind.fold if kind else {}
    timed = getattr(kind, "own_time", None) is not None     # its events' own time (``time:``): moves and stays by it
    bounds = kind.bounds if kind else None
    for e in events:
        if e["type"] == SNAPSHOT:
            restore(it, e, history, transcript)
            continue
        if kind is not None and kind.sealed and not e["type"].startswith("ergostat.") and not (
                isinstance(kind.sealed, tuple) and e["type"] in kind.sealed and e.get("source") == "ergostat"):
            it.refused.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": "sealed",
                               "why": f"only ergostat writes a {kind.name}"})    # (SPEC §12r: M1)
            continue
        if kind is not None and e["type"] in getattr(kind, "quiet_from", ()) \
                and it.n and it.state not in kind.moves_from.get(e["type"], (it.state,)) \
                and moves_as_from(it, e) not in kind.moves_from.get(e["type"], ()):
            continue                                         # a reading that moves only from those states: passed over whole
        if kind is not None and kind.handlers is not None and kind.passes_over(it, e):
            continue                                         # a broadcast that does not reach it (every(), SPEC §5a)
        seen = it.n                                          # its events before this one: the count a reader saw
        at = own_time(kind, e) if timed and form_of(e) == "data" else e["time"]    # when it happened: its moves' time
        at = at if isinstance(at, (int, float)) else e["time"]
        if not it.n:
            it.first = e["time"]
            if kind and kind.states:                 # it arrives: a move into its first state, counted like any other
                it.state, it.entered = kind.states[0], at
                it.moves.append({"time": at, "from": None, "to": it.state, "event": e["id"], "type": e["type"],
                               "source": e.get("source")})
        it.n += 1
        it.last = max(it.last, e["time"])
        it.latest = e["type"]
        if kind is not None and e["type"] in kind.if_unchanged:     # written from a reading of the item (SPEC §5a)
            data = e.get("data") if isinstance(e.get("data"), dict) else {}
            read = data.get("read")
            if type(read) is not int or read != seen:          # changed since it was read, or not said: nothing applies
                why = f"written from the item at {read!r} events, and it had {seen}: ignored"
                it.refused.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": "read", "why": why})
                if history:
                    it.changes.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": "read",
                                       "op": "refused", "path": "", "before": None, "after": None, "why": why})
                continue
            e = {**e, "data": {k: v for k, v in data.items() if k != "read"}}
        if e["type"].startswith(LEASE_PREFIX):             # a lease taken, renewed, ended (SPEC §9.5): ergostat's own
            if not lease_fold.ours(it, e, kind):            # (another materialization's lease on the same id)
                continue
            to, why = lease_fold.apply(it, e, kind, history)
            if why is not None:
                it.refused.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": "lease", "why": why})
                if history:
                    it.changes.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": "lease",
                                       "op": "refused", "path": "", "before": None, "after": None, "why": why})
            elif to and to != it.state:
                it.moves.append(_move(it, e["time"], to, e))
                it.state, it.entered = to, e["time"]
            continue
        if kind is not None and kind.name == OPERATING:      # an operating state entered or left (SPEC §9.5): ergostat's own
            why = operating.apply(it, e)
            if why is not None:
                it.refused.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": "operating", "why": why})
            continue
        lease = it.fields.get("lease")
        if not isinstance(lease, dict):                     # only an item's own lease is ergostat's (a workspace's
            lease = None                                     # or an action's `lease` is a fencing number: plain data)
        why = lease_fold.fenced(it, e) if lease is not None else None
        if why is not None:                                  # a run whose lease ended: what it says is refused
            it.refused.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": form_of(e), "why": why})
            if history:
                it.changes.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": form_of(e),
                                   "op": "refused", "path": "", "before": None, "after": None, "why": why})
            continue
        handled = kind is not None and kind.handlers is not None and form_of(e) == "data"
        rule_of: dict = {}
        moved_to = None
        taken = e["type"]                                    # what moves-from names: its kind of event (else type)
        if handled:                                          # the materialization's handlers (handlers.py, SPEC §5a)
            done5, why, moved_to, taken = apply_event(kind, it, e)
            done = [d[:4] for d in done5]
            rule_of = {d[1]: d[4] for d in done5}
        else:
            done, why = fold_event(it.fields, e, rules, bounds, it.acc)
        if lease is not None and it.fields.get("lease") is not lease:   # the lease is ergostat's: no event's data replaces it
            it.fields["lease"] = lease
        if why is not None:
            it.refused.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": form_of(e), "why": why})
            if history:
                it.changes.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": form_of(e),
                                   "op": "refused", "path": "", "before": None, "after": None, "why": why})
        elif history and done:
            form = form_of(e)
            for op, path, before, after in done:
                c = {"time": e["time"], "event": e["id"], "type": e["type"], "form": form, "op": op, "path": path,
                     "before": before, "after": after}
                if form == "data":
                    c["rule"] = rule_of.get(path) or rules.get(field_of(path), "replace")
                it.changes.append(c)
        to = (moved_to if handled else kind.on.get(e["type"])) if kind else None
        if e["type"] == REOPENED and kind and kind.states and _for(e, "reopened", kind):   # reopened: back to the state
            want = ((e.get("data") or {}).get("reopened") or {}).get("to")             # it names (else the first)
            to = want if want in kind.states else kind.states[0]
        if e["type"] == JOINED and kind and kind.states and _for(e, "joined", kind):
            want = ((e.get("data") or {}).get("joined") or {}).get("to")      # only forward: a parent past it stays
            ahead = it.state not in kind.states or kind.states.index(it.state) < kind.states.index(want) \
                if want in kind.states else False
            to = want if ahead else None
        if why is not None and form_of(e) in ("patch", "set"):   # a refused patch or set moves nothing either: its
            to = None                                            # `test` is a precondition of the whole event (§5a)
        if to and to != it.state and kind and it.state not in kind.moves_from.get(taken, (it.state,)) \
                and moves_as_from(it, e) not in kind.moves_from.get(taken, ()):        # (leased: from where it was taken)
            why = f"moves only from {', '.join(kind.moves_from[taken])}, not from {it.state}: ignored"
            it.refused.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": "from", "why": why})
            if history:
                it.changes.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": "from",
                                   "op": "refused", "path": "", "before": None, "after": None, "why": why})
            to = None
        if to and to != it.state and kind and it.state in kind.final:             # final: a move out of it is ignored, and said
            it.refused.append({"time": e["time"], "event": e["id"], "type": e["type"], "form": "final",
                               "why": f"after {it.state}: ignored"})
            to = kind.final[it.state].get(to)
        if to and to != it.state:
            it.moves.append(_move(it, at, to, e))
            it.state, it.entered = to, at
        if it.late:                                          # a state delivered late: placed among its moves by its time
            late, it.late = it.late, []
            if kind is not None and taken not in kind.moves_from and passed(it.moves, late):
                it.redone = True
                if it.moves and it.moves[-1]["to"] == it.state:
                    it.entered = it.moves[-1]["time"]
        if lease is not None:
            lease_fold.renew(it, e)
            lease_fold.news(it, e)
    return it


def passed(moves: list[dict], late: list[dict]) -> bool:
    """States an object passed through, delivered after a later one (a materialization that names its events' own time,
    ``time:``): each placed among its ``moves`` (oldest first, changed in place) at its time, so its stays and moves
    are as they happened, not as they arrived. A state it was already in then, or that it entered next, is that stay
    begun earlier; one older than its arrival is when it arrived; one after its latest move (between entering its
    state and a later word of it) is passed over. Whether any move changed."""
    changed = False
    for x in late:
        t = x["time"]
        i = len(moves)
        while i and moves[i - 1]["time"] > t:
            i -= 1
        if i == len(moves):
            continue
        arrival = i == 0 and moves[0]["from"] is None
        j = 1 if arrival else i                              # where it goes: after its arrival, which it moves earlier
        if j >= len(moves) and not (arrival and moves[0]["to"] == x["to"]):
            continue
        if arrival:
            moves[0] = {**moves[0], "time": t}
            changed = True
        prev = moves[j - 1] if j else None
        if prev is not None and prev["to"] == x["to"]:
            continue
        nxt = moves[j]
        if nxt["to"] == x["to"]:
            moves[j] = {**nxt, "time": t}
        else:
            moves.insert(j, {"time": t, "from": prev["to"] if prev else None, "to": x["to"], "event": x["event"],
                             "type": x["type"], "source": x.get("source")})
            moves[j + 1] = {**nxt, "from": x["to"]}
        changed = True
    return changed


def asks_transcript(kinds, fields=()) -> bool:
    """Whether a fold needs a transcript's events (``claude.*``): its kind moves on one, or what is
    asked of it (a sensor's ``where:``, a column) names a field they fold into. Otherwise they are
    left out, and a session with thousands of lines folds as fast as one without."""
    from ..transcripts import FIELDS
    return any(t.startswith("claude.") for k in kinds for t in k.on) or \
        any(k.fold.get(f) and f in FIELDS for k in kinds for f in fields)


def _index(events, spec, transcript: bool):
    """The record's item index for these kinds, caught up (``itemindex.py``); None for a record kept
    nowhere on disk."""
    from .itemindex import index_for
    return index_for(events, spec, transcript)


def late_cap(ix, kind: str | None = None) -> int:
    """How many items changed since a moment are each folded again from the record; past it, the whole record up to
    the moment is folded instead (``_late``, ``asof.AsOf``)."""
    return max(50, ix.total(kind) // 10)


def _late(ix, events, spec, kind: str | None, until: float | None, transcript: bool,
          keys: tuple | None = None) -> dict[tuple, Item] | None:
    """The items (of ``kind``; else of every materialization) with an event after ``until``, each folded again from the
    record up to then (dropped when it had none by then), by item (``(materialization, id)``); None when that is most of
    them (a moment long past: the caller folds the record itself). With ``keys``, only those whose fields ``keys`` may
    have changed since (``Index.still``): the caller reads the rest from the index. Under the index's lock."""
    if until is None:
        return {}
    cap = late_cap(ix, kind)
    ids = ix.late(until, kind, limit=cap + 1)
    if len(ids) > cap:
        return None
    if keys is not None:
        still = ix.still(ids, keys, until, kind)
        ids = [i for i in ids if i not in still]
    skip = () if transcript else (TRANSCRIPT_TYPES,)
    out = {}
    for i in ids:
        for k in ([spec.items[kind]] if kind else materializations_of(spec, i, open=True) or [None]):
            evs = events_for(events, k, i, until, skip, spec=spec)
            if evs:
                out[(k.name if k else None, i)] = fold(i, evs, k, transcript=transcript)
    return out


def project(events, spec: Spec, kind: str | None = None, until: float | None = None, fields=(),
            transcript: bool | None = None) -> list[Item]:
    """Every item (of ``kind``, when given) as it stood at ``until``, the latest first. A transcript's
    events are folded in only when asked (``transcript``) or needed (``asks_transcript``, for ``fields``).
    Read from the item index (``itemindex.py``), which follows the record; an item with something after
    ``until`` is folded again from the record. (Moves are history: a count of moves in a past span
    reads them from the items as they are now, ``until=None``, unless it also matches fields, which may
    have changed since; ``moved`` reads only the span's.) Every item of a kind is read from disk:
    what counts or pages through them (``measure``, ``moved``, ``listing``) reads only what it needs."""
    kinds = [spec.items[kind]] if kind else list(spec.items.values())
    if kind and not kinds:
        return []
    if transcript is None:
        transcript = asks_transcript(kinds, fields)
    ix = _index(events, spec, transcript)
    if ix is not None:
        with ix.snapshot():
            late = _late(ix, events, spec, kind, until, transcript)
            if late is not None:
                out = ix.items(kind, until=until) + [i for i in late.values() if not kind or i.kind == kind]
                return sorted(out, key=lambda i: -i.last)
    return fold_all(events, spec, kind, until, transcript)


def fold_all(events, spec: Spec, kind: str | None, until: float | None, transcript: bool) -> list[Item]:
    """Every item (of ``kind``; None: every item, of a kind or of none) as it stood at ``until``, folded from the
    record itself, the latest first."""
    by: dict[tuple, list[dict]] = {}
    skip = () if transcript else (TRANSCRIPT_TYPES,)
    one_k = spec.items[kind] if kind else None
    if reads_all(spec) if one_k is None else not one_k.by_item:
        evs = events.query(n=None, until=until, skip=skip)
    else:
        evs = events.of_items([one_k.id] if one_k else None, until=until, skip=skip)
    from .runitems import RUN, all_of
    if RUN in (getattr(spec, "items", None) or {}) and (one_k is None or one_k.name == RUN):
        evs = sorted([e for e in evs if not str(e.get("item") or "").startswith(RUN + "/")] + all_of(events, until),
                     key=lambda e: e.get("seq") or 0)
    from . import episodeitems as eps
    if eps.EPISODE in (getattr(spec, "items", None) or {}) and (one_k is None or one_k.name == eps.EPISODE):
        evs = sorted([e for e in evs if not str(e.get("item") or "").startswith(eps.EPISODE + "/")]
                     + eps.all_of(events, until), key=lambda e: e.get("seq") or 0)
    from . import modelitems
    want = tuple(n for n in modelitems.kinds(spec) if one_k is None or one_k.name == n)
    if want:                                                 # the goals' and agents' readings (modelitems.py)
        evs = sorted([e for e in evs if modelitems.ours(e.get("item")) is None] + modelitems.all_of(events, spec, until, want),
                     key=lambda e: e.get("seq") or 0)
    for e in evs:
        wide: list = []
        for k, key in routes(spec, e, every=wide):
            if one_k is None or k is one_k:
                by.setdefault((k.name if k else None, key), []).append(e)
        for k in wide:                                       # a broadcast: every item of the materialization made so far
            if one_k is None or k is one_k:
                for (name, _), es in by.items():
                    if name == k.name:
                        es.append(e)
    out = [fold(key, es, spec.items[name] if name else None, transcript=transcript) for (name, key), es in by.items()]
    return sorted(out, key=lambda i: -i.last)


ARRIVALS = object()             # moved(came=ARRIVALS): only the arrivals (an item's first state), as from: outside says


def _arg(came):
    """``move_of``'s ``came`` as ``moved`` takes it: None (any) for ANY, ARRIVALS for the arrivals, else the state."""
    from .itemindex import ANY
    return None if came is ANY else ARRIVALS if came is None else came


def move_of(q: dict) -> tuple[str, str | None, object]:
    """A flow's (or an auxiliary's) item sensor as the move it counts: ``(key, state, came)``, ``key`` "to" for
    ``entering:``, "from" for ``leaving:``; ``came`` the one state ``from:`` says the items come from (None: the
    arrivals), else ``ANY``."""
    from .itemindex import ANY
    key, state = ("to", q["entering"]) if q.get("entering") else ("from", q.get("leaving"))
    return key, state, (q["from"] if "from" in q and key == "to" else ANY)


def _came_ok(m: dict, came) -> bool:
    from .itemindex import ANY
    return came is ANY or m.get("from") == came or (came is not None and m.get("back") == came)


def moved(events, spec: Spec, kind: str, key: str, state: str | None, since: float, until: float,
          where: dict | None = None, at: float | None = None, came=None) -> list[float]:
    """When ``kind``'s items moved into (``key`` "to") or out of ("from") ``state``, between ``since``
    and ``until`` (both included), oldest first: read from the index's moves for the span alone. With
    ``where``, only items whose fields match it, as they stood at ``at`` (else as they are now). ``came``
    (``itemindex.ANY`` when None is not meant): only moves into ``state`` from that state (None: arrivals)."""
    from .itemindex import ANY
    came = ANY if came is None else came
    came = None if came is ARRIVALS else came
    where = where or {}
    k = spec.items.get(kind)
    if k is None:
        return []
    transcript = asks_transcript([k], tuple(where))
    ix = _index(events, spec, transcript)
    if ix is not None:
        with ix.snapshot():
            late = _late(ix, events, spec, kind, at, transcript, keys=tuple(where)) if where else {}
            if late is not None:                  # (the rest of those changed since ``at``: as they were then, to then)
                got = ix.moved(kind, key, state, since, until if not where or at is None else min(until, at), came=came)
                if where:
                    got = [(i, t) for i, t in got if (kind, i) not in late]
                    ids = {i for i, _ in got}
                    ok = {i.id for i in ix.items(kind, ids=ids, moves=False) if matches(i, where)}
                    got = [(i, t) for i, t in got if i in ok]
                times = [t for _, t in got]
                times += [m["time"] for i in late.values() if i.kind == kind and matches(i, where)
                          for m in i.moves if m[key] == state and since <= m["time"] <= until and _came_ok(m, came)]
                return sorted(times)
    its = project(events, spec, kind, until=at if where else None, fields=tuple(where), transcript=transcript)
    return sorted(m["time"] for i in its if matches(i, where) for m in i.moves if m[key] == state
                  and since <= m["time"] <= until and _came_ok(m, came))


def moved_by_source(events, spec: Spec, kind: str, key: str, state: str | None, since: float, until: float,
                    came=None) -> dict[str | None, int]:
    """``moved``'s moves (no ``where``) counted by the source of the event that made each: the index's moves for the
    span alone, one count per source; for a record kept nowhere on disk, its items folded."""
    from .itemindex import ANY
    came = ANY if came is None else came
    came = None if came is ARRIVALS else came
    k = spec.items.get(kind)
    if k is None:
        return {}
    transcript = asks_transcript([k], ())
    ix = _index(events, spec, transcript)
    if ix is not None:
        with ix.snapshot():
            return ix.moved_by_source(kind, key, state, since, until, came=came)
    out: dict[str | None, int] = {}
    for i in project(events, spec, kind, transcript=transcript):
        for m in i.moves:
            if m[key] == state and since <= m["time"] <= until and _came_ok(m, came):
                out[m.get("source")] = out.get(m.get("source"), 0) + 1
    return out


def in_states(events, spec: Spec, kind: str, states=None, where: dict | None = None, until: float | None = None,
              items: bool = False, transcript: bool | None = None) -> tuple[int, float | None, list[Item]]:
    """``kind``'s items in ``states`` (any, when None) matching ``where``, as they stood at ``until``:
    how many, when the one longest in its state entered it, and (``items``, or with ``where``) the
    items themselves. Counted by the index when nothing asks for their fields. ``transcript``: as ``project``."""
    where = where or {}
    k = spec.items.get(kind)
    if k is None:
        return 0, None, []
    transcript = asks_transcript([k], tuple(where)) if transcript is None else transcript
    ix = _index(events, spec, transcript)
    if ix is not None:
        with ix.snapshot():
            late = _late(ix, events, spec, kind, until, transcript)
            if late is not None:
                extra = [i for i in late.values() if i.kind == kind and (not states or i.state in states) and matches(i, where)]
                if where or items:
                    got = [i for i in ix.items(kind, states=states, until=until, moves=False) if matches(i, where)] + extra
                    return len(got), min((i.entered for i in got), default=None), got
                n = ix.count(kind, states, until)

                def oldest_entered():
                    w, a = ix._where(kind, states, until)
                    return ix.db.execute(f"select min(entered) from {ix.rows(kind)}{w}", a).fetchone()[0]
                oldest = ix.read(oldest_entered)
                firsts = [x for x in (oldest, *(i.entered for i in extra)) if x is not None]
                return n + len(extra), min(firsts, default=None), extra
    got = [i for i in project(events, spec, kind, until=until, fields=tuple(where), transcript=transcript)
           if (not states or i.state in states) and matches(i, where)]
    return len(got), min((i.entered for i in got), default=None), got


def _prefix(k: ItemKind, where: dict) -> str | None:
    """The id range ``where`` is, when it names only the kind's ``prefix`` field, one text value: ``KIND/VALUE/``."""
    f = getattr(k, "prefix", None)
    if not f or set(where) != {f}:
        return None
    vals = {v for v in (where[f] if isinstance(where[f], (list, tuple)) else [where[f]]) if isinstance(v, str)}
    v = vals.pop() if len(vals) == 1 else None
    return f"{k.name}/{v}/" if v and "/" not in v else None


def in_states_page(events, spec: Spec, kind: str, states=None, where: dict | None = None, until: float | None = None,
                   n: int = 500, offset: int = 0) -> tuple[int, list[Item]]:
    """``kind``'s items in ``states`` matching ``where`` as they stood at ``until``, the latest first: how many,
    and ``n`` of them from ``offset`` (a side panel's list, the Items page's set). Counted and paged by the
    index when nothing asks for their fields; else read without their moves and matched here."""
    where = where or {}
    k = spec.items.get(kind)
    if k is None:
        return 0, []
    transcript = asks_transcript([k], tuple(where) + tuple(k.show))
    ix = _index(events, spec, transcript)
    if ix is not None:
        with ix.snapshot():
            late = _late(ix, events, spec, kind, until, transcript)
            if late is not None:
                extra = [i for i in late.values() if i.kind == kind and (not states or i.state in states) and matches(i, where)]
                pre = _prefix(k, where)
                if pre is not None and not extra:            # its id range alone (``ItemKind.prefix``): paged by the index
                    return (ix.count(kind, states, until, pre=pre),
                            ix.items(kind, states, until, n=n, offset=offset, moves=False, pre=pre))
                if not where and not extra:
                    return ix.count(kind, states, until), ix.items(kind, states, until, n=n, offset=offset, moves=False)
                got = [i for i in ix.items(kind, states, until, moves=False) if matches(i, where)] + extra
                got.sort(key=lambda i: -i.last)
                return len(got), got[offset:offset + n]
    got = [i for i in project(events, spec, kind, until=until, fields=tuple(where) + tuple(k.show), transcript=transcript)
           if (not states or i.state in states) and matches(i, where)]
    return len(got), got[offset:offset + n]


def moved_items(events, spec: Spec, kind: str, key: str, states, since: float, until: float,
                where: dict | None = None) -> list[Item]:
    """``kind``'s items with a move into (``key`` "to") or out of ("from") one of ``states`` between ``since``
    and ``until``, matching ``where``, as they stood at ``until``, with their moves: the candidates are the
    index's moves for the span alone (the caller says which of their moves count)."""
    where = where or {}
    k = spec.items.get(kind)
    if k is None:
        return []
    transcript = asks_transcript([k], tuple(where) + tuple(k.show))
    ix = _index(events, spec, transcript)
    if ix is not None:
        with ix.snapshot():
            late = _late(ix, events, spec, kind, until, transcript)
            if late is not None:
                ids = {i for s in states for i, _ in ix.moved(kind, key, s, since, until)} - {i for _, i in late}
                got = ix.items(kind, until=until, ids=ids) + [i for i in late.values() if i.kind == kind]
                return [i for i in got if matches(i, where)
                        and any(m[key] in states and since <= m["time"] <= until for m in i.moves)]
    return [i for i in project(events, spec, kind, until=until, fields=tuple(where) + tuple(k.show), transcript=transcript)
            if matches(i, where) and any(m[key] in states and since <= m["time"] <= until for m in i.moves)]


def current(events, spec: Spec, ids, fields=()) -> dict[str, Item]:
    """The items ``ids`` as they are now, by id (one with no event left out; of an id several materializations see, the
    one ``materialization`` names), without their moves: read from the item index, which folds a transcript's events in only when
    ``fields`` need them (``asks_transcript``), as every read of it does; for a record kept nowhere on disk, each
    folded from the record (``one``)."""
    ids = sorted({i for i in ids if i})
    ks = {i: materialization(spec, i) for i in ids}
    ix = _index(events, spec, asks_transcript([k for k in ks.values() if k], tuple(fields))) if ids else None
    if ix is None:
        return {i: it for i in ids if (it := one(events, spec, i)) is not None}
    with ix.snapshot():
        return {it.id: it for it in ix.items(ids=ids, moves=False) if it.kind == (ks[it.id].name if ks[it.id] else None)}


def one(events, spec: Spec, id: str, kind: str | None = None) -> Item | None:
    """The item ``id`` of materialization ``kind`` (``materialization``: with none named, the first that matches), folded from
    the record now; None when nothing is recorded about it, or ``kind`` does not match it."""
    k = materialization(spec, id, kind)
    if kind is not None and k is None:
        return None
    evs = events_for(events, k, id, spec=spec)
    return fold(id, evs, k) if evs else None


def relation_of(spec: Spec, id: str, rel: str):
    """The relation ``rel`` an item of ``id`` holds: the one declared by a materialization that matches it (the links are
    kept by id and relation: SPEC §5a, *Relations*); None when none declares it."""
    return next((k.relations[rel] for k in materializations_of(spec, id) if rel in k.relations), None)


def one_each(items, spec: Spec, prefer=()) -> dict[str, Item]:
    """Items by id, one each: of an id several materializations see, the one of the first of ``prefer`` (a relation's
    materializations, the ones it names) it is in, else the first in the model's order."""
    order = {n: i for i, n in enumerate([*prefer, *(getattr(spec, "items", None) or {})])}
    out: dict[str, Item] = {}
    for it in items:
        have = out.get(it.id)
        if have is None or order.get(it.kind or "", len(order)) < order.get(have.kind or "", len(order)):
            out[it.id] = it
    return out


def refused_by(events, spec: Spec, e: dict, every: bool = False) -> str | None:
    """Why the event ``e`` (recorded) changed nothing: what a materialization that folds it said in refusing it, the first
    in the model's order (``NAME: why`` when several see its id); None when each applied it, or none folds it. Plain
    data is looked at only when a materialization has fold rules (else nothing refuses it), unless ``every``."""
    item = e.get("item")
    if not (isinstance(item, str) and "/" in item):
        return None
    ks = materializations_of(spec, item) if spec is not None else []
    if not every and e.get("patch") is None and e.get("set") is None and not any(k.fold or k.handlers for k in ks):
        return None
    for k in ks or [None]:
        evs = events_for(events, k, item, spec=spec)
        why = next((r["why"] for r in fold(item, evs, k).refused if r["event"] == e["id"]), None) if evs else None
        if why:
            return f"{k.name}: {why}" if len(ks) > 1 else why
    return None


def field_at(fields: dict, name: str):
    """A field's value, or a field's field's (``lease.back``) when no field has the whole name."""
    if name in fields or "." not in name:
        return fields.get(name)
    v = fields
    for part in name.split("."):
        if not isinstance(v, dict):
            return None
        v = v.get(part)
    return v


def same(have, want) -> bool:
    """Typed JSON equality (SPEC §6, ``where:``): numbers as numbers (1 is 1.0), strings as strings, booleans as
    booleans (true is not 1), null as null; a list or a map equal element by element."""
    if isinstance(have, bool) or isinstance(want, bool):
        return isinstance(have, bool) and isinstance(want, bool) and have == want
    if isinstance(have, int | float) and isinstance(want, int | float):
        return float(have) == float(want)
    if isinstance(have, list) and isinstance(want, list):
        return len(have) == len(want) and all(same(a, b) for a, b in zip(have, want, strict=True))
    if isinstance(have, dict) and isinstance(want, dict):
        return have.keys() == want.keys() and all(same(have[k], want[k]) for k in have)
    if have is None or want is None:
        return have is None and want is None
    if isinstance(have, str) or isinstance(want, str):
        return isinstance(have, str) and isinstance(want, str) and have == want
    return have == want


def typed_too(where: dict) -> dict:
    """A ``where`` typed as text (a page's or a command's filter, ``priority:1``): each value also as the JSON number,
    boolean or null it spells, so a filter typed as text matches the field whichever type it holds."""
    out = {}
    for k, v in where.items():
        vs = v if isinstance(v, list) else [v]
        more = []
        for x in vs:
            if isinstance(x, str):
                try:
                    j = json.loads(x)
                except ValueError:
                    continue
                if j is None or isinstance(j, bool | int | float):
                    more.append(j)
        out[k] = [*vs, *more]
    return out


def matches(it: Item, where: dict) -> bool:
    for k, want in where.items():
        have = field_at(it.fields, k)
        wants = want if isinstance(want, list) else [want]
        if not any(same(have, w) for w in wants):
            return False
    return True


def measure(events, spec: Spec, s: Sensor, now: float | None = None) -> tuple[float | None, str]:
    """A sensor that counts items: a stock's count (or its oldest item's age in hours), or a flow's
    rate per hour of items entering or leaving a state."""
    q = s.items or {}
    now = now or time.time()
    where = q.get("where") or {}
    if not (q.get("entering") or q.get("leaving")):  # a stock, or an auxiliary: how many there are now
        states = q.get("state") or None
        held = q.get("leased") and states and LEASED not in states   # (and those leased from them: taken there, held)
        lw = {**where, "lease.back": list(states)} if held else None
        if q.get("measure") == "age":                   # since it was first seen, whatever states it passed through
            _, _, got = in_states(events, spec, q["kind"], states, where, until=now, items=True)
            if held:
                got = got + in_states(events, spec, q["kind"], [LEASED], lw, until=now, items=True)[2]
            return (max((now - i.first) / 3600 for i in got) if got else 0.0), ""
        n, entered, _ = in_states(events, spec, q["kind"], states, where, until=now)
        if held:
            n2, e2, _ = in_states(events, spec, q["kind"], [LEASED], lw, until=now)
            n, entered = n + n2, min((x for x in (entered, e2) if x is not None), default=None)
        if q.get("measure") == "oldest":
            return ((now - entered) / 3600 if n and entered is not None else 0.0), ""
        return float(n), ""
    over = q.get("over") or 3600.0
    since = now - over
    key, state, came = move_of(q)
    per = 3600.0 / over if s.of.kind == "flow" else 1.0   # a flow: per hour; an auxiliary: how many over the window
    if q.get("sum"):                                # a field summed over the items moving, not how many moved
        return sum(x for _, x in summed(events, spec, q, since, now)) * per, ""
    n = sum(1 for t in moved(events, spec, q["kind"], key, state, since, now, where, at=now, came=_arg(came)) if t > since)
    return n * per, ""


def summed(events, spec: Spec, q: dict, since: float, until: float) -> list[tuple[float, float]]:
    """A flow's ``sum:`` sensor: each move of its items into (or out of) its state in the span, with the item's
    field ``q["sum"]`` (a number; else 0), as the item stood at ``until``."""
    key, state, came = move_of(q)
    out = []
    for i in moved_items(events, spec, q["kind"], key, [state], since, until, q.get("where")):
        v = field_at(i.fields, q["sum"])
        v = float(v) if isinstance(v, int | float) and not isinstance(v, bool) else 0.0
        out += [(m["time"], v) for m in i.moves if m[key] == state and since < m["time"] <= until and _came_ok(m, came)]
    return sorted(out)


def glob_ok(pattern: str) -> bool:
    return "/" in pattern and not pattern.startswith("/")


def text_of(fields: dict) -> str:
    """What a search reads of an item (SPEC §5a, *Search*): the string values of its fields, nested ones too, in the
    document's order, one per line, casefolded, cut to the first ``TEXT_MOST`` characters."""
    out, size, todo = [], 0, [fields]
    while todo and size < TEXT_MOST:
        v = todo.pop()
        if isinstance(v, str):
            out.append(v)
            size += len(v) + 1
        elif isinstance(v, (dict, list)):
            todo += reversed(list(v.values()) if isinstance(v, dict) else v)
    return "\n".join(out).casefold()[:TEXT_MOST]


def words(search: str) -> tuple[str, ...]:
    """A search's words, casefolded as ``text_of`` is: one at least, ``SEARCH_WORDS`` at most (else ``BadSet``)."""
    from .item_sets import BadSet
    got = tuple(search.casefold().split())
    if not got or len(got) > SEARCH_WORDS:
        raise BadSet(f"search: give 1 to {SEARCH_WORDS} words (an item matches when its fields hold every one)")
    return got


NAME_MOST = 200         # an object's display name, cut


def display_name(k, it: "Item") -> str | None:
    """An object's name (SPEC §5a, *An object's name*): its materialization's ``name:`` evaluated over its folded fields
    (``key`` its key). None (the key is shown) when the materialization writes none, or for this object it is empty, null,
    not text or a number, or raises."""
    v = getattr(k, "display", None) if k is not None else None
    if v is None:
        return None
    from .handlers import evaluate
    got = evaluate(v, {**(it.fields if isinstance(it.fields, dict) else {}), "key": it.id})
    if isinstance(got, bool) or not isinstance(got, (str, int, float)):
        return None
    got = str(got).strip()
    most = getattr(k, "display_most", 0)
    if most and len(got := " ".join(got.split())) > most:   # (its own most: cut at a word, said cut, a question's words)
        cut = got[:most - 1]
        got = (cut.rsplit(" ", 1)[0] if " " in cut[most // 2:] else cut).rstrip(" ,;:.") + "…"
    return got[:NAME_MOST] or None


def kinds_of(spec) -> dict:
    return getattr(spec, "items", None) or {}


def listing(events, spec, kind: str | None = None, state: str | None = None, until: float | None = None,
            n: int = LISTED, offset: int = 0, search: str | None = None, states=None) -> dict:
    """What the Items page and ``ergostat item`` show: each kind with its count per state, and
    the items themselves (newest first), filtered by kind and state (or any of ``states``), and by ``search`` (``words``: items
    whose ``text_of`` holds every word): ``n`` of them from ``offset``.
    Counted and paged by the item index: only the items shown are read."""
    kinds = kinds_of(spec)
    ws = words(search) if search is not None else ()
    plain = (spec is None or not kinds) and not ws
    if plain:
        every = events.items()
        page = [fold(i["item"], events.query(n=None, item=i["item"], until=until, skip=(TRANSCRIPT_TYPES,)), None, transcript=False)
                for i in every[offset:offset + n]]
        counts: dict[str, dict[str, int]] = {}
        for i in page:
            c = counts.setdefault(i.kind or "", {})
            c[i.state or ""] = c.get(i.state or "", 0) + 1
        page = [i for i in page if (kind is None or (i.kind or "") == kind) and (state is None or (i.state or "") == state)]
        total = len(every)
    else:
        page, counts, total = _paged(events, spec, kind, state, until, n, offset, ws, states)
    from ..transcripts import FIELDS
    lines = events.counted(TRANSCRIPT_TYPES, until=until)            # left out of the fold: counted, not read
    page = [copy.copy(i) for i in page]                                # what the index lent: changed only as copies
    for i in page:
        if (i.id in lines or i.rolled) and not any(f in i.fields for f in FIELDS):
            n_, last = lines.get(i.id, (0, i.last))
            i.n, i.last = i.n + n_ + i.rolled, max(i.last, last)
    from .grouptally import offered
    from .item_systems import OTHER, TITLES, groups, kind_systems
    where = kind_systems(spec)              # each kind's system (item_systems.py): the page groups by it
    unmaterialized = sum(counts.get("", {}).values())
    systems = groups(spec, {**where, **({"": {"system": OTHER}} if unmaterialized else {})})
    for g in systems:
        g["materializations"] = [k for k in g["materializations"] if k]
    return {"materializations": [{"name": k.name, "title": TITLES.get(k.name), "id": k.id, "states": k.states, "show": k.show, "formats": k.formats,
                       "description": k.description, "system": where[k.name]["system"], "system_why": where[k.name]["why"],
                       "relations": {r: x.kinds for r, x in k.relations.items()},
                       "progress": [r for r, x in k.relations.items() if offered(k, x)],   # (grouptally.py)
                       "counts": counts.get(k.name, {}), "moves": moves(events, spec, k.name),
                       **finishes(events, spec, k.name)} for k in kinds.values()],
            "systems": systems, "unmaterialized": unmaterialized,
            "total": total, "offset": offset,
            "items": [_listed(i, kinds, where) for i in page]}


def moves(events, spec, kind: str) -> list[dict]:
    """The moves a kind's items have made, from one state to another (``from`` none: arrived in ``to``), with how many
    times, the most first: what the list's header draws as the kind's graph of states (SPEC §5a, *The list's header*).
    As the index keeps them now (``ItemIndex.steps``: counted as the moves are folded, never read from the record
    here); none for a record kept nowhere on disk."""
    ix = _index(events, spec, False)
    if ix is None:
        return []
    with ix.snapshot():
        return ix.steps(kind)


def finishes(events, spec, kind: str) -> dict:
    """A kind's finished and paused states as the listing gives them (``finished.finish_of``), from the states its
    items have left by now (none known for a record kept nowhere on disk)."""
    from .finished import finish_of
    ix = _index(events, spec, False)
    if ix is not None:
        with ix.snapshot():
            left = set(ix.left(kind))
    f = finish_of(spec, kind, left if ix is not None else set())
    return {"finished": f["finished"], "paused": f["paused"], "dead": f["dead"], "finished_from": f["from"],
            "lives_on": f["lives_on"]}


def hidden_states(k: dict) -> list[str]:
    """The states the Items list leaves out unless asked (SPEC §5a, *Finished items*): a listed kind's finished
    states and ``dead``; none for a kind that lives on. Paused states stay."""
    return [] if k.get("lives_on") else [*k.get("finished", []), *([DEAD] if k.get("dead") else [])]


def _paged(events, spec, kind: str | None, state: str | None, until: float | None, n: int, offset: int, ws=(),
           states=None):
    """The listing's page of items, its counts per kind and state, and how many match: in ``state``, or any of
    ``states`` (a list; the index pages them)."""
    kinds = kinds_of(spec)
    transcript = asks_transcript(list(kinds.values()), tuple(f for k in kinds.values() for f in k.show))
    states = list(states) if states is not None else None if state is None else [state]

    def want(i: Item) -> bool:
        return (kind is None or (i.kind or "") == kind) and (states is None or (i.state or "") in states) and \
            all(w in text_of(i.fields) for w in ws)
    ix = _index(events, spec, transcript)
    if ix is not None:
        with ix.snapshot():
            late = _late(ix, events, spec, None, until, transcript)
            if late is not None:
                counts = ix.counts(until)
                for i in late.values():
                    c = counts.setdefault(i.kind or "", {})
                    c[i.state or ""] = c.get(i.state or "", 0) + 1
                extra = [i for i in late.values() if want(i)]
                if extra:
                    page = sorted(ix.items(kind, states, until, n=offset + n, words=ws) + extra,
                                  key=lambda i: -i.last)[offset:offset + n]
                else:
                    page = ix.items(kind, states, until, n=n, offset=offset, words=ws)
                return page, counts, ix.count(kind, states, until, ws) + len(extra)
    its = project(events, spec, until=until, transcript=transcript)
    counts = {}
    for i in its:
        c = counts.setdefault(i.kind or "", {})
        c[i.state or ""] = c.get(i.state or "", 0) + 1
    shown = [i for i in its if want(i)]
    return shown[offset:offset + n], counts, len(shown)


SORTED_MOST = 5_000    # the most items a kind's page reads to sort by a field: past it, the newest of them (``kind_page``)


def _hit(i: Item, q: str | None, ws) -> bool:
    return not q or q in i.id or all(w in text_of(i.fields) for w in ws)


def _by_field(its: list[Item], sort: str) -> list[Item]:
    """``its`` ordered by a field (``-f``: down): numbers as numbers, then text; a missing or non-finite value last, the
    newest first among equals."""
    import math
    f, down = sort.lstrip("-"), sort.startswith("-")
    v = lambda i: field_at(i.fields, f)   # noqa: E731
    num = [i for i in its if isinstance(v(i), (int, float)) and not isinstance(v(i), bool) and math.isfinite(v(i))]
    seen = {id(i) for i in num}
    text = [i for i in its if id(i) not in seen and v(i) is not None and not isinstance(v(i), float)]
    seen |= {id(i) for i in text}
    word = lambda x: x if isinstance(x, str) else json.dumps(x, sort_keys=True, default=str)   # noqa: E731
    return sorted(num, key=v, reverse=down) + sorted(text, key=lambda i: word(v(i)), reverse=down) + \
        [i for i in its if id(i) not in seen]


def kind_page(events, spec, kind: str, state: str | None = None, until: float | None = None, n: int = LISTED,
              offset: int = 0, q: str | None = None, sort: str | None = None, states=None) -> dict:
    """One page of ``kind``'s items (in ``state``, or any of ``states``, when given), as a kind's own page lists them (SPEC §5a, *A kind's
    page*): with ``q``, only those whose id holds it or whose fields hold each of its words, out of every item of the
    kind, finished or not; newest first, or by a field (``sort``: ``f`` up, ``-f`` down) over the whole filtered set,
    the newest ``SORTED_MOST`` of it when larger (``cut``). ``offset`` past the end is the last page's. How many match
    (``total``), and how many of them are finished (``finished``, of the kind's finished states)."""
    k = spec.items[kind]
    ws = words(q) if q else ()
    states = list(states) if states is not None else None if state is None else [state]
    done = set(finishes(events, spec, kind)["finished"])
    transcript = asks_transcript([k], tuple(k.show))

    def paged(rows, fetch):                               # rows: (id, last, state, the item when already folded)
        total = len(rows)
        reach = min(total, SORTED_MOST) if sort else total
        at = max(0, min(offset, (reach - 1) // max(1, n) * max(1, n) if reach else 0))
        page = _by_field(fetch(rows[:SORTED_MOST]), sort)[at:at + n] if sort else fetch(rows[at:at + n])
        return {"items": page, "total": total, "offset": at, "finished": sum(r[2] in done for r in rows),
                "cut": SORTED_MOST if sort and total > SORTED_MOST else None}
    ix = _index(events, spec, transcript)
    if ix is not None:
        with ix.snapshot():
            late = _late(ix, events, spec, kind, until, transcript)
            if late is not None:
                def read():
                    got = {}
                    for ww, has in ([((), None)] if not q else [(ws, None), ((), q)]):
                        w, a = ix._where(kind, states, until, ww)
                        if has is not None:
                            w, a = (w + " and " if w else " where ") + "instr(id, ?) > 0", [*a, has]
                        for i, last, st in ix.db.execute(f"select id, last, state from {ix.rows(kind)}{w}", a):
                            got[i] = (i, last, ix.name(st), None)
                    return got
                got = ix.read(read)
                for i in late.values():
                    got.pop(i.id, None)
                    if i.kind == kind and (states is None or i.state in states) and _hit(i, q, ws):
                        got[i.id] = (i.id, i.last, i.state, i)

                def fetch(rs):
                    have = {i.id: i for i in ix.items(kind, until=until, moves=False, ids=[r[0] for r in rs if r[3] is None])}
                    return [r[3] or have[r[0]] for r in rs if r[3] or r[0] in have]
                return paged(sorted(got.values(), key=lambda r: -r[1]), fetch)
    its = [i for i in project(events, spec, kind, until=until, fields=tuple(k.show), transcript=transcript)
           if (states is None or i.state in states) and _hit(i, q, ws)]
    return paged([(i.id, i.last, i.state, i) for i in its], lambda rs: [r[3] for r in rs])


def _listed(i: Item, kinds: dict, where: dict | None = None) -> dict:
    """An item as a list shows it, with its kind's system: a conversation folded from its transcript
    only when a column asks."""
    from ..transcripts import FIELDS
    from .item_systems import OTHER
    d = i.as_dict()
    d["system"] = ((where or {}).get(i.kind or "") or {}).get("system", OTHER)
    k = kinds.get(i.kind or "")
    d["name"] = display_name(k, i)
    if any(f in d["fields"] for f in FIELDS):
        d["fields"] = {f: v for f, v in d["fields"].items() if f not in FIELDS or (k and f in k.show)}
    return d


HISTORY_SHOWN = 100     # each field's latest changes in the item's detail; all of them with history=None
MOVES_SHOWN = 500       # its latest moves in the item's page's answer (``moves_total``: how many it made)
PATH_SHOWN = 100        # its latest steps through the model in that answer (``path_total``: how many)
LOG_PAGE = 25           # an item's history, a page: its newest events, each with what it changed
LOG_MOST = 100          # the most of its history asked at once


def log(events, spec, id: str, until: float | None = None, n: int = LOG_PAGE, offset: int = 0, after: int | None = None,
        kind: str | None = None) -> dict | None:
    """An item's history a page at a time (SPEC §5a, History): its own events (not its transcript's lines), newest first,
    from ``offset``, ``n`` of them; each with the move it made, each field change it made and why it was refused. With
    ``after`` (a seq), those since it alone: nothing new is answered without folding when the record holds nothing of
    the id since. ``total``: how many there are (since ``after``); ``newest``: the newest one's seq, to ask after next.
    None when nothing is recorded about it, or ``kind`` does not match it."""
    from .runitems import RUN
    k = materialization(spec, id, kind)
    if kind is not None and k is None:
        return None
    n, offset = max(1, min(int(n), LOG_MOST)), max(0, int(offset))
    if after is not None and (k is None or (k.by_item and k.name not in (RUN, "ergostat.episode", "ergostat.goal", "ergostat.agent"))) \
            and not events.query(n=1, item=id, after_seq=after, until=until):
        return {"id": id, "materialization": k.name if k else None, "log": [], "total": 0, "offset": 0, "newest": after}
    evs = events_for(events, k, id, until, spec=spec)
    if not evs:
        return None
    it = fold(id, evs, k, history=True)
    own = [e for e in evs if not e["type"].startswith("claude.")]
    newer = [e for e in own if after is None or (e.get("seq") or 0) > after]
    page = _kinds_named(k, newer[::-1][offset:offset + n])
    moves, changes, refused = _made(it, {e.get("id") for e in page})
    snap = next((e for e in evs if e["type"] == SNAPSHOT), None)
    return {"id": id, "materialization": it.kind, "total": len(newer), "offset": offset,
            "newest": max((e.get("seq") or 0 for e in own), default=after or 0),
            "log": [{"event": e, "move": moves.get(e.get("id")), "changes": changes.get(e.get("id"), []),
                     "refused": refused.get(e.get("id"))} for e in page],
            "transcript_events": len(evs) - len(own),
            "rollup": {k_: v for k_, v in (snap["data"].get("rollup") or {}).items() if k_ not in ("moves", "refused", "materializations")}
            if snap else None}


_HISTORIES: dict = {}      # (record, model, id, until) → its events and its fold, kept while it has nothing new
HISTORIES_KEPT = 32


def _folded(events, spec, k, item: str, until: float | None) -> tuple[list[dict], Item | None]:
    """One item's events (events_for: a goal's, an agent's and a run's derived ones too) and its fold with its history,
    folded once and kept while the record holds nothing new of the id (as ``log`` does with ``after``): what its
    history and its refused changes read, costing that one item's events, never the record's."""
    from .runitems import RUN
    key = (id(events), id(spec), item, until)
    got = _HISTORIES.get(key)
    direct = k is None or (k.by_item and k.name not in (RUN, "ergostat.episode", "ergostat.goal", "ergostat.agent"))
    if got is None or not direct or events.query(n=1, item=item, after_seq=got["newest"], until=until):
        evs = events_for(events, k, item, until, spec=spec)
        got = {"evs": evs, "it": fold(item, evs, k, history=True) if evs else None,
               "newest": max((e.get("seq") or 0 for e in evs), default=0)}
        _HISTORIES.pop(key, None)
        _HISTORIES[key] = got
        while len(_HISTORIES) > HISTORIES_KEPT:
            _HISTORIES.pop(next(iter(_HISTORIES)))
    return got["evs"], got["it"]


def refused(events, spec, item: str, until: float | None = None) -> list[dict] | None:
    """One item's refused changes, newest first (``item I | items | refused``, the model query's): each changeset its
    materialization could not apply, so none of it did ({time, event, type, form, why}), from its fold as its history keeps
    it (the roll-up snapshots' too); None when nothing is recorded about it."""
    _evs, it = _folded(events, spec, materialization_holding(events, spec, item), item, until)
    if it is None:
        return None
    return [dict(r) for r in reversed(it.refused)]


SPANS_MOST = 500          # an item's spans read at most (its latest moves, or its state field's latest changes)


def _why_said(e: dict) -> str:
    """What an event says of why it moved its item, in a line: its data's ``because``, ``why``, ``note`` or ``says``."""
    x = e.get("data") if isinstance(e.get("data"), dict) else {}
    return next((str(x[k]).strip() for k in ("because", "why", "note", "says") if isinstance(x.get(k), str) and x[k].strip()), "")


def spans(events, spec, item: str, until: float | None = None) -> dict | None:
    """One item's states over time (``item I | items | spans``, the model query's): each state it entered, when, and
    the event that moved it there (its kind, type, source and why), from its moves; an item with none (its materialization
    declares no states) from its ``state`` field's changes. The latest ``SPANS_MOST``, oldest first, with ``last`` (its
    latest event's time). From its fold as its history keeps it: that one item's events, never the record's. None when
    nothing is recorded about it."""
    k = materialization_holding(events, spec, item)
    evs, it = _folded(events, spec, k, item, until)
    if it is None:
        return None
    if it.moves:
        steps = [{"time": m["time"], "to": str(m["to"]), "event": m.get("event"), "type": m.get("type"),
                  "source": m.get("source")} for m in it.moves[-SPANS_MOST:]]
        by = "moves"
    else:
        cs = [c for c in it.history("state").get("state", []) if c.get("op") != "refused" and c.get("path") == "/state"
              and c.get("after") is not None]
        steps = [{"time": c["time"], "to": c["after"] if isinstance(c["after"], str) else json.dumps(c["after"]),
                  "event": c.get("event"), "type": c.get("type")} for c in cs[-SPANS_MOST:]]
        by = "state field"
    want = {s["event"] for s in steps if s.get("event")}
    named = {e.get("id"): e for e in _kinds_named(k, [e for e in evs if e.get("id") in want])}
    for s in steps:
        e = named.get(s.get("event")) or {}
        s["kind"] = e.get("kind")
        s["source"] = s.get("source") or e.get("source")
        s["why"] = _why_said(e) or None
    return {"steps": steps, "last": it.last, "from": by, "materialization": k.name if k else None}


def relations(events, spec, item: str, until: float | None = None) -> dict | None:
    """One item's relations both ways (``item I | items | relations``, the model query's): ``related`` of its fold
    (what its fields name, what names it through the item index's links), each related item's materialization, state, name,
    title and whether it is done, what it waits on that is not, and each of its materialization's relations' rule. None when
    nothing is recorded about it or it has none."""
    k = materialization_holding(events, spec, item)
    _evs, it = _folded(events, spec, k, item, until)
    return None if it is None else related(events, spec, it, k)


def history(events, spec, item: str, keep=None, n: int = LOG_PAGE, offset: int = 0,
            until: float | None = None) -> dict | None:
    """One item's history a page at a time, as a log's model query answers it (``item I | items | events``, the
    Design Bible's C7 with ``changes`` and ``page``): the events its materialization folds into it (events_for: a goal's,
    an agent's and a run's derived ones too), those ``keep`` holds for, newest first from ``offset``, ``n`` of them,
    each with its kind, the move and the field changes it made and why it was refused. ``total``: how many ``keep``
    holds for; ``transcript_events``: its transcript's lines (claude.*) ``keep`` leaves out; ``rollup``: what is rolled
    up. Folded once and kept while the record holds nothing new of the id (as ``log`` does with ``after``); None when
    nothing is recorded about it."""
    k = materialization_holding(events, spec, item)
    n, offset = max(1, min(int(n), 500)), max(0, int(offset))
    evs, it = _folded(events, spec, k, item, until)
    if it is None:
        return None
    shown = [e for e in evs if keep is None or keep(e)]
    page = _kinds_named(k, shown[::-1][offset:offset + n])
    moves, changes, refused = _made(it, {e.get("id") for e in page})
    snap = next((e for e in evs if e["type"] == SNAPSHOT), None)
    left = sum(1 for e in evs if e["type"].startswith("claude.") and not (keep is None or keep(e)))
    return {"events": [{**e, "kind": e.get("kind"),
                        "move": ({"from": m.get("from"), "to": m.get("to")} if (m := moves.get(e.get("id"))) else None),
                        "changes": changes.get(e.get("id"), []), "refused": refused.get(e.get("id"))} for e in page],
            "total": len(shown), "offset": offset,
            **({"transcript_events": left} if left else {}),
            **({"rollup": {k_: v for k_, v in (snap["data"].get("rollup") or {}).items()
                           if k_ not in ("moves", "refused", "materializations")}} if snap else {})}


def _made(it: Item, want: set) -> tuple[dict, dict, dict]:
    """What each of the events ``want`` (their ids) made of the item ``it`` (folded with its history): the move, each
    field change (a move's own /state change left out) and why it was refused."""
    moves = {m["event"]: m for m in it.moves if m.get("event") in want}
    refused = {r["event"]: r.get("why") or "refused" for r in it.refused if r.get("event") in want}
    changes: dict[str, list[dict]] = {}
    for c in it.changes:
        if c.get("event") in want and c.get("op") not in ("rolled up", "refused") \
                and not (c["event"] in moves and c.get("path") == "/state"):
            changes.setdefault(c["event"], []).append({"field": field_of(c["path"]), "path": c["path"] or "/", "op": c["op"],
                                                       "before": c.get("before"), "after": c.get("after")})
    return moves, changes, refused


def made(events, spec, id: str, ids: list[str], until: float | None = None) -> dict[str, dict]:
    """Each of the events ``ids`` of one item with what it made of it (an item's history, the log shape's ``changes``:
    the Design Bible's C7): event id → {kind (the materialization's kind of event that took it), move ({from, to}),
    changes (each field's before and after), refused}. The item's own events folded once (as its history's page is,
    never the record); an id it does not hold is left out."""
    k = materialization(spec, id, None)
    evs = events_for(events, k, id, until, spec=spec)
    if not evs:
        return {}
    it = fold(id, evs, k, history=True)
    want = set(ids)
    moves, changes, refused = _made(it, want)
    kinds = {e.get("id"): e.get("kind") for e in _kinds_named(k, [e for e in evs if e.get("id") in want])}
    out = {}
    for i in ids:
        m = moves.get(i)
        out[i] = {"kind": kinds.get(i), "move": {"from": m.get("from"), "to": m.get("to")} if m else None,
                  "changes": changes.get(i, []), "refused": refused.get(i)}
    return out


def detail(events, spec, id: str, until: float | None = None, history: int | None = HISTORY_SHOWN,
           kind: str | None = None) -> dict | None:
    """An item in full, as it stood at ``until``: materialization ``kind``'s fold of ``id`` (with none named, the first
    that matches: ``materialization``), its fields, its moves, each field's history (its latest ``history`` changes, and how
    many there were), what was refused, and its record; ``materializations``, every materialization that sees the id. None when
    nothing is recorded about it, or ``kind`` does not match it."""
    k = materialization(spec, id, kind) if kind is not None else materialization_holding(events, spec, id)
    if kind is not None and k is None:      # (none named: also one keyed by its events' data, i-0abc or an ARN)
        return None
    evs = events_for(events, k, id, until, spec=spec)
    if not evs:
        return None
    it = fold(id, evs, k, history=True)
    d = it.as_dict(moves=True, history=True)
    d["name"] = display_name(k, it)
    d["changes"] = {f: len(cs) for f, cs in d["history"].items()}
    if history is not None:
        d["history"] = {f: cs[-history:] for f, cs in d["history"].items()}
    from .item_systems import OTHER, kind_systems
    d["system"] = kind_systems(spec)[k.name]["system"] if k else OTHER
    own = [e for e in evs if not e["type"].startswith("claude.")]
    snap = next((e for e in evs if e["type"] == SNAPSHOT), None)
    if k is not None and k.risk is not None:                 # its risk score now (numbers/itemrisk.py); none as of then
        from ..numbers.itemrisk import item as risk_of
        try:                                                  # (a score that fails is said, never the item's whole page)
            d["risk_score"] = risk_of(events, spec, k.name, id) if until is None else None
        except Exception as e:
            d["risk_score"] = {"score": None, "why": [], "said": f"failed: {type(e).__name__}: {e}"[:300]}
    return {**d,
            "rollup": {k_: v for k_, v in (snap["data"].get("rollup") or {}).items() if k_ not in ("moves", "refused", "materializations")}
            if snap else None,
            "record_total": len(own),
            "materializations": [x.name for x in materializations_of(spec, id)],
            "materialization_of": {"name": k.name, "id": k.id, "states": k.states, "on": k.on, "show": k.show, "formats": k.formats,
                        "fold": k.fold, **k.definition()} if k else None,
            "transcript_events": len(evs) - len(own),
            "relations": related(events, spec, it, k),
            "record": _kinds_named(k, own[-500:]),
            **{x: v for x, v in with_runs(events, spec, [d], until)[0].items() if x.startswith("running_")}}


def with_runs(events, spec, ds: list[dict], until: float | None = None) -> list[dict]:
    """Of these items as answers give them, each agent's object (``ergostat.agent/NAME``) with a run of its begun and
    not ended carries it: ``running_since`` (when it began) and ``running_run`` (its run's object), read from its open
    run (``runitems.open_runs``: the index's id range of the agent's runs), never added as a state of its own; a page
    says "running for 11m (since 14:03)" in its state's place. The others as they are."""
    from .modelitems import AGENT
    want = [d["id"][len(AGENT) + 1:] for d in ds if d.get("materialization") == AGENT and str(d.get("id", "")).startswith(AGENT + "/")]
    if not want or spec is None:
        return ds
    from .runitems import open_runs
    got = open_runs(_index(events, spec, False), want, until)
    out = []
    for d in ds:
        r = got.get(str(d.get("id", ""))[len(AGENT) + 1:]) if d.get("materialization") == AGENT else None
        out.append({**d, "running_since": r["since"], "running_run": r["run"]} if r else d)
    return out


def _kinds_named(k, evs: list[dict]) -> list[dict]:
    """Its events, each named by the materialization's kind of event that takes it (``kind``; none: the remainder), when
    the materialization declares its kinds (``events:``): what the item's events histogram stacks them by."""
    if k is None or k.handlers is None:
        return evs
    out = []
    for e in evs:
        try:
            ek = k.kind_of(e)
        except Exception:                    # an expression that fails on one event: that event unnamed, not the page
            ek = None
        out.append({**e, "kind": ek.name} if ek is not None else e)
    return out


def related(events, spec, it: Item, k) -> dict | None:
    """An item's relations both ways (SPEC §5a, *Relations*): what its fields name, and what names it (the inverse,
    from the item index), each with the related item's kind, state and status; None when there are none."""
    from .relations import ids_in
    out: dict = {"out": {}, "in": {}}
    for r in (k.relations if k else {}):
        if ids_in(it.fields.get(r)):
            out["out"][r] = ids_in(it.fields.get(r))
    ix = _index(events, spec, False) if any(x.relations for x in kinds_of(spec).values()) else None
    if ix is not None:
        with ix.snapshot():
            for a, r, _, held in ix.links_to_kinds([it.id]):
                # (the relation of the materialization whose item holds the link, as the links table keeps it: an id
                #  keyed by its data matches no materialization's query, and its links were dropped)
                hk = kinds_of(spec).get(held or "")
                rel = hk.relations.get(r) if hk is not None and r in (hk.relations or {}) else relation_of(spec, a, r)
                if rel is not None and (k is None or k.name in rel.kinds):
                    out["in"].setdefault(rel.inverse, []).append(a)
            ids = {x for v in (*out["out"].values(), *out["in"].values()) for x in v}
            prefer = [x for r in (k.relations.values() if k else []) for x in r.kinds]
            seen = one_each(ix.items(None, ids=ids, moves=False), spec, prefer) if ids else {}
    else:
        seen = {}
    if not out["out"] and not out["in"]:
        return None
    from ..precedence import Kinds, starts, status
    info = Kinds(spec, ix)
    title = lambda x: x.fields.get("title") if isinstance(x.fields.get("title"), str) else ""      # noqa: E731
    kinds = kinds_of(spec)
    out["items"] = {i: {"materialization": x.kind, "state": x.state, "title": title(x), "name": display_name(kinds.get(x.kind or ""), x),
                        "done": status(x, info[x.kind], []) == "done"} for i, x in seen.items()}
    prec = {r: rel for r, rel in (k.relations.items() if k else []) if rel.precedence}
    out["waiting"] = [i for r in prec for i in out["out"].get(r, []) if not (out["items"].get(i) or {}).get("done")
                      and not (i in seen and starts(seen[i], prec[r]))]
    out["relations"] = {r: {"materializations": rel.kinds, "precedence": rel.precedence, "inverse": rel.inverse, "group": rel.group,
                            "starts_at": rel.starts_at} for r, rel in (k.relations.items() if k else [])}
    return out
