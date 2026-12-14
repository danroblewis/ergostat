"""The query engine over the whole record (SPEC §5a, *The query engine*): ``POST /api/events/query``.

A query is an expression of the event, in the handlers' language (``spec/handlers.py``): ``data``, ``type``, ``key``,
``source``, ``time``, missing paths null. It is never answered by reading the whole record: an index of its own
(``<state>/eventquery.db``) holds, per event, a posting for each value at the paths queries and ``when:``s use (the
event's ``type``, ``source`` and ``key``, and its data's paths to three levels deep, at most ``POSTINGS`` of them), kept
up to date as events are recorded (caught up from the record's last indexed ``seq`` before each answer: a constant cost
per event, at most ``STEP_MOST`` events an answer). Made on a long record, it never indexes the whole record at once
under its lock: it starts with the newest ``STEP_MOST`` and fills the rest back in the background, a chunk at a time
(``fill``); an answer meanwhile says ``indexing`` and the time it holds events from (``indexed_since``). A query is planned over its expression: ``path == value``, ``path != value``, ``path.startswith(text)``,
``glob(path, pattern)``, ``has(text)`` (from a trigram index of each event's text values, lower-cased: exact for text
of three characters or more), ``not``, ``and`` and ``or`` of them read their candidates from the index; a candidate set
that the index answers exactly (every part of the expression one of those, on an indexed path) needs no event read but
the ones shown; otherwise the expression is evaluated on the candidates (at most ``EVALUATE_MOST``, the newest first).
A query no part of which the index can answer is a scan (``scanned: true``), of the newest ``SCAN_MOST`` events.

``unexplained()``: the events no materialization takes, from the postings the unexplained events' tally writes as it reads
each new event (``mark_unexplained``, numbers/unexplained.py); the Events dashboard's answer (``listed``) holds only
the candidates it shows against the model's materializations again. ``listed`` is ``GET /api/events?query=``: plain words a
full-text search (``as_query``), the page's scope words terms of the query (SPEC §5a, *The Events dashboard's query*).

The answer: the matching events, newest first (``limit``, at most ``LIMIT_MOST``), the total, how it was answered,
and, given ``compare`` (an earlier query), how many events this one adds and drops against it."""

from __future__ import annotations

import ast
import json
import logging
import random
import re
import sqlite3
import threading
import time
import weakref
from pathlib import Path

from . import oldwords

log = logging.getLogger(__name__)
INDEX = "eventquery.db"
VERSION = 3                # (3: ergostat's own events under the new word, materialization)
POSTINGS = 64              # the most postings one event writes (its paths beyond are not indexed)
DEPTH = 3                  # data paths indexed: data.a, data.a.b, data.a.b.c
TEXT_MOST = 100            # text longer than this is indexed by its first TEXT_MOST characters (as a prefix)
CHUNK = 2_000              # events indexed per transaction (the lock held for one, then let go)
STEP_MOST = 20_000         # events an answer's own catch-up indexes at most; the rest are its fill's (fill)
EVALUATE_MOST = 100_000    # candidates an expression is evaluated on, at most (the newest)
SCAN_MOST = 50_000         # events a query the index cannot answer reads, at most (the newest)
LIMIT_MOST = 500           # events an answer lists, at most
SCHEMA = """
create table if not exists meta (key text primary key, value);
create table if not exists paths (id integer primary key, path text unique not null);
create table if not exists ev (seq integer primary key, id text, time real, type text, item text, source text, data text);
create index if not exists ev_time on ev(time);
create index if not exists ev_source_time on ev(source, time);
create table if not exists post (p integer not null, v text not null, seq integer not null);
create index if not exists post_pv on post(p, v, seq);
create virtual table if not exists txt using fts5(t, tokenize='trigram case_sensitive 1', content='', detail=full);
create table if not exists unexplained (seq integer primary key);
create table if not exists unexplained_state (key text primary key, value);
"""
SEP = "\x1f"               # between an event's texts in its text row (a searched text never holds it: no match spans two)
RESET = "delete from ev; delete from post; delete from paths; delete from meta; insert into txt(txt) values('delete-all');"
UNEXPLAINED_RESET = "delete from unexplained; delete from unexplained_state;"   # (a record made again; else kept)
UNEXPLAINED_UNINDEXED = ("not counted: the events no materialization takes are counted by modelling's events loop, and it has "
                         "not run here (its drafting off, ai: false, or not yet), so none is known, not none is unexplained")
RECHECK_MOST = 5000        # unexplained() candidates held against the materializations in one answer, at most
WALK_MOST = 20_000         # events an Events page's answer reads to fill its page, at most
_LOCK = threading.RLock()   # also held through a query: one connection, shared by the server's threads


class QueryError(ValueError):
    """A query that does not parse, or uses what the expression language does not allow."""


# ---- values as the index keeps them

def canon(v) -> str | None:
    """A value's key in the index: text ``s...`` (``t...``: the first TEXT_MOST characters of longer text), a number
    ``n...`` (1 and 1.0 the same), a boolean ``b1``/``b0``, null ``z``; a list or an object ``c`` (only that the path
    is there)."""
    if v is None:
        return "z"
    if isinstance(v, bool):
        return "b1" if v else "b0"
    if isinstance(v, (int, float)):
        return "n" + (str(int(v)) if float(v).is_integer() and abs(v) < 1e15 else repr(float(v)))
    if isinstance(v, str):
        return ("s" + v) if len(v) <= TEXT_MOST else ("t" + v[:TEXT_MOST])
    return "c"


def postings(e: dict) -> list[tuple[str, str]]:
    """The (path, value key) pairs an event is indexed under: its type, source and key, and its data's paths to DEPTH
    levels (a list or an object: that it is there), at most POSTINGS."""
    out = [("type", canon(e.get("type")))]
    if e.get("source") is not None:
        out.append(("source", canon(e.get("source"))))
    if e.get("item") is not None:
        out.append(("key", canon(e.get("item"))))
    stack = [("data", e.get("data") if isinstance(e.get("data"), dict) else {}, 0)]
    while stack and len(out) < POSTINGS:
        path, d, depth = stack.pop(0)
        for k, v in d.items():
            if len(out) >= POSTINGS:
                break
            p = f"{path}.{k}"
            out.append((p, canon(v)))
            if isinstance(v, dict) and depth + 1 < DEPTH:
                stack.append((p, v, depth + 1))
    return out


def text_of(e: dict) -> str:
    """An event's text row, what ``has(TEXT)`` is answered from: its text values (type, key, source, data's,
    nested), lower-cased, SEP between them."""
    from .spec.handlers import event_texts
    return SEP.join(t.replace(SEP, " ").lower() for t in event_texts(_env(e)))


# ---- the index

def state_dir(events) -> Path | None:
    from .spec.itemindex import state_dir as sd
    return sd(events)


class Index:
    @property
    def events(self):
        """The record indexed, while anything else holds it: the open indexes (``_OPEN``) never keep a record (and all
        it has read) alive after its project is gone; ``index_for`` closes the index then."""
        return self._events()

    @events.setter
    def events(self, events) -> None:
        self._events = weakref.ref(events)

    def __init__(self, events):
        self.events = events
        d = state_dir(events)
        self.path = (d / INDEX) if d is not None else None
        self.db = sqlite3.connect(str(self.path) if self.path else ":memory:", check_same_thread=False, timeout=30)
        self.db.execute("pragma journal_mode=wal")
        self.db.execute("pragma synchronous=normal")
        self.db.executescript(SCHEMA)
        self._paths: dict[str, int] = {p: i for i, p in self.db.execute("select id, path from paths")}
        self.upkeep = {"events": 0, "seconds": 0.0}

    def _meta(self, k, default=None):
        r = self.db.execute("select value from meta where key = ?", (k,)).fetchone()
        return r[0] if r else default

    def _pid(self, path: str, make: bool = True) -> int | None:
        """A path's id. The cache is this process's; others (the engine, the page's server, a sensor's program) add paths
        to the same file, so a miss asks the file, and a new path is added only if no one has (insert or ignore)."""
        i = self._paths.get(path)
        if i is None:
            if make:
                self.db.execute("insert or ignore into paths(path) values (?)", (path,))
            r = self.db.execute("select id from paths where path = ?", (path,)).fetchone()
            i = r[0] if r else None
            if i is not None:
                self._paths[path] = i
        return i

    def _fresh(self) -> None:
        """The path cache dropped when the file was made again (by this process or another): its ids are gone."""
        epoch = self._meta("epoch", 0)
        if epoch != getattr(self, "_epoch", None):
            self._paths, self._epoch = {}, epoch

    def _reset(self, script: str) -> None:
        self.db.executescript(script)
        self.db.execute("insert or replace into meta(key, value) values ('epoch', ?)", (time.time(),))
        self.db.commit()
        self._fresh()

    def catch_up(self) -> int:
        """What the record holds that the index does not, indexed, a bounded amount (``STEP_MOST``) a call: never the
        whole record under the lock. The index holds the events of seq (``floor``, ``last``]: made new, it starts with
        the newest ``STEP_MOST``; far behind, it takes the next ``STEP_MOST`` and the rest are its ``fill``'s (a
        thread, a chunk at a time, the lock let go between: forward to the record's end, then back to its start).
        The record gone back (a fresh one, events taken out) starts it again. Returns how many it indexed."""
        gen = getattr(self.events, "generation", lambda: 0)()
        self._fresh()
        if self._meta("version") != VERSION or self._meta("generation", gen) != gen:
            self._reset(RESET)
        last = int(self._meta("last", 0) or 0)
        top = self.events.last_seq()
        if last > top:
            self._reset(RESET + UNEXPLAINED_RESET)
            last = 0
        if last == 0 and self._meta("floor") is None and top > STEP_MOST:     # made new on a long record: its newest
            self._set(floor=top - STEP_MOST, last=top - STEP_MOST, gen=gen)
        n = self._forward(gen, STEP_MOST)
        if self.behind():
            fill(self)
        return n

    def _set(self, **kw) -> None:
        gen = kw.pop("gen")
        self.db.executemany("insert or replace into meta(key, value) values (?, ?)",
                            [*kw.items(), ("version", VERSION), ("generation", gen)])
        self.db.commit()

    def floor(self) -> int:
        """The seq the index holds every event after (0: from the record's start)."""
        return int(self._meta("floor", 0) or 0)

    def behind(self) -> bool:
        """Whether some of the record is not indexed yet: before its floor, or after its last."""
        ev = self.events
        return ev is not None and (self.floor() > 0 or int(self._meta("last", 0) or 0) < ev.last_seq())

    def covers(self) -> dict | None:
        """What a partial index says of an answer: the earliest time it holds while it fills back (else None)."""
        if self.floor() <= 0:
            return None
        t = self.db.execute("select min(time) from ev").fetchone()[0]
        return {"indexing": True, "indexed_since": t}

    def _forward(self, gen, most: int) -> int:
        """At most ``most`` events after ``last``, indexed in chunks of ``CHUNK``."""
        n = 0
        while n < most:
            last = int(self._meta("last", 0) or 0)
            if not self.events.query(n=None, after_seq=last, first=1):
                break
            got = self._index(gen, lambda last: self.events.query(n=None, after_seq=last, first=min(CHUNK, most - n)),
                              forward=True)
            if not got:
                break
            n += got
        return n

    def _back(self, gen, most: int) -> int:
        """The ``most`` events before the floor, indexed; the floor moved down to them (0 when none are left)."""
        floor = self.floor()
        if floor <= 0:
            return 0
        return self._index(gen, lambda _: self.events.query(n=most, before_seq=floor + 1), forward=False)

    def _index(self, gen, read, forward: bool) -> int:
        t0 = time.perf_counter()
        self.db.execute("begin immediate")
        try:
            self._fresh()
            last = int(self._meta("last", 0) or 0)      # another process may have indexed these meanwhile
            evs = read(last)
            if forward:
                evs = [e for e in evs if e["seq"] > last]
            if evs:
                self.db.executemany("insert or replace into ev(seq, id, time, type, item, source, data) values (?,?,?,?,?,?,?)",
                                    [(e["seq"], e["id"], e["time"], e["type"], e.get("item"), e.get("source"),
                                      json.dumps(e.get("data") or {}, separators=(",", ":"), default=str)) for e in evs])
                rows = []
                for e in evs:
                    for p, v in postings(e):
                        rows.append((self._pid(p), v, e["seq"]))
                self.db.executemany("insert into post(p, v, seq) values (?,?,?)", rows)
                self.db.executemany("insert into txt(rowid, t) values (?, ?)", [(e["seq"], text_of(e)) for e in evs])
            meta = [("last", evs[-1]["seq"])] if forward and evs else \
                [] if forward else [("floor", max(0, evs[0]["seq"] - 1) if len(evs) else 0)]
            self.db.executemany("insert or replace into meta(key, value) values (?, ?)",
                                [*meta, ("version", VERSION), ("generation", gen)])
            self.db.execute("commit")
        except BaseException:
            self.db.execute("rollback")
            self._paths = {}                              # ids it cached in the rolled-back transaction are gone
            raise
        self.upkeep["events"] += len(evs)
        self.upkeep["seconds"] += time.perf_counter() - t0
        return len(evs)

    # ---- reading it

    def lookup(self, path: str, value) -> set[int]:
        p = self._pid(path, make=False)
        if p is None:
            return set()
        return {r[0] for r in self.db.execute("select seq from post where p = ? and v = ?", (p, canon(value)))}

    def prefixed(self, path: str, prefix: str) -> set[int]:
        p = self._pid(path, make=False)
        if p is None:
            return set()
        out: set[int] = set()
        for tag in ("s", "t"):
            lo = tag + prefix
            out |= {r[0] for r in self.db.execute("select seq from post where p = ? and v >= ? and v < ?",
                                                  (p, lo, lo + "\U0010ffff"))}
        return out

    def containing(self, text: str) -> set[int] | None:
        """The events some text of which contains ``text`` (lower-cased), from the trigram index: exact for text of
        three characters or more; None for shorter (the index cannot say)."""
        t = text.lower()
        if len(t) < 3 or SEP in t:
            return None
        return {r[0] for r in self.db.execute("select rowid from txt where txt match ?", ('"' + t.replace('"', '""') + '"',))}

    def present(self, path: str) -> set[int]:
        p = self._pid(path, make=False)
        if p is None:
            return set()
        return {r[0] for r in self.db.execute("select seq from post where p = ? and v != 'z'", (p,))}

    def all(self) -> set[int]:
        return {r[0] for r in self.db.execute("select seq from ev")}

    def unexplained(self) -> set[int]:
        """The events the unexplained events' tally (numbers/unexplained.py) found no materialization takes."""
        return {r[0] for r in self.db.execute("select seq from unexplained")}

    def unexplained_by_source(self, since: float, until: float) -> dict:
        """The unexplained events of [since, until] by their source (None: none said), as the tally found them: the
        window's events by their time index, each held against the tally by its seq; never the whole record."""
        with _LOCK:
            return {r[0]: r[1] for r in self.db.execute(
                "select source, count(*) from ev where time >= ? and time <= ? "
                "and exists (select 1 from unexplained u where u.seq = ev.seq) group by source", (since, until))}

    def unexplained_indexed(self) -> int | None:
        """How far the tally has indexed the record (its cursor), or None when it never has."""
        r = self.db.execute("select value from unexplained_state where key = 'seq'").fetchone()
        return int(r[0]) if r else None

    def window(self, since: float | None, until: float | None) -> set[int] | None:
        if since is None and until is None:
            return None
        return {r[0] for r in self.db.execute("select seq from ev where time >= ? and time <= ?",
                                              (since if since is not None else -1e300, until if until is not None else 1e300))}

    def newest(self, n: int, since: float | None = None, until: float | None = None) -> list[int]:
        return [r[0] for r in self.db.execute("select seq from ev where time >= ? and time <= ? order by seq desc limit ?",
                                              (since if since is not None else -1e300,
                                               until if until is not None else 1e300, n))]

    def events_of(self, seqs: list[int]) -> list[dict]:
        out: dict[int, dict] = {}
        for i in range(0, len(seqs), 500):
            part = seqs[i:i + 500]
            for r in self.db.execute(f"select seq, id, time, type, item, source, data from ev where seq in "
                                     f"({','.join('?' * len(part))})", part):
                out[r[0]] = {"seq": r[0], "id": r[1], "time": r[2], "type": r[3], "item": r[4], "source": r[5],
                             "data": json.loads(r[6] or "{}")}
        return [out[s] for s in seqs if s in out]

    def count(self) -> int:
        return self.db.execute("select count(*) from ev").fetchone()[0]

    def close(self) -> None:
        self.db.close()


_OPEN: dict[str, Index] = {}


def index_for(events) -> Index:
    """The record's query index, kept open, caught up."""
    d = state_dir(events)
    k = str(d) if d is not None else f"mem:{id(events)}"
    with _LOCK:
        for gone in [g for g, x in _OPEN.items() if x.events is None]:     # its record gone: its index closed
            _OPEN.pop(gone).close()
        ix = _OPEN.get(k)
        if ix is None or ix.events is not events:
            if ix is not None:
                ix.close()
            ix = _OPEN[k] = Index(events)
        ix.catch_up()
        return ix


_FILLING: set[int] = set()


def fill(ix: Index) -> None:
    """Index the rest of the record in the background, a chunk (``CHUNK``) at a time under the lock, letting it go
    between: forward to the record's end first, then back from the floor to the record's start. One thread an index;
    it ends when nothing is left, the index is closed, or its record is gone."""
    if id(ix) in _FILLING:
        return
    _FILLING.add(id(ix))

    def run():
        try:
            while True:
                with _LOCK:
                    if ix.events is None:
                        return
                    gen = getattr(ix.events, "generation", lambda: 0)()
                    if ix not in _OPEN.values() or not (ix._forward(gen, CHUNK) or ix._back(gen, CHUNK)):
                        return
        except Exception as e:                       # (a closed index, a record rewritten: the next answer starts again)
            log.debug("ergostat: the events index's fill stopped: %s", e)
        finally:
            _FILLING.discard(id(ix))
    threading.Thread(target=run, name="eventquery-fill", daemon=True).start()


# ---- planning

def _unexplained(_current):          # (never called: _env gives each event its own, by its posting)
    return False


QUERY_FUNCTIONS = {"unexplained": _unexplained}


_VAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")


def bind(text: str, given: dict | None) -> tuple[str, dict]:
    """A query's ``$NAME``s (the page's words, like ``$agent``, and a dashboard's variables, outside a string: the page
    sends each it names, as a variable is sent) as names of its parse, and what each stands
    for: the one value chosen (a text), null for none, a list for several. Never written into the text: each is a
    constant of the parse (handlers.compile_value ``bound``), so no value can change what the query means. A
    ``$NAME`` none was given for is a QueryError saying so; one inside a string is the string's own."""
    out, consts, i, quote = [], {}, 0, None
    given = given or {}
    while i < len(text):
        ch = text[i]
        if quote is not None:
            if ch == "\\":
                out.append(text[i:i + 2])
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "$" and (m := _VAR.match(text, i)):
            name = m.group(1)
            if name not in given:
                raise QueryError(f"query: ${name} has no value here: the page has no word {name} and the dashboard no "
                                 f"variable {name} (the page's words: system, materialization, item, agent, goal, session; "
                                 "or a variable)")
            vs = [str(v) for v in given[name]]
            consts[f"__var_{name}"] = vs[0] if len(vs) == 1 else None if not vs else vs
            out.append(f"__var_{name}")
            i = m.end()
            continue
        out.append(ch)
        i += 1
    return "".join(out), consts


def compile_query(text: str, given: dict | None = None):
    """A query's expression (handlers.Value); QueryError when it is not one. ``unexplained()``: the events no
    materialization takes (the unexplained events' tally's postings). ``given``: a dashboard's variables (name → the values
    chosen), each ``$NAME`` of the text a value of its parse (``bind``)."""
    from .spec.handlers import BadExpr, compile_value
    if not isinstance(text, str) or not text.strip():
        raise QueryError("query: an expression of the event (type == 'x', data.a.b == 'y', ...)")
    text, consts = bind(oldwords.events(text), given)
    try:
        return compile_value(text, QUERY_FUNCTIONS, ("data", "time", "type", "key", "source"), consts)
    except BadExpr as e:
        raise QueryError(f"query: {e}".replace("__var_", "$")) from None


def path_of(n) -> str | None:
    """The indexed path an expression names (``type``, ``key``, ``source``, ``data.a.b``), or None."""
    parts = []
    while isinstance(n, (ast.Attribute, ast.Subscript)):
        if isinstance(n, ast.Attribute):
            parts.append(n.attr)
        else:
            if not (isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str)):
                return None
            parts.append(n.slice.value)
        n = n.value
    if not isinstance(n, ast.Name):
        return None
    if n.id in ("type", "key", "source") and not parts:
        return n.id
    if n.id == "data" and 1 <= len(parts) <= DEPTH:
        return "data." + ".".join(reversed(parts))
    return None


def _const(n):
    if isinstance(n, ast.Constant):
        return True, n.value
    if isinstance(n, ast.Name) and n.id in ("true", "false", "null", "True", "False", "None"):
        return True, {"true": True, "True": True, "false": False, "False": False}.get(n.id)
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub) and isinstance(n.operand, ast.Constant) \
            and isinstance(n.operand.value, (int, float)):
        return True, -n.operand.value
    return False, None


class Plan:
    def __init__(self, ix: Index):
        self.ix = ix
        self._all: set[int] | None = None
        self.used: list[str] = []          # how each part was read (said in the answer)

    def all(self) -> set[int]:
        if self._all is None:
            self._all = self.ix.all()
        return self._all

    def of(self, n) -> tuple[set[int] | None, bool]:
        """The candidates the index gives for expression ``n`` (None: it cannot say), and whether they are exactly
        the events it holds for."""
        if isinstance(n, ast.BoolOp):
            parts = [self.of(v) for v in n.values]
            if isinstance(n.op, ast.And):
                sets = [s for s, _ in parts if s is not None]
                if not sets:
                    return None, False
                out = set.intersection(*sorted(sets, key=len))
                return out, all(s is not None and ex for s, ex in parts)
            if any(s is None for s, _ in parts):
                return None, False
            return set().union(*(s for s, _ in parts)), all(ex for _, ex in parts)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            s, ex = self.of(n.operand)
            if s is None or not ex:
                return None, False
            return self.all() - s, True
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and isinstance(n.ops[0], (ast.Eq, ast.NotEq)):
            a, b = n.left, n.comparators[0]
            for x, y in ((a, b), (b, a)):
                p = path_of(x)
                ok, c = _const(y)
                if p is not None and ok and (c is None or isinstance(c, (str, int, float, bool))):
                    if c is None:                      # == null: the path missing, or null
                        s = self.all() - self.ix.present(p)
                    elif isinstance(c, str) and len(c) > TEXT_MOST:
                        s = self.ix.prefixed(p, c[:TEXT_MOST])
                        self.used.append(f"{p} (prefix)")
                        return (s if isinstance(n.ops[0], ast.Eq) else None), False
                    else:
                        s = self.ix.lookup(p, c)
                    self.used.append(p)
                    return (s, True) if isinstance(n.ops[0], ast.Eq) else (self.all() - s, True)
            return None, False
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Attribute) and f.attr == "startswith" and len(n.args) == 1:
                p = path_of(f.value)
                ok, c = _const(n.args[0])
                if p is not None and ok and isinstance(c, str):
                    self.used.append(p)
                    return self.ix.prefixed(p, c[:TEXT_MOST]), len(c) <= TEXT_MOST
            if isinstance(f, ast.Name) and f.id == "has" and n.args:
                ok, c = _const(n.args[-1])
                if ok and isinstance(c, str):
                    got = self.ix.containing(c)
                    if got is not None:
                        self.used.append("text")
                        return got, len(n.args) == 1           # has(VALUE, 'x'): the event's text has it; VALUE's, evaluated
            if isinstance(f, ast.Name) and f.id == "unexplained" and not n.args:
                self.used.append("unexplained")
                return self.ix.unexplained(), True
            if isinstance(f, ast.Name) and f.id == "glob" and len(n.args) == 2:
                p = path_of(n.args[0])
                ok, c = _const(n.args[1])
                if p is not None and ok and isinstance(c, str):
                    cut = min([c.index(x) for x in "*?[" if x in c] or [len(c)])
                    self.used.append(p)
                    exact = cut == len(c) - 1 and c.endswith("*") and cut <= TEXT_MOST
                    return self.ix.prefixed(p, c[:min(cut, TEXT_MOST)]), exact
            return None, False
        p = path_of(n)                               # a path alone: it is there (and the expression says the rest)
        if p is not None:
            self.used.append(p)
            return self.ix.present(p), False
        ok, c = _const(n)
        if ok and isinstance(c, bool):
            return (self.all() if c else set()), True
        return None, False


# ---- answering

def _env(e: dict, unexplained: set[int] | None = None) -> dict:
    out = {"data": e.get("data") or {}, "time": e.get("time"), "type": e.get("type"), "key": e.get("item"),
           "source": e.get("source")}
    if unexplained is not None:
        out["functions"] = {"unexplained": (lambda _c, _u=e.get("seq") in unexplained: _u)}
    return out


def _uses_unexplained(q) -> bool:
    return q.tree is not None and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                                      and n.func.id == "unexplained" for n in ast.walk(q.tree))


def matches(ix: Index, q, since=None, until=None, sample: int | None = None) -> dict:
    """The seqs of the events query ``q`` holds for (newest first), and how they were found."""
    from .spec.handlers import evaluate
    plan = Plan(ix)
    cands, exact = plan.of(q.tree) if q.tree is not None else ((plan.all() if q.literal else set()), True)
    win = ix.window(since, until)
    out = {"indexed": cands is not None, "exact": bool(exact and cands is not None), "paths": sorted(set(plan.used))}
    if cands is None:                                # a scan: the newest events, each evaluated
        seqs = ix.newest(SCAN_MOST, since, until)
        out.update(scanned=True, read=len(seqs), capped=len(seqs) >= SCAN_MOST)
    else:
        if win is not None:
            cands = cands & win
        seqs = sorted(cands, reverse=True)
        out.update(scanned=False, candidates=len(seqs))
        if exact:
            out.update(seqs=seqs, total=len(seqs), read=0)
            return out
        if len(seqs) > EVALUATE_MOST:
            out["capped"] = True
            seqs = seqs[:EVALUATE_MOST]
    if sample and len(seqs) > sample:
        rng = random.Random(0)
        picked = sorted(rng.sample(seqs, sample), reverse=True)
        out.update(sampled=True, sample_of=len(seqs))
        ratio = len(seqs) / sample
        seqs = picked
    else:
        ratio = None
    got = []
    ux = ix.unexplained() if _uses_unexplained(q) else None
    for i in range(0, len(seqs), 2000):
        for e in ix.events_of(seqs[i:i + 2000]):
            if evaluate(q, _env(e, ux)):
                got.append(e["seq"])
    out.update(seqs=got, total=round(len(got) * ratio) if ratio else len(got), read=len(seqs))
    if ratio:
        out["estimated"] = True
    return out


def run(events, ask: dict) -> dict:
    """``POST /api/events/query``: ``{query, since?, until?, limit?, sample?, compare?}``."""
    with _LOCK:                    # the index's one connection is not read by two threads at once, nor closed under one
        return _run(events, ask)


def _run(events, ask: dict) -> dict:
    if not isinstance(ask, dict):
        raise QueryError("a query is {query, since?, until?, limit?, sample?, compare?}")
    q = compile_query(ask.get("query"))
    since, until = ask.get("since"), ask.get("until")
    lim = ask.get("limit")
    limit = max(0, min(int(lim) if isinstance(lim, (int, float)) and not isinstance(lim, bool) else 50, LIMIT_MOST))
    sample = ask.get("sample")
    sample = int(sample) if isinstance(sample, (int, float)) and not isinstance(sample, bool) and sample > 0 else None
    t0 = time.perf_counter()
    ix = index_for(events)
    m = matches(ix, q, since, until, sample)
    seqs = m.pop("seqs")
    shown = ix.events_of(seqs[:limit])
    out = {"query": q.text, "total": m.pop("total"), "events": shown, "shown": len(shown), **m,
           "record": ix.count(), **(ix.covers() or {})}
    if ask.get("compare") not in (None, ""):
        c = compile_query(ask["compare"])
        old = matches(ix, c, since, until, sample)
        a, b = set(seqs), set(old["seqs"])
        out["compare"] = {"query": c.text, "total": old["total"], "added": len(a - b), "dropped": len(b - a),
                          **({"estimated": True} if old.get("estimated") or m.get("estimated") else {})}
    if since is not None or until is not None:      # a window that leaves events out says so
        whole = matches(ix, q)["total"]
        if whole > out["total"]:
            from .spec.workbench import window_note
            note = window_note(_Whole(events), q.text, since, until, out["total"])
            if note:
                out["window"] = note
    out["took_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return out


class _Whole:
    """A project-like holder of the record, for ``window_note``."""

    def __init__(self, events):
        self.events = events


def events_matching(events, text: str, since=None, until=None, most: int = 200_000) -> tuple[list[dict], dict]:
    """Every event a query holds for, oldest first (at most ``most``, the newest), and how they were found: what the
    workbench's answers read."""
    q = compile_query(text)
    with _LOCK:
        return _matching(events, q, since, until, most)


def _matching(events, q, since, until, most: int) -> tuple[list[dict], dict]:
    ix = index_for(events)
    m = matches(ix, q, since, until)
    seqs = m.pop("seqs")
    if len(seqs) > most:
        m["capped"] = True
        seqs = seqs[:most]
    return ix.events_of(sorted(seqs)), m


# ---- the unexplained events' postings (written by the tally, numbers/unexplained.py)

def _opened(events) -> Index:
    """The record's query index, kept open, not caught up (the tally writes its postings by seq alone)."""
    d = state_dir(events)
    k = str(d) if d is not None else f"mem:{id(events)}"
    ix = _OPEN.get(k)
    if ix is None or ix.events is not events:
        if ix is not None:
            ix.close()
        ix = _OPEN[k] = Index(events)
    return ix


def mark_unexplained(events, seqs: list[int], upto: int, again: bool = False) -> None:
    """The tally's postings: ``seqs`` unexplained, the record read up to ``upto``; ``again``: it counts from the
    record's start (every posting before taken out). A cost per new event only."""
    with _LOCK:
        ix = _opened(events)
        ix.db.execute("begin immediate")
        try:
            if again:
                ix.db.execute("delete from unexplained")
            ix.db.executemany("insert or ignore into unexplained(seq) values (?)", [(int(s),) for s in seqs])
            ix.db.execute("insert or replace into unexplained_state(key, value) values ('seq', ?)", (int(upto),))
            ix.db.execute("commit")
        except BaseException:
            ix.db.execute("rollback")
            raise


def _recheck(spec, e: dict) -> str | None:
    """The tally's rule, held now: None while the event is still unexplained; ``taken`` when a materialization takes it
    now (or it is ergostat's own), ``ignored`` when the owner's ignore-events ignores its group."""
    from .numbers import unexplained as ux
    if ux.own(e) or ux.why(spec, e) is None:
        return "taken"
    return "ignored" if ux.ignored(spec, ux.group_of(e)[1]) else None


# ---- the Events dashboard's query (SPEC §5a, *The Events dashboard's query*)

_WORD = re.compile(r"^[^\s'\"()\[\]=!<>+*,]+$")
_KEYWORDS = {"and", "or", "not", "in", "is", "if", "else"}


_TERM = re.compile(r'"([^"]*)"|(\S+)')


def as_query(text: str) -> str:
    """The Events dashboard's box: plain words with no operators a full-text search for them as one phrase (``RDS DB
    Instance Event`` → ``has('RDS DB Instance Event')``: the words together, in order); phrases in double quotes beside
    them each a phrase of its own, all of them in the event (``aws "disk full"`` → ``has('aws') and has('disk full')``);
    anything else the expression it is."""
    terms = [(m.group(1), m.group(2)) for m in _TERM.finditer(text or "")]
    if terms and all(w is None or (_WORD.match(w) and w.lower() not in _KEYWORDS and not w.startswith("$"))
                     for p, w in terms) and all(p is None or p.strip() for p, w in terms):
        phrases: list[str] = []
        run: list[str] = []                  # the plain words in a row: one phrase
        for p, w in terms:
            if w is not None:
                run.append(w)
                continue
            if run:
                phrases.append(" ".join(run))
                run = []
            phrases.append(" ".join(p.split()))
        if run:
            phrases.append(" ".join(run))
        return " and ".join(f"has({x!r})" for x in phrases)
    return (text or "").strip()


def scope_terms(scope: dict) -> list[str]:
    """The Events dashboard's scope words as terms of the query: ``item``, ``source``, ``machine`` (that source or its
    instances), ``match`` (an exact type glob, item or source: the old filter), ``scoped`` (a system's item globs and
    sources)."""
    out = []
    if scope.get("item"):
        out.append(f"key == {scope['item']!r}")
    if scope.get("source"):
        out.append(f"source == {scope['source']!r}")
    if scope.get("machine"):
        m = str(scope["machine"])
        out.append(f"(source == {m!r} or source.startswith({m + '/'!r}))")
    if scope.get("match"):
        m = str(scope["match"])
        out.append(f"(glob(type, {m!r}) or key == {m!r} or source == {m!r})")
    if scope.get("scoped") is not None:
        globs, sources = scope["scoped"]
        ors = [f"glob(key, {str(g)!r})" for g in globs] + \
              [f"source == {str(s)!r} or source.startswith({str(s) + '/'!r})" for s in sources]
        out.append("(" + " or ".join(ors) + ")" if ors else "false")
    return out


def by_source(events, sources: list[str], since: float, until: float, step: float | None = None,
              points: int = 0) -> dict:
    """How many events each source (a block's name: its events' ``source``, or ``NAME/...``) recorded in the window,
    from the index's (source, time) index: each source's window read alone, never the record. ``step`` and
    ``points``: counted too a point of a time grid ending at ``until``, each point the events in the step before it
    ({source: {"total": N, "points": [N, ...]}}, oldest first); a point that ends before the source's first event in
    the record is None (not recording yet, not none recorded: an individuals chart's limits never take it)."""
    out: dict = {}
    with _LOCK:
        ix = index_for(events)
        for s in sources:
            counts: list = [0] * points
            total = 0
            first = None
            for lo, hi in ((s, s), (s + "/", s + "/\U0010ffff")):
                if step and points:
                    t0 = ix.db.execute("select min(time) from ev where source >= ? and source <= ?", (lo, hi)).fetchone()[0]
                    first = t0 if first is None or (t0 is not None and t0 < first) else first
                    rows = ix.db.execute("select cast((? - time) / ? as integer) as b, count(*) from ev where source >= ? "
                                         "and source <= ? and time > ? and time <= ? group by b",
                                         (until, step, lo, hi, since, until)).fetchall()
                    for b, c in rows:
                        if 0 <= b < points:
                            counts[points - 1 - b] += c
                        total += c
                else:
                    total += ix.db.execute("select count(*) from ev where source >= ? and source <= ? and time > ? "
                                           "and time <= ?", (lo, hi, since, until)).fetchone()[0]
            if step and points:
                # point i ends at until - (points - 1 - i) * step: one ending before the first event knew nothing yet
                counts = [None if first is None or until - (points - 1 - i) * step < first else c
                          for i, c in enumerate(counts)]
            out[s] = {"total": total, **({"points": counts} if step and points else {})}
    return out


def listed(events, text: str, *, spec=None, n: int = 80, since=None, until=None, scope: dict | None = None,
           skip: tuple[str, ...] = (), given: dict | None = None, offset: int = 0) -> dict:
    """``GET /api/events?query=``: the newest ``n`` events the query holds for (oldest first, as the record lists
    them), past its newest ``offset`` (a page further back: the log's ``page``), within the scope, the types in
    ``skip`` (globs) left out; read through the index, never a scan of the
    record (a query no part of which is indexed: the newest ``SCAN_MOST`` evaluated). With ``unexplained()``, each
    candidate shown is held again against the model's materializations (``spec``): one a materialization now takes drops out
    (its posting taken out), at most ``RECHECK_MOST`` held an answer."""
    import fnmatch
    asked = as_query(text)
    q = compile_query(" and ".join([f"({asked})", *scope_terms(scope or {})]), given)   # (given: the dashboard's variables)
    with _LOCK:
        t0 = time.perf_counter()
        ix = index_for(events)
        m = matches(ix, q, since, until)
        seqs = m.pop("seqs")
        ux = ix.unexplained() if _uses_unexplained(q) and spec is not None else None
        kept: list[dict] = []
        read = rechecked = dropped = 0
        offset = max(0, int(offset))
        passed = 0                                   # (the newest ``offset`` that hold: a later page's, not shown)
        taken: list[int] = []
        for i in range(0, len(seqs), 200):
            if len(kept) >= n or read >= WALK_MOST:
                break
            for e in ix.events_of(seqs[i:i + 200]):
                read += 1
                if skip and any(fnmatch.fnmatchcase(str(e["type"]), g) for g in skip):
                    continue
                if ux is not None and e["seq"] in ux and rechecked < RECHECK_MOST:
                    rechecked += 1
                    said = _recheck(spec, e)
                    if said is not None:
                        dropped += 1
                        if said == "taken":            # a materialization takes it now: no longer a candidate
                            taken.append(e["seq"])
                        continue
                if passed < offset:
                    passed += 1
                    continue
                kept.append(e)
                if len(kept) >= n:
                    break
        if taken:
            ix.db.executemany("delete from unexplained where seq = ?", [(s,) for s in taken])
            ix.db.commit()
        out = {"query": asked, "total": max(0, m.pop("total") - dropped), **m, "walked": read, "record": ix.count(), **(ix.covers() or {}),
               "offset": offset}
        if ux is not None:
            out.update(rechecked=rechecked, dropped=dropped)
        if _uses_unexplained(q) and ix.unexplained_indexed() is None:
            out["unexplained"] = UNEXPLAINED_UNINDEXED
        out["took_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    held = events.get_many([e["id"] for e in kept]) if hasattr(events, "get_many") else \
        {e["id"]: events.get(e["id"]) for e in kept} if hasattr(events, "get") else {}
    shown = [held.get(e["id"]) or e for e in kept]   # as the record holds it (read together: each segment once)
    out["events"] = sorted(shown, key=lambda e: e["seq"])
    out["shown"] = len(shown)
    return out
