"""One item explored (docs/stories/20-exploring-one-item.md): its ``changes`` (each field an event changed, from what to
what, and which block, valve, flow or agent made it: the *where*) and the parts it passed ``through`` (each stock it
was counted in, as spans of presence; the flows that moved it; the blocks, and the roles they fill, that acted on it;
the sensors that read it; the goals it counted toward), both narrowed by a time step before them; and the parts it
touched in a window, which ``item X`` with a time step draws alone.

Read from the item's own fold with its history (its events by its key, as its work log and ``lineage`` read it), the
model and its footprint of the item's materialization (spec/footprint.py); never the record whole. Presence is a span,
never a negative: leaving a stock ends a span and is not a row of its own."""

from __future__ import annotations

from .ask import Asker
from .rows import COMPUTED, LITERAL, MOST_ROWS, Rows, col

LEASED = "leased"
PRESENT, MOVED, ACTED, READ, COUNTED = "present in", "moved by", "acted on it", "read it", "counted toward"
WAYS = (PRESENT, MOVED, ACTED, READ, COUNTED)


def _sensor(g, part: str, name: str | None) -> str | None:
    """The graph's id of the sensor ``name`` that reads ``part`` (``sensor.waiting.main``)."""
    if g is None or not name:
        return None
    got = [x for x, _e in g.neighbours(part, ("signal",), "out") if x.startswith("sensor.")] if part in g.nodes else []
    return next((x for x in got if x == f"sensor.{name}" or x.endswith(f".{name}")), got[0] if got else None)


def _model(a: Asker, g, kk) -> tuple[dict, list[dict], dict]:
    """The item's materialization's footprint: per state, the stocks counting it there ([(part, sensor, where)]); the flows
    counting a move ([{part, entering|leaving, where}]); the goals on each part (part → [goal])."""
    from ..spec.footprint import kind_footprint
    fp = kind_footprint(a.spec, kk.name) if kk is not None and a.spec is not None else None
    stocks: dict[str, list[tuple[str, str, dict | None]]] = {}
    flows: list[dict] = []
    for c in (fp or {}).get("counted_in", []):
        if c["kind"] == "flow":
            flows.append({**c, "sensor": _sensor(g, c["part"], c.get("sensor"))})
        else:
            for s in c.get("states") or ["*"]:
                stocks.setdefault(s, []).append((c["part"], _sensor(g, c["part"], c.get("sensor")), c.get("where")))
    goals: dict[str, list[str]] = {}
    for name, g in (getattr(a.spec, "goals", None) or {}).items():
        goals.setdefault(str(g.of), []).append(name)
    return stocks, flows, goals


def _holds(where, fields) -> bool:
    from ..spec.footprint import _holds as h
    return h(where, fields or {})


def _roles(g, block: str) -> list[str]:
    """The roles (valve, controller, sensor) a block of the model fills, valves first."""
    if g is None or f"block.{block}" not in g.nodes:
        return []
    got = [x for x, _e in g.neighbours(f"block.{block}", ("fills",), "out")]
    return sorted(got, key=lambda x: (not x.startswith("valve."), x))


def _flow_counting(flows: list[dict], m: dict, fields: dict) -> dict | None:
    """The flow that counted a move: one entering its new state, else one leaving its old, whose where its fields hold."""
    for c in flows:
        if c.get("entering") and c["entering"] == m.get("to") and _holds(c.get("where"), fields):
            return c
    for c in flows:
        if c.get("leaving") and c["leaving"] == m.get("from") and _holds(c.get("where"), fields):
            return c
    return None


def _flow_of(flows: list[dict], m: dict, fields: dict) -> str | None:
    c = _flow_counting(flows, m, fields)
    return c["part"] if c else None


def _stocks_at(stocks: dict, state, fields) -> list[tuple[str, str, dict | None]]:
    return [x for x in [*stocks.get(str(state), []), *stocks.get("*", [])] if _holds(x[2], fields)]


def _block_of(a: Asker, source) -> str | None:
    from .node import writer_of
    w = writer_of(source)
    return w if w and w in (getattr(a.spec, "blocks", None) or {}) else None


def _within(a: Asker, windowed: bool, start, end) -> bool:
    if not windowed:
        return True
    s = float(start) if start is not None else a.since
    e = float(end) if end is not None else a.until
    return s <= a.until and e >= a.since


CHANGES = ("time", "event", "type", "kind", "field", "from", "to", "op", "by", "rung", "run", "part", "flow", "into",
           "lane", "start", "end")


def changes(a: Asker, g, item: str | None, windowed: bool) -> Rows:
    """A row per change one item took, oldest first: each field an event changed (its ``from`` and ``to``) and each
    move (``field`` state), with the event's writer (``by``, ``rung``, ``run``) and the part of the model that made it
    (``part``: the role its writer fills, a valve first, else the block; for a move no block of the model wrote, the
    flow that counted it), the flow that counted a move (``flow``) and the stock it came to be counted in (``into``).
    After a time step, only those in its window. ``lane``, ``start`` and ``end`` draw it as spans (a tick a change)."""
    from .node import _fold, _kind_of, _run_of, _value, _who, writer_of
    from ..spec.items import field_of
    cols = [col("time", "time", "start", COMPUTED), col("event", role="link", cls=COMPUTED), col("type", role="dim"),
            col("kind", role="dim", cls=COMPUTED), col("field", role="dim", cls=COMPUTED), col("from", cls=COMPUTED),
            col("to", cls=COMPUTED), col("op", role="dim", cls=COMPUTED), col("by", role="dim", cls=COMPUTED),
            col("rung", role="dim", cls=COMPUTED), col("run", role="link", cls=COMPUTED),
            col("part", role="dim", cls=COMPUTED), col("flow", role="dim", cls=COMPUTED),
            col("into", role="dim", cls=COMPUTED), col("lane", role="dim", cls=COMPUTED),
            col("start", "time", "start", COMPUTED), col("end", "time", "end", COMPUTED)]
    if item is None:
        return Rows("changes", cols, [])
    a.computed_reading(f"item.{item}", "changes")
    evs, it, kk = _fold(a, item)
    k = kk.name if kk is not None else None
    if it is None:
        return Rows("changes", cols, [], materialization=k, of=[item])
    by_id = {e.get("id"): e for e in evs}
    stocks, flows, _goals = _model(a, g, kk)
    moved = {m.get("event") for m in it.moves}
    raw = []
    for n, m in enumerate(it.moves):
        raw.append((m["time"], n, "state", m.get("from"), m.get("to"), "move", m.get("event"), m.get("type"), m))
    for n, c in enumerate(it.changes):
        if c.get("op") in ("rolled up", "refused") or (c.get("event") in moved and c.get("path") == "/state"):
            continue
        raw.append((c["time"], len(it.moves) + n, field_of(c.get("path") or "") or "(whole)", c.get("before"),
                    c.get("after"), c.get("op"), c.get("event"), c.get("type"), None))
    raw.sort(key=lambda x: (x[0], x[1]))
    memo: dict = {}
    who: dict = {}
    rows = []
    for t, _n, f, before, after, op, eid, typ, m in raw:
        if not _within(a, windowed, t, t):
            continue
        e = by_id.get(eid) or {}
        w = writer_of(e.get("source"))
        if w not in who:
            who[w] = _who(a, w)
        blk = _block_of(a, e.get("source"))
        flow = _flow_of(flows, m, it.fields) if m is not None else None
        into = None
        if m is not None:
            got = _stocks_at(stocks, m.get("to"), it.fields)
            into = got[0][0] if got else None
        roles = _roles(g, blk) if blk else []
        part = roles[0] if roles else (f"block.{blk}" if blk else flow)
        rows.append({"time": t, "event": eid, "type": typ, "kind": _kind_of(kk, e) if e else None, "field": f,
                     "from": _value(before), "to": _value(after), "op": op, "by": w, "rung": who[w]["rung"],
                     "run": _run_of(a, e, memo) if e else None, "part": part, "flow": flow, "into": into,
                     "lane": f, "start": t, "end": t})
    if len(rows) > MOST_ROWS:
        a.note(f"changes: its latest {MOST_ROWS} of {len(rows)}")
        rows = rows[-MOST_ROWS:]
    return Rows("changes", cols, rows, materialization=k, of=[item])


THROUGH = ("id", "kind", "name", "way", "start", "end", "state", "times", "now", "goal", "by", "lane", "link")


def contacts(a: Asker, g, item: str) -> tuple[list[dict], str | None]:
    """Every contact one item had with a part of the model, oldest first (``through``'s rows before a window), and its
    materialization: each stay in a stock that counted it, each move a flow counted, each run of a block that took it and
    each run (or event) of a block that wrote it, with the roles that block fills; the sensors that counted it in each
    stock and the goals on those stocks, over the same span."""
    from .node import _fold, _run_of
    evs, it, kk = _fold(a, item)
    k = kk.name if kk is not None else None
    if it is None:
        return [], k
    stocks, flows, goals = _model(a, g, kk)
    out: list[dict] = []
    end_of = lambda i: it.moves[i + 1]["time"] if i + 1 < len(it.moves) else None   # noqa: E731

    def add(part: str, way: str, start, end, state=None, times=1, goal=None, by=None):
        out.append({"id": part, "way": way, "start": start, "end": end, "state": state, "times": times, "goal": goal,
                    "by": by})

    # presence: a span a stay in a state a stock counts (a lease is the stay it was taken from, kept going)
    stay = None                                            # (state, start)
    for i, m in enumerate(it.moves):
        to = m.get("to")
        if to == LEASED:
            continue
        if stay is not None:
            _close(add, stocks, goals, it.fields, stay, m["time"])
        stay = (to, m["time"])
        fc = _flow_counting(flows, m, it.fields)
        if fc:
            add(fc["part"], MOVED, m["time"], m["time"], to, by=m.get("type"))
            if fc.get("sensor"):
                add(fc["sensor"], READ, m["time"], m["time"], to, by=m.get("type"))
    if stay is not None:
        _close(add, stocks, goals, it.fields, stay, None)
    # acted on it: each lease a block held (into leased, to the next move), and each run (else event) of a block that
    # wrote its events
    hist = list(((it.fields.get("lease") or {}) if isinstance(it.fields.get("lease"), dict) else {}).get("history") or [])
    taken = [i for i, m in enumerate(it.moves) if m.get("to") == LEASED]
    skip = len(hist) - len(taken)
    for j, i in enumerate(taken):
        h = hist[j + skip] if 0 <= j + skip < len(hist) else {}
        blk = h.get("block")
        if blk:
            _acted(g, add, blk, it.moves[i]["time"], end_of(i), "took it")
    memo: dict = {}
    runs: dict = {}
    for e in evs:
        blk = _block_of(a, e.get("source"))
        if not blk:
            continue
        key = (blk, _run_of(a, e, memo) or e.get("id"))
        x = runs.setdefault(key, [e["time"], e["time"], 0])
        x[0], x[1], x[2] = min(x[0], e["time"]), max(x[1], e["time"]), x[2] + 1
    for (blk, _r), (s, t, n) in runs.items():
        _acted(g, add, blk, s, t, "wrote it", n)
    out.sort(key=lambda r: (r["start"] if r["start"] is not None else 0, WAYS.index(r["way"]), r["id"]))
    return _merged(out), k


def _merged(rows: list[dict]) -> list[dict]:
    """A part's spans one after the other (a stay in new, then in open, both counted by one stock) as one span: its
    presence there, unbroken; its states joined."""
    last: dict = {}
    out = []
    for r in rows:
        key = (r["id"], r["way"])
        p = last.get(key)
        if p is not None and r["way"] in (PRESENT, READ, COUNTED) and p["end"] is not None and p["end"] == r["start"]:
            p["end"] = r["end"]
            p["times"] += r["times"]
            if r["state"] and r["state"] not in str(p["state"]).split(", "):
                p["state"] = f"{p['state']}, {r['state']}" if p["state"] else r["state"]
            continue
        last[key] = r
        out.append(r)
    return out


def _close(add, stocks, goals, fields, stay, end) -> None:
    state, start = stay
    for part, sensor, _where in _stocks_at(stocks, state, fields):
        add(part, PRESENT, start, end, state)
        if sensor:
            add(sensor, READ, start, end, state)
        for g in goals.get(part, []):
            add(f"goal.{g}", COUNTED, start, end, state, goal=g)


def _acted(g, add, blk: str, start, end, how: str, times: int = 1) -> None:
    add(f"block.{blk}", ACTED, start, end, times=times, by=how)
    for r in _roles(g, blk):
        add(r, ACTED, start, end, times=times, by=how)
        if r.startswith("valve."):                      # (and the flows that valve moves)
            for f, _e in g.neighbours(r, ("signal",), "out"):
                if f.startswith("flow."):
                    add(f, ACTED, start, end, times=times, by=how)


def through(a: Asker, g, item: str | None, windowed: bool) -> Rows:
    """A row per contact one item had with a part of the model (``contacts``), oldest first; after a time step, those
    overlapping its window. ``id`` the part (``stock.unfixed``), ``kind``, ``name``, ``way`` (present in, moved by,
    acted on it, read it, counted toward), ``start``, ``end`` (none while it is still there), ``state`` (its state
    there), ``times``, ``now``, ``goal``, ``by`` (a move's event type; a block's: took it, wrote it), ``lane`` (the
    part's kind and name, for spans), ``link``."""
    from urllib.parse import quote
    cols = [col("id", role="link"), col("kind", role="dim"), col("name", role="dim"),
            col("way", role="dim", cls=COMPUTED), col("start", "time", "start", COMPUTED),
            col("end", "time", "end", COMPUTED), col("state", role="dim", cls=COMPUTED),
            col("times", "number", "measure", COMPUTED), col("now", "bool", cls=COMPUTED),
            col("goal", role="dim", cls=LITERAL), col("by", role="dim", cls=COMPUTED),
            col("lane", role="dim", cls=COMPUTED), col("link", cls=LITERAL)]
    if item is None:
        return Rows("through", cols, [])
    a.computed_reading(f"item.{item}", "through")
    got, k = contacts(a, g, item)
    rows = []
    for r in got:
        if not _within(a, windowed, r["start"], r["end"]):
            continue
        kind, name = r["id"].split(".", 1)
        link = f"/agents/{quote(name, safe='')}" if kind == "block" else (
            f"/goals/{quote(name, safe='')}" if kind == "goal" else None)
        rows.append({**r, "kind": kind, "name": name, "lane": f"{kind} {name}",
                     "now": r["end"] is None and r["way"] in (PRESENT, READ, COUNTED), "link": link})
    if len(rows) > MOST_ROWS:
        a.note(f"through: its latest {MOST_ROWS} of {len(rows)}")
        rows = rows[-MOST_ROWS:]
    return Rows("through", cols, rows, materialization=k, of=[item])


def parts_in(a: Asker, g, item: str, windowed: bool) -> set[str]:
    """The parts of the model one item was in contact with (in the window, after a time step), but the goals it
    counted toward (a goal kept draws its whole loop): what ``item X`` with a time step keeps of its path."""
    try:
        got, _k = contacts(a, g, item)
    except Exception as e:                              # (never the answer's undoing: its path alone, said)
        a.note(f"{item}'s contacts could not be read ({type(e).__name__}: {e})")
        return set()
    return {r["id"] for r in got if _within(a, windowed, r["start"], r["end"])
            and not r["id"].startswith("goal.") and r["id"] in g.nodes}
