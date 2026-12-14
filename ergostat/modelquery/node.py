"""An item as a node in four graphs (docs/stories/07-an-item-as-a-node.md): its lifecycle (``next``), its makers
(``writers``, ``lineage``), its dependents (``readers``) and its neighbours (``causes``, ``caused``, ``neighbours``).

Every step reads one item's own fold (its events by its key, folded once with its history and kept until something new
of it is recorded: spec/items._folded, as its work log reads it), the item index (its row, its fields, its materialization's
moves), the model, and the record's own indexes (an event by its id, the events that name one as ``causedby``), each
bounded; never the record whole, so what a step costs grows with the item, not with the record. Object-centric process
mining (van der Aalst; OCEL 2.0) reads an object's lifecycle and its object graph together; data lineage (W3C PROV,
OpenLineage) says which activity, by which agent, made each attribute: the steps here are both, over ergostat's own
record."""

from __future__ import annotations

import json
import re
from urllib.parse import quote

from .ask import Asker
from .parse import QueryError
from .rows import (COMPUTED, LITERAL, MOST_ROWS, RUN, RUN_ENDS, URGENCY, Rows, _keeps, _names, _said, _stuck, col,
                   counted, finished_of, names_by)

HOPS = 4                  # how far causes and caused follow a chain through runs and events about no item (as made does)
OWN_EVENTS = 200          # an item's newest events whose causes (or what they caused) are followed
LOOKS = 2000              # lookups of what an event caused, in all (the record's causedby index), as made's
GETS = 300                # lookups of an event by its id, in all (the record's id index), for causes
NEIGHBOURS = 50           # the rows neighbours answers at most
RUNS_LOOKED = 100         # a writer's distinct causedby ids looked up to count its runs, at most
PEOPLE = ("owner", "web", "person", "page", "you")    # sources that are a person at the page or the command line
ERGOSTAT = "ergostat"


def _fold(a: Asker, item: str):
    """The item's events and its fold with its history (spec/items._folded), and its materialization; (None, None, k) when
    nothing is recorded about it or it cannot be read (said in notes)."""
    from ..spec import items as its
    a._kept("events", f"key == {item!r}")
    if a.dry:
        return [], None, None
    try:
        k = its.materialization_holding(a.p.events, a.spec, item)
        evs, it = its._folded(a.p.events, a.spec, k, item, a.until if a.past else None)
        return evs, it, k
    except Exception as e:                          # (never the answer's undoing)
        a.note(f"{item}'s fold could not be read ({type(e).__name__}: {e})")
        return [], None, None


def writer_of(source) -> str | None:
    """The block, collector or person an event's ``source`` names (a run's ``BLOCK/RUN`` is its block)."""
    return str(source).split("/", 1)[0] if source else None


def _who(a: Asker, w: str | None) -> dict:
    """A writer's kind (collector, block, ergostat, person, outside), its rung, and why it acts (its description; the
    goal it serves)."""
    spec = a.spec
    b = (getattr(spec, "blocks", None) or {}).get(w) if w else None
    if b is not None:
        agent = (getattr(a.model, "agents", None) or {}).get(w)
        rung = getattr(agent, "kind", None) if agent is not None else None
        if agent is None and hasattr(spec, "agents"):
            from ..spec.ir import block_rung
            rung = block_rung(spec, w)
        daemon = bool(getattr(b, "collector", False)) or w in (getattr(spec, "daemons", None) or {})   # (Spec.role)
        goal = getattr(b, "goal", None)
        why = b.description or None
        if goal:
            why = f"{why}; serves goal {goal}" if why else f"serves goal {goal}"
        return {"kind": "collector" if daemon else "block", "rung": rung, "why": why, "goal": goal,
                "link": f"/agents/{quote(w, safe='')}"}
    d = (getattr(spec, "daemons", None) or {}).get(w) if w else None
    if d is not None:
        return {"kind": "collector", "rung": "program", "why": getattr(d, "description", None) or None, "goal": None,
                "link": None}
    if w == ERGOSTAT:
        return {"kind": "ergostat", "rung": "program", "why": "ergostat's own bookkeeping", "goal": None, "link": None}
    if w in PEOPLE:
        return {"kind": "person", "rung": "person", "why": None, "goal": None, "link": None}
    return {"kind": "outside" if w else None, "rung": None, "why": None, "goal": None, "link": None}


def _run_of(a: Asker, e: dict, memo: dict) -> str | None:
    """The run an event was recorded in: its ``causedby`` when that is a run's start (``agent.started``), as ``made``
    reads a run's events; one lookup by id (the record's index), memoised."""
    cid = e.get("causedby")
    if not cid:
        return None
    if cid not in memo:
        c = a.p.events.get(cid) if len(memo) < GETS else None
        memo[cid] = f"{RUN}/{c['item']}/{c['id']}" if c and c.get("type") == "agent.started" and c.get("item") else None
    return memo[cid]


def _value(v):
    """A field's value as a table cell says it: a list or a map as its JSON, cut at 200 characters."""
    if isinstance(v, (dict, list)):
        t = json.dumps(v, default=str)
        return t if len(t) <= 200 else t[:199] + "…"
    return v


def _one(a: Asker, prev: Rows, step: str, at) -> str | None:
    ids = [str(r["id"]) for r in prev.rows if r.get("id") is not None]
    if len(ids) > 1:
        raise QueryError(f"{step} follows one item: item I | items | {step}; these are {len(ids)}", at)
    return ids[0] if ids else None


# ---- 1. its lifecycle: the likely next states

NEXT = ("state", "share", "moves", "finished", "from")


def next_states(a: Asker, prev: Rows, at) -> Rows:
    """The states its items are known to move to from the state it is in, all time (the item index's per-materialization
    count of each move, ``materialization_steps``: one indexed read), each with its ``share`` of those moves (0 to 1), how
    many (``moves``) and whether it finishes; none for an item in a finished state (the doc says so). With none on the
    record yet, the states the model says it moves on to (``finished.declared_next``: no share, 0 moves; the doc's
    ``declared``), so a sendback state is never shown as an end. A move into a
    lease's ``leased`` is the move from the state it was taken from, as the index counts it."""
    cols = [col("state", role="dim"), col("share", "number", "measure", COMPUTED), col("moves", "number", "measure"),
            col("finished", "bool", cls=COMPUTED), col("from", role="dim")]
    item = _one(a, prev, "next", at)
    k = prev.materialization
    if item is None or k is None:
        return Rows("next", cols, [], materialization=k)
    a.computed_reading(f"item.{item}", "next")
    now = next((r.get("state") for r in prev.rows if str(r.get("id")) == item and "state" in r), None)
    if now is None:
        got = a.sql("select state from item_list where materialization = :materialization and id = :item",
                    {"materialization": k, "item": item})
        now = got[1][0][0] if got and got[1] else None
    done = finished_of(a, k)
    if now is None or now in done:
        return Rows("next", cols, [], materialization=k, doc={"state": now, "finished": now in done})
    got = a.sql("select to_state, n from materialization_steps where materialization = :materialization and from_state = :state "
                "and to_state is not null and to_state != from_state", {"materialization": k, "state": now})
    moves = [(str(t), int(n or 0)) for t, n in (got[1] if got else []) if t not in ("leased",)]
    total = sum(n for _, n in moves)
    if not moves:                                    # none on the record yet: where the model says it goes (no share)
        from ..spec.finished import declared_next
        rows = [{"state": t, "share": None, "moves": 0, "finished": t in done, "from": now}
                for t in declared_next(a.spec, k, now)]
        return Rows("next", cols, rows, materialization=k, doc={"state": now, "moves": 0, "declared": bool(rows)})
    rows = [{"state": t, "share": round(n / total, 4) if total else None, "moves": n, "finished": t in done, "from": now}
            for t, n in sorted(moves, key=lambda x: (-x[1], x[0]))]
    return Rows("next", cols, rows, materialization=k, doc={"state": now, "moves": total})


# ---- 2. its makers: who wrote it, and each field's lineage

WRITERS = ("writer", "kind", "rung", "types", "events", "moves", "fields", "runs", "first", "last", "why", "goal",
           "declared", "link")


def _declared_writes(spec, k: str | None) -> dict[str, list[str]]:
    """Per field, the kinds of event of materialization ``k`` that write it, as written (``routed: queue ← data.queue``); a
    spread (``each field of data``) under ``*``. The model alone."""
    from ..spec.handlers import SPREAD
    kind = (getattr(spec, "items", None) or {}).get(k) if k else None
    out: dict[str, list[str]] = {}
    if kind is None:
        return out
    if kind.handlers is not None:
        for ev in kind.kinds:
            for f, v in ev.fields.items():
                if f == SPREAD:
                    out.setdefault("*", []).append(f"{ev.name}: each field of {_said(v)}")
                else:
                    out.setdefault(f, []).append(f"{ev.name}: {f} ← {_said(v)}")
    elif kind.on:                                   # (ergostat's own: each type it moves on, its data spread in)
        out["*"] = [f"each field of data ({', '.join(list(kind.on)[:4])}{', …' if len(kind.on) > 4 else ''})"]
    return out


def _types_of(spec, k: str | None) -> set[str]:
    """The event types materialization ``k``'s kinds of event name literally in their ``when`` (``type == 'x'``)."""
    kind = (getattr(spec, "items", None) or {}).get(k) if k else None
    if kind is None:
        return set()
    out = set(kind.on or ())
    for ev in kind.kinds if kind.handlers is not None else ():
        out |= set(re.findall(r"type\s*==\s*['\"]([^'\"]+)['\"]", _said(ev.when) if ev.when is not None else ""))
    q = getattr(kind, "query", None)
    out |= set(re.findall(r"type\s*==\s*['\"]([^'\"]+)['\"]", str(getattr(q, "text", q) or "")))
    return out


def _tally(a: Asker, item: str, by: dict, causes: dict):
    """One item's events counted into ``by`` by writer (types, events, moves, fields set, first, last) from its fold,
    and each writer's distinct ``causedby`` ids into ``causes`` (its runs, looked up later). Returns its materialization."""
    evs, it, kk = _fold(a, item)
    changed: dict[str, set] = {}
    for c in (it.changes if it is not None else ()):
        if c.get("op") not in ("rolled up", "refused"):
            changed.setdefault(c.get("event"), set()).add(_field(c.get("path")))
    for m in (it.moves if it is not None else ()):
        changed.setdefault(m.get("event"), set()).add("state")
    for e in evs:
        w = writer_of(e.get("source"))
        x = by.setdefault(w, {"types": {}, "events": 0, "moves": 0, "fields": set(), "first": None, "last": None})
        x["types"][e["type"]] = x["types"].get(e["type"], 0) + 1
        x["events"] = (x["events"] or 0) + 1
        got = changed.get(e.get("id"), set())
        x["fields"] |= got - {"state"}
        x["moves"] = (x["moves"] or 0) + ("state" in got)
        x["first"] = e["time"] if x["first"] is None else min(x["first"], e["time"])
        x["last"] = e["time"] if x["last"] is None else max(x["last"], e["time"])
        if e.get("causedby") and len(causes.setdefault(w, set())) < RUNS_LOOKED:
            causes[w].add(e["causedby"])
    return kk


SAMPLE = 20               # a materialization's newest items whose folds its writers' events and fields are read from


def writers(a: Asker, prev: Rows | None, k: str | None, at) -> Rows:
    """The blocks and collectors whose events fold into it: after one item, from its fold (each event's ``source``: its
    types, how many, the moves it made, the fields it set, its runs, first and last); after a materialization, its items'
    moves in the window by the source of the event that made each (the item index's moves, one indexed count per
    state, as a flow's rate by source) and the rest from its newest ``SAMPLE`` items' folds (said in the answer's
    notes); beside both, the blocks the model declares to take its items or to emit what its kinds of event name
    (``declared``). Each with its kind (collector, block, ergostat, person, outside), rung, and why it acts (its
    description, the goal it serves). The most first."""
    cols = [col("writer", role="dim"), col("kind", role="dim", cls=COMPUTED), col("rung", role="dim", cls=COMPUTED),
            col("types", "list", cls=COMPUTED), col("events", "number", "measure", COMPUTED),
            col("moves", "number", "measure", COMPUTED), col("fields", "list", cls=COMPUTED),
            col("runs", "number", "measure", COMPUTED), col("first", "time", "start", COMPUTED),
            col("last", "time", "end", COMPUTED), col("why", cls=LITERAL), col("goal", role="dim", cls=LITERAL),
            col("declared", cls=LITERAL), col("link", cls=LITERAL)]
    by: dict[str | None, dict] = {}
    causes: dict[str | None, set] = {}
    if prev is not None:                            # one item: its own fold
        item = _one(a, prev, "writers", at)
        if item is None:
            return Rows("writers", cols, [])
        a.computed_reading(f"item.{item}", "writers")
        kk = _tally(a, item, by, causes)
        k = kk.name if kk is not None else prev.materialization
    else:                                           # a materialization: its moves in the window by source; its newest items
        if k is None:
            return Rows("writers", cols, [])
        a.computed_reading(f"materialization.{k}", "writers")
        from ..spec import items as its
        got = a.sql("select state from model_states where materialization = :materialization", {"materialization": k})
        states = [r[0] for r in (got[1] if got else []) if r[0]]
        moved: dict = {}
        if not a.dry:
            for s in states:
                try:
                    for so, n in its.moved_by_source(a.p.events, a.spec, k, "to", s, a.since, a.until).items():
                        moved[writer_of(so)] = moved.get(writer_of(so), 0) + n
                except Exception as e:              # (the index busy: said, never a wrong number)
                    a.note(f"writers: could not be read ({type(e).__name__})")
                    break
        got = a.sql(f"select id from item_list where materialization = :materialization order by last desc limit {SAMPLE}",
                    {"materialization": k})
        newest = [str(r[0]) for r in (got[1] if got else [])]
        for i in newest:
            _tally(a, i, by, causes)
        for x in by.values():
            x["moves"] = None
        for w, n in moved.items():
            by.setdefault(w, {"types": {}, "events": None, "moves": None, "fields": set(), "first": None,
                              "last": None})["moves"] = n
        if newest:
            a.note(f"writers: moves in the window; events, fields and runs of its newest {len(newest)} items")
    memo: dict = {}
    for w, x in by.items():
        x["runs"] = len({r for c in causes.get(w, ()) if (r := _run_of(a, {"causedby": c}, memo))}) or None
    declared = _declared_writers(a, k)
    for w, why in declared.items():
        by.setdefault(w, {"types": {}, "events": None, "moves": None, "fields": set(), "first": None, "last": None,
                          "runs": None})["declared"] = why
    rows = []
    for w, x in by.items():
        who = _who(a, w)
        rows.append({"writer": w or "(no source)", "kind": who["kind"], "rung": who["rung"],
                     "types": sorted(x["types"], key=lambda t: -x["types"][t]), "events": x["events"],
                     "moves": x["moves"],
                     "fields": sorted(x["fields"]), "runs": x.get("runs"), "first": x["first"], "last": x["last"],
                     "why": who["why"], "goal": who["goal"], "declared": x.get("declared"), "link": who["link"]})
    rows.sort(key=lambda r: (-(r["events"] or 0), -(r["moves"] or 0), r["writer"]))
    return Rows("writers", cols, rows[:MOST_ROWS], materialization=k)


def _declared_writers(a: Asker, k: str | None) -> dict[str, str]:
    """The blocks the model declares to write materialization ``k``'s items: those that take them (``takes:``), and those
    whose runs may say (``on: {emits:}``) a type its kinds of event name. The model alone."""
    spec = a.spec
    if k is None or spec is None:
        return {}
    types = _types_of(spec, k)
    out: dict[str, str] = {}
    for b in (getattr(spec, "blocks", None) or {}).values():
        if b.takes is not None and b.takes.kind == k:
            out[b.name] = f"takes its items in {' or '.join(b.takes.at)}"
        emits = set(b.on.emits) if b.on is not None else set()
        if emits & types:
            said = ", ".join(sorted(emits & types))
            out[b.name] = f"{out[b.name]}; emits {said}" if b.name in out else f"emits {said}"
    return out


def _kind_of(k, e: dict | None) -> str | None:
    """The materialization's kind of event that takes ``e`` (its ``events:`` name); none for a materialization declaring none."""
    if k is None or e is None or getattr(k, "handlers", None) is None:
        return None
    try:
        ek = k.kind_of(e)
    except Exception:                               # (an expression that fails on one event: unnamed, not the answer)
        return None
    return ek.name if ek is not None else None


def _field(path) -> str:
    from ..spec.items import field_of
    return field_of(path or "") or "(whole)"


LINEAGE = ("field", "value", "set by", "kind", "rung", "event", "as", "run", "when", "changes", "why", "declared",
           "seen", "link", "declared by", "set in")


def lineage(a: Asker, prev: Rows, at) -> Rows:
    """A row per field of one item (its state first), and per field its materialization declares that it does not hold yet:
    its ``value`` now; the event that last set it (``event`` its type, ``as`` its materialization's kind of event), that
    event's writer (``set by``: its source's block or collector; ``kind``, ``rung``), its ``run`` (the event's
    ``causedby`` when that is a run's start), ``when``, how many ``changes`` it had, ``why`` (the writer's description
    and goal); and ``declared``, the kinds of event that write it as the materialization writes them. ``seen``: observed
    (set by an event) or declared (no event has set it yet). From the item's fold with its history (its events by its
    key), never the record."""
    cols = [col("field", role="dim"), col("value", cls=COMPUTED), col("set by", role="dim", cls=COMPUTED),
            col("kind", role="dim", cls=COMPUTED), col("rung", role="dim", cls=COMPUTED), col("event", role="dim"),
            col("as", role="dim", cls=COMPUTED), col("run", role="link", cls=COMPUTED), col("when", "time", cls=COMPUTED),
            col("changes", "number", "measure", COMPUTED), col("why", cls=LITERAL), col("declared", "list", cls=LITERAL),
            col("seen", role="dim", cls=COMPUTED), col("link", cls=LITERAL), col("declared by", cls=LITERAL),
            col("set in", role="link", cls=COMPUTED)]
    item = _one(a, prev, "lineage", at)
    if item is None:
        return Rows("lineage", cols, [])
    a.computed_reading(f"item.{item}", "lineage")
    evs, it, kk = _fold(a, item)
    k = kk.name if kk is not None else prev.materialization
    if it is None:
        return Rows("lineage", cols, [], materialization=k)
    by_id = {e.get("id"): e for e in evs}
    last: dict[str, dict] = {}
    n: dict[str, int] = {}
    for c in it.changes:
        if c.get("op") in ("rolled up", "refused"):
            continue
        f = _field(c.get("path"))
        n[f] = n.get(f, 0) + 1
        last[f] = c
    for m in it.moves:                               # (its state: set by the event that moved it)
        n["state"] = n.get("state", 0) + 1
        last["state"] = {"event": m.get("event"), "type": m.get("type"), "time": m.get("time")}
    declared = _declared_writes(a.spec, k)
    kind = (getattr(a.spec, "items", None) or {}).get(k) if k else None
    fields = ["state"] if it.state is not None or "state" in last else []
    fields += [f for f in it.fields if f not in fields]
    fields += [f for f in (getattr(kind, "declared", None) or {}) if f not in fields]
    memo: dict = {}
    rows = []
    for f in fields[:MOST_ROWS]:
        c = last.get(f)
        e = by_id.get(c.get("event")) if c else None
        w = writer_of(e.get("source")) if e else None
        who = _who(a, w) if e else {"kind": None, "rung": None, "why": None, "goal": None, "link": None}
        v = it.state if f == "state" else it.fields.get(f)
        if f in (getattr(kind, "relations", None) or {}) and isinstance(v, (list, tuple)) and len(v) == 1:
            v = v[0]                                 # (a relation's one id: change/1, never ["change/1"])
        rows.append({"field": f, "value": _value(v),
                     "set by": w if e else None, "kind": who["kind"], "rung": who["rung"],
                     "event": (e or {}).get("type") or (c or {}).get("type"), "as": _kind_of(kk, e),
                     "run": _run_of(a, e, memo) if e else None, "when": (c or {}).get("time"),
                     "changes": n.get(f, 0), "why": who["why"],
                     "declared": declared.get(f, []) + [x for x in declared.get("*", []) if f != "state"],
                     "seen": "observed" if c else "declared", "link": who["link"]})
    for r in rows:                                   # (the kinds of event alone, a table's short words for declared)
        r["declared by"] = ", ".join(dict.fromkeys(x.split(":", 1)[0] for x in r["declared"])) or None
    for r, f in zip(rows, fields[:MOST_ROWS], strict=False):   # what set it, to open: its run, else the episode its
        c = last.get(f)                                         # writer was in (a daemon's), else the event itself
        e = by_id.get(c.get("event")) if c else None
        r["set in"] = r["run"] or (episode_at(a, r["set by"], e["time"]) if e and r["set by"] else None) \
            or (e or {}).get("id")
    return Rows("lineage", cols, rows, materialization=k)


def episode_at(a: Asker, block: str | None, t: float) -> str | None:
    """The episode a continuous block (a daemon, a controller) was in at ``t``: its newest begun by then (its id range
    of the item index, one row)."""
    from ..spec.episodeitems import EPISODE
    if not block:
        return None
    lo = f"{EPISODE}/{block}/"
    got = a.sql("select id from item_list where materialization = :k and id >= :lo and id < :hi and first <= :t "
                "order by first desc limit 1", {"k": EPISODE, "lo": lo, "hi": lo[:-1] + "0", "t": t})
    return got[1][0][0] if got and got[1] else None


# ---- 3. its dependents: what in the model reads it now

READERS = ("id", "kind", "name", "why", "now", "when", "state", "stuck at", "system", "link")


def readers(a: Asker, graph, prev: Rows | None, ks: list[str], at) -> Rows:
    """What in the model reads it. After a materialization: ``counted`` (every part that counts its items, with why). After
    one item: that, narrowed to the item as it is now (its state and fields from the item index; its moves, when a flow
    counts them, from its fold: never the record): a
    stock's or auxiliary's sensor counting its state with its fields holding the sensor's ``where`` (``now``); a flow
    that counted a move it made (``when``); a block that takes it now (its ``at`` state and ``where``) or took it (its
    runs: the item index's ``run_links``); the goals on those or served by those blocks, each with its state and where
    a stuck one stops; the feedback loops through them; and the owner's dashboards whose queries name its materialization.
    The stuck goals first among the goals."""
    from ..spec.footprint import _holds, kind_footprint
    cols = [col("id", role="link", cls=LITERAL), col("kind", role="dim", cls=LITERAL),
            col("name", role="dim", cls=LITERAL), col("why", cls=COMPUTED), col("now", "bool", cls=COMPUTED),
            col("when", "time", cls=COMPUTED), col("state", cls=COMPUTED), col("stuck at", cls=COMPUTED),
            col("system", role="dim", cls=LITERAL), col("link", cls=LITERAL)]
    if prev is None:
        got = counted(a, graph, ks)
        for r in got.rows:
            r.setdefault("now", None)
            r.setdefault("when", None)
        rows = got.rows + [r for k in ks for r in _dashboards(a, k)]
        return Rows("readers", cols, rows, materialization=ks[0] if len(ks) == 1 else None)
    item = _one(a, prev, "readers", at)
    k = prev.materialization
    if item is None or k is None:
        return Rows("readers", cols, [], materialization=k)
    a.computed_reading(f"item.{item}", "readers")
    fp = kind_footprint(a.spec, k)
    if fp is None:
        return Rows("readers", cols, [], materialization=k)
    got = a.sql("select state from item_list where materialization = :materialization and id = :item",
                {"materialization": k, "item": item})
    state = got[1][0][0] if got and got[1] else None
    got = a.sql("select field, value from item_fields where materialization = :materialization and id = :item",
                {"materialization": k, "item": item})
    fields = {f: _parsed(v) for f, v in (got[1] if got else []) if f is not None}
    moves = []                                       # (its moves, for the flows that counted one: from its fold,
    if any(c["kind"] == "flow" for c in fp["counted_in"]):   # its events by its key, as its other panels read it)
        _evs, it, _k = _fold(a, item)
        moves = list(it.moves) if it is not None else []
    spans = [(m["to"], m["time"], moves[j + 1]["time"] if j + 1 < len(moves) else None) for j, m in enumerate(moves)]
    rows: list[dict] = []
    kept: set[str] = set()
    for c in fp["counted_in"]:
        m = c.get("measure")
        what = f"the {m} of its items" if m and m != "count" else "its items"
        if c["kind"] == "flow":
            s = c.get("entering") or c.get("leaving")
            hit = [e if c.get("entering") else lf for st, e, lf in spans if st == s and (c.get("entering") or lf)]
            if not hit or not _holds(c.get("where"), fields):
                continue
            way = "into" if c.get("entering") else "out of"
            rows.append({"kind": "flow", "name": c["name"], "why": f"counted its move {way} {s}", "now": False,
                         "when": max(hit), "system": c.get("system"),
                         "link": f"/diagrams?around={quote('flow/' + c['name'], safe='/')}"})
        else:
            if (c["states"] and state not in c["states"]) or not _holds(c.get("where"), fields):
                continue
            rows.append({"kind": c["kind"], "name": c["name"], "now": True, "when": None, "system": c.get("system"),
                         "why": f"counts {what} in {', '.join(c['states']) or 'every state'}: counts it now"
                                + (f" ({state})" if state else ""),
                         "link": f"/diagrams?around={quote(c['kind'] + '/' + c['name'], safe='/')}"})
        kept.add(c["part"])
    took = _took_by(a, k, item)
    for t in fp["taken_by"]:
        now = state in t["at"] and _holds(t.get("where"), fields)
        runs = took.get(t["block"], 0)
        if not now and not runs:
            continue
        why = f"{t['says']}: takes it now" + (f" ({state})" if state else "") if now else \
            f"took it ({runs} run{'s' if runs != 1 else ''})"
        rows.append({"kind": "block", "name": t["block"], "why": why, "now": now, "when": None, "system": t.get("system"),
                     "link": f"/diagrams?view=blocks&around={quote('block/' + t['block'], safe='/')}"})
        kept |= {f"block.{t['block']}", *t.get("out", [])}
    goals = []
    for g in fp["goals"]:
        served = g["why"].startswith("served by block ") and f"block.{g['why'][len('served by block '):]}" in kept
        if g["of"] not in kept and not served:
            continue
        now = (a.snap.get("loops") or {}).get(g["goal"]) or {}     # (the moment's snapshot: only for a goal kept)
        node = graph.nodes.get(f"goal.{g['goal']}")
        keeps = (_keeps(a, node) if node is not None else None) or f"{g['of'].split('.', 1)[-1]} {g['hold']}"
        goals.append({"kind": "goal", "name": g["goal"], "why": f"keeps {keeps}, {g['why']}", "now": True, "when": None,
                      "system": g.get("system"), "state": now.get("word") or "unmeasured",
                      "link": f"/goals/{quote(g['goal'], safe='')}",
                      "stuck at": _stuck(a, node) if node is not None else None})
        kept.add(f"goal.{g['goal']}")
    goals.sort(key=lambda r: URGENCY.get(r["state"], 2))
    rows += goals
    for lp in fp["loops"]:
        through = [x for x in lp["parts"] if x in kept]
        if not through:
            continue
        rows.append({"kind": "loop", "name": lp["name"], "now": True, "when": None, "system": None, "link": None,
                     "why": f"a feedback loop through {', '.join(x.split('.', 1)[-1] for x in through)}"})
    rows += _dashboards(a, k)
    for r in rows:
        r["id"] = f"{r['kind']}.{r['name']}"
        r.setdefault("state", None)
        r.setdefault("stuck at", None)
    return Rows("readers", cols, rows, materialization=k, doc={"state": state})


def _parsed(v):
    if isinstance(v, str) and v[:1] in "[{":
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _took_by(a: Asker, k: str, item: str) -> dict[str, int]:
    """How many runs of each block took the item (``ergostat.run``'s ``item``, read from its inverse ``runs``: the item
    index's links, kept past a block's run cap)."""
    from ..spec.runitems import run_of
    from .related import follow
    try:
        got, _cut = follow(a, [(item, k)], "runs")
    except QueryError:
        return {}
    out: dict[str, int] = {}
    for _, x, _k in got:
        b = (run_of(x) or (None, None))[0]
        if b:
            out[b] = out.get(b, 0) + 1
    return out


def _dashboards(a: Asker, k: str) -> list[dict]:
    """The owner's dashboards with a panel whose query names materialization ``k`` (as a word): the model alone."""
    out = []
    word = re.compile(rf"(?<![\w.-]){re.escape(k)}(?![\w-])")
    for d in (getattr(a.spec, "dashboards", None) or {}).values():
        if d.materialization == k:
            continue                                 # (its own list or item page: not another's interest)
        if any(word.search(json.dumps(p.params, default=str)) for p in d.panels):
            out.append({"kind": "dashboard", "name": d.name, "why": f"a dashboard that asks of {k}"
                        + (f": {d.title}" if d.title else ""), "now": None, "when": None, "system": d.system,
                        "link": f"/{quote(d.name, safe='')}", "id": f"dashboard.{d.name}", "state": None,
                        "stuck at": None})
    return out


# ---- 4. its neighbours: what caused it, what it caused, and its relations

CAUSES = ("item", "materialization", "name", "state", "what", "source", "type", "caused", "events", "hops", "first", "last",
          "way", "link")


def _chain_cols() -> list[dict]:
    return [col("item", role="link", cls=COMPUTED), col("materialization", role="dim"), col("name", cls=COMPUTED),
            col("state", role="dim"), col("what", cls=COMPUTED), col("source", role="dim", cls=COMPUTED),
            col("type", role="dim", cls=COMPUTED), col("caused", role="dim", cls=COMPUTED),
            col("events", "number", "measure", COMPUTED), col("hops", "number", cls=COMPUTED),
            col("first", "time", "start", COMPUTED), col("last", "time", "end", COMPUTED),
            col("way", role="dim", cls=COMPUTED), col("link", cls=COMPUTED)]


def _about(e: dict) -> str | None:
    """The item an event is about, when it names one (``kind/key``): never a block's or ergostat's own name."""
    it = e.get("item")
    return it if isinstance(it, str) and "/" in it else None


def _add(on: dict, key, base: dict, e_time: float, mine: dict, hops: int) -> None:
    x = on.setdefault(key, {**base, "events": 0, "first": e_time, "last": e_time, "hops": hops, "caused": {}})
    x["events"] += 1
    x["first"], x["last"] = min(x["first"], e_time), max(x["last"], e_time)
    x["hops"] = min(x["hops"], hops)
    t = mine.get("type")
    if t:
        x["caused"][t] = x["caused"].get(t, 0) + 1


def causes(a: Asker, prev: Rows, at) -> Rows:
    """Upstream: what caused its events. For each of its newest ``OWN_EVENTS`` events, the event it names as
    ``causedby`` (the record's id index), and on through a run's start (the run is a row: ``ergostat.run/BLOCK/ID``,
    then what started the run) and events about no item, up to ``HOPS`` steps; a row per other item reached, per run,
    and per event about no item that ends a chain (a collector's webhook: its source and type). ``events``: how many of
    its events trace to it; ``caused``: the types of its events it caused; ``hops``: the fewest steps. ``GETS``
    lookups at most, said when cut."""
    item = _one(a, prev, "causes", at)
    if item is None:
        return Rows("causes", _chain_cols(), [])
    a.computed_reading(f"item.{item}", "causes")
    evs, _it, _k = _fold(a, item)
    if a.dry:
        return Rows("causes", _chain_cols(), [])
    ev = a.p.events
    own = {x.get("id") for x in evs}
    memo: dict[str, dict | None] = {}
    on: dict = {}
    cut = False
    for e in [x for x in evs if not str(x.get("type", "")).startswith("claude.")][-OWN_EVENTS:]:
        cid, hops, seen = e.get("causedby"), 1, set()
        while cid and hops <= HOPS and cid not in seen:
            seen.add(cid)
            if cid not in memo:
                if len(memo) >= GETS:
                    cut = True
                    break
                memo[cid] = ev.get(cid)
            c = memo[cid]
            if c is None or c.get("id") in own:      # (gone; or its own event, keyed by its data: its own chain)
                break
            other = _about(c)
            if c.get("type") == "agent.started" and c.get("item"):
                run = f"{RUN}/{c['item']}/{c['id']}"
                _add(on, run, {"item": run, "what": f"a run of {c['item']}", "source": c["item"], "type": c["type"]},
                     e["time"], e, hops)
            elif other == item:
                break                                # (its own event: what caused that is its own chain)
            elif other is not None:
                _add(on, other, {"item": other, "what": None, "source": writer_of(c.get("source")), "type": c["type"]},
                     e["time"], e, hops)
                break                                # (another item: what caused it is its own)
            elif not c.get("causedby"):              # (an event about no item ends the chain: who said it)
                key = ("event", writer_of(c.get("source")), c.get("type"))
                _add(on, key, {"item": None, "what": f"{writer_of(c.get('source')) or 'someone'}'s {c.get('type')}",
                               "source": writer_of(c.get("source")), "type": c.get("type")}, e["time"], e, hops)
            cid, hops = c.get("causedby"), hops + 1
        if cut:
            break
    if cut:
        a.note(f"causes: the first {GETS} lookups of an event by its id")
    return _chain_rows(a, on, "upstream", "causes")


def caused(a: Asker, prev: Rows, at) -> Rows:
    """Downstream: what its events caused on other items. For each of its newest ``OWN_EVENTS`` events, the events
    that name it as ``causedby`` (the record's causedby index), through a run it started (the run a row; its start and
    end never followed past) and events about no item, up to ``HOPS`` steps; a row per other item an event landed on,
    and per run. ``LOOKS`` lookups at most, said when cut."""
    item = _one(a, prev, "caused", at)
    if item is None:
        return Rows("caused", _chain_cols(), [])
    a.computed_reading(f"item.{item}", "caused")
    evs, _it, _k = _fold(a, item)
    if a.dry:
        return Rows("caused", _chain_cols(), [])
    ev = a.p.events
    until = a.until if a.past else None
    on: dict = {}
    looks, cut = 0, False
    for e in [x for x in evs if not str(x.get("type", "")).startswith("claude.")][-OWN_EVENTS:]:
        ask, seen = [e["id"]], {e["id"]}
        for hops in range(1, HOPS + 1):
            nxt = []
            for cid in ask:
                if looks >= LOOKS:
                    cut = True
                    break
                looks += 1
                for c in ev.caused_by(cid):
                    if until is not None and c["time"] > until:
                        continue
                    other = _about(c)
                    if c.get("type") == "agent.started" and c.get("item"):
                        run = f"{RUN}/{c['item']}/{c['id']}"
                        _add(on, run, {"item": run, "what": f"a run of {c['item']}", "source": c["item"],
                                       "type": c["type"]}, c["time"], e, hops)
                        if c["id"] not in seen:
                            seen.add(c["id"])
                            nxt.append(c["id"])      # (what the run made: its own events, the next step)
                    elif other == item or c.get("type") in RUN_ENDS:
                        continue
                    elif other is not None and not other.startswith(RUN + "/"):
                        _add(on, other, {"item": other, "what": None, "source": writer_of(c.get("source")),
                                         "type": c["type"]}, c["time"], e, hops)
                    elif c["id"] not in seen:
                        seen.add(c["id"])
                        nxt.append(c["id"])          # (about no item: what it caused, the next step)
            ask = nxt
            if not ask or cut:
                break
        if cut:
            break
    if cut:
        a.note(f"caused: the first {LOOKS} lookups of what its events caused")
    return _chain_rows(a, on, "downstream", "caused")


def _chain_rows(a: Asker, on: dict, way: str, kind: str) -> Rows:
    ids = [x["item"] for x in on.values() if x.get("item")]
    said = describe(a, ids)
    rows = []
    for x in on.values():
        d = said.get(x["item"], {}) if x.get("item") else {}
        rows.append({"item": x.get("item"), "materialization": d.get("materialization"), "name": d.get("name"),
                     "state": d.get("state"), "what": x.get("what") or d.get("name") or x.get("item"),
                     "source": x.get("source"), "type": x.get("type"),
                     "caused": ", ".join(sorted(x["caused"], key=lambda t: -x["caused"][t])) or None,
                     "events": x["events"], "hops": x["hops"], "first": x["first"], "last": x["last"], "way": way,
                     "link": None})
    rows.sort(key=lambda r: (r["hops"], -(r["last"] or 0)))
    return Rows(kind, _chain_cols(), rows[:MOST_ROWS])


def describe(a: Asker, ids: list[str]) -> dict[str, dict]:
    """Each item's materialization, state and name (its materialization's ``name:`` over its fields, else its title), from the
    item index's rows and fields for those ids alone."""
    from .rows import ABOUT, TITLED
    out: dict[str, dict] = {}
    ids = list(dict.fromkeys(i for i in ids if i))[:MOST_ROWS]
    if not ids:
        return out
    names = ", ".join(f"'{t}'" for t in dict.fromkeys((*TITLED, *ABOUT)))
    ps = {f"d{k}": x for k, x in enumerate(ids)}
    got = a.sql(f"select materialization, id, state from item_list where id in ({', '.join(f':d{k}' for k in range(len(ids)))})",
                ps)
    for k, i, st in (got[1] if got else []):
        out.setdefault(i, {"materialization": k, "state": st, "fields": {}})
    for k in {r["materialization"] for r in out.values() if r["materialization"]}:   # (its fields: by its materialization, indexed)
        mine = [i for i, r in out.items() if r["materialization"] == k]
        ps = {"materialization": k, **{f"d{j}": x for j, x in enumerate(mine)}}
        got = a.sql(f"select id, field, value from item_fields where materialization = :materialization and field in ({names}) "
                    f"and id in ({', '.join(f':d{j}' for j in range(len(mine)))})", ps)
        for i, fld, val in (got[1] if got else []):
            if fld and val not in (None, ""):
                out[i]["fields"][fld] = val
    for k in {r["materialization"] for r in out.values() if r["materialization"]}:
        mine = [{"id": i} for i, r in out.items() if r["materialization"] == k]
        if names_by(a.spec, k):
            _names(a, k, mine)
        for m in mine:
            f = out[m["id"]]["fields"]
            out[m["id"]]["name"] = m.get("name") or next((str(f[t]) for t in TITLED if f.get(t)), None)
    return out


NEIGHBOURS_COLS = ("item", "materialization", "name", "state", "way", "how", "events", "last", "link")


def neighbours(a: Asker, prev: Rows, at) -> Rows:
    """Its relations both ways (``relations``), what caused its events (``causes``) and what they caused
    (``caused``), as one table: ``way`` related, upstream or downstream; ``how`` the relation's name, or what caused
    what (``caused ticket.routed``); at most ``NEIGHBOURS`` rows, its relations first. ``as graph`` draws it with the
    item in the middle."""
    from .rows import relations
    cols = [col("item", role="link", cls=COMPUTED), col("materialization", role="dim"), col("name", cls=COMPUTED),
            col("state", role="dim"), col("way", role="dim", cls=COMPUTED), col("how", cls=COMPUTED),
            col("events", "number", "measure", COMPUTED), col("last", "time", cls=COMPUTED), col("link", cls=COMPUTED)]
    item = _one(a, prev, "neighbours", at)
    if item is None:
        return Rows("neighbours", cols, [])
    rows: list[dict] = []
    for r in relations(a, [item], at).rows:
        rows.append({"item": r["other"], "materialization": r.get("materialization"), "name": r.get("name") or r.get("title"),
                     "state": r.get("state"), "way": "related",
                     "how": r["relation"] if r["way"] == "it names" else f"{r['relation']} (names it)",
                     "events": None, "last": None, "link": None})
    chained: dict = {}
    for got in (causes(a, prev, at), caused(a, prev, at)):
        for r in got.rows:
            how = (f"caused its {r['caused']}" if r["way"] == "upstream" and r.get("caused")
                   else f"its {r['caused']} caused {r['type']}" if r.get("caused") else r.get("type"))
            key = r["item"] or (r["way"], r["what"])
            x = chained.get(key)
            if x is not None:                        # (both ways: it started a run that wrote back to it)
                x.update(way="both", how=f"{x['how']}; {how}", events=(x["events"] or 0) + (r["events"] or 0),
                         last=max(x["last"] or 0, r["last"] or 0))
                continue
            chained[key] = {"item": r["item"], "materialization": r["materialization"], "name": r["name"] or r["what"],
                            "state": r["state"], "way": r["way"], "how": how, "events": r["events"], "last": r["last"],
                            "link": None}
    rows += list(chained.values())
    if len(rows) > NEIGHBOURS:
        a.note(f"neighbours: the first {NEIGHBOURS} of {len(rows)}")
    me = describe(a, [item]).get(item) or {}
    return Rows("neighbours", cols, rows[:NEIGHBOURS], of=[item], doc={"name": me.get("name") or item})


def neighbours_graph(rows: Rows) -> dict:
    """The S5 graph of an item's neighbours: the item in the middle, each neighbour a node (its state in its label), an edge
    from cause to effect (upstream into the item, downstream out of it) or along the relation (it names: out of it)."""
    from ..datasources._frames import _graph
    from ..query.graphs import panel
    me = rows.of[0] if rows.of else "(it)"
    ids, labels, kinds = [me], [str((rows.doc or {}).get("name") or me)], ["item"]
    src, dst, rel = [], [], []
    for r in rows.rows:
        nid = r["item"] or f"{r['way']}:{r['name']}"
        if nid not in ids:
            ids.append(nid)
            name = str(r["name"] or r["item"] or nid)
            labels.append(f"{name} · {r['state']}" if r.get("state") else name)
            kinds.append("item" if r["item"] else "event")
        out = r["way"] in ("downstream", "both") or (r["way"] == "related" and not str(r["how"]).endswith("(names it)"))
        src.append(me if out else nid)
        dst.append(nid if out else me)
        rel.append(str(r["how"] or r["way"]))
    full = {"kind": "lineage",
            "nodes": {"id": ids, "label": labels, "type": kinds, "fields": []},
            "edges": {"id": [f"{s}->{d}:{i}" for i, (s, d) in enumerate(zip(src, dst, strict=True))], "source": src,
                      "target": dst, "relation": rel, "evidence": ["observed"] * len(src), "fields": []},
            "semantics": {"paths_real": True}, "time": {"mode": "snapshot"},
            "omitted": {"nodes": 0, "edges": 0, "weight_share": 0, "how": ""}}
    return panel(_graph(full), {})


# ---- what it is: a materialization's representative fields (story 6, G1)

INFER_SAMPLE = 200        # a materialization's newest items its representative fields are inferred from
INFER_MOST = 4            # the representative fields inferred, at most
HOLD_SHARE = 0.8          # of its items a field must hold to be one
VARY_SHARE = 0.5          # its values distinct in at least this share of those that hold it
WORDS_MOST = 120          # a value read as words is at most this long, typically
_INFERRED: dict = {}      # (materialization, its newest item's last, the model) → its inferred fields
_IDLIKE = re.compile(r"^(?:[0-9a-f]{12,}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|\d+)$", re.I)
INFERRED_WORDS = "inferred: the fields its objects differ in; declare show: to choose"


def representative(a: Asker, k: str | None) -> tuple[list[str], bool]:
    """The fields that say what one of ``k``'s objects is and why it matters, most telling first, and whether they were
    inferred: its ``show:`` as declared (its state and a lease left out); with none, inferred (invariant 11: said so)
    from its newest ``INFER_SAMPLE`` items' fields (``item_fields`` for those ids alone, never the materialization's every
    item): those at least ``HOLD_SHARE`` of them hold, whose values vary (distinct in at least ``VARY_SHARE`` of them),
    and that read as words (text, not an id, a hash or a path, ``WORDS_MOST`` characters typically), a time, or a link
    to another object; never its name's field, its key or an id; at most ``INFER_MOST``, in their declared order, else
    by name."""
    kind = (getattr(a.spec, "items", None) or {}).get(k) if k else None
    if kind is None:
        return [], False
    shown = [str(f) for f in (getattr(kind, "show", None) or ()) if str(f) not in ("state", "lease")]
    if shown:
        return shown, False
    got = a.sql(f"select id, last from item_list where materialization = :materialization order by last desc limit {INFER_SAMPLE}",
                {"materialization": k})
    ids = [str(r[0]) for r in (got[1] if got else [])]
    if not ids:
        return [], True
    key = (k, got[1][0][1], id(a.spec))
    if key in _INFERRED:
        return _INFERRED[key], True
    ps = {"materialization": k, **{f"r{j}": x for j, x in enumerate(ids)}}
    got = a.sql(f"select id, field, value from item_fields where materialization = :materialization and id in "
                f"({', '.join(f':r{j}' for j in range(len(ids)))})", ps)
    by: dict[str, list] = {}
    for _i, f, v in (got[1] if got else []):
        if f not in ("state", "lease") and v not in (None, ""):
            by.setdefault(str(f), []).append(v)
    declared = getattr(kind, "declared", None) or {}
    types = {f: getattr(getattr(d, "type", None), "base", None) for f, d in declared.items()}
    from ..spec.ir import own_type
    from ..spec.items import materializations_of
    name_field = str(getattr(getattr(kind, "display", None), "text", "") or "").strip()
    out = []
    for f in [*[x for x in declared if x in by], *sorted(x for x in by if x not in declared)]:
        vs = by[f]
        if f == name_field or f == "id" or f.endswith("_id") or f in (kind.key or ()):
            continue                                 # (its name is its heading; its key and ids say nothing more)
        if len(vs) < HOLD_SHARE * len(ids):
            continue
        timed = types.get(f) == "time" or own_type(k, f, vs[:50]) == "time"
        texts = [v for v in vs if isinstance(v, str)]
        linked = len(texts) == len(vs) and all("/" in v and " " not in v and materializations_of(a.spec, v) for v in texts[:20])
        words = len(texts) == len(vs) and not any(_IDLIKE.match(v) or ("/" in v and " " not in v) or v[:1] in "[{"
                                                  for v in texts[:50])
        if words:
            lens = sorted(len(v) for v in texts)
            words = lens[len(lens) // 2] <= WORDS_MOST
        if not (timed or linked or words):
            continue
        if not (linked or timed) and len({str(v) for v in vs}) < VARY_SHARE * len(vs):
            continue
        out.append(f)
        if len(out) >= INFER_MOST:
            break
    if len(_INFERRED) > 256:
        _INFERRED.clear()
    _INFERRED[key] = out
    return out, True
