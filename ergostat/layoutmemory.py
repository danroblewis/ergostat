"""The last layout each page was seen in (the page-layout solver's ``Remembered``, lib/layout/solve.ts), kept on the
server for every viewer, not in one browser: placement is per page (the owner's decision).

**A page's layout is an object**: an item of the built-in materialization ``ergostat.layout``, its key the page's key (a path
pattern: ``/``, ``/goals``, ``/goal/*``), its id ``ergostat.layout/HASH``, folded from its events:

- ``ergostat.layout.seen``: ``page`` (the key), ``band`` (``wide``, ``medium`` or ``narrow``) and the placement under
  the band's own field (``wide``, ``medium``, ``narrow``: the latest of each is kept), ``last_seen``, ``seen`` (summed).

The record must not grow with every look: an event is written only when the placement differs from the one the object
already holds for that band (compared as canonical JSON); otherwise nothing is written and the reply says so."""

from __future__ import annotations

import hashlib
import json
import time

LAYOUT = "ergostat.layout"
SEEN = f"{LAYOUT}.seen"
BANDS = ("wide", "medium", "narrow")
PAGE = 300            # characters of a page's key, at most
PANELS = 200          # panels a placement names, at most (in any one of its lists or maps)
BYTES = 64 * 1024     # a placement's canonical JSON, at most (with what draws it again: its links whole, its candidates)
LISTS = ("shown", "folded", "order", "links")
MAPS = ("row", "span", "fit")


def layout_kind():
    """``ergostat.layout``: the last layout each page was seen in, per band (built in)."""
    from .spec.ir import ItemKind
    return ItemKind(LAYOUT, f"{LAYOUT}/*", ["seen"], {SEEN: "seen"}, ["page", "seen", "last_seen"], {}, None,
                    "the last layout each page was seen in, for each width band (wide, medium, narrow): which panels "
                    "are shown and folded, their order, rows and spans, shared by every viewer; written only when it "
                    "changes (built in)", sealed=True, fold={"seen": "sum"})


class Refused(ValueError):
    pass


def item_id(page: str) -> str:
    return f"{LAYOUT}/{hashlib.sha1(page.encode()).hexdigest()[:16]}"


def canonical(x) -> str:
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _page(raw) -> str:
    if not isinstance(raw, str) or not raw.strip() or len(raw) > PAGE:
        raise Refused(f"page: the page's key (a path such as /goal/*), at most {PAGE} characters")
    return raw.strip()


def _placement(raw) -> dict:
    if not isinstance(raw, dict):
        raise Refused("placement: a JSON object")
    for k in LISTS:
        if k in raw and not (isinstance(raw[k], list) and len(raw[k]) <= PANELS):
            raise Refused(f"placement.{k}: a list of at most {PANELS}")
    for k in MAPS:
        if k in raw and not (isinstance(raw[k], dict) and len(raw[k]) <= PANELS):
            raise Refused(f"placement.{k}: an object of at most {PANELS}")
    if len(canonical(raw).encode()) > BYTES:
        raise Refused(f"placement: at most {BYTES // 1024} KB")
    return raw


def _spec(p):
    return getattr(p.model, "spec", None)


def on(spec) -> bool:
    return LAYOUT in (getattr(spec, "items", None) or {})


def _one(p, iid: str):
    from .spec import items as its
    spec = _spec(p)
    return its.current(p.events, spec, [iid]).get(iid) if spec is not None else None


def seen(p, page, band, placement, by: str = "owner", t: float | None = None) -> dict:
    """The page was seen laid out so: ``{"written": True, "id", "event"}``, or ``{"written": False}`` when the object
    already holds this placement for this band."""
    page = _page(page)
    if band not in BANDS:
        raise Refused(f"band: one of {', '.join(BANDS)}")
    placement = _placement(placement)
    iid = item_id(page)
    it = _one(p, iid)
    held = (getattr(it, "fields", None) or {}).get(band)
    if held is not None and canonical(held) == canonical(placement):
        return {"written": False, "id": iid}
    t = time.time() if t is None else t
    ev = p.events.add(SEEN, item=iid, source="ergostat", at=t,
                      data={"page": page, "band": band, band: placement, "seen": 1, "last_seen": t, "by": by})
    return {"written": True, "id": iid, "event": ev["id"]}


def get(p, page) -> dict:
    """``GET /api/layouts?page=KEY``: ``{page, wide, medium, narrow, seen, last_seen}``, nulls when unknown."""
    if not isinstance(page, str) or not page.strip():
        return {"error": "page: the page's key"}
    page = page.strip()
    it = _one(p, item_id(page)) if on(_spec(p)) else None
    f = dict(getattr(it, "fields", None) or {})
    return {"page": page, **{b: f.get(b) if isinstance(f.get(b), dict) else None for b in BANDS},
            "seen": int(f.get("seen") or 0), "last_seen": f.get("last_seen")}


def post(live, body: bytes) -> tuple[int, dict]:
    """``POST /api/layouts/seen`` from the page: ``{page, band, placement}``."""
    from .webaccess import who
    try:
        ask = json.loads(body or b"null")
    except (ValueError, RecursionError):
        return 400, {"error": "the request is not JSON"}
    if not isinstance(ask, dict):
        return 400, {"error": "the request is a JSON object"}
    p = live.get()
    if not on(_spec(p)):
        return 400, {"error": "the model is an ergostat.toml: layouts are kept with an ergostat.yaml model"}
    try:
        return 200, seen(p, ask.get("page"), ask.get("band"), ask.get("placement"), by=who())
    except Refused as e:
        return 400, {"error": str(e)}
