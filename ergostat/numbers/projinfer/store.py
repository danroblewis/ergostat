"""The incremental state of modelling2's inference, kept in one SQLite file under the project's state directory
(``<state>/modelling2/infer.db``): never a rescan of the record.

**The fold** (``fold``): the events recorded after a cursor (the record's ``seq``), at most ``chunk`` a run, each
flattened (``flat.flatten``) and counted: per field (events seen, its distinct values up to ``DISTINCT``, each such
value's first and last time, its event types, keyable and numeric values), per value (the value index: how many events
hold it, in any field: a word or id as itself, a number with its field, ``infer.vkey(p, x, {})``; at most ``VALUES``
kept, the oldest seen once dropped first), per family (source and type), and per field its value profile
(``profile.py``: a mergeable value sketch with times, its distinct count, shape and behaviour over time; the domains
are found from these, never from the fields' names), merged with each fold's. The event itself is kept in a bounded sample, the newest ``SAMPLE`` of each stratum (its
family and its shape: the set of its paths, so a family's rare kinds of event are never crowded out by its frequent
readings), ``SAMPLE_MOST`` in all, which the inference reads. ergostat's own events are counted and left out (``unexplained.own``).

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
from pathlib import Path

from . import flat
from . import profile as pf
from .infer import keyable, numeric, token_like, vkey

SAMPLE = 1500             # events kept a stratum (family and shape), the newest
SAMPLE_MOST = 150_000     # events kept in all (past this, the largest strata are cut)
DISTINCT = 256            # distinct values kept a field, with their first and last time
VALUES = 400_000          # values kept in the index
FIELDS = 5000             # fields counted at most (past this, new paths are not counted)
CHUNK = 25_000            # events read in one fold at most
BACKFILL = 100_000        # the first fold starts this many events back from the record's end
GROW = 1.25               # evidence must grow by this factor before a decision is made again
FIELD_MIN = 10            # events a field needs before it is profiled
FAMILY_MIN = 30           # events a new family needs before its key is searched


def path_of(p) -> Path:
    d = Path(p.dir) / "modelling2"
    d.mkdir(parents=True, exist_ok=True)
    return d / "infer.db"


@contextmanager
def opened(p, path: Path | None = None):
    c = sqlite3.connect(str(path or path_of(p)), timeout=60)
    try:
        c.execute("pragma journal_mode=wal")
        c.executescript("""
            create table if not exists meta(k text primary key, v text);
            create table if not exists sample(seq integer primary key, fam text, stratum text, ev text);
            create index if not exists sample_fam on sample(fam, seq);
            create index if not exists sample_stratum on sample(stratum, seq);
            create table if not exists fam(fam text primary key, n integer, searched integer default 0);
            create table if not exists vc(v text primary key, n integer, last integer);
            create table if not exists field(path text primary key, n integer, keyable integer, numeric integer,
                tokens integer, vals text, many integer, types text, first real, last real, profiled integer default 0,
                state text);
            create table if not exists prof(path text primary key, p text);
        """)
        yield c
        c.commit()
    finally:
        c.close()


def meta(c, k: str, default=None):
    r = c.execute("select v from meta where k = ?", (k,)).fetchone()
    return json.loads(r[0]) if r else default


def set_meta(c, k: str, v) -> None:
    c.execute("insert or replace into meta(k, v) values (?, ?)", (k, json.dumps(v)))


def family(e: dict) -> str:
    return f"{e.get('source') or ''}/{e.get('type') or ''}"


def stratum(fam: str, row: dict) -> str:
    """The event's stratum: its family and its shape (its paths, lists' indexes and derived names left out)."""
    import hashlib
    shape = sorted({k.replace("[]", "").replace("[0]", "") for k in row if not k.endswith("~last")})
    return fam + "#" + hashlib.sha256("|".join(shape).encode()).hexdigest()[:8]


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
        else:
            evs, last = list(events), None
        fields: dict[str, list] = {}
        fams: dict[str, int] = {}
        vcs: dict[str, list] = {}
        own_n = 0
        rows_in = []
        prof = pf.Profiler()
        for e in evs:
            if own(e):
                own_n += 1
                continue
            r = flat.flatten(raw(e))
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
            for x in seen:
                g = vcs.get(x)
                if g is None:
                    vcs[x] = [1, int(e.get("seq") or 0)]
                else:
                    g[0] += 1
                    g[1] = int(e.get("seq") or 0)
            rows_in.append((int(e["seq"]) if e.get("seq") is not None else None, fam, stratum(fam, r),
                            json.dumps(raw(e), default=str)))
        _merge_fields(c, fields)
        _merge_profiles(c, prof.p)
        for fam, n in fams.items():
            c.execute("insert into fam(fam, n) values (?, ?) on conflict(fam) do update set n = n + excluded.n", (fam, n))
        c.executemany("insert into vc(v, n, last) values (?, ?, ?) on conflict(v) do update set n = n + excluded.n, "
                      "last = excluded.last", [(k, a, b) for k, (a, b) in vcs.items()])
        c.executemany("insert or replace into sample(seq, fam, stratum, ev) values (?, ?, ?, ?)", rows_in)
        for s_ in {r[2] for r in rows_in}:
            c.execute("delete from sample where stratum = ? and seq < coalesce((select seq from sample where stratum = ? "
                      "order by seq desc limit 1 offset ?), -1)", (s_, s_, SAMPLE - 1))
        total = c.execute("select count(*) from sample").fetchone()[0]
        while total > SAMPLE_MOST:                     # the largest strata cut by a tenth each, the oldest first
            big = c.execute("select stratum, count(*) n from sample group by stratum order by n desc limit 1").fetchone()
            cut = max(1, big[1] // 10)
            c.execute("delete from sample where seq in (select seq from sample where stratum = ? order by seq limit ?)",
                      (big[0], cut))
            total -= cut
        n_vc = c.execute("select count(*) from vc").fetchone()[0]
        if n_vc > VALUES:
            c.execute("delete from vc where v in (select v from vc order by (n > 1), last limit ?)", (n_vc - VALUES,))
        if events is None:
            seqs = [int(e["seq"]) for e in evs if e.get("seq") is not None]
            cursor = max([cursor, *seqs])
            if len(evs) < chunk:
                cursor = max(cursor, last)
            set_meta(c, "cursor", cursor)
            set_meta(c, "behind", max(0, last - cursor))
        set_meta(c, "read", int(meta(c, "read", 0)) + len(evs) - own_n)
        set_meta(c, "own", int(meta(c, "own", 0)) + own_n)
        took = time.perf_counter() - t0
        set_meta(c, "last_fold", {"at": time.time(), "events": len(evs), "own": own_n, "seconds": round(took, 4)})
        set_meta(c, "folds", (meta(c, "folds", []) + [{"events": len(evs), "seconds": round(took, 4)}])[-200:])
        waiting = fields_waiting(c)
    return {"read": len(evs), "own": own_n, "seconds": took, "fields_waiting": waiting}


def _merge_fields(c, fields: dict) -> None:
    if not fields:
        return
    have = {}
    names = list(fields)
    for i in range(0, len(names), 500):
        part = names[i:i + 500]
        for r in c.execute(f"select path, n, keyable, numeric, tokens, vals, many, types, first, last from field "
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
            out.append((path_, f[0], f[1], f[2], f[3], json.dumps(f[4]), f[5], json.dumps(f[6]), f[7], f[8]))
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
                    json.dumps(types), r[8], f[8]))
    c.executemany("insert into field(path, n, keyable, numeric, tokens, vals, many, types, first, last) values "
                  "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?) on conflict(path) do update set n = excluded.n, keyable = excluded.keyable, "
                  "numeric = excluded.numeric, tokens = excluded.tokens, vals = excluded.vals, many = excluded.many, "
                  "types = excluded.types, first = excluded.first, last = excluded.last", out)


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
    return {path_: pf.Profile.load(p) for path_, p in c.execute("select path, p from prof")}


def fields_waiting(c) -> int:
    """Fields with new evidence since they were last profiled: enough events and none profiled yet, or grown by a
    quarter since."""
    return c.execute("select count(*) from field where n >= ? and (profiled = 0 or n >= ? * profiled)",
                     (FIELD_MIN, GROW)).fetchone()[0]


def families_due(c) -> list[str]:
    """Families due a key search: new with enough events, or grown by a quarter since their last search."""
    return [r[0] for r in c.execute("select fam from fam where (searched = 0 and n >= ?) or (searched > 0 and n >= ? * searched)",
                                    (FAMILY_MIN, GROW))]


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
    return Counter(dict(c.execute("select v, n from vc")))
