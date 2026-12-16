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
from .rows import MOST_IDS as R_MOST_IDS
from .rows import (COMPUTED, LITERAL, MOST_ROWS, RUN, RUN_ENDS, URGENCY, Rows, _keeps, _names, _said, _stuck, col,
                   counted, finished_of, names_by)

HOPS = 4                  # how far causes and caused follow a chain through runs and events about no item (as made does)
OWN_EVENTS = 200          # an item's newest events whose causes (or what they caused) are followed
LOOKS = 2000              # lookups of what an event caused, in all (the record's causedby index), as made's
GETS = 300                # lookups of an event by its id, in all (the record's id index), for causes
NEIGHBOURS = 50           # the rows neighbours answers at most
NEIGHBOURS_DRAWN = 2000   # the neighbours its graph draws at most (grouped by materialization when they are many)
NEIGHBOURS_ALONE = 24     # the neighbours its graph draws each alone at most; past it, grouped by materialization
RUNS_LOOKED = 100         # a writer's distinct causedby ids looked up to count its runs, at most
PEOPLE = ("owner", "web", "person", "page", "you")    # sources that are a person at the page or the command line
ERGOSTAT = "ergostat"


def _fold(a: Asker, item: str, within: str | None = None):
    """The item's events and its fold with its history (spec/items._folded), and its materialization (``within``, when
    the caller knows it: an id two materializations hold, a review keyed by its question's id, is folded as the one
    asked); (None, None, k) when nothing is recorded about it or it cannot be read (said in notes)."""
    from ..spec import items as its
    a._kept("events", f"key == {item!r}")
    if a.dry:
        return [], None, None
    try:
        k = (getattr(a.spec, "items", None) or {}).get(within) if within else None
        k = k if k is not None else its.materialization_holding(a.p.events, a.spec, item)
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


def _tally(a: Asker, item: str, by: dict, causes: dict, within: str | None = None):
    """One item's events counted into ``by`` by writer (types, events, moves, fields set, first, last) from its fold,
    and each writer's distinct ``causedby`` ids into ``causes`` (its runs, looked up later). Returns its materialization."""
    evs, it, kk = _fold(a, item, within)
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
MOST_KINDS = 40           # the kinds of thing (materializations) a slice's writers or lineage reads, at most (said when cut)
SLICE_SAMPLE = 60         # a slice's newest items folded, shared among its kinds (SLICE_LEAST a kind at least, SAMPLE at most)
SLICE_LEAST = 5


def _per_kind(n: int) -> int:
    """How many of each kind's newest items a slice of ``n`` kinds folds: ``SAMPLE`` for one, fewer as there are more."""
    return SAMPLE if n <= 1 else max(SLICE_LEAST, min(SAMPLE, SLICE_SAMPLE // n))


def _writer_cols() -> list[dict]:
    return [col("writer", role="dim"), col("kind", role="dim", cls=COMPUTED), col("rung", role="dim", cls=COMPUTED),
            col("types", "list", cls=COMPUTED), col("events", "number", "measure", COMPUTED),
            col("moves", "number", "measure", COMPUTED), col("fields", "list", cls=COMPUTED),
            col("runs", "number", "measure", COMPUTED), col("first", "time", "start", COMPUTED),
            col("last", "time", "end", COMPUTED), col("why", cls=LITERAL), col("goal", role="dim", cls=LITERAL),
            col("declared", cls=LITERAL), col("link", cls=LITERAL)]


def _kind_tally(a: Asker, k: str, by: dict, causes: dict, sample: int) -> int:
    """A materialization's writers counted into ``by``: its moves in the window by the source of the event that made each
    (the item index's moves, one indexed count per state) and the rest from the folds of its newest ``sample`` items.
    Returns how many items were folded."""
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
    newest = _newest(a, k, sample)
    for i in newest:
        _tally(a, i, by, causes, k)
    for x in by.values():
        x["moves"] = None
    for w, n in moved.items():
        by.setdefault(w, {"types": {}, "events": None, "moves": None, "fields": set(), "first": None,
                          "last": None})["moves"] = n
    return len(newest)


FOLD_EVENTS = 20000       # the events a kind's newest items may hold in all to be folded for writers or lineage


def _newest(a: Asker, k: str, sample: int) -> list[str]:
    """A materialization's newest ``sample`` items, while the events they hold come to at most ``FOLD_EVENTS`` (the item
    index's count of each item's events; the newest always), so what a fold costs is bounded when its items are long."""
    got = a.sql(f"select id, events from item_list where materialization = :materialization order by last desc "
                f"limit {int(sample)}", {"materialization": k})
    out, n = [], 0
    for i, evs in (got[1] if got else []):
        n += int(evs or 0)
        if out and n > FOLD_EVENTS:
            break
        out.append(str(i))
    return out


ITEMS_EVENTS = 60000      # the events several items given (… | items | lineage) may hold in all to be folded


def _bounded(a: Asker, step: str, pairs: list[tuple[str, str | None]]) -> list[tuple[str, str | None]]:
    """Several items given, ``(id, materialization)``: at most ``MOST_IDS`` of them, in their order, while the events they
    hold come to at most ``ITEMS_EVENTS`` (the item index's count; the first always); said in the notes when cut."""
    pairs = list(dict.fromkeys(pairs))
    given = len(pairs)
    pairs = pairs[:R_MOST_IDS]
    if pairs and not a.dry:
        ps = {f"i{j}": i for j, (i, _k) in enumerate(pairs)}
        got = a.sql(f"select id, materialization, events from item_list where id in "
                    f"({', '.join(f':i{j}' for j in range(len(pairs)))})", ps)
        held = {(str(i), k): int(n or 0) for i, k, n in (got[1] if got else [])}
        anyk = {str(i): int(n or 0) for i, _k, n in (got[1] if got else [])}
        out, n = [], 0
        for i, k in pairs:
            n += held.get((i, k), anyk.get(i, 0))
            if out and n > ITEMS_EVENTS:
                break
            out.append((i, k))
        pairs = out
    if len(pairs) < given:
        a.note(f"{step}: the first {len(pairs)} of {given} items (at most {R_MOST_IDS}, holding at most "
               f"{ITEMS_EVENTS} events)")
    return pairs


def _writer_rows(a: Asker, k: str | None, by: dict, causes: dict, memo: dict) -> list[dict]:
    """The rows of ``by`` (a writer each, as ``writers`` says it), with each writer's runs looked up and the blocks the
    model declares to write ``k``'s items beside them; the most first."""
    for w, x in by.items():
        x["runs"] = len({r for c in causes.get(w, ()) if (r := _run_of(a, {"causedby": c}, memo))}) or None
    for w, why in _declared_writers(a, k).items():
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
    return rows


def writers(a: Asker, prev: Rows | None, k: str | None, at) -> Rows:
    """The blocks and collectors whose events fold into it: after one item, from its fold (each event's ``source``: its
    types, how many, the moves it made, the fields it set, its runs, first and last); after a materialization, its items'
    moves in the window by the source of the event that made each (the item index's moves, one indexed count per
    state, as a flow's rate by source) and the rest from its newest ``SAMPLE`` items' folds (said in the answer's
    notes); beside both, the blocks the model declares to take its items or to emit what its kinds of event name
    (``declared``). Each with its kind (collector, block, ergostat, person, outside), rung, and why it acts (its
    description, the goal it serves). The most first. The doc's ``reads``: the blocks that read it (``_reads``), for
    ``as graph``."""
    cols = _writer_cols()
    by: dict[str | None, dict] = {}
    causes: dict[str | None, set] = {}
    ids = None
    if prev is not None:                            # one item: its own fold
        item = _one(a, prev, "writers", at)
        if item is None:
            return Rows("writers", cols, [])
        a.computed_reading(f"item.{item}", "writers")
        kk = _tally(a, item, by, causes, prev.materialization)
        k = kk.name if kk is not None else prev.materialization
        ids = [item]
    else:                                           # a materialization: its moves in the window by source; its newest items
        if k is None:
            return Rows("writers", cols, [])
        a.computed_reading(f"materialization.{k}", "writers")
        n = _kind_tally(a, k, by, causes, SAMPLE)
        if n:
            a.note(f"writers: moves in the window; events, fields and runs of its newest {n} items")
    rows = _writer_rows(a, k, by, causes, {})
    reads = [{"reader": b, "materialization": kk, "rung": _who(a, b)["rung"], **x}
             for (b, kk), x in _reads(a, [k] if k else [], ids).items()]
    return Rows("writers", cols, rows[:MOST_ROWS], materialization=k, doc={"reads": reads})


WAYS = ("writes", "reads")


def writers_slice(a: Asker, ks: list[str] | None, prev: Rows | None, at) -> Rows:
    """``writers`` of more than one materialization or more than one item: the production chain, program → kind of
    thing → program. A row per writer and kind of thing it writes (``way`` writes: as ``writers`` says it for one,
    each kind's newest items folded, fewer a kind as there are more kinds: ``_per_kind``), and a row per block and kind
    it reads (``way`` reads: the model's ``takes:`` and ``on:`` event types its kinds of event name, and the record's runs
    that took one of its items, ``runs``). After items: their own folds (``MOST_IDS`` at most, said when cut), and the
    runs that took them. ``as graph`` draws it: a node a program or a kind, an edge a write or a read."""
    base = _writer_cols()
    cols = [base[0], col("way", role="dim", cls=COMPUTED), col("materialization", role="dim"), *base[1:]]
    per: dict[str, tuple[dict, dict]] = {}
    ids = None
    if prev is not None:
        got = _bounded(a, "writers", [(str(r["id"]), r.get("materialization") or prev.materialization)
                                      for r in prev.rows if r.get("id") is not None])
        ids = [i for i, _k in got]
        for i, kk in got:
            by: dict = {}
            causes: dict = {}
            kobj = _tally(a, i, by, causes, kk)
            k = kobj.name if kobj is not None else kk
            into = per.setdefault(k, ({}, {}))
            _merge(into[0], by)
            for w, cs in causes.items():
                into[1].setdefault(w, set()).update(cs)
        ks = [k for k in per if k]
    else:
        ks = list(dict.fromkeys(ks or []))
        if len(ks) > MOST_KINDS:
            a.note(f"writers: the first {MOST_KINDS} of {len(ks)} kinds of thing")
            ks = ks[:MOST_KINDS]
        n = _per_kind(len(ks))
        folded = 0
        for k in ks:
            a.computed_reading(f"materialization.{k}", "writers")
            by, causes = {}, {}
            folded += _kind_tally(a, k, by, causes, n)
            per[k] = (by, causes)
        if folded:
            a.note(f"writers: moves in the window; events, fields and runs of each kind's newest {n} items (fewer "
                   f"where they hold more than {FOLD_EVENTS} events)")
    rows = []
    for k in ks:                                    # (each kind's runs looked up on its own: GETS lookups a kind)
        by, causes = per.get(k, ({}, {}))
        rows += [{**r, "way": "writes", "materialization": k} for r in _writer_rows(a, k, by, causes, {})]
    for (b, k), x in _reads(a, ks, ids).items():
        who = _who(a, b)
        rows.append({"writer": b, "way": "reads", "materialization": k, "kind": who["kind"], "rung": who["rung"],
                     "types": [], "events": None, "moves": None, "fields": [], "runs": x["runs"], "first": None,
                     "last": x["last"], "why": who["why"], "goal": who["goal"], "declared": x["declared"],
                     "link": who["link"]})
    order = {k: j for j, k in enumerate(ks)}
    rows.sort(key=lambda r: (order.get(r["materialization"], len(order)), WAYS.index(r["way"]), -(r["events"] or 0),
                             -(r["moves"] or 0), -(r["runs"] or 0), r["writer"]))
    if len(rows) > MOST_ROWS:
        a.note(f"writers: the first {MOST_ROWS} of {len(rows)} rows")
    return Rows("writers", cols, rows[:MOST_ROWS], doc={"slice": True})


def _merge(into: dict, by: dict) -> None:
    """One item's tally (``_tally``) added into another's, writer by writer."""
    for w, x in by.items():
        y = into.setdefault(w, {"types": {}, "events": 0, "moves": 0, "fields": set(), "first": None, "last": None})
        for t, n in x["types"].items():
            y["types"][t] = y["types"].get(t, 0) + n
        y["events"] = (y["events"] or 0) + (x["events"] or 0)
        y["moves"] = (y["moves"] or 0) + (x["moves"] or 0)
        y["fields"] |= x["fields"]
        for f, pick in (("first", min), ("last", max)):
            if x[f] is not None:
                y[f] = x[f] if y[f] is None else pick(y[f], x[f])


def _reads(a: Asker, ks: list[str], ids: list[str] | None = None) -> dict[tuple[str, str], dict]:
    """The blocks that read each of the materializations ``ks`` (or, with ``ids``, those items): ``(block, materialization)``
    → its ``runs`` (the record: the runs that took one of its items, the item index's links from a run to its item,
    one grouped query), the newest run's start (``last``), and ``declared`` (the model: it takes its items, ``takes:``;
    it is started by a type its kinds of event name, ``on:``). A run's item is read as the materialization its block
    takes when that one holds it (an id two materializations hold: a review keyed by its question's id)."""
    spec = a.spec
    blocks = (getattr(spec, "blocks", None) or {}) if spec is not None else {}
    out: dict[tuple[str, str], dict] = {}
    for k in ks:
        types = _types_of(spec, k) if spec is not None else set()
        for b in blocks.values():
            why = []
            if b.takes is not None and b.takes.kind == k:
                why.append(f"takes its items in {' or '.join(b.takes.at)}")
            on = list(b.on.events) if b.on is not None else []
            hit = [t for t in on if t in types or (t.endswith(".*") and any(x.startswith(t[:-1]) for x in types))]
            if hit:
                why.append(f"started by {', '.join(hit)}")
            if why:
                out[(b.name, k)] = {"runs": None, "last": None, "declared": "; ".join(why)}
    if not ks or a.dry:
        return out
    cut = len(RUN) + 2
    ps = {f"k{j}": k for j, k in enumerate(ks)}
    where = f"t.materialization in ({', '.join(f':k{j}' for j in range(len(ks)))})"
    if ids:
        ps.update({f"i{j}": x for j, x in enumerate(ids[:R_MOST_IDS])})
        where += f" and l.target in ({', '.join(f':i{j}' for j in range(len(ids[:R_MOST_IDS])))})"
    got = a.sql(f"select substr(l.id, {cut}, instr(substr(l.id, {cut}), '/') - 1), t.materialization, count(*), "
                f"max(s.value) from item_links l join item_list t on t.id = l.target left join item_fields s on "
                f"s.materialization = '{RUN}' and s.id = l.id and s.field = 'started' where l.materialization = '{RUN}' "
                f"and l.relation = 'item' and {where} group by 1, 2", ps)
    for b, k, n, last in (got[1] if got else []):
        if not b:
            continue
        t = getattr(blocks.get(b), "takes", None)
        if t is not None and t.kind != k and t.kind in ks:
            continue                                 # (its runs take items of the one it declares: that one read)
        x = out.setdefault((b, k), {"runs": None, "last": None, "declared": None})
        x["runs"] = int(n or 0) or None
        try:
            x["last"] = float(last) if last is not None else None
        except (TypeError, ValueError):
            x["last"] = None
    return out


def writers_graph(rows: Rows) -> dict:
    """The S5 graph of ``writers`` (kind model): a node a program (a block, a collector, a person, ergostat) or a kind of
    thing, an edge a write (program → kind: ``n`` its events, else its moves) or a read (kind → program: ``n`` its
    runs); an edge only declared is ``declared``, one seen ``observed``, one both ``both``. The production chain."""
    edges: dict[tuple[str, str, str], dict] = {}
    nodes: dict[str, tuple] = {}

    def prog(r: dict, name: str) -> str:              # (its rung said: invariant 4, a writer is never just "agent")
        nid = f"block.{name}" if r.get("link") else name
        nodes.setdefault(nid, (name, r.get("kind") or "program", r.get("rung") or r.get("kind") or "program"))
        return nid

    def kind(k: str) -> str:
        nid = f"materialization.{k}"
        nodes.setdefault(nid, (k, "materialization"))
        return nid

    def edge(s: str, d: str, rel: str, n, seen: bool, said: bool) -> None:
        x = edges.setdefault((s, d, rel), {"n": 0, "seen": False, "said": False})
        x["n"] += int(n or 0)
        x["seen"] |= seen
        x["said"] |= said

    for r in rows.rows:
        k = r.get("materialization") or rows.materialization
        if not k:
            continue
        if (r.get("way") or "writes") == "writes":
            n = r.get("events") or r.get("moves")
            edge(prog(r, r["writer"]), kind(k), "writes", n, bool(n), bool(r.get("declared")))
        else:
            edge(kind(k), prog(r, r["writer"]), "reads", r.get("runs"), bool(r.get("runs")), bool(r.get("declared")))
    for x in (rows.doc or {}).get("reads") or []:
        if rows.materialization and x["materialization"] == rows.materialization:
            r = {"link": f"/agents/{quote(x['reader'], safe='')}", "kind": "block", "rung": x.get("rung")}
            edge(kind(x["materialization"]), prog(r, x["reader"]), "reads", x.get("runs"), bool(x.get("runs")),
                 bool(x.get("declared")))
    ev = lambda x: "both" if x["seen"] and x["said"] else "observed" if x["seen"] else "declared"   # noqa: E731
    return _lineage_panel(nodes, {key: {"n": x["n"], "ev": ev(x)} for key, x in edges.items()}, [], "window")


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
    evs, it, kk = _fold(a, item, prev.materialization)
    k = kk.name if kk is not None else prev.materialization
    if it is None:
        return Rows("lineage", cols, [], materialization=k, of=[item])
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
    return Rows("lineage", cols, rows, materialization=k, of=[item])


def lineage_sum(a: Asker, prev: Rows | None, ks: list[str] | None, at) -> Rows:
    """``lineage`` of more than one item, or of kinds of thing: summed per kind of thing, a row per field and the writer
    that set it (``set by``; its kind, rung and why as ``lineage`` says them), with on how many of the items read it set
    it (``items``, of ``of``), its ``changes``, its distinct ``runs``, the type of event it set it by most (``event``,
    ``as``) and the newest (``when``); then each field the materialization declares that none of them holds (``seen``
    declared). After items: their own folds (``MOST_IDS`` at most, said when cut); after kinds of thing: each kind's
    newest items (``_per_kind``, said in the notes)."""
    cols = [col("field", role="dim"), col("materialization", role="dim"), col("set by", role="dim", cls=COMPUTED),
            col("kind", role="dim", cls=COMPUTED), col("rung", role="dim", cls=COMPUTED),
            col("event", role="dim", cls=COMPUTED), col("as", role="dim", cls=COMPUTED),
            col("items", "number", "measure", COMPUTED), col("of", "number", cls=COMPUTED),
            col("changes", "number", "measure", COMPUTED), col("runs", "number", "measure", COMPUTED),
            col("when", "time", cls=COMPUTED), col("why", cls=LITERAL), col("declared", "list", cls=LITERAL),
            col("declared by", cls=LITERAL), col("seen", role="dim", cls=COMPUTED), col("link", cls=LITERAL)]
    pairs: list[tuple[str, str | None]] = []
    order: list[str] = []
    if prev is not None:
        pairs = _bounded(a, "lineage", [(str(r["id"]), r.get("materialization") or prev.materialization)
                                        for r in prev.rows if r.get("id") is not None])
    else:
        order = list(dict.fromkeys(ks or []))
        if len(order) > MOST_KINDS:
            a.note(f"lineage: the first {MOST_KINDS} of {len(order)} kinds of thing")
            order = order[:MOST_KINDS]
        n = _per_kind(len(order))
        for k in order:
            a.computed_reading(f"materialization.{k}", "lineage")
            pairs += [(i, k) for i in _newest(a, k, n)]
        if pairs:
            a.note(f"lineage: summed over each kind's newest {n} items (fewer where they hold more than "
                   f"{FOLD_EVENTS} events)")
    acc: dict[tuple, dict] = {}
    fields_of: dict[str, list[str]] = {}
    read: dict[str, int] = {}
    memo: dict = {}
    for i, kk in pairs:
        evs, it, kobj = _fold(a, i, kk)
        k = kobj.name if kobj is not None else kk
        if it is None or k is None:
            continue
        if k not in order:
            order.append(k)
        read[k] = read.get(k, 0) + 1
        by_id = {e.get("id"): e for e in evs}
        sets = [(_field(c.get("path")), c) for c in it.changes if c.get("op") not in ("rolled up", "refused")]
        sets += [("state", {"event": m.get("event"), "type": m.get("type"), "time": m.get("time")}) for m in it.moves]
        named: dict = {}
        for f, c in sets:
            e = by_id.get(c.get("event"))
            w = writer_of(e.get("source")) if e else None
            x = acc.setdefault((k, f, w), {"items": set(), "changes": 0, "types": {}, "as": {}, "runs": set(),
                                           "when": None})
            x["items"].add(i)
            x["changes"] += 1
            t = (e or {}).get("type") or c.get("type")
            if t:
                x["types"][t] = x["types"].get(t, 0) + 1
            if e is not None:
                eid = e.get("id")
                if eid not in named:
                    named[eid] = _kind_of(kobj, e)
                if named[eid]:
                    x["as"][named[eid]] = x["as"].get(named[eid], 0) + 1
                if (r := _run_of(a, e, memo)) is not None:
                    x["runs"].add(r)
            tm = c.get("time")
            if tm is not None:
                x["when"] = tm if x["when"] is None else max(x["when"], tm)
            fs = fields_of.setdefault(k, [])
            if f not in fs:
                fs.append(f)
    if len(memo) >= GETS:
        a.note(f"lineage: runs of the first {GETS} lookups of an event by its id")
    most = lambda d: max(d, key=lambda t: (d[t], t)) if d else None   # noqa: E731
    rows: list[dict] = []
    for k in order:
        declared = _declared_writes(a.spec, k)
        kind = (getattr(a.spec, "items", None) or {}).get(k)
        fs = fields_of.get(k, [])
        fs = (["state"] if "state" in fs else []) + [f for f in fs if f != "state"]
        decl = lambda f: declared.get(f, []) + [x for x in declared.get("*", []) if f != "state"]   # noqa: E731
        for f in fs:
            ws = sorted((w for (kk, ff, w) in acc if kk == k and ff == f),
                        key=lambda w: (-acc[(k, f, w)]["changes"], str(w)))
            for w in ws:
                x = acc[(k, f, w)]
                who = _who(a, w) if w else {"kind": None, "rung": None, "why": None, "goal": None, "link": None}
                rows.append({"field": f, "materialization": k, "set by": w, "kind": who["kind"], "rung": who["rung"],
                             "event": most(x["types"]), "as": most(x["as"]), "items": len(x["items"]),
                             "of": read.get(k, 0), "changes": x["changes"], "runs": len(x["runs"]) or None,
                             "when": x["when"], "why": who["why"], "declared": decl(f), "seen": "observed",
                             "link": who["link"]})
        for f in (getattr(kind, "declared", None) or {}):
            if f not in fs:
                rows.append({"field": f, "materialization": k, "set by": None, "kind": None, "rung": None, "event": None,
                             "as": None, "items": 0, "of": read.get(k, 0), "changes": 0, "runs": None, "when": None,
                             "why": None, "declared": decl(f), "seen": "declared", "link": None})
    for r in rows:
        r["declared by"] = ", ".join(dict.fromkeys(x.split(":", 1)[0] for x in r["declared"])) or None
    if len(rows) > MOST_ROWS:
        a.note(f"lineage: the first {MOST_ROWS} of {len(rows)} rows")
    return Rows("lineage", cols, rows[:MOST_ROWS], materialization=order[0] if len(order) == 1 else None,
                doc={"summed": True})


GRAPH_NODES = 40          # a lineage graph's nodes, at most, before its fields are drawn a node per writer (graphfit.PANEL)


def lineage_graph(a: Asker, rows: Rows) -> dict:
    """The S5 graph of ``lineage`` (kind model). Summed (more than one item, or kinds of thing): a writer → each field it
    set (``n`` its changes) → its kind of thing; past ``GRAPH_NODES``, a writer → each kind, the fields it set on the
    edge. One item: each field → the item, set by the run (or, with none, the writer's event) that last set it (``n``
    its changes), and each such run's own inputs as the record links them: the item it took (the item index's links
    from a run to its item) and what started it (its ``cause``, the event its start names as ``causedby``: the item
    that event is about, or who said it)."""
    nodes: dict[str, tuple[str, str]] = {}
    edges: dict[tuple[str, str, str], dict] = {}

    def node(nid: str, label: str, kind: str) -> str:
        nodes.setdefault(nid, (label, kind))
        return nid

    def edge(s: str, d: str, rel: str, n=None, ev: str = "observed") -> None:
        x = edges.setdefault((s, d, rel), {"n": 0, "ev": ev})
        x["n"] += int(n or 0)

    def prog(w: str | None, link) -> str:
        w = w or "(no source)"
        return node(f"block.{w}" if link else w, w, "program")

    if (rows.doc or {}).get("summed"):
        seen = [r for r in rows.rows if r.get("seen") == "observed"]
        writers_ = {r["set by"] for r in seen}
        kinds = {r["materialization"] for r in seen}
        fields = {(r["materialization"], r["field"]) for r in seen}
        apart = len(writers_) + len(kinds) + len(fields) <= GRAPH_NODES
        by: dict[tuple, list[str]] = {}
        sets: dict[tuple, list[dict]] = {}
        for r in seen:
            sets.setdefault((r["set by"], r.get("link"), r["materialization"]), []).append(r)
        for (who, link, k), rs in sets.items():
            w = prog(who, link)
            kid = node(f"materialization.{k}", k, "materialization")
            if apart:
                for r in rs:
                    fid = node(f"field:{k}.{r['field']}", r["field"] if len(kinds) == 1 else f"{k}.{r['field']}",
                               "field")
                    edge(w, fid, "sets", r["changes"])
                    edge(fid, kid, "of")
                continue
            names = [r["field"] for r in rs]
            if len(kinds) > 1:                         # (too many to draw apart, of several kinds: a writer → each kind)
                edge(w, kid, "sets", sum(r["changes"] or 0 for r in rs))
                by[(w, kid, "sets")] = names
                continue
            fid = node(f"fields:{who}:{k}", names[0] if len(names) == 1 else    # (of one: the fields each one set)
                       f"{len(names)} fields: {', '.join(names[:3])}{', …' if len(names) > 3 else ''}", "field")
            edge(w, fid, "sets", sum(r["changes"] or 0 for r in rs))
            edge(fid, kid, "of", len(names))
            by[(w, fid, "sets")] = names
        fs = [", ".join(by.get(key, [])) or None for key in edges]
        return _lineage_panel(nodes, edges, [{"name": "fields", "type": "text", "values": fs}] if by else [])
    item = rows.of[0] if rows.of else None
    k = rows.materialization
    if item is None:
        return _lineage_panel(nodes, edges, [])
    me = node(f"{k}:{item}", item, "item")
    setters: dict[str, list[dict]] = {}
    for r in rows.rows:
        if r.get("seen") != "observed":
            continue
        if r.get("run"):
            parts = r["run"].split("/")             # (its block's: a lease ergostat wrote in a block's run is that run)
            sid = node(r["run"], f"{parts[1] if len(parts) > 2 else r['set by']} run {parts[-1][:6]}", "run")
        else:
            sid = node(f"{r['set by']}:{r['event']}", f"{r['set by'] or 'someone'}: {r['event']}", "event")
        setters.setdefault(sid, []).append(r)
    apart = len(setters) + sum(len(v) for v in setters.values()) + 1 <= GRAPH_NODES
    by: dict[tuple, list[str]] = {}
    for sid, rs in setters.items():
        if not apart:                                # (too many to draw apart: a node of the fields each one set)
            names = [r["field"] for r in rs]
            fid = node(f"fields:{sid}", names[0] if len(names) == 1 else
                       f"{len(names)} fields: {', '.join(names[:3])}{', …' if len(names) > 3 else ''}", "field")
            edge(sid, fid, "sets", sum(r["changes"] or 0 for r in rs))
            edge(fid, me, "of", len(names))
            by.setdefault((sid, fid, "sets"), []).extend(names)
            continue
        for r in rs:
            fid = node(f"field:{r['field']}", r["field"], "field")
            edge(sid, fid, r["event"] or "sets", r["changes"])
            edge(fid, me, "of")
    for run, took, cause in _runs_read(a, [s for s in setters if s.startswith(RUN + "/")]):
        if took is not None:                         # (itself, or an id it shares: an input, drawn apart from it)
            tid = node(f"took:{took[1]}:{took[0]}", took[0] if took[1] == k and took[0] != item else
                       f"{took[0]} ({'itself, taken' if took[0] == item and took[1] == k else took[1]})", "item")
            edge(tid, run, "took")
        if cause is not None:
            if cause[0] == f"item:{item}":
                cid = node(f"started:{item}", f"{item} (an event of its own)", "event")
            else:
                cid = node(cause[0], cause[1], cause[2])
            edge(cid, run, "started")
    fs = [", ".join(by.get(key, [])) or None for key in edges]
    return _lineage_panel(nodes, edges, [{"name": "fields", "type": "text", "values": fs}] if by else [])


def _runs_read(a: Asker, runs: list[str]) -> list[tuple]:
    """Each run's inputs as the record links them: ``(run, (item, materialization) | None, (id, label, type) | None)``,
    the item it took (the item index's link from the run to its item, read as the materialization its block takes when
    that one holds it) and what started it (its ``cause``: the event its start names as ``causedby``, looked up by its
    id: the item it is about, else who said it); ``GETS`` lookups at most."""
    runs = list(dict.fromkeys(runs))[:MOST_ROWS]
    if not runs or a.dry:
        return []
    ps = {f"r{j}": x for j, x in enumerate(runs)}
    inn = ", ".join(f":r{j}" for j in range(len(runs)))
    got = a.sql(f"select l.id, l.target, t.materialization from item_links l left join item_list t on t.id = l.target "
                f"where l.materialization = '{RUN}' and l.relation = 'item' and l.id in ({inn})", ps)
    blocks = getattr(a.spec, "blocks", None) or {}
    took: dict[str, tuple] = {}
    for rid, target, k in (got[1] if got else []):
        b = blocks.get(str(rid).split("/")[1]) if "/" in str(rid) else None
        t = getattr(b, "takes", None)
        if rid in took and not (t is not None and t.kind == k):
            continue
        took[rid] = (target, k)
    got = a.sql(f"select id, value from item_fields where materialization = '{RUN}' and field = 'cause' and id in ({inn})",
                ps)
    cause_of = {rid: v for rid, v in (got[1] if got else []) if v}
    out = []
    looked = 0
    for rid in runs:
        cause = None
        cid = cause_of.get(rid)
        if cid and looked < GETS:
            looked += 1
            c = a.p.events.get(cid)
            if c is not None:
                other = _about(c)
                if c.get("type") == "agent.started" and c.get("item"):
                    cause = (f"{RUN}/{c['item']}/{c['id']}", f"{c['item']} run {str(c['id'])[:6]}", "run")
                elif other is not None:
                    cause = (f"item:{other}", other, "item")
                else:
                    who = writer_of(c.get("source")) or "someone"
                    cause = (f"{who}:{c.get('type')}", f"{who}: {c.get('type')}", "event")
        out.append((rid, took.get(rid), cause))
    return out


def _in_order(nodes: dict, edges: dict) -> list[str]:
    """The nodes in the order the work passes through them, so a layered drawing reads left to right and draws a line
    back only where the chain goes round: from each source (a node no edge enters: its own programs first, ergostat's
    bookkeeping last, the heaviest first), breadth first along the heaviest edges; then any left."""
    ins = {d for (_s, d, _r) in edges}
    out: dict[str, list[tuple[float, str]]] = {}
    for (s, d, _r), x in edges.items():
        out.setdefault(s, []).append((-(x.get("n") or 0), d))
    weight = {i: sum(-w for w, _d in out.get(i, [])) for i in nodes}
    sources = sorted((i for i in nodes if i not in ins), key=lambda i: (nodes[i][0] == ERGOSTAT, -weight[i], nodes[i][0]))
    order: list[str] = []
    seen: set[str] = set()
    for src in sources:
        queue = [src]
        while queue:
            i = queue.pop(0)
            if i in seen:
                continue
            seen.add(i)
            order.append(i)
            queue += [d for _w, d in sorted(out.get(i, [])) if d not in seen]
    return order + [i for i in nodes if i not in seen]


def _lineage_panel(nodes: dict, edges: dict, efields: list[dict], mode: str = "snapshot") -> dict:
    from ..datasources._frames import _graph
    from ..query.graphs import panel
    order = _in_order(nodes, edges)
    nodes = {i: nodes[i] for i in order}
    es = list(edges.items())
    # a node that is an agent's block carries its rung (a third value): C6 draws it as a block with its rung's word in it
    rungs = [v[2] if len(v) > 2 else None for v in nodes.values()]
    full = {"kind": "model",
            "nodes": {"id": list(nodes), "label": [v[0] for v in nodes.values()], "type": [v[1] for v in nodes.values()],
                      "fields": [{"name": "rung", "type": "text", "values": rungs}] if any(rungs) else []},
            "edges": {"id": [f"{rel}:{s}->{d}" for (s, d, rel), _x in es], "source": [s for (s, _d, _r), _x in es],
                      "target": [d for (_s, d, _r), _x in es], "relation": [rel for (_s, _d, rel), _x in es],
                      "evidence": [x["ev"] for _k, x in es], "n": [x["n"] or None for _k, x in es], "fields": efields},
            "semantics": {"paths_real": False}, "time": {"mode": mode},
            "omitted": {"nodes": 0, "edges": 0, "weight_share": 0, "how": ""}}
    return panel(_graph(full), {})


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
    # (every one of them kept beside the rows, at most NEIGHBOURS_DRAWN: the graph draws them all, grouped)
    return Rows("neighbours", cols, rows[:NEIGHBOURS], of=[item],
                doc={"name": me.get("name") or item, "total": len(rows), "every": rows[:NEIGHBOURS_DRAWN]})


def neighbours_graph(rows: Rows) -> dict:
    """The S5 graph of an item's neighbours: the item in the middle, each neighbour a node (its state in its label), an edge
    from cause to effect (upstream into the item, downstream out of it) or along the relation (it names: out of it),
    labelled by the relation or the cause. Its every neighbour (``doc.every``, while the rows are still the ones the
    step answered); past ``NEIGHBOURS_ALONE`` of them, those of one materialization (a run's, a lease's) one node with
    their count, each kind of edge to it one edge with its count, and how it was grouped said under it."""
    from ..datasources._frames import _graph
    from ..query.graphs import panel
    me = rows.of[0] if rows.of else "(it)"
    doc = rows.doc or {}
    every = doc.get("every") or []
    rs = every if (len(rows.rows) <= len(every) and all(x is y for x, y in zip(rows.rows, every, strict=False))
                   and len(rows.rows) == min(len(every), NEIGHBOURS)) else rows.rows
    total = doc.get("total") if rs is every else None
    ids, labels, kinds, groups = [me], [str(doc.get("name") or me)], ["the item"], [None]
    nodes = {r["item"] or f"{r['way']}:{r['name']}" for r in rs} - {me}
    grouped = len(nodes) > NEIGHBOURS_ALONE
    held: dict[str, set] = {}                        # (a group's node: the neighbours it stands for)
    edges: dict[tuple, dict] = {}                    # (an edge a pair of ends: its words, each with its count)
    for r in rs:
        one = r["item"] or f"{r['way']}:{r['name']}"
        if one == me:                                # (an event of its own that wrote back to it: it, in the middle)
            continue
        kind = str(r.get("materialization") or ("other items" if r["item"] else "events"))
        out = r["way"] in ("downstream", "both") or (r["way"] == "related" and not str(r["how"]).endswith("(names it)"))
        # (grouped: a materialization's on each side of it, those before it on its left and those after on its right)
        nid = f"group:{kind}:{'after' if out else 'before'}" if grouped else one
        if nid not in held:
            held[nid] = set()
            ids.append(nid)
            name = str(r["name"] or r["item"] or nid)
            labels.append(kind if grouped else f"{name} · {r['state']}" if r.get("state") else name)
            kinds.append("item" if r["item"] else "event")
            groups.append(kind)
        held[nid].add(one)
        words = edges.setdefault((me, nid) if out else (nid, me), {})
        w = _edge_words(r) if grouped else str(r["how"] or r["way"])
        words[w] = words.get(w, 0) + 1
    if grouped:                                      # (a group's count in its label: the neighbours it stands for)
        labels = [f"{lab} ({len(held[i]):,})" if i in held else lab for i, lab in zip(ids, labels, strict=True)]
    es = list(edges)
    rel = [", ".join(edges[e]) for e in es]
    said = []
    if grouped:
        said.append(f"{len(nodes)} neighbours, grouped by materialization (each with how many); "
                    "| where materialization = … | as graph draws one group's each")
    if total is not None and total > len(rs):
        said.append(f"the first {len(rs):,} of {total:,} neighbours drawn")
    full = {"kind": "lineage",
            "nodes": {"id": ids, "label": labels, "type": kinds, "group": groups, "fields": []},
            "edges": {"id": [f"{s}->{d}" for s, d in es], "source": [e[0] for e in es],
                      "target": [e[1] for e in es], "relation": rel,
                      "evidence": ["observed"] * len(es), "n": [sum(edges[e].values()) for e in es], "fields": []},
            "semantics": {"paths_real": True}, "time": {"mode": "snapshot"},
            "omitted": {"nodes": 0, "edges": 0, "weight_share": 0, "how": ""}}
    return panel(_graph(full), {"note": "; ".join(said)} if said else {})


def _edge_words(r: dict) -> str:
    """An edge's words when its neighbours are grouped: the relation's name (``cells``, ``leads (names it)``), or which
    way the cause ran (``caused it``, ``it caused``, ``both ways``), never one event's own types: a group's edges are
    then one an each way, each with its count."""
    if r["way"] == "related":
        return str(r["how"] or "related")
    return {"upstream": "caused it", "downstream": "it caused", "both": "both ways"}.get(r["way"], str(r["way"]))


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


# ---- why it waits, per block (docs/proposals/items-drill-down.md, G5)

BLOCKING = ("block", "agent", "rung", "why not", "kind", "since")


def blocking(a: Asker, prev: Rows, at) -> Rows:
    """A row per block that could take one item from its state: ``block``, its ``agent`` and ``rung`` (the agent's kind,
    invariant 4), ``why not`` (why that block does not take it now: its where:, its pool, a gate, the budget, the engine,
    its runs failing, or what holds the item before any block looks; ``would take it now`` when nothing does),
    ``kind`` (the reason's kind, why.ROOTS; ``takes``, ``held``) and ``since``. ``why`` is the first of them as a column;
    this is every one. Of the record as it is now: none at a past moment (said in the doc), as ``why``."""
    cols = [col("block", role="dim", cls=COMPUTED), col("agent", role="dim", cls=COMPUTED),
            col("rung", role="dim", cls=COMPUTED), col("why not", cls=COMPUTED), col("kind", role="dim", cls=COMPUTED),
            col("since", "time", cls=COMPUTED)]
    item = _one(a, prev, "blocking", at)
    if item is None:
        return Rows("blocking", cols, [], materialization=prev.materialization)
    if a.past:
        return Rows("blocking", cols, [], materialization=prev.materialization,
                    doc={"said": "Asked of the record as it is now; this page is at a past moment."})
    a.computed_reading(f"item.{item}", "blocking")
    from ..why import blocking as each
    try:
        got = each(a.p, item)
    except Exception as e:                           # (never the answer's undoing)
        a.note(f"blocking: cannot say ({type(e).__name__})")
        got = {"rows": [], "said": None}
    return Rows("blocking", cols, list(got["rows"]), materialization=prev.materialization,
                doc={"said": got["said"]} if got.get("said") else None)
