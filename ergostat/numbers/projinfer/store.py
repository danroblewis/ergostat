"""The incremental state of modelling2's inference, kept in one SQLite file under the project's state directory
(``<state>/modelling2/infer.db``): never a rescan of the record.

**The fold** (``fold``): the events recorded after a cursor (the record's ``seq``), at most ``chunk`` a run, each
flattened (``flat.flatten``) and counted: per field (events seen, its distinct values up to ``DISTINCT``, each such
value's first and last time, its event types, keyable and numeric values), per value (the value index: how many events
hold it, in any field: a word or id as itself, a number with its field, ``infer.vkey(p, x, {})``; at most ``VALUES``
kept, the oldest seen once dropped first), per family (source and type), and per field its value profile
(``profile.py``: a mergeable value sketch with times, its distinct count, shape and behaviour over time; the domains
are found from these, never from the fields' names), merged with each fold's. ergostat's own events are counted and
left out (``unexplained.own``). The string fields' templates are learned as they are folded (``templates.py``, kept in
the meta as ``templates``), and a message-like field's derived fields (the template, the ids inside the message) are
counted, profiled and sampled by like any field.

**The sample is of whole objects, not of recent events** (``sample``). An event's *handles* are its values in the
fields that could name objects (``field.ident``, ``is_ident``: keyable, ``IDENT`` distinct values or more, recurring, not small
numbers: never a state, a host, a constant, an event's own id; whatever the fields are called; once a field's values
are handles they stay so); its handle hash is the smallest of their hashes (``profile.h64``, the value
sketches' own hash, so the sample and the sketches are coordinated). An event is kept when its handle hash is under
the threshold ``m``: every event holding a chosen value is kept, whatever field it sits in, so each chosen object's
events are all there, early and late, frequent and rare kinds alike. Events with no handle (readings, constants) are
kept in a small reservoir of each family instead, whole series at a time (by the hash of their word values, a
reading's labels, so readings keep their cadence; a family of few events, a handful of
runs whose ids are too few to be handles yet, is kept whole; a series too big for its family's share alone is kept in
blocks of time spread over its life, never dropped whole by its hash). When the objects' sample passes ``OBJECTS``
events, ``m`` is lowered to the hash that keeps ``SHRINK`` of them, deterministically: objects are dropped wholesale,
never parts of them; each family's reservoir likewise past its share of ``RESERVOIR``. The record read's first and last times are kept
(``span``) so the inference can tell which objects are censored by its edges.

**First run on a big record**: the cursor starts ``backfill`` events back from the record's end (the newest events),
never at its start; from then on it is incremental.

**Hysteresis**: a field is profiled again only when its events grew by ``GROW`` (a quarter) since it was last
profiled; a family is due a key search when it is new with ``FAMILY_MIN`` events, or grew by a quarter since its last
search."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from ... import oldwords
from . import flat
from . import profile as pf
from . import templates as tp
from .infer import NUM_RE, keyable, numeric, token_like, vkey

OBJECTS = 30_000          # events of sampled objects kept at most (past this, the threshold is lowered)
RESERVOIR = 6_000         # events with no handle (readings, constants), whole series of each family, in all
RESERVOIR_FAMILY = 300    # ... and at least this many a family (a family of fewer is kept whole)
BIG_SERIES = 8            # a family's big series (each over half its share) kept in blocks of time, at most
SHRINK = 0.8              # the share of the sample a lowered threshold keeps
IDENT = 24                # distinct values a field needs before its values are handles (fewer: a state, a host)
NOT_HANDLES = ("id", "causedby", "seq", "time")   # the event's own id, and the id of another event: never an object
DISTINCT = 256            # distinct values kept a field, with their first and last time
VALUES = 400_000          # values kept in the index
FIELDS = 5000             # fields counted at most (past this, new paths are not counted)
CHUNK = 25_000            # events read in one fold at most
BACKFILL = 100_000        # the first fold starts this many events back from the record's end
GROW = 1.25               # evidence must grow by this factor before a decision is made again
FIELD_MIN = 10            # events a field needs before it is profiled
FAMILY_MIN = 30           # events a new family needs before its key is searched
DIR = "modelling2"        # the folder under the state directory, unless a template's run is in its own (``folder``)
_FOLDER: ContextVar[str] = ContextVar("projinfer_folder", default=DIR)


@contextmanager
def folder(name: str):
    """The store's folder (under the state directory) is ``name`` for the block of code, then what it was: a modelling
    template's own state, beside modelling2's. Scoped, never a module global another template's run could see."""
    tok = _FOLDER.set(name)
    try:
        yield
    finally:
        _FOLDER.reset(tok)


def folder_of() -> str:
    return _FOLDER.get()


def path_of(p) -> Path:
    d = Path(p.dir) / _FOLDER.get()
    d.mkdir(parents=True, exist_ok=True)
    return d / "infer.db"


@contextmanager
def opened(p, path: Path | None = None):
    c = sqlite3.connect(str(path or path_of(p)), timeout=60)
    try:
        c.execute("pragma journal_mode=wal")
        c.executescript("""
            create table if not exists meta(k text primary key, v text);
            create table if not exists sample(seq integer primary key, fam text, stratum text, ev text, h integer,
                r integer);
            create index if not exists sample_fam on sample(fam, seq);
            create table if not exists fam(fam text primary key, n integer, searched integer default 0);
            create table if not exists vc(v text primary key, n integer, last integer);
            create table if not exists field(path text primary key, n integer, keyable integer, numeric integer,
                tokens integer, vals text, many integer, types text, first real, last real, profiled integer default 0,
                state text, ident integer default 0);
            create table if not exists prof(path text primary key, p text);
        """)
        _upgrade(c)
        yield c
        c.commit()
    finally:
        c.close()


def meta(c, k: str, default=None):
    r = c.execute("select v from meta where k = ?", (k,)).fetchone()
    return oldwords.stored(r[0]) if r else default


def set_meta(c, k: str, v) -> None:
    c.execute("insert or replace into meta(k, v) values (?, ?)", (k, json.dumps(v)))


def family(e: dict) -> str:
    return f"{e.get('source') or ''}/{e.get('type') or ''}"


def raw(e: dict) -> dict:
    return {k: e.get(k) for k in ("id", "seq", "time", "type", "source", "item", "causedby", "data")}


def fold(p, chunk: int = CHUNK, backfill: int = BACKFILL, events=None, path: Path | None = None) -> dict:
    """The record's new events folded into the counters and the sample. ``events``: given instead of read (a test,
    a measurement). Returns what it read."""
    from ...spec.items import TRANSCRIPT_TYPES
    from ..unexplained import own
    t0 = time.perf_counter()
    with opened(p, path) as c:
        cursor = meta(c, "cursor")
        if events is None:
            last = p.events.last_seq()
            if cursor is None:
                cursor = max(0, last - backfill)
                set_meta(c, "backfill_from", cursor)
            if last < cursor:                                   # a record made again: from its end, as at first
                cursor = max(0, last - backfill)
            evs = p.events.query(n=None, after_seq=cursor, first=chunk, skip=(TRANSCRIPT_TYPES,))
        else:                                                   # (left out as the record's query leaves them)
            import fnmatch
            evs, last = [e for e in events if not fnmatch.fnmatchcase(str(e.get("type") or ""), TRANSCRIPT_TYPES)], None
        fields: dict[str, list] = {}
        fams: dict[str, int] = {}
        vcs: dict[str, list] = {}
        own_n = 0
        rows_in = []
        prof = pf.Profiler()
        miner = tp.Miner.load(meta(c, "templates"))
        flats = []
        for e in evs:                                   # the templates learned from the chunk first, then each row
            if own(e, getattr(getattr(p, "model", None), "spec", None)):   # (read by them: its derived fields)
                own_n += 1
                continue
            r = flat.flatten(raw(e))
            miner.add_row(r)
            flats.append((e, r))
        msgs = miner.live()
        for e, r in flats:
            r = tp.derive(r, msgs)
            fam = family(e)
            prof.add_row(r, float(e.get("time") or 0.0))
            fams[fam] = fams.get(fam, 0) + 1
            seen = set()
            t = float(e.get("time") or 0.0)
            for path_, v in r.items():
                if path_ in ("source", "type", "id"):
                    continue
                f = fields.get(path_)
                if f is None:
                    f = fields[path_] = [0, 0, 0, 0, {}, 0, {}, t, t]     # n keyable numeric tokens vals many types first last
                f[0] += 1
                f[8] = t
                f[6][fam] = f[6].get(fam, 0) + 1
                for x in flat.values(v):
                    if keyable(x):
                        f[1] += 1
                        seen.add(vkey(path_, x, {}))
                    if numeric(x):
                        f[2] += 1
                    if token_like(x):
                        f[3] += 1
                    sx = str(x)[:100]
                    got = f[4].get(sx)
                    if got is not None:
                        got[1] = t
                        got[2] += 1
                    elif len(f[4]) < DISTINCT:
                        f[4][sx] = [t, t, 1]
                    else:
                        f[5] += 1
            for x in sorted(seen):
                g = vcs.get(x)
                if g is None:
                    vcs[x] = [1, int(e.get("seq") or 0)]
                else:
                    g[0] += 1
                    g[1] = int(e.get("seq") or 0)
            rows_in.append((e, fam, r))
        _merge_fields(c, fields)
        _merge_profiles(c, prof.p)
        set_meta(c, "templates", miner.dump())
        for fam, n in fams.items():
            c.execute("insert into fam(fam, n) values (?, ?) on conflict(fam) do update set n = n + excluded.n", (fam, n))
        c.executemany("insert into vc(v, n, last) values (?, ?, ?) on conflict(v) do update set n = n + excluded.n, "
                      "last = excluded.last", [(k, a, b) for k, (a, b) in vcs.items()])
        _slot_idents(c, [p_ for p_ in fields if tp.slot(p_)])
        _sample(c, rows_in)
        n_vc = c.execute("select count(*) from vc").fetchone()[0]
        if n_vc > VALUES:
            c.execute("delete from vc where v in (select v from vc order by (n > 1), last, v limit ?)", (n_vc - VALUES,))
        if events is None:
            seqs = [int(e["seq"]) for e in evs if e.get("seq") is not None]
            cursor = max([cursor, *seqs])
            if len(evs) < chunk:
                cursor = max(cursor, last)
            set_meta(c, "cursor", cursor)
            set_meta(c, "behind", max(0, last - cursor))
        ts = [float(e.get("time") or 0.0) for e, _, _ in rows_in]
        if ts:
            lo, hi = meta(c, "span", [None, None])
            set_meta(c, "span", [min(ts) if lo is None else min(lo, min(ts)), max(ts) if hi is None else max(hi, max(ts))])
        set_meta(c, "read", int(meta(c, "read", 0)) + len(evs) - own_n)
        set_meta(c, "own", int(meta(c, "own", 0)) + own_n)
        took = time.perf_counter() - t0
        set_meta(c, "last_fold", {"at": time.time(), "events": len(evs), "own": own_n, "seconds": round(took, 4)})
        set_meta(c, "folds", (meta(c, "folds", []) + [{"events": len(evs), "seconds": round(took, 4)}])[-200:])
        waiting = fields_waiting(c)
    return {"read": len(evs), "own": own_n, "seconds": took, "fields_waiting": waiting}


TOP = 2 ** 63               # the hashes' range (63 bits: SQLite's integers are signed)


def hv(x) -> int:
    """A value's hash, as the value sketches hash it (``profile.h64``), in 63 bits."""
    return pf.h64(pf.text(x)) >> 1


def idents(c) -> set:
    """The fields whose values are handles: keyable, with ``IDENT`` distinct values or more (``field.ident``)."""
    return {r[0] for r in c.execute("select path from field where ident = 1")}


def handle(row: dict, ident: set) -> int | None:
    """The event's handle hash: the smallest hash of its values in the fields that could name objects; None when it
    has none (a reading, a constant)."""
    got = None
    for path_, v in row.items():
        if path_ in ident and path_ not in NOT_HANDLES:
            for x in flat.values(v):
                if keyable(x):
                    h = hv(x)
                    got = h if got is None or h < got else got
    return got


def series(fam: str, row: dict) -> int:
    """An event with no handle, by the series it belongs to: the hash of its family and its word values (a reading's
    labels: a metric's name, its volume, its job), so the reservoir keeps or drops a series whole and its readings keep
    their cadence. Numbers (the readings themselves) and lists are left out. The whole text is hashed (never a
    value's first hundred characters, as ``hv`` hashes a value): long field names would leave only the first few words
    in it, and every event of a family whose first words agree would be one series, kept or dropped together."""
    words = sorted(f"{p}={x}" for p, x in row.items() if p not in NOT_HANDLES and isinstance(x, str) and keyable(x)
                   and not NUM_RE.match(x))
    return pf.h64("\x00" + fam + "\x1f" + "\x1f".join(words)) >> 1


def _sample(c, rows_in: list) -> None:
    """The fold's events into the sample: an event with a handle under ``m`` (every event of a chosen object), one with
    no handle under its family's reservoir threshold (by its series' hash, ``series``, ``rf``: whole series of each
    family, so a family of few events, a handful of runs whose ids are not handles yet, is kept whole), or in a kept
    block of time of one of its big series (``rk``, ``_blocks``); then bounded
    (``_bound``)."""
    ident = idents(c)
    m, rf = int(meta(c, "m", TOP)), meta(c, "rf", {})
    big = meta(c, "rk", {})
    out = []
    for e, fam, row in rows_in:
        h = handle(row, ident)
        rh = None if h is not None else series(fam, row)
        b = (big.get(fam) or {}).get(str(rh), False) if rh is not None else False
        if (h is not None and h < m) or (rh is not None and b is False and rh < int(rf.get(fam, TOP))) or \
                (b is not False and _in_block(float(e.get("time") or 0.0), b)):
            out.append((int(e["seq"]) if e.get("seq") is not None else None, fam, fam, json.dumps(raw(e), default=str),
                        h, rh))
    c.executemany("insert or replace into sample(seq, fam, stratum, ev, h, r) values (?, ?, ?, ?, ?, ?)", out)
    _bound(c)


def _in_block(t: float, b) -> bool:
    """Whether an event at ``t`` falls in a kept block of a big series (``b``: its first time, its blocks' length and
    the power of two of blocks it keeps one of; None or a length of nothing: every event, the newest kept)."""
    if not b or not b[1]:
        return True
    return int((t - b[0]) // b[1]) % (2 ** b[2]) == 0


def _blocks(c, fam: str, r: int, b, most: int) -> tuple[list | None, int]:
    """A big series held to ``most`` events: in blocks of time (each about a quarter of ``most`` events long when it
    was first found big), one block of every 2, 4, 8, ... kept, the stride doubled while it holds more, so it keeps
    its cadence within a block and its whole life across them (a status held for hours and then changed shows); then its
    newest ``most`` when the blocks alone cannot. Returns its blocks (``_in_block``) and the events it keeps."""
    rows = [(seq, float(json.loads(ev).get("time") or 0.0))
            for seq, ev in c.execute("select seq, ev from sample where fam = ? and r = ? order by seq", (fam, r))]
    if b is None:
        ts = [t for _, t in rows]
        span = max(ts) - min(ts) if ts else 0.0
        b = [min(ts) if ts else 0.0, span * max(1, most // 4) / len(rows) if rows and span > 0 else 0.0, 0]
    kept = [x for x in rows if _in_block(x[1], b)]
    while len(kept) > most and b[1] and b[2] < 40:
        b[2] += 1
        kept = [x for x in kept if _in_block(x[1], b)]
    if len(kept) > most:
        kept = kept[-most:]
    if len(kept) < len(rows):
        keep = {seq for seq, _ in kept}
        c.executemany("delete from sample where seq = ?", [(seq,) for seq, _ in rows if seq not in keep])
    return b, len(kept)


def _bound(c) -> None:
    """Past ``OBJECTS`` events of objects, ``m`` lowered to the handle hash that keeps ``SHRINK`` of them: objects
    dropped wholesale. Each family's reservoir held to its share of ``RESERVOIR`` (``RESERVOIR_FAMILY`` at least):
    past it, its big series (each more than half of ``SHRINK`` of its share; ``BIG_SERIES`` at most, kept in ``rk``)
    held together to half of that in blocks of time (``_blocks``), and its threshold for the others lowered to the hash
    that keeps the rest."""
    n = c.execute("select count(*) from sample where h is not null").fetchone()[0]
    if n > OBJECTS:
        cut = c.execute("select h from sample where h is not null order by h limit 1 offset ?",
                        (int(SHRINK * OBJECTS),)).fetchone()[0]
        set_meta(c, "m", min(int(meta(c, "m", TOP)), int(cut)))
        c.execute("delete from sample where h >= ?", (int(cut),))
    per = dict(c.execute("select fam, count(*) from sample where r is not null group by fam"))
    if not per:
        return
    share = max(RESERVOIR_FAMILY, RESERVOIR // len(per))
    rf, rk = meta(c, "rf", {}), meta(c, "rk", {})
    for fam, k in per.items():
        if k <= share:
            continue
        keep = int(SHRINK * share)
        # a big series (more than half of what its family keeps: one busy object's status, a heartbeat) is never cut by
        # its hash, which drops a series whole: one that size past the cut would take every event of its kind with it,
        # now and from then on. It is kept, in blocks of time spread over its life (``_blocks``)
        counts = dict(c.execute("select r, count(*) from sample where fam = ? and r is not null group by r", (fam,)))
        big = {r: b for r, b in (rk.get(fam) or {}).items() if int(r) in counts}
        for r, n in sorted(counts.items()):
            if n > keep // 2 and str(r) not in big and len(big) < BIG_SERIES:
                big[str(r)] = None
        each = keep // (2 * len(big)) if big else 0
        held = 0
        for r in list(big):
            big[r], n = _blocks(c, fam, int(r), big[r], max(1, each))
            held += n
        if big:
            rk[fam] = big
        else:
            rk.pop(fam, None)
        bigs = [int(r) for r in big]
        light = sum(n for r, n in counts.items() if r not in bigs)
        if held + light <= share:
            continue
        room = max(1, keep - held)
        mine = f"fam = ? and r is not null and r not in ({','.join('?' * len(bigs))})"
        got = c.execute(f"select r from sample where {mine} order by r limit 1 offset ?", (fam, *bigs, room)).fetchone()
        if got is None:
            continue
        cut = got[0]
        if cut == c.execute(f"select min(r) from sample where {mine}", (fam, *bigs)).fetchone()[0]:
            # one series past the room alone: its newest kept, its threshold left
            c.execute(f"delete from sample where {mine} and seq not in (select seq from sample where {mine} order by "
                      "seq desc limit ?)", (fam, *bigs, fam, *bigs, room))
            continue
        rf[fam] = min(int(rf.get(fam, TOP)), int(cut))
        c.execute(f"delete from sample where {mine} and r >= ?", (fam, *bigs, int(cut)))
    set_meta(c, "rk", rk)
    set_meta(c, "rf", rf)


def _upgrade(c) -> None:
    """An infer.db from before the sample was of whole objects: the field's ``ident`` column added and set, and the
    sample kept so far (the newest events of each stratum) given its handle hashes, then bounded as a fold bounds it."""
    cols = {r[1] for r in c.execute("pragma table_info(field)")}
    if "ident" not in cols:
        c.execute("alter table field add column ident integer default 0")
        for path_, n, k, num, vals, many in c.execute("select path, n, keyable, numeric, vals, many from field").fetchall():
            c.execute("update field set ident = ? where path = ?", (is_ident(path_, n, k, num, json.loads(vals), many),
                                                                   path_))
    cols = {r[1] for r in c.execute("pragma table_info(sample)")}
    if "h" not in cols:
        c.execute("alter table sample add column h integer")
        c.execute("alter table sample add column r integer")
        c.execute("drop index if exists sample_stratum")
        ident = idents(c)
        out = []
        for seq, ev in c.execute("select seq, ev from sample").fetchall():
            e = json.loads(ev)
            row = flat.flatten(e)
            h = handle(row, ident)
            out.append((h, None if h is not None else series(family(e), row), seq))
        c.executemany("update sample set h = ?, r = ? where seq = ?", out)
        _bound(c)
        c.commit()


def is_ident(path_: str, n: int, keyable_n: int, numeric_n: int, vals: dict, many: int) -> int:
    """A field whose values could name objects, from its values only: keyable, ``IDENT`` distinct values or more (a
    state, a host, a constant have fewer), not small whole numbers (counts, percentages), and recurring (a third of
    its values seen twice or more: an event's own id or a random measurement is not a handle). ``vals``: its values
    kept (``DISTINCT`` at most) with their first and last time and count."""
    if path_ in NOT_HANDLES or n <= 0 or keyable_n < 0.9 * n or (len(vals) < IDENT and not many):
        return 0
    if numeric_n >= 0.5 * n:
        lens = sorted(len(x) for x in vals)
        if not lens or lens[len(lens) // 2] < 3:
            return 0
    return int(sum(1 for v in vals.values() if v[2] >= 2) >= 0.3 * len(vals))


def _slot_idents(c, paths: list) -> None:
    """An id inside a message (``templates.py``: ``F~tplK.J``) is said once in its field, which is one template's: its
    values recur in the other templates' fields (a job queued, then started), so a slot's values are handles when they
    recur in the value index (any field), as ``is_ident`` asks of a field's values within it."""
    for path_ in paths:
        r = c.execute("select n, keyable, numeric, vals, many, ident from field where path = ?", (path_,)).fetchone()
        if r is None or r[5] or r[0] <= 0 or r[1] < 0.9 * r[0]:
            continue
        vals = json.loads(r[3])
        if len(vals) < IDENT and not r[4]:
            continue
        if r[2] >= 0.5 * r[0] and sorted(len(x) for x in vals)[len(vals) // 2] < 3:
            continue                                     # (small whole numbers: counts, never names)
        keys = [vkey(path_, x, {}) for x in vals]
        got = {}
        for i in range(0, len(keys), 500):
            part = keys[i:i + 500]
            got.update(c.execute(f"select v, n from vc where v in ({','.join('?' * len(part))})", part).fetchall())
        if sum(1 for k in keys if got.get(k, 0) >= 2) >= 0.3 * len(keys):
            c.execute("update field set ident = 1 where path = ?", (path_,))


def _merge_fields(c, fields: dict) -> None:
    if not fields:
        return
    have = {}
    names = list(fields)
    for i in range(0, len(names), 500):
        part = names[i:i + 500]
        for r in c.execute(f"select path, n, keyable, numeric, tokens, vals, many, types, first, last, ident from field "
                           f"where path in ({','.join('?' * len(part))})", part):
            have[r[0]] = r
    count = c.execute("select count(*) from field").fetchone()[0]
    out = []
    for path_, f in fields.items():
        r = have.get(path_)
        if r is None:
            if count >= FIELDS:
                continue
            count += 1
            out.append((path_, f[0], f[1], f[2], f[3], json.dumps(f[4]), f[5], json.dumps(f[6]), f[7], f[8],
                        is_ident(path_, f[0], f[1], f[2], f[4], f[5])))
            continue
        vals = json.loads(r[5])
        many = r[6] + f[5]
        for x, (a, b, k) in f[4].items():
            got = vals.get(x)
            if got is not None:
                got[1], got[2] = b, got[2] + k
            elif len(vals) < DISTINCT:
                vals[x] = [a, b, k]
            else:
                many += 1
        types = json.loads(r[7])
        for k, n in f[6].items():
            types[k] = types.get(k, 0) + n
        out.append((path_, r[1] + f[0], r[2] + f[1], r[3] + f[2], r[4] + f[3], json.dumps(vals), many,
                    json.dumps(types), r[8], f[8], max(r[10] or 0, is_ident(path_, r[1] + f[0], r[2] + f[1],
                                                                            r[3] + f[2], vals, many))))
    c.executemany("insert into field(path, n, keyable, numeric, tokens, vals, many, types, first, last, ident) values "
                  "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) on conflict(path) do update set n = excluded.n, "
                  "keyable = excluded.keyable, numeric = excluded.numeric, tokens = excluded.tokens, vals = excluded.vals, "
                  "many = excluded.many, types = excluded.types, first = excluded.first, last = excluded.last, "
                  "ident = excluded.ident", out)


def _merge_profiles(c, got: dict) -> None:
    """Each field's profile from this fold merged into the one kept (the fields counted, and the universe's)."""
    if not got:
        return
    names = list(got)
    have, known = {}, set()
    for i in range(0, len(names), 500):
        part = names[i:i + 500]
        q = ",".join("?" * len(part))
        have.update(dict(c.execute(f"select path, p from prof where path in ({q})", part)))
        known.update(r[0] for r in c.execute(f"select path from field where path in ({q})", part))
    out = []
    for path_, p in got.items():
        if not path_.startswith("\x00") and path_ not in known:
            continue                                   # past FIELDS: not counted, not profiled
        if path_ in have:
            p = pf.Profile.load(have[path_]).merge(p)
        out.append((path_, p.dump()))
    c.executemany("insert or replace into prof(path, p) values (?, ?)", out)


def profiles(c) -> dict:
    """Every field's value profile (``profile.Profile``), and the universe's."""
    return {path_: pf.Profile.load(p) for path_, p in c.execute("select path, p from prof order by path")}


def fields_waiting(c) -> int:
    """Fields with new evidence since they were last profiled: enough events and none profiled yet, or grown by a
    quarter since."""
    return c.execute("select count(*) from field where n >= ? and (profiled = 0 or n >= ? * profiled)",
                     (FIELD_MIN, GROW)).fetchone()[0]


def families_due(c) -> list[str]:
    """Families due a key search: new with enough events, or grown by a quarter since their last search."""
    return [r[0] for r in c.execute("select fam from fam where (searched = 0 and n >= ?) or (searched > 0 and n >= ? * searched) "
                                    "order by fam",
                                    (FAMILY_MIN, GROW))]


def span(c) -> tuple[float, float] | None:
    """The first and last times of the record read: the edges past which an object's life is censored."""
    got = meta(c, "span")
    return tuple(got) if got and got[0] is not None else None


def miner(c) -> "tp.Miner":
    """The templates learned so far (``templates.Miner``)."""
    return tp.Miner.load(meta(c, "templates"))


def sample_events(c, fams: list[str] | None = None) -> list[dict]:
    if fams is None:
        rows = c.execute("select ev from sample order by seq")
    else:
        rows = []
        for f in fams:
            rows += c.execute("select ev from sample where fam = ? order by seq", (f,)).fetchall()
        rows.sort(key=lambda r: json.loads(r[0]).get("seq") or 0)
    return [json.loads(r[0]) for r in rows]


def value_index(c) -> dict:
    from collections import Counter
    return Counter(dict(c.execute("select v, n from vc order by v")))
