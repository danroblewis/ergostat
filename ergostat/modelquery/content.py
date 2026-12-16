"""An item's content and its process (docs/solver/proposals/content-emphasis.md): which of a materialization's fields say
what an item is or says (its content: what came in from outside, a reader's or a person's words, what its loop
concluded) and which are what ergostat's loop keeps to run it (its process: counters folded from moves, leases,
health); and the relations an item page follows to its linked items' content. Facts for the page's candidates
(candidates.py ``content_questions``) and the model query's ``show its content``; never a rule of the solver's.

A field's role is declared where the model says it (a field's ``about: content | process``), else inferred and said so
(invariant 11):

- a counter folded from moves (``fold: add`` or ``count``), or a lease: process;
- computed (``from:``) from process fields alone: process;
- a field that only feeds a relation (the ``from:`` of a relation's own field, or the relation's field itself: the
  relation's panels show what it names): left out of the content, neither shown nor counted;
- else content (a field is the owner's unless the model shows it is bookkeeping).
"""
from __future__ import annotations

import re

COUNTERS = ("add", "count")               # folds that count moves: a process's bookkeeping
PROCESS_NAMES = ("lease",)                # ergostat's own fields on an item: its lease
TITLED = ("title", "name", "summary")   # an item's words, the first of its fields it has (else its key's own part)
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _kind(spec, k: str):
    return (getattr(spec, "items", None) or {}).get(k) if spec is not None and k else None


def relation_feeds(spec, k: str) -> set[str]:
    """The fields that only make a relation's links: each relation's own field, and a plain field its ``from:`` copies
    (``answers: {from: question}``: question)."""
    kind = _kind(spec, k)
    if kind is None:
        return set()
    declared = getattr(kind, "declared", None) or {}
    out = set(getattr(kind, "relations", None) or {})
    for r in list(out):
        f = declared.get(r)
        expr = str(getattr(f, "expr", "") or "").strip()
        if expr and _WORD.fullmatch(expr) and expr in declared:
            out.add(expr)
    return out


def roles(spec, k: str) -> dict[str, tuple[str, bool]]:
    """Each declared field of ``k``: its role (``content`` or ``process``) and whether that was inferred."""
    kind = _kind(spec, k)
    if kind is None:
        return {}
    declared = getattr(kind, "declared", None) or {}
    out: dict[str, tuple[str, bool]] = {}
    for f, d in declared.items():
        said = str(getattr(d, "about", "") or "")
        if said:
            out[f] = (said, False)
        elif str(getattr(d, "fold", "") or "") in COUNTERS or f in PROCESS_NAMES:
            out[f] = ("process", True)
    # (computed from process fields alone: process; worked out until nothing changes, a field read through another)
    for _ in range(4):
        moved = False
        for f, d in declared.items():
            if f in out:
                continue
            expr = str(getattr(d, "expr", "") or "")
            if not expr:
                continue
            reads = {w for w in _WORD.findall(expr) if w in declared and w != f}
            if reads and all(out.get(w, ("content",))[0] == "process" for w in reads):
                out[f] = ("process", True)
                moved = True
        if not moved:
            break
    for f in declared:
        out.setdefault(f, ("content", True))
    return out


def content_fields(spec, k: str) -> tuple[list[str], bool]:
    """``k``'s content fields, its ``show:`` first then in declared order, without what only feeds a relation, its
    state or a lease; and whether any of them was inferred (none declared ``about:``)."""
    kind = _kind(spec, k)
    if kind is None:
        return [], False
    rs = roles(spec, k)
    feeds = relation_feeds(spec, k)
    shown = [str(f) for f in (getattr(kind, "show", None) or ())]
    order = list(dict.fromkeys([*[f for f in shown if f in rs], *rs]))
    key = list(getattr(kind, "key", None) or ())
    whole = set(key) if len(key) == 1 else set()     # (a key of one field is its id: said by its heading)
    # (a field its show: names is said, even one a relation's link is copied from: a contributor's leader)
    out = [f for f in order if rs[f][0] == "content" and (f not in feeds or f in shown) and f not in whole
           and f not in ("state", "lease")]
    inferred = any(rs[f][1] for f in out)
    return out, inferred


def label_of(spec, k: str) -> str | None:
    """The field that names one of ``k``'s items in words, short: its ``name:`` when it is one field, else the first
    of TITLED it declares as content, else the last part of a key of several (a hypothesis's own name within its
    question); None: its id is its name."""
    kind = _kind(spec, k)
    if kind is None:
        return None
    said = str(getattr(getattr(kind, "display", None), "text", "") or "").strip()
    declared = getattr(kind, "declared", None) or {}
    if said and _WORD.fullmatch(said) and said in declared:
        return said
    rs = roles(spec, k)
    key = list(getattr(kind, "key", None) or ())
    feeds = relation_feeds(spec, k) | set(key)       # (its key is its id: no words)
    got = next((f for f in TITLED if f in declared and rs.get(f, ("content",))[0] == "content" and f not in feeds), None)
    if got is None and len(key) > 1 and key[-1] in declared:
        got = key[-1]                                # (a key of several parts: its own, the last, names it among its peers)
    return got


def relations_of(spec, k: str) -> list[dict]:
    """Every declared relation an item of ``k`` is in, both ways: ``name`` (what ``follow`` takes from this end: the
    relation's own name, or its inverse's), ``to`` (the other end's materialization), ``one`` (it names one item from
    this end), ``way`` (``out``: ``k`` declares it; ``in``: the other end does)."""
    items = getattr(spec, "items", None) or {}
    out = []
    kind = items.get(k)
    for name, r in (getattr(kind, "relations", None) or {}).items():
        if getattr(r, "remote", ""):
            continue
        for t in getattr(r, "kinds", None) or ():
            if t in items:
                out.append({"name": name, "to": t, "one": str(getattr(r, "cardinality", "") or "") in ("1:1", "N:1"),
                            "way": "out", "role": getattr(r, "role", "") or ""})
    for o, ok in items.items():
        for name, r in (getattr(ok, "relations", None) or {}).items():
            inv = str(getattr(r, "inverse", "") or "")
            if not inv or getattr(r, "remote", "") or k not in (getattr(r, "kinds", None) or ()):
                continue
            card = str(getattr(r, "cardinality", "") or "")
            out.append({"name": inv, "to": o, "one": card in ("1:1", "1:N"), "way": "in", "via": name,
                        "role": getattr(r, "role", "") or ""})
    return out


def to_one(spec, k: str) -> list[dict]:
    """``k``'s own relations that name one item each (``N:1``, ``1:1``): what a row of it can show a column of."""
    return [r for r in relations_of(spec, k) if r["way"] == "out" and r["one"]]


def association_ends(spec, assoc: str, page: str) -> list[dict]:
    """The ends an association ``assoc`` (a materialization naming two or more items by to-one relations) names besides
    ``page``'s, those worth a column: an end that is itself only a join of the others (each of its to-one relations
    naming one of them or the page's materialization, two or more: a doc is a question's paper) is left out, as is a
    second relation to a materialization already named."""
    ones = [r for r in to_one(spec, assoc) if r["to"] != page]
    targets = {r["to"] for r in ones} | {page}
    out, seen = [], set()
    for r in ones:
        if r["to"] in seen:
            continue
        theirs = to_one(spec, r["to"])
        if len(theirs) >= 2 and all(x["to"] in targets for x in theirs):
            continue                                   # (a join of the others: says nothing they do not)
        seen.add(r["to"])
        out.append(r)
    return out


def ends_shown(spec, k: str, came: str) -> tuple[list[str], set[str]]:
    """What ``k``'s items reached from ``came``'s (by ``follow``) show of the other items each names: a column
    ``REL.LABEL`` (``of_paper.title``; ``REL`` alone when the item has no words but its id) for each to-one relation to
    an end besides ``came`` (association_ends); and the fields those columns stand in for (each end's feeds, and a key field named as its end's
    materialization), left out of its content."""
    ends = association_ends(spec, k, came)
    kind = _kind(spec, k)
    declared = getattr(kind, "declared", None) or {}
    cols, gone = [], set()
    for e in ends:
        lab = label_of(spec, e["to"])
        cols.append(f"{e['name']}.{lab}" if lab else e["name"])
        gone.add(e["name"])
        if lab:                                      # (its own copy of the end's words: said once)
            gone.add(lab)
        expr = str(getattr(declared.get(e["name"]), "expr", "") or "").strip()
        if _WORD.fullmatch(expr or "-"):
            gone.add(expr)
        if e["to"] in (getattr(kind, "key", None) or ()):
            gone.add(e["to"])
    for name, r in (getattr(kind, "relations", None) or {}).items():   # (the item it was reached from: the page's own)
        if came in (getattr(r, "kinds", None) or ()):
            gone.add(name)
            expr = str(getattr(declared.get(name), "expr", "") or "").strip()
            if _WORD.fullmatch(expr or "-"):
                gone.add(expr)
    return cols, gone
