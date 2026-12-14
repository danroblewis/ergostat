"""Queries the owner looked at, named and kept (the owner, 2026-12-05: "maybe a simpler 'previously used queries'
system: a way to give names to a query ... if a model query is looked at longer than some time, an AI agent proposes a
name for it ... we treat named and saved queries as dashboards, put them on the navbar, limit to the best 4 or 5"), and
the owner's remarks ("a way for me to say things, not directly to any AI agent: some agents just receive those events").

**A query is an object**: an item of the built-in materialization ``ergostat.query``, its key the query's signature
(``understanding.signature``: the same question however it is written), folded from its events:

- ``ergostat.query.looked`` (the page, when a query's answer has been on screen ``DWELL`` seconds: ``looked: 1``, and
  again as the owner leaves it with the rest of the time: ``looked: 0``): its ``source``, ``text``, ``kind``, ``draw``,
  ``dwell`` (seconds, summed), ``looked`` (times, summed), ``last_looked``;
- ``ergostat.query.named`` (the owner's name), ``ergostat.query.pinned`` (``pinned`` true or false),
  ``ergostat.query.removed`` (off the nav bar, until saved again), ``ergostat.query.saved`` (named and pinned: a
  proposal accepted, or kept from the Query page), ``ergostat.query.dismissed`` (a proposal declined);
- ``query.named`` and ``query.proposed``: a block's (the companion design's narrow AI namer, its resident), never the
  owner's: a name proposed for a query looked at unnamed, and a query (or a layout of several) proposed to the owner,
  with why. They are not under ``ergostat.`` because a block says them (SPEC §9.3: no block says ergostat's own).

**The nav bar's queries** (``bar``): the pinned ones, then the best of the rest by use, ``BAR`` in all. Use is the
time looked at and the times looked, halved for every ``HALF_LIFE`` since last looked at: what the owner looks at
long and lately. A removed or dismissed one is never there, and a proposal only once accepted.

**A remark** (``ergostat.remark.said``, about ``ergostat.remark/ID``): what the owner says on the page to no one. No
agent is asked it and nothing is routed (``ergostat.message`` is routed to the work in flight it concerns, and
delivered: that is speaking to an agent). A block may be started by it (``on: {event: ergostat.remark.said}``), the
one kind of ``ergostat.`` event a block may be started by besides ``ergostat.query.looked``: the owner's own words and
looks, never ergostat's own workings (spec/triggers.py ``HEARD``)."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
import uuid

QUERY = "ergostat.query"
REMARK = "ergostat.remark"
LOOKED = f"{QUERY}.looked"
NAMED = f"{QUERY}.named"
PINNED = f"{QUERY}.pinned"
REMOVED = f"{QUERY}.removed"
SAVED = f"{QUERY}.saved"
DISMISSED = f"{QUERY}.dismissed"
AI_NAMED = NAMED_BY_AI = "query.named"   # a block's: a name proposed (the companion's namer)
PROPOSED = "query.proposed"       # a block's: a query (or a layout) proposed (the companion)
SAID = f"{REMARK}.said"
STATES = ["looked", "proposed", "saved", "dismissed", "removed"]
SOURCES = ("model", "sql", "promql", "events")
DWELL = 20.0              # seconds a query's answer is on screen before it counts as looked at (the page's)
BAR = 5                   # queries on the nav bar, at most
HALF_LIFE = 3 * 86400.0   # seconds after which a query's use counts half
TEXT = 4000               # characters of a query's text kept
NAME = 40                 # characters of a name, at most
REMARK_MOST = 2000
PANELS = 8                # queries in a proposed layout, at most


def query_kind():
    """``ergostat.query``: each query the owner looked at, named, kept or was proposed (built in)."""
    from .spec.ir import ItemKind
    on = {SAVED: "saved", PROPOSED: "proposed", DISMISSED: "dismissed", REMOVED: "removed"}
    k = ItemKind(QUERY, f"{QUERY}/*", list(STATES), on, ["name", "source", "text", "looked", "dwell", "pinned"], {}, None,
                 "each query the owner looked at on the page (its answer on screen 20 seconds or more): how often and "
                 "how long, its name (the owner's, or one the companion's namer proposed), whether it is pinned to the "
                 "nav bar or removed from it; and queries the companion proposed, accepted (saved) or dismissed "
                 "(built in)", fold={"looked": "sum", "dwell": "sum"})
    k.display = _display()
    return k


def remark_kind():
    """``ergostat.remark``: each thing the owner said on the page to no agent (built in)."""
    from .spec.ir import ItemKind
    return ItemKind(REMARK, f"{REMARK}/*", ["said"], {SAID: "said"}, ["text", "by", "where"], {}, None,
                    "each thing the owner said on the page to no agent in particular: a block may be started by it "
                    "(on: {event: ergostat.remark.said}), none is asked it (built in)", sealed=True)


def _display():
    from .spec.handlers import compile_value
    return compile_value("name", {}, ("name", "key"))


# ---- names

def words_name(source: str, text: str) -> str:
    """A query's name from its own words, when nobody named it: its comment line when it has one, else its steps
    without ``all``, its ``as`` and its ``show`` lists (a model query), else its first words; ``NAME`` characters."""
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    for x in lines:
        if x.startswith("#"):
            said = x.lstrip("#").replace("!!make", "").strip()
            if said:
                return _cut(said)
    body = " ".join(x for x in lines if not x.startswith("#"))
    if source == "model":
        steps = [re.sub(r"\b(stock|flow|goal|auxiliary)\.", "", re.sub(r"^(materialization|keep)\s+", "", re.sub(r"\s+", " ", s).strip()))
                 for s in body.split("|")]
        keep = [s for s in steps if s and s != "all" and not re.match(r"^(as|show|sort|first|last)\b", s)]
        return _cut(" · ".join(keep or steps[:1]))
    return _cut(re.sub(r"\s+", " ", body))


def _cut(s: str) -> str:
    s = s.strip()
    if len(s) <= NAME:
        return s
    cut = s[:NAME].rsplit(" ", 1)[0].rstrip(" ·,|")
    return (cut or s[:NAME]) + "…"


def clean_name(raw) -> str | None:
    """A name as given (the owner's, an AI's): one line, trimmed, at most ``NAME`` characters; None when it says nothing."""
    if not isinstance(raw, str):
        return None
    s = re.sub(r"\s+", " ", raw).strip().strip("\"'`").strip()
    return s[:NAME].strip() or None


# ---- the object

def item_id(source: str, text: str) -> str:
    from .understanding import signature
    return f"{QUERY}/{signature(source, text)}"


def layout_id(source: str, texts: list[str]) -> str:
    """A proposal's id: its one query's, or a layout's of several (its queries in order, as one)."""
    return item_id(source, texts[0] if len(texts) == 1 else "\n;\n".join(texts))


def _spec(p):
    return getattr(p.model, "spec", None)


def on(spec) -> bool:
    return QUERY in (getattr(spec, "items", None) or {})


def _one(p, iid: str):
    from .spec import items as its
    spec = _spec(p)
    return its.current(p.events, spec, [iid]).get(iid) if spec is not None else None


def _add(p, kind: str, item: str, data: dict, by: str, t: float | None = None) -> dict:
    return p.events.add(kind, item=item, source="ergostat", at=t, data={**data, "by": by})


class Refused(ValueError):
    pass


def _query_of(ask: dict) -> tuple[str, str, str, dict]:
    source = ask.get("source")
    text = ask.get("text")
    if source not in SOURCES:
        raise Refused(f"source: one of {', '.join(SOURCES)}")
    if not isinstance(text, str) or not text.strip():
        raise Refused("text: the query")
    kind = ask.get("kind") if isinstance(ask.get("kind"), str) else ""
    draw = ask.get("draw") if isinstance(ask.get("draw"), dict) else {}
    return source, text.strip()[:TEXT], kind[:40], draw


def looked(p, ask: dict, by: str = "owner", t: float | None = None) -> dict:
    """The page saw a query's answer on screen: ``{source, text, kind?, draw?, dwell, first?, system?}``. ``first``: it
    has just passed ``DWELL`` (counted a look); else the rest of the time, as the owner left it."""
    source, text, kind, draw = _query_of(ask)
    try:
        dwell = float(ask.get("dwell") or 0)
    except (TypeError, ValueError):
        raise Refused("dwell: seconds") from None
    if not (0 < dwell <= 86400):
        raise Refused("dwell: seconds, above 0 and at most a day")
    t = time.time() if t is None else t
    iid = item_id(source, text)
    data = {"source": source, "text": text, "words": words_name(source, text), "dwell": round(dwell, 1),
            "looked": 1 if ask.get("first") else 0,
            "last_looked": t, **({"kind": kind} if kind else {}), **({"draw": draw} if draw else {}),
            **({"system": str(ask["system"])[:200]} if isinstance(ask.get("system"), str) and ask["system"] else {})}
    ev = _add(p, LOOKED, iid, data, by, t)
    return {"recorded": True, "id": iid, "event": ev["id"]}


def named(p, iid: str, name, by: str = "owner") -> dict:
    n = clean_name(name)
    if n is None:
        raise Refused("name: a few words")
    _known(p, iid)
    _add(p, NAMED, iid, {"name": n, "named_by": by}, by)
    return {"recorded": True, "id": iid, "name": n}


def pinned(p, iid: str, pin: bool, by: str = "owner") -> dict:
    _known(p, iid)
    _add(p, PINNED, iid, {"pinned": bool(pin)}, by)
    return {"recorded": True, "id": iid, "pinned": bool(pin)}


def removed(p, iid: str, by: str = "owner") -> dict:
    _known(p, iid)
    _add(p, REMOVED, iid, {"pinned": False}, by)
    return {"recorded": True, "id": iid}


def saved(p, ask: dict, by: str = "owner") -> dict:
    """A query kept: ``{id}`` (a proposal accepted, or one already known) or ``{source, text, kind?, draw?}``, with
    ``name?``: named (the given name, else the one it has, else its words) and pinned to the nav bar."""
    if isinstance(ask.get("id"), str) and ask["id"].startswith(QUERY + "/"):
        iid = ask["id"]
        it = _known(p, iid)
        f = dict(it.fields or {})
        data: dict = {}
    else:
        source, text, kind, draw = _query_of(ask)
        iid = item_id(source, text)
        it = _one(p, iid)
        f = dict(getattr(it, "fields", None) or {})
        data = {"source": source, "text": text, **({"kind": kind} if kind else {}), **({"draw": draw} if draw else {})}
    name = clean_name(ask.get("name")) or f.get("name") or words_name(str(data.get("source") or f.get("source") or ""),
                                                                    str(data.get("text") or f.get("text") or ""))
    _add(p, SAVED, iid, {**data, "name": name, "named_by": f.get("named_by") or by if not clean_name(ask.get("name")) else by,
                         "pinned": True, "saved_at": time.time()}, by)
    return {"recorded": True, "id": iid, "name": name}


def dismissed(p, iid: str, by: str = "owner") -> dict:
    _known(p, iid)
    _add(p, DISMISSED, iid, {"pinned": False}, by)
    return {"recorded": True, "id": iid}


def _known(p, iid: str):
    if not isinstance(iid, str) or not iid.startswith(QUERY + "/"):
        raise Refused(f"id: a query's ({QUERY}/...)")
    it = _one(p, iid)
    if it is None:
        raise Refused(f"{iid}: no such query")
    return it


def remark(p, text, by: str = "owner", where: str | None = None) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise Refused("text: what you want to say")
    t = time.time()
    rid = hashlib.sha1(f"{text}\n{t}\n{uuid.uuid4().hex}".encode()).hexdigest()[:10]
    ev = p.events.add(SAID, item=f"{REMARK}/{rid}", source=by, at=t,
                      data={"text": text.strip()[:REMARK_MOST], "by": by, **({"where": where[:300]} if where else {})})
    return {"recorded": True, "id": ev["item"], "event": ev["id"]}


# ---- the listing (GET /api/queries)

def use(f: dict, now: float) -> float:
    """A query's use: seconds looked at, and half a minute a look, halved for every ``HALF_LIFE`` since last looked."""
    dwell = float(f.get("dwell") or 0)
    times = float(f.get("looked") or 0)
    last = f.get("last_looked") or f.get("saved_at")
    age = max(0.0, now - float(last)) if isinstance(last, (int, float)) else HALF_LIFE * 4
    return (dwell + 30.0 * times) * math.pow(0.5, age / HALF_LIFE)


def row(it, now: float) -> dict:
    f = dict(it.fields or {})
    source, text = str(f.get("source") or ""), str(f.get("text") or "")
    name = f.get("name") if isinstance(f.get("name"), str) and f.get("name") else None
    return {"id": it.id, "state": it.state, "name": name or words_name(source, text), "named": bool(name),
            "named_by": (f.get("named_by") or f.get("proposed_by")) if name else None, "source": source, "text": text,
            "kind": f.get("kind") or None, "draw": f.get("draw") if isinstance(f.get("draw"), dict) else None,
            "panels": _panels(f.get("panels")), "why": f.get("why") or None, "by": f.get("proposed_by") or None,
            "looked": int(f.get("looked") or 0), "dwell": round(float(f.get("dwell") or 0), 1),
            "last_looked": f.get("last_looked"), "pinned": bool(f.get("pinned")), "use": round(use(f, now), 2),
            "first": it.first, "last": it.last}


def _panels(raw) -> list[dict] | None:
    if not isinstance(raw, list):
        return None
    out = [{"source": x["source"], "text": str(x["text"])[:TEXT], **({"kind": x["kind"]} if isinstance(x.get("kind"), str) else {}),
            **({"title": str(x["title"])[:80]} if x.get("title") else {})}
           for x in raw[:PANELS] if isinstance(x, dict) and x.get("source") in SOURCES and isinstance(x.get("text"), str)
           and x["text"].strip()]
    return out or None


def listing(p) -> dict:
    """``{bar, all, proposals, dwell}``: the nav bar's queries (pinned first, then by use: ``BAR``), every query looked
    at or kept (by use), and the companion's proposals waiting (newest first)."""
    from .spec import items as its
    spec = _spec(p)
    if not on(spec):
        return {"bar": [], "all": [], "proposals": [], "dwell": DWELL, "most": BAR, "off": True}
    now = time.time()
    rows = [row(it, now) for it in its.project(p.events, spec, kind=QUERY)]
    kept = [r for r in rows if r["state"] in ("looked", "saved") and r["text"] and (r["looked"] or r["state"] == "saved")]
    kept.sort(key=lambda r: (-r["use"], r["name"]))
    bar = [r for r in kept if r["pinned"]][:BAR]
    bar += [r for r in kept if not r["pinned"]][:BAR - len(bar)]
    proposals = sorted((r for r in rows if r["state"] == "proposed"), key=lambda r: -(r["last"] or 0))
    return {"bar": bar, "all": kept, "proposals": proposals, "dwell": DWELL, "most": BAR}


def one(p, iid: str) -> dict | None:
    it = _one(p, iid)
    return row(it, time.time()) if it is not None else None


# ---- the web server's requests

def post(live, path: str, body: bytes) -> tuple[int, dict]:
    """``POST /api/queries/looked|name|pin|remove|save|dismiss`` and ``/api/remark``, from the page."""
    from .webaccess import who
    try:
        ask = json.loads(body or b"null")
    except (ValueError, RecursionError):
        return 400, {"error": "the request is not JSON"}
    if not isinstance(ask, dict):
        return 400, {"error": "the request is a JSON object"}
    p = live.get()
    if not on(_spec(p)):
        return 400, {"error": "the model is an ergostat.toml: saved queries need an ergostat.yaml model"}
    by = who()
    try:
        if path == "remark":
            return 200, remark(p, ask.get("text"), by=by, where=ask.get("where") if isinstance(ask.get("where"), str) else None)
        what = path.removeprefix("queries/")
        if what == "looked":
            return 200, looked(p, ask, by=by)
        if what == "save":
            return 200, saved(p, ask, by=by)
        iid = ask.get("id")
        if what == "name":
            return 200, named(p, iid, ask.get("name"), by=by)
        if what == "pin":
            return 200, pinned(p, iid, bool(ask.get("pinned", True)), by=by)
        if what == "remove":
            return 200, removed(p, iid, by=by)
        if what == "dismiss":
            return 200, dismissed(p, iid, by=by)
    except Refused as e:
        return 400, {"error": str(e)}
    return 404, {"error": f"{path}: queries/looked, name, pin, remove, save, dismiss, or remark"}
