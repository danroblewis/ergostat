"""What the owner does on the page, recorded so the page designer's sensors can say whether its pages help the owner
understand at a glance (docs/research/user-understanding-metrics.md, sections 5.1 to 5.3 and 7; the owner, 2026-12-01:
build its sensors, record and show only, nothing acts on them yet). Never time on a page: only the traces failing to
understand leaves (asking again, rephrasing, asking an agent).

On only when the owner's model turns it on (``uses: modelling: with: {record-use: true}``, invariant 12): the model
then has the built-in materializations ``ergostat.visit`` and ``ergostat.ask`` (spec/ir.py), and nothing here writes
without them. Turning it off stops it at once (the next request reads the model as it is).

**The events** (written by the web server when the page asks, in the project's own record, nothing personal beyond
what the page already knows: the address and the query's text):

- ``ergostat.page.viewed``: a page shown (its address changed): ``address``, ``from``, ``how`` (nav, link, back,
  typed), and the visit's numbers after it (``views``, ``pages``, ``lostness``).
- ``ergostat.query.ran``: the owner ran a query on the Query page, or a ``!!make`` line (source ``make``): ``source``,
  ``text``, ``signature``, ``rows`` or ``error``, and the rephrase chain it is in.
- ``ergostat.query.kept``: a query kept (a dashboard saved with it, or a goal made from it): ``signatures``.
- ``ergostat.query.chain-ended``: a rephrase chain (two queries or more, each within ``CHAIN`` seconds of the last and
  alike) ended, resolved or not, and how.

Each is about the visit (``ergostat.visit/ID``): a new one after ``VISIT`` seconds with no event from the page. The
visit's fields are what each event leaves on it (its counts summed, the rest the latest).

- ``ergostat.ask.new``, ``.repeated``, ``.findability``, ``.still-asked``: one question asked (a query the owner ran,
  or one an agent ran in a session the project follows), about the item ``ergostat.ask/SIGNATURE``, its type the
  state the ask leaves it in; ``ergostat.ask.answered``: a dashboard saved, or a goal made, with that query.

The signature (``signature``) is what makes "the same question" computable without AI (section 5.1).

Every write reads one item from the item index (the visit, or the question) and writes one event: its cost is per
event, never the record's (``visit_now`` reads the newest event of one type by its index)."""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
from datetime import datetime

from . import oldwords

VISIT_KIND = "ergostat.visit"
ASK_KIND = "ergostat.ask"
VIEWED = "ergostat.page.viewed"
RAN = "ergostat.query.ran"
KEPT = "ergostat.query.kept"
CHAIN_ENDED = "ergostat.query.chain-ended"
ASK_STATES = ["new", "repeated", "findability", "answered", "still-asked"]
VISIT_STATES = ["reading", "querying", "kept"]
VISIT = 1800.0            # seconds with no event from the page that end a visit
CHAIN = 300.0             # seconds within which a query alike to the last continues its rephrase chain
ALIKE = 0.5               # the words two queries share, of all their words, for one to rephrase the other
ADDRESSES = 200           # distinct addresses a visit keeps (its pages: counted while there is room)
DAYS = 14                 # the days a question keeps it was asked on (the latest)
TEXT = 2000               # characters of a query's text kept
HOWS = ("nav", "link", "back", "typed")
SOURCES = ("model", "sql", "promql", "events", "make")
STOP = frozenset("a an and are as at be by do for from how i in is it me my of on or show the this to what when where "
                 "which who why with".split())


def on(spec) -> bool:
    """Whether the model records the owner's use of the page (``record-use: true``: its materializations are there)."""
    items = getattr(spec, "items", None) or {}
    return VISIT_KIND in items and ASK_KIND in items


# ---- the signature: one question however it is written (section 5.1)

def _uncommented(text: str) -> str:
    return "\n".join(x for x in (text or "").splitlines() if not x.lstrip().startswith("#"))


def normal(source: str, text: str) -> str:
    """A query's normal form: the same question drawn differently, or over another window, is the same question.

    - model: its steps, the spaces made one, ``| as KIND`` left out;
    - sql: its literals ``?``, lowered, the spaces made one;
    - promql: its ranges (``[5m]``, ``$window``) left out, the spaces made none;
    - events: lowered, the spaces made one;
    - make (a ``# ... !!make`` comment): its words lowered, without ``!!make`` and the stop words, in order of first
      use, each once."""
    if source == "make":
        words = re.findall(r"[a-z0-9_.-]+", (text or "").lower().replace("!!make", " "))
        return " ".join(dict.fromkeys(w for w in words if w not in STOP and w.strip(".-")))
    t = _uncommented(text)
    if source == "model":
        steps = [re.sub(r"\s+", " ", s).strip() for s in t.split("|")]
        return " | ".join(s for s in steps if s and not re.fullmatch(r"as\s+\S+", s))
    if source == "sql":
        t = re.sub(r"'(?:[^']|'')*'", "?", t)
        t = re.sub(r"(?<![\w.:$])\d+(?:\.\d+)?(?![\w.])", "?", t)
        return re.sub(r"\s+", " ", t.lower()).strip().rstrip(";").strip()
    if source == "promql":
        t = re.sub(r"\[[^\]]*\]", "[]", t)
        t = re.sub(r"\boffset\s+\S+", "", t)
        return re.sub(r"\s+", "", t)
    return re.sub(r"\s+", " ", t.lower()).strip()


def signature(source: str, text: str) -> str:
    """The question's signature: 16 hex characters of the hash of its source and its normal form."""
    return hashlib.sha1(f"{source}\n{oldwords.hashed(normal(source, text))}".encode()).hexdigest()[:16]


def words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_.$:-]+", _uncommented(text).lower())) - {"|", "-"}


def alike(a: tuple[str, str], b: tuple[str, str]) -> bool:
    """Whether query ``b`` rephrases ``a`` (each ``(source, text)``): the same source, and half their words or more
    shared, of all of them. (In a chain, a ``!!make`` continues the one it follows, and the query after it continues it
    too: the owner asked the AI to say what they could not.)"""
    if a[0] != b[0]:
        return False
    x, y = words(a[1]), words(b[1])
    return bool(x | y) and len(x & y) / len(x | y) >= ALIKE


def lostness(views: int, pages: int, least: int = 1) -> float:
    """Smith's lostness of a path (1996): ``views`` pages seen (repeats counted), ``pages`` of them distinct, ``least``
    the fewest the answer needed (a page meant to answer at a glance: 1). 0 on the shortest path; above about 0.4 the
    one on it looked lost to observers."""
    if views <= 0 or pages <= 0:
        return 0.0
    return round(math.sqrt((pages / views - 1) ** 2 + (least / pages - 1) ** 2), 3)


def day_of(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%d")


# ---- the visit now: one item of the index, kept in memory between requests

_lock = threading.RLock()
_now: dict[str, tuple[str, float]] = {}      # the record's directory -> (the visit, its latest event's time)


def _newest(p, kind: str) -> dict | None:
    got = p.events.query(n=1, type=kind)
    return got[-1] if got else None


def _last(p) -> tuple[str, float] | None:
    """The latest visit and its latest event's time: from memory, else the newest viewed and ran events (each by its
    type's index), then kept in memory."""
    key = str(p.dir)
    got = _now.get(key)
    if got is None:
        last = max((e for e in (_newest(p, VIEWED), _newest(p, RAN)) if e), key=lambda e: e["time"], default=None)
        if last is not None and isinstance(last.get("item"), str):
            got = _now[key] = (last["item"], float(last["time"]))
    return got


def visit_now(p, t: float) -> tuple[str, bool]:
    """The visit an event at ``t`` is about, and whether it is new: the latest, while its latest event is no more than
    ``VISIT`` seconds before ``t``; else a new one."""
    got = _last(p)
    if got is not None and t - got[1] <= VISIT:
        return got[0], False
    import uuid
    return f"{VISIT_KIND}/{uuid.uuid4().hex[:12]}", True


def _item(p, spec, iid: str):
    from .spec import items as its
    return its.current(p.events, spec, [iid]).get(iid)


def _fields(it) -> dict:
    return dict(getattr(it, "fields", None) or {})


def _add(p, kind: str, item: str, data: dict, t: float, by: str, id: str | None = None) -> dict:
    return p.events.add(kind, item=item, source="ergostat", at=t, id=id, data={**data, "by": by})


def _open_chain(f: dict) -> dict | None:
    """The visit's rephrase chain under way (its ``chain`` fields), or None."""
    c = f.get("chain")
    return c if isinstance(c, dict) and c.get("n") else None


def _end_chain(p, vid: str, chain: dict, how: str, t: float, by: str) -> dict | None:
    """The chain ended (``how``: kept, another question, the visit ended): a chain of two queries or more is recorded,
    resolved unless its last query failed or a ``!!make`` was asked in it (the owner gave up writing it)."""
    if int(chain.get("n") or 0) < 2:
        return None
    unresolved = how != "kept" and bool(chain.get("failed") or chain.get("made"))
    why = ("its last query was kept" if how == "kept" else "its last query failed" if chain.get("failed")
           else "a !!make was asked in it" if chain.get("made") else "its last query answered")
    return _add(p, CHAIN_ENDED, vid, {"chains": 1, "chains_unresolved": 1 if unresolved else 0, "length": int(chain["n"]),
                                      "resolved": not unresolved, "how": how, "why": why, "chain": None}, t, by)


def _begin(p, spec, t: float, by: str) -> tuple[str, dict]:
    """The visit an event at ``t`` is about, and its fields now; a new one ends the chain the last left open."""
    old = _last(p)
    vid, new = visit_now(p, t)
    if new:
        if old is not None:
            prev = _item(p, spec, old[0])
            c = _open_chain(_fields(prev))
            if c:
                _end_chain(p, old[0], c, "the visit ended", old[1], by)
        return vid, {}
    return vid, _fields(_item(p, spec, vid))


def _seen(p, vid: str, t: float) -> None:
    with _lock:
        _now[str(p.dir)] = (vid, t)


# ---- what the page records

def viewed(p, spec, ask: dict, by: str = "owner", t: float | None = None) -> dict:
    """A page shown: ``{address, from?, how?}``. Returns ``{recorded, visit}``."""
    t = time.time() if t is None else t
    address = str(ask.get("address") or "")[:300]
    if not address.startswith("/"):
        return {"recorded": False, "error": "address: the page's path, from /"}
    how = ask.get("how") if ask.get("how") in HOWS else "link"
    with _lock:
        vid, f = _begin(p, spec, t, by)
        seen = [a for a in (f.get("addresses") or []) if isinstance(a, str)]
        views = int(f.get("views") or 0) + 1
        fresh = address not in seen
        pages = len(seen) + (1 if fresh and len(seen) < ADDRESSES else 0)
        trail = [a for a in (f.get("trail") or []) if isinstance(a, str)][-2:]
        back = 1 if len(trail) == 2 and trail[0] == address and trail[1] != address else 0   # A, B, then A again
        frm = str(ask.get("from") or (trail[-1] if trail else "") or "")[:300] or None
        data = {"address": address, "from": frm, "how": how, "views": 1, "pages": pages,
                "addresses": [address] if fresh and len(seen) < ADDRESSES else [],
                "back_and_forth": back, "lostness": lostness(views, pages), "trail": [*trail, address][-2:],
                "first_at": f.get("first_at") or t}
        for k in ("dashboard", "system"):
            if isinstance(ask.get(k), str) and ask[k]:
                data[k] = ask[k][:120]
        ev = _add(p, VIEWED, vid, data, t, by)
        _seen(p, vid, t)
    return {"recorded": True, "visit": vid, "id": ev["id"]}


def ran(p, spec, ask: dict, by: str = "owner", t: float | None = None) -> dict:
    """The owner ran a query: ``{source, text, rows?, error?, shape?, address?}`` (``source`` ``make``: a ``!!make``
    line, drafted). It continues the visit's rephrase chain when alike to the last within ``CHAIN`` seconds; else ends
    it and starts one. Answered (no error), it is asked of its question too (``asked``)."""
    t = time.time() if t is None else t
    source = ask.get("source")
    text = str(ask.get("text") or "")
    if source not in SOURCES or not text.strip():
        return {"recorded": False, "error": f"source: one of {', '.join(SOURCES)}, and text: the query"}
    text = text[:TEXT]
    error = str(ask["error"])[:300] if ask.get("error") else None
    sig = signature(source, text)
    address = str(ask.get("address") or "")[:300] or None
    with _lock:
        vid, f = _begin(p, spec, t, by)
        c = _open_chain(f)
        if c and t - float(c.get("at") or 0) <= CHAIN and ("make" in (source, c.get("source"))
                                                            or alike((str(c.get("source")), str(c.get("text") or "")), (source, text))):
            chain = {**c, "n": int(c["n"]) + 1}
        else:
            if c:
                _end_chain(p, vid, c, "another question", t, by)
            chain = {"n": 1, "made": False}
        chain.update({"source": source, "text": text[:400], "signature": sig, "at": t, "failed": bool(error),
                      "made": bool(chain.get("made")) or source == "make"})
        data = {"source": source, "text": text, "signature": sig, "address": address, "queries": 1,
                "errors": 1 if error else 0, "chain": chain, "chain_length": chain["n"]}
        if error:
            data["error"] = error
        elif isinstance(ask.get("rows"), int):
            data["rows"] = ask["rows"]
        if isinstance(ask.get("shape"), str):
            data["shape"] = ask["shape"][:40]
        ev = _add(p, RAN, vid, data, t, by)
        _seen(p, vid, t)
    if not error:
        asked(p, spec, source, text, address or "", t, by=by, via="owner")
    return {"recorded": True, "visit": vid, "id": ev["id"], "signature": sig, "chain": chain["n"]}


def kept(p, spec, queries: list[tuple[str, str]], where: str, by: str = "owner", t: float | None = None) -> dict:
    """Queries kept where they are seen from now on (``where``: ``dashboard NAME`` saved, ``goal NAME`` made): each
    question with that signature answered there, and the visit's rephrase chain ended resolved when its last query is
    one of them."""
    t = time.time() if t is None else t
    sigs = sorted({signature(s, x) for s, x in queries if s in SOURCES and x.strip()})
    if not sigs:
        return {"recorded": False}
    answered = []
    for sig in sigs:
        iid = f"{ASK_KIND}/{sig}"
        if _item(p, spec, iid) is not None:
            _add(p, f"{ASK_KIND}.answered", iid, {"answered_by": where[:200], "answered_at": t}, t, by)
            answered.append(iid)
    with _lock:
        got = _last(p)
        if got is not None and t - got[1] <= VISIT:
            vid = got[0]
            f = _fields(_item(p, spec, vid))
            c = _open_chain(f)
            if c and c.get("signature") in sigs:
                _end_chain(p, vid, c, "kept", t, by)
            _add(p, KEPT, vid, {"signatures": sigs, "where": where[:200]}, t, by)
            _seen(p, vid, t)
    return {"recorded": True, "answered": answered}


def panel_queries(panels) -> list[tuple[str, str]]:
    """The ``(source, text)`` of each query a dashboard's panels ask (a ``query:`` entry, or a list of them)."""
    out = []
    for x in panels if isinstance(panels, list) else []:
        x = x if isinstance(x, dict) else getattr(x, "params", None) or {}   # (a compiled panel: its params)
        q = x.get("query")
        for e in q if isinstance(q, list) else [q]:
            if not isinstance(e, dict):
                continue
            for s in ("model", "sql", "promql", "events"):
                if isinstance(e.get(s), str) and e[s].strip():
                    out.append((s, e[s]))
            if e.get("source") in ("model", "sql", "promql", "events") and isinstance(e.get("text"), str):
                out.append((e["source"], e["text"]))
        out += panel_queries(x.get("panels") if isinstance(x, dict) else None)
    return out


def _on_page(spec, sig: str) -> str | None:
    """The dashboard of the model's that has a panel asking this question, if one has (read once a model)."""
    cache = getattr(spec, "_asked_on_pages", None)
    if cache is None:
        cache = {}
        for name, d in sorted((getattr(spec, "dashboards", None) or {}).items()):
            for s, x in panel_queries(getattr(d, "panels", None) or []):
                cache.setdefault(signature(s, x), name)
        try:
            spec._asked_on_pages = cache
        except AttributeError:
            pass
    return cache.get(sig)


def asked(p, spec, source: str, text: str, where: str, t: float, by: str = "owner", via: str = "owner",
          id: str | None = None, session: str | None = None) -> dict | None:
    """One ask of a question: its item moved to the state the ask leaves it in (section 5.2): ``still-asked`` when it
    was answered before this ask, ``findability`` when asked on two days or more while a dashboard of the model asks it
    too (the answer is on a page the owner did not find), ``repeated`` when asked on two days or more and no page asks
    it, else ``new``. ``id``: the event's own (an agent's ask, read again from its transcript, is not recorded again)."""
    sig = signature(source, text)
    iid = f"{ASK_KIND}/{sig}"
    f = _fields(_item(p, spec, iid))
    day = day_of(t)
    days = sorted({*[d for d in (f.get("days") or []) if isinstance(d, str)], day})[-DAYS:]
    page = _on_page(spec, sig)
    answered_at = f.get("answered_at")
    if isinstance(answered_at, (int, float)) and t > answered_at:
        state = "still-asked"
    elif len(days) >= 2:
        state = "findability" if page else "repeated"
    else:
        state = "new"
    data = {"asked": 1, "by_agent": 1 if via == "agent" else 0, "asked_after": 1 if state == "still-asked" else 0,
            "days": [day], "on_days": len(days), "text": text[:TEXT], "source": source, "via": via,
            "from": where[:300] or None, "on_page": page, "asked_at": t}
    if via == "agent":
        data["agent_at"] = t
        if session:
            data["session"] = session[:200]
    return _add(p, f"{ASK_KIND}.{state}", iid, data, t, by, id=id)


# ---- questions put to an agent (S3): the queries an agent ran in a session the project follows

READS = ("event", "events", "item", "items", "why", "held-up", "status", "residual", "fit", "loop", "explain",
         "findings", "query")
COMMAND = re.compile(r"(?:^|[\s;&|(])(?:\S*/)?ergostat\s+(" + "|".join(re.escape(r) for r in READS) + r")\b([^\n;&|]*)")
API = re.compile(r"/api/query\?[^\s'\"]*")


def agent_queries(call: dict) -> list[tuple[str, str]]:
    """The questions about the project's data one tool call of an agent asked, as ``(source, text)``: an ergostat MCP
    tool's ``query`` (``sql``, ``promql``) input, an ``ergostat`` command that reads the record or the model (READS), or
    the page's /api/query asked by curl. Never a query about anything else (a web search's ``query`` is not ergostat's)."""
    if not isinstance(call, dict):
        return []
    name, inp = str(call.get("name") or ""), call.get("input")
    if not isinstance(inp, dict):
        return []
    out = []
    if "ergostat" in name.lower():
        for k, src in (("query", "events"), ("sql", "sql"), ("promql", "promql"), ("model", "model")):
            if isinstance(inp.get(k), str) and inp[k].strip():
                out.append((src, inp[k].strip()))
    cmd = inp.get("command")
    if isinstance(cmd, str):
        out += [("events", f"ergostat {m[0]}{m[1]}".strip()) for m in COMMAND.findall(cmd)]
        out += [("events", m) for m in API.findall(cmd)]
    return out


def from_transcript(p, spec, evs: list[dict]) -> int:
    """Each ergostat query an agent ran in the transcript lines ``evs`` (``claude.tool-use``, as transcripts.py records
    them) asked of its question, ``via: agent``, at the line's time; its event's id made from the line's, so a line read
    again records nothing new. How many were asked."""
    if not on(spec):
        return 0
    n = 0
    for e in evs:
        if e.get("type") != "claude.tool-use":
            continue
        for i, call in enumerate((e.get("data") or {}).get("tool_calls") or []):
            for j, (src, text) in enumerate(agent_queries(call)):
                eid = hashlib.sha1(f"{e['id']}\nask {i} {j}".encode()).hexdigest()[:32]
                if p.events.get(eid) is not None:
                    continue
                asked(p, spec, src, text, str(e.get("item") or ""), float(e.get("at") or e.get("time") or time.time()),
                      by="agent", via="agent", id=eid, session=str(e.get("item") or ""))
                n += 1
    return n


# ---- the web server's requests

def post(live, path: str, body: bytes) -> tuple[int, dict]:
    """``POST /api/use/viewed`` (``viewed``) and ``/api/use/ran`` (``ran``), from the page. With recording off (the
    model has no ``record-use: true``): 200 and ``{recorded: false, off: true}``, nothing written."""
    from .webaccess import who
    try:
        ask = json.loads(body or b"null")
    except (ValueError, RecursionError):
        return 400, {"error": "the request is not JSON"}
    if not isinstance(ask, dict):
        return 400, {"error": "the request is a JSON object"}
    p = live.get()
    spec = getattr(p.model, "spec", None)
    if not on(spec):
        return 200, {"recorded": False, "off": True}
    if path == "use/viewed":
        got = viewed(p, spec, ask, by=who())
    elif path == "use/ran":
        got = ran(p, spec, ask, by=who())
    else:
        return 404, {"error": f"{path}: use/viewed or use/ran"}
    return (200 if got.get("recorded") else 400), got
