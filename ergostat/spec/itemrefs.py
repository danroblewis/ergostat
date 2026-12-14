"""Computed fields that read another item (SPEC §5a, *Computed fields*; feature request F4): ``item('model/iris').w0``
reads the item ``model/iris``, and ``RELATION.FIELD`` (``model.w0``) the item a relation names. Such a field is never
folded: what it reads changes without an event about this item, so a folded copy would go stale (the associations
proposal: never copy one entity's data into another's fold). It is worked out each time the item is read from the item
index (``ItemIndex.items``), and the dispatcher works it out again at each look, so a block's ``takes: where:`` on it
follows the item it reads: when that item changes, the next look sees it.

Bounded: per read, one indexed lookup of each distinct item named (the ids a relation names read in one query), and
of a relation made from events (``from:``), its links of each item read; never the record, never every item."""

from __future__ import annotations

import json

from .handlers import Items, evaluate

TO_ONE = ("1:1", "N:1")


def kinds_reading(kinds: dict) -> dict:
    """The materializations with a computed field that reads another item: name → its ItemKind."""
    return {n: k for n, k in (kinds or {}).items() if getattr(k, "computed_late", None)}


def fill(ix, items: list, kinds: dict | None = None) -> list:
    """Each item's computed fields that read another item, worked out now over the item index ``ix`` and written into
    its fields (null: left out). ``kinds``: the materializations that have such fields (``kinds_reading``)."""
    kinds = kinds_reading(ix.kinds) if kinds is None else kinds
    mine = [it for it in items if it.kind in kinds]
    if not mine:
        return items
    seen: dict[str, dict | None] = {}

    def read(ids: list[str], prefer=()) -> None:
        want = sorted({i for i in ids if isinstance(i, str) and i and i not in seen})
        if not want:
            return
        from .items import one_each
        got = one_each(ix.items(ids=want, moves=False, refs=False), ix.spec, prefer)
        for i in want:
            it = got.get(i)
            seen[i] = None if it is None else {"key": it.id, "state": it.state, **it.fields}

    def look(x):
        if isinstance(x, list):
            read(x)
            return Items(seen.get(i) if isinstance(i, str) else None for i in x)
        if not isinstance(x, str) or not x:
            return None
        if x not in seen:
            read([x])
        return seen.get(x)

    for name, k in kinds.items():               # the ids the relations name, read at once
        rels = [r for r in (getattr(k, "relations", None) or {}).values() if not r.remote]
        ids = [i for it in mine if it.kind == name for r in rels for i in _ids(it.fields.get(r.name))]
        read(ids, [x for r in rels for x in r.kinds])
    for it in mine:
        k = kinds[it.kind]
        scope = {**it.fields, "key": it.id, "state": it.state, "_seed": it.id, "_items": look}
        for r in (getattr(k, "relations", None) or {}).values():
            v = it.fields.get(r.name)
            if v is None and r.source:              # (a relation made from events: its links, kept in the index)
                v = ix.linked(it.kind, it.id, r.name)
            if isinstance(v, list) and len(v) <= 1 and (r.cardinality in TO_ONE or not r.cardinality):
                v = v[0] if v else None             # (a link to one: the id, so RELATION.FIELD is one value)
            scope[r.name] = v
        for f, v in k.computed_late:
            scope["_field"] = f
            new = evaluate(v, scope)
            if isinstance(new, list):
                new = list(new)
            d = k.declared.get(f)
            if new is not None and d is not None and not d.type.fits(new):
                new = None                          # (not of its type: no value, as an expression that raised)
            scope[f] = new
            if new is None:
                it.fields.pop(f, None)
            else:
                it.fields[f] = json.loads(json.dumps(new, default=str)) if isinstance(new, (dict, list)) else new
    return items


def _ids(v) -> list[str]:
    if isinstance(v, str):
        return [v]
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []
