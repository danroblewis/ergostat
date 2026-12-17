"""G built from a project's stores (Appendix B, G.2): store access only.

- **the model as declared** (the compiled spec, ``p.model``): the system, its parts (stocks, flows, auxiliaries,
  parameters, the compiled sensors, controllers and valves, blocks, goals) and their relations (drains, feeds,
  measures, reads, sets, moves, acts-for, fills, keeps, outputs, takes, counted-by); the user's materializations
  (ergostat's own, ``ergostat.*`` and ``session``, are a system of their own, not in the user's start) with their
  states, fields and kinds of event;
- **the item index** (SQLite, ``spec/itemindex.py``): each item (its id, state, fields as folded, first and last),
  its associations (``links``), its moves (``moves``), and the events each folded (``item_events``);
- **the event log** (``p.events``): each event's type, source, time and cause. An event folded into k items is k
  entries, one inside each (each carrying the event's id as ``event``): the item index's ``item_events`` and each
  materialization's declared key (``ItemKind.keys_of``), unioned. ``source`` is the event's source to its first ``/``
  when it names a block; ``caused-by`` joins every entry of an event to every entry of its cause.

Readings are counted, never held one by one (open question 5): they are not members. Nothing here samples or caps: G
holds every member of the stores as they stand at the build. A build is kept, per project, until the record or the
model changes (its last event, its generation, the model file's time), and is said in the answer (``as of``)."""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict

from . import meta
from .graph import Graph

log = logging.getLogger("ergostat")
_KEPT: dict = {}
_LOCK = threading.Lock()
FRESH = 30.0                # seconds a build is used for while the record grows (the answer says the moment it holds)


def user_materializations(spec) -> list[str]:
    from ..spec.ir import SESSION
    return [k for k in (getattr(spec, "items", None) or {}) if not k.startswith("ergostat.") and k != SESSION]


def _version(p) -> tuple:
    ev = p.events
    gen = ev.generation() if hasattr(ev, "generation") else None
    last = ev.last_seq() if hasattr(ev, "last_seq") else None
    mp = getattr(p.model, "path", None)
    try:
        mt = mp.stat().st_mtime if mp else None
    except OSError:
        mt = None
    return (id(p.model), gen, last, mt)


def graph_of(p, until: float | None = None) -> Graph:
    """G for the project (as of ``until``: G_t, built fresh). The build is kept until the record changes and FRESH
    seconds have passed (a page asking again and again reads one build; the answer says what it holds to)."""
    if until is not None:
        return build(p, until)
    key = str(getattr(p, "dir", id(p)))
    v = _version(p)
    with _LOCK:
        got = _KEPT.get(key)
    if got is not None and (got[0] == v or (got[0][:2] == v[:2] and got[0][3] == v[3] and time.time() - got[2] < FRESH)):
        return got[1]
    g = build(p)
    with _LOCK:
        _KEPT[key] = (v, g, time.time())
    return g


def build(p, until: float | None = None) -> Graph:
    t0 = time.time()
    spec = getattr(p.model, "spec", None)
    m = p.model
    sysname = getattr(spec, "name", None) or getattr(m, "name", "system")
    ROOT = f"system.{sysname}"
    nodes, contains, rel = [], [], []
    nodes.append({"id": ROOT, "kind": "system", "name": sysname, "attrs": {}})

    def node(i, kind, name, /, parent=ROOT, fields=None, **attrs):
        # an item's own fields come as a dict, so a field called name, kind or parent cannot clash with the arguments
        attrs = {**attrs, **(fields or {})}
        nodes.append({"id": i, "kind": kind, "name": name, "attrs": {k: v for k, v in attrs.items() if v is not None}})
        if parent is not None:
            contains.append([parent, i])

    def scal(o, *names):
        return {n: getattr(o, n) for n in names if isinstance(getattr(o, n, None), (str, int, float, bool))}

    stocks = getattr(spec, "stocks", {}) or {}
    flows = getattr(spec, "flows", {}) or {}
    auxs = getattr(spec, "auxiliaries", {}) or {}
    params = getattr(spec, "parameters", {}) or {}
    blocks = getattr(spec, "blocks", {}) or {}
    goals = getattr(spec, "goals", {}) or {}
    for n, x in stocks.items():
        node(f"stock.{n}", "stock", n, **scal(x, "unit", "description"))
    for n, x in flows.items():
        node(f"flow.{n}", "flow", n, **scal(x, "unit", "description"))
        if getattr(x, "source", None):
            rel.append([f"flow.{n}", "drains", f"stock.{x.source}"])
        if getattr(x, "target", None):
            rel.append([f"flow.{n}", "feeds", f"stock.{x.target}"])
    for n, x in auxs.items():
        node(f"auxiliary.{n}", "auxiliary", n, **scal(x, "unit", "description"))
    for n, x in params.items():
        node(f"parameter.{n}", "parameter", n, **scal(x, "value", "unit"))
    for n, x in blocks.items():
        node(f"block.{n}", "block", n, **scal(x, "type", "mode", "description"))
    for n, x in goals.items():
        hold = getattr(x, "hold", None)
        node(f"goal.{n}", "goal", n, setpoint=f"{hold.op} {hold.value}" if hold is not None else None)
        of = getattr(x, "of", None)
        if of is not None:
            rel.append([f"goal.{n}", "keeps", f"{of.kind}.{of.name}"])

    def part_of(name):
        for kind, coll in (("stock", stocks), ("flow", flows), ("auxiliary", auxs)):
            if name in coll:
                return f"{kind}.{name}"
        return None
    for n, x in (getattr(m, "sensors", {}) or {}).items():
        node(f"sensor.{n}", "sensor", n, **scal(x, "unit"))
        if (pt := part_of(getattr(x, "measures", None))):
            rel.append([f"sensor.{n}", "measures", pt])
        if getattr(x, "agent", None):
            rel.append([f"block.{x.agent}", "fills", f"sensor.{n}"])
    for n, x in (getattr(m, "controllers", {}) or {}).items():
        node(f"controller.{n}", "controller", n, **scal(x, "setpoint"))
        for r in getattr(x, "reads", None) or ():
            rel.append([f"controller.{n}", "reads", f"sensor.{r}"])
        for v in getattr(x, "drives", None) or ():
            rel.append([f"controller.{n}", "sets", f"valve.{v}"])
        if n in goals:
            rel.append([f"controller.{n}", "acts-for", f"goal.{n}"])
        if getattr(x, "agent", None):
            rel.append([f"block.{x.agent}", "fills", f"controller.{n}"])
    for n, x in (getattr(m, "valves", {}) or {}).items():
        node(f"valve.{n}", "valve", n, **scal(x, "mode"))
        if getattr(x, "flow", None):
            rel.append([f"valve.{n}", "moves", f"flow.{x.flow}"])
        if getattr(x, "agent", None):
            rel.append([f"block.{x.agent}", "fills", f"valve.{n}"])
    user = user_materializations(spec)
    for n, x in blocks.items():
        for refs in (getattr(x, "outputs", None) or {}).values():
            for r in refs:
                rel.append([f"block.{n}", "outputs", f"{r.kind}.{r.name}"])
        tk = getattr(x, "takes", None)
        if tk is not None and tk.kind in user:
            for s in tk.at or []:
                rel.append([f"block.{n}", "takes", f"state.{tk.kind}.{s}"])
    counted = []
    for coll, kind in ((stocks, "stock"), (flows, "flow")):
        for n, x in coll.items():
            for s in (getattr(x, "sensors", None) or {}).values():
                it = getattr(s, "items", None)
                if it and it.get("kind") in user:
                    sts = it.get("state") or ([it["entering"]] if it.get("entering") else [])
                    if isinstance(sts, str):
                        sts = [sts]
                    for st in sts:
                        counted.append([f"state.{it['kind']}.{st}", "counted-by", f"{kind}.{n}"])
                    if not sts:
                        counted.append([f"materialization.{it['kind']}", "counted-by", f"{kind}.{n}"])
    inverses: dict[str, set] = defaultdict(set)
    rels_of: dict[str, dict] = {}
    for k in user:
        ik = spec.items[k]
        mid = f"materialization.{k}"
        node(mid, "materialization", k, **scal(ik, "description"))
        rels_of[k] = {}
        for r in (getattr(ik, "relations", None) or {}).values():
            to = r.kinds[0] if getattr(r, "kinds", None) else None
            rels_of[k][r.name] = to
            if getattr(r, "inverse", None):
                inverses[r.inverse].add(r.name)
        for f, fd in (getattr(ik, "declared", None) or {}).items():
            if f == "state":
                continue
            t = getattr(getattr(fd, "type", None), "base", None) or "text"
            node(f"field.{k}.{f}", "field", f, parent=mid, type=t)
        for ek in getattr(ik, "kinds", None) or []:
            node(f"kind.{k}.{ek.name}", "eventkind", ek.name, parent=mid)
        for s in getattr(ik, "states", None) or []:
            node(f"state.{k}.{s}", "state", s, parent=mid)
    _items(p, spec, user, rels_of, node, rel, nodes, contains, until)
    ids = {x["id"] for x in nodes}
    rel = [r for r in rel + counted if r[0] in ids and r[2] in ids]
    g = Graph(nodes, contains, rel, inverses=inverses, root=ROOT,
              own={"built": time.time(), "until": until, "seconds": round(time.time() - t0, 3),
                   "last_seq": p.events.last_seq() if hasattr(p.events, "last_seq") else None})
    log.info("ergostat: slicequery: built G (%d members) in %.2f s", g.n, time.time() - t0)
    return g


def _items(p, spec, user, rels_of, node, rel, nodes, contains, until):
    """The items, their associations, moves and event entries: from the item index (as of ``until``: the index as
    it stood then, ``spec/asof.py``) and the event log."""
    from ..spec import codec
    from ..spec.itemindex import index_for
    ix = index_for(p.events, spec, False)
    states = {x["id"] for x in nodes if x["kind"] == "state"}
    by_rid: dict[int, str] = {}
    item_by: dict[tuple, str] = {}
    if ix is None:
        return
    blocks = set((getattr(spec, "blocks", {}) or {}))
    with ix.snapshot():
        db = ix.db
        names = dict(db.execute("select id, name from names"))
        tables = {r[0] for r in db.execute("select name from sqlite_master where type = 'table'")}
        if until is None:
            for k in user:
                t = f"items/{k}"
                if t not in tables:
                    continue
                for rid, iid, st, first, last, body in db.execute(f'select rid, id, state, first, last, body from "{t}"'):
                    try:
                        f = codec.unpack(body).get("f", {}) if body else {}
                    except Exception:
                        f = {}
                    _item(k, iid, names.get(st), f, first, last, node, states, item_by)
                    by_rid[rid] = item_by[(k, iid)]
            rid_kind = {rid: key.split("/", 1)[0][5:] for rid, key in by_rid.items()}
            for rid, relid, dst in db.execute("select rid, rel, dst from links"):
                a = by_rid.get(rid)
                if a is None:
                    continue
                k = rid_kind[rid]
                rname = names.get(relid)
                to = rels_of.get(k, {}).get(rname)
                b = item_by.get((to, dst)) if to else None
                if b is not None:
                    rel.append([a, rname, b])
            n_moves = 0
            for row, (rid, t, frm, dst, ev, ty, so) in enumerate(db.execute(
                    "select rid, t, frm, dst, event, type, source from moves order by rowid")):
                a = by_rid.get(rid)
                if a is None:
                    continue
                n_moves += 1
                node(f"move.{a[5:]}#{row}", "move", f"{names.get(frm) or '·'}→{names.get(dst)}", parent=a,
                     time=t, **{"from": names.get(frm), "to": names.get(dst)}, event=ev, type=names.get(ty),
                     source=(names.get(so) or "").split("/")[0] or None)
            about: dict[str, set] = defaultdict(set)
            for rid, _seq, ev in db.execute("select rid, seq, ev from item_events"):
                if rid in by_rid:
                    about[ev].add(by_rid[rid])
        else:
            from ..spec.asof import AsOf
            src = AsOf(ix, p.events, spec, until)
            for k in user:
                for it in src.items(k):
                    if it.first and it.first > until:
                        continue
                    _item(k, it.id, it.state, it.fields, it.first, it.last, node, states, item_by)
                    key = item_by[(k, it.id)]
                    for row, mv in enumerate(it.moves or []):
                        if mv.get("time") is not None and mv["time"] <= until:
                            node(f"move.{key[5:]}#{row}", "move", f"{mv.get('from') or '·'}→{mv.get('to')}", parent=key,
                                 time=mv["time"], **{"from": mv.get("from"), "to": mv.get("to")}, event=mv.get("event"),
                                 type=mv.get("type"), source=(mv.get("source") or "").split("/")[0] or None)
            ids_by_kind = defaultdict(list)
            for (k, iid) in item_by:
                ids_by_kind[iid].append(k)
            for iid, rname, dst in src.links_from(list(ids_by_kind)):
                for k in ids_by_kind[iid]:
                    to = rels_of.get(k, {}).get(rname)
                    b = item_by.get((to, dst)) if to else None
                    if b is not None:
                        rel.append([item_by[(k, iid)], rname, b])
            about = defaultdict(set)
            rid_of = {}
            for k in user:
                t = f"items/{k}"
                if t in tables:
                    for rid, iid in db.execute(f'select rid, id from "{t}"'):
                        if (k, iid) in item_by:
                            rid_of[rid] = item_by[(k, iid)]
            for rid, _seq, ev in db.execute("select rid, seq, ev from item_events"):
                if rid in rid_of:
                    about[ev].add(rid_of[rid])
    evs = _events(p, until)
    for eid, e in evs.items():                         # each materialization's declared key, beside item_events
        for k in user:
            try:
                keys = spec.items[k].keys_of(e)
            except Exception:
                keys = []
            for key in keys:
                iid = item_by.get((k, key))
                if iid:
                    about[eid].add(iid)
    entries: dict[str, list] = {}
    for eid, its in about.items():
        e = evs.get(eid)
        if e is None:
            continue                                   # (an event no longer in the record, or after `at`)
        src = (e.get("source") or "").split("/")[0]
        for it in sorted(its):
            en = f"event.{it[5:]}#{eid}"
            node(en, "event", e.get("type") or "", parent=it, type=e.get("type"), source=src or None, time=e.get("time"),
                 event=eid)
            entries.setdefault(eid, []).append(en)
            if src in blocks:
                rel.append([en, "source", f"block.{src}"])
    for eid, ens in entries.items():
        cb = evs[eid].get("causedby")
        if cb and cb in entries:
            for en in ens:
                for c2 in entries[cb]:
                    rel.append([en, "caused-by", c2])


def _item(k, iid, st, fields, first, last, node, states, item_by):
    attrs = {a: v for a, v in (fields or {}).items() if isinstance(v, (str, int, float, bool)) and a != "state"}
    if st is not None:
        attrs["state"] = st
    attrs["first"], attrs["last"] = first, last
    key = f"item.{k}/{iid}"
    sid = f"state.{k}.{st}"
    if st is not None and sid not in states:           # a state no longer declared, still held by items
        node(sid, "state", st, parent=f"materialization.{k}")
        states.add(sid)
    node(key, "item", iid, parent=sid if st is not None else f"materialization.{k}", fields={"materialization": k, **attrs})
    item_by[(k, iid)] = key


def _events(p, until: float | None) -> dict[str, dict]:
    """Every event of the record (as of ``until``), by id: its type, source, time and cause."""
    got = p.events.query(n=None, **({"until": until} if until is not None else {}))
    out = {}
    for e in got:
        i = e.get("id")
        if i is not None:
            out[i] = e
    return out
