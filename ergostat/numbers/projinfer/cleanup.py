"""Cleanup of the written materializations (modelling2's tidying; SPEC §12e2, *Cleanup*): what the healer does not do.
The healer (``heal.py``) watches each materialization against its own level when written, so one poor from the start is
never seen; and it only ever adds. This module holds each materialization to **fixed bars**, and finds what should go or
be joined:

- **Health against fixed bars** (``health``): the materialization folded over the sample (bounded, never the record):
  its *keyed share* (of the events it reads, the share an object takes), its *invariant breaks* (events refused, moves
  out of a finished state, objects born twice, classes whose objects never meet: ``score.blunt``), and *what it
  explains* (its keyed events that break nothing). Under a bar it is **poor**, with the reasons in words; one whose
  objects are not objects at all (one object, a record an event, a key of a few values: ``score.blunt``'s) **explains
  nothing**.
- **Similar pairs** (``similar``): two materializations whose objects' ids are mostly the same (half of the fewer's, five
  at least) and whose fields or kinds of event overlap. **The same object** when they read the same kinds of event,
  or when an attribute agrees on the shared ids (nine in ten: the same customer, the same total) and none disagrees:
  a lifecycle written in two halves; proposed as a **merge** (``merged``), which must pass the blunt invariant
  check (``merge_check``: the merged kind breaks no more invariants than the two apart) and the materialization
  simulation. **Different objects sharing an id** (a CI run and the rollout named by its number: no attribute in
  common): proposed as a **relation** (``related``; docs/proposals/associations.md: a role, a cardinality), never
  a merge.

Standard library only; the materialization language is read through compiled kinds and ``spec.workbench.fold_all``."""

from __future__ import annotations

import re
from collections import Counter

from . import flat
from . import heal as hl
from . import score as sc

BAR_KEYED = 0.8          # the least share of the events it reads a materialization keys
BAR_BREAKS = 0.1         # the most share of the events it reads that break an invariant
BAR_EXPLAINS = 0.5       # the least share of the events it reads that it explains (keyed, breaking nothing)
LEAST_READ = 20          # events read before a materialization is held to the bars
SHARED_LEAST = 5         # ids two materializations share before they are a pair
OVERLAP = 0.5            # ... and the share of the fewer's ids that is
AGREE = 0.9              # an attribute agreeing on this share of the shared ids (five compared at least): one object's
DISAGREE = 0.5           # an attribute of one name differing on this share of them: two objects
NOTHING = {"one object": "one object holds every event (a constant key)",
           "records": "an object an event (records, not objects with a life)",
           "coarse key": "a few objects each of many events (a key of few values: a host, a channel)"}


def family(e: dict) -> str:
    return f"{e.get('source') or ''}/{e.get('type') or ''}"


def folded(kind, evs: list[dict]) -> dict:
    """The materialization over the events: its objects, the events each holds, which it read and which it keyed."""
    from ...spec import workbench as wb
    items, by_key, took, _rem, _unk = wb.fold_all(kind, evs, history=False)
    obj = {}
    for k, es in by_key.items():
        for e in es:
            obj.setdefault(e["id"], str(k))
    return {"items": items, "obj": obj, "took": took, "read": [e for e in evs if e["id"] in took]}


def entries(name: str, f: dict, index: dict) -> list[tuple]:
    """Its events as ``score.blunt`` reads them: each event's class its family, about its object (or none)."""
    return [sc.entry(index[e["id"]], float(e.get("time") or 0.0), family(e), name, f["obj"].get(e["id"]))
            for e in f["read"]]


def _finished(kind) -> set:
    return set(getattr(kind, "finished", None) or []) | set((getattr(kind, "final", None) or {}).keys())


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def health(name: str, kind, evs: list[dict], f: dict | None = None) -> dict:
    """The materialization held to the fixed bars on ``evs``: ``{read, keyed, objects, keyed_share, breaks, explained,
    parts, nothing, poor: [reasons], enough}``. ``enough`` False under ``LEAST_READ`` events read: no judgement."""
    f = f or folded(kind, evs)
    read, keyed = len(f["read"]), len(f["obj"])
    out = {"read": read, "keyed": keyed, "objects": len(f["items"]), "enough": read >= LEAST_READ, "poor": [],
           "nothing": None}
    if not read:
        return out
    index = {e["id"]: i for i, e in enumerate(f["read"])}
    ents = entries(name, f, index)
    b = sc.blunt(ents, sc.reference(ents))
    parts = b["parts"]
    fin = _finished(kind)
    refused = sum(len(it.refused) for it in f["items"].values())
    out_fin = sum(1 for it in f["items"].values() for m in it.moves if m.get("from") in fin)
    nothing = next((w for w in NOTHING if parts.get(w)), None)
    breaks = refused + out_fin + int(parts.get("born twice", 0) + parts.get("join naming nothing", 0))
    bad = float(b["bad"].get(name, 0)) - (read - keyed)          # (blunt's bad holds the keyless events too)
    explained = 0 if nothing else max(0, keyed - max(0, int(bad)) - refused - out_fin)
    out.update(keyed_share=round(keyed / read, 4), breaks=breaks, explained=explained,
               explained_share=round(explained / read, 4), refused=refused, after_finished=out_fin,
               parts={k: v for k, v in parts.items() if k != "unexplained"}, nothing=nothing)
    if not out["enough"]:
        return out
    poor = []
    if nothing:
        poor.append(f"its objects are not objects: {NOTHING[nothing]}")
    if keyed / read < BAR_KEYED:
        poor.append(f"it keys {_pct(keyed / read)} of the {read} events it reads (the bar: {_pct(BAR_KEYED)})")
    if breaks / read > BAR_BREAKS:
        said = ", ".join(f"{k} {v:g}" for k, v in (("refused", refused), ("out of a finished state", out_fin),
                                                    ("born twice", parts.get("born twice", 0)),
                                                    ("a join naming nothing", parts.get("join naming nothing", 0))) if v)
        poor.append(f"{breaks} of the {read} events it reads break an invariant ({said}; the bar: "
                    f"{_pct(BAR_BREAKS)})")
    if not nothing and explained / read < BAR_EXPLAINS:
        poor.append(f"it explains {_pct(explained / read)} of the events it reads (the bar: {_pct(BAR_EXPLAINS)})")
    out["poor"] = poor
    return out


# ---------------------------------------------------------------------------------------------------------------
# Similar pairs


def _fields(body: dict) -> list[str]:
    keys = set(hl.key_fields(body))
    return [str(f) for f in (body.get("fields") or {}) if str(f) not in keys and f != "state"]


def _agreement(a: dict, b: dict, shared: list, fa: str, fb: str) -> tuple[int, float]:
    """``(compared, share equal)`` of field ``fa`` of A's objects and ``fb`` of B's, over the shared ids where both
    have a value."""
    n = same = 0
    for k in shared:
        x, y = a[k].fields.get(fa), b[k].fields.get(fb)
        if x is None or y is None:
            continue
        n += 1
        same += str(x) == str(y)
    return n, (same / n if n else 0.0)


def lifecycle(items: dict) -> bool:
    """Whether its objects move through states of their own (some object moved)."""
    return any(m.get("from") is not None and m.get("from") != m.get("to") for it in items.values() for m in it.moves)


def varying(body: dict, f: dict) -> set[str]:
    """The fields whose value changes within one object (a status, a count): not attributes of it, so never
    evidence that two objects are, or are not, one."""
    rd = hl.reads(body)
    seen: dict = {}
    out = set()
    for e in f["read"]:
        k, kn = f["obj"].get(e["id"]), f["took"].get(e["id"])
        if k is None or kn not in rd:
            continue
        row = None
        for fld, ps in rd[kn].items():
            if fld in out or not ps:
                continue
            if row is None:
                row = flat.flatten({"data": e.get("data")})
            v = next((row.get(p_) for p_ in ps if row.get(p_) is not None), None)
            if v is None:
                continue
            was = seen.setdefault((fld, k), str(v))
            if was != str(v):
                out.add(fld)
    return out


def similar(a: dict, b: dict) -> dict | None:
    """Two materializations (each ``{name, body, fold}``) as a pair, or None: ``{shared, overlap, families, fields,
    agree: [(fa, fb, share)], disagree: [field], same, why}``."""
    ia = {str(k): it for k, it in a["fold"]["items"].items()}
    ib = {str(k): it for k, it in b["fold"]["items"].items()}
    if len(hl.key_fields(a["body"])) != 1 or len(hl.key_fields(b["body"])) != 1:
        return None
    shared = sorted(set(ia) & set(ib))
    if len(shared) < SHARED_LEAST or len(shared) < OVERLAP * min(len(ia), len(ib)):
        return None
    fa = {family(e) for e in a["fold"]["read"]}
    fb = {family(e) for e in b["fold"]["read"]}
    fams = sorted(fa & fb)
    names = sorted(set(a["body"].get("fields") or {}) & set(b["body"].get("fields") or {}))
    agree, disagree = [], []
    va, vb = varying(a["body"], a["fold"]), varying(b["body"], b["fold"])
    for x in [x for x in _fields(a["body"]) if x not in va]:
        for y in [y for y in _fields(b["body"]) if y not in vb]:
            n, s = _agreement(ia, ib, shared, x, y)
            if n >= SHARED_LEAST and s >= AGREE:
                agree.append((x, y, round(s, 3)))
            elif x == y and n >= SHARED_LEAST and 1 - s >= DISAGREE:
                disagree.append(x)
    if not (fams or names or agree):
        return None
    same = bool(fams) or (bool(agree) and not disagree)
    ov = len(shared) / min(len(ia), len(ib))
    if fams:
        why = f"they read the same kinds of event ({', '.join(fams[:3])}) and {_pct(ov)} of the fewer's ids are both's"
    elif same:
        why = (f"{_pct(ov)} of the fewer's ids are both's and their objects agree on "
               + ", ".join(f"{x}" + (f" (its {y})" if y != x else "") for x, y, _ in agree[:3])
               + ": one object, its lifecycle written in two")
    else:
        why = (f"{_pct(ov)} of the fewer's ids are both's, but " +
               (f"they differ on {', '.join(disagree[:3])}" if disagree else "no attribute of one is the other's") +
               ": two kinds of object sharing an id")
    return {"shared": len(shared), "overlap": round(ov, 3), "families": fams, "fields": names, "agree": agree,
            "disagree": disagree, "same": same, "why": why,
            "lifecycles": [lifecycle(a["fold"]["items"]), lifecycle(b["fold"]["items"])]}


DUP_SHARE = 0.5          # a materialization whose keyed events are this share or more another's ...
DUP_ONE = 0.9            # ... its objects (this share of them, ``SHARED_LEAST`` at least) each the other's one object


def duplicate(a: dict, b: dict) -> str | None:
    """Whether materialization ``a`` (``{name, body, fold}``) holds ``b``'s objects again, under another key or as a part of
    them (the pods keyed by their address, beside the pods keyed by name; the running pods alone): most of the events
    it keys (``DUP_SHARE``) are ``b``'s, and its objects (``DUP_ONE`` of them, and ``OVERLAP`` of ``b``'s) each hold
    events of one object of ``b``'s, an object no other of its own does: one object each, ``a`` the lesser copy; both
    lifecycles (some object of each moved: never a catch-all of names). When each is so of the other,
    the one keying fewer events is. The reason in words, or None."""
    if not (lifecycle(a["fold"]["items"]) and lifecycle(b["fold"]["items"])):
        return None                                  # (a lifecycle held again: never a catch-all of names)
    oa, ob = a["fold"]["obj"], b["fold"]["obj"]
    ra = [e["id"] for e in a["fold"]["read"] if e["id"] in oa]
    shared = [e for e in ra if e in ob]
    if not ra or len(shared) < DUP_SHARE * len(ra):
        return None
    to: dict = {}
    for e in shared:
        to.setdefault(oa[e], set()).add(ob[e])
    back: dict = {}
    for o, ys in to.items():
        for y in ys:
            back.setdefault(y, set()).add(o)
    one = sum(1 for o, ys in to.items() if len(ys) == 1 and len(back[next(iter(ys))]) == 1)
    n = len(a["fold"]["items"])
    if one < SHARED_LEAST or one < DUP_ONE * n or one < OVERLAP * len(b["fold"]["items"]):
        return None                                  # (and most of the other's objects: the same objects, not a few)
    rb = [e["id"] for e in b["fold"]["read"] if e["id"] in ob]
    if len(rb) < len(ra) or (len(rb) == len(ra) and a["name"] < b["name"]):
        return None                                  # (it is the fuller of the two: the other is the copy)
    return (f"{_pct(len(shared) / len(ra))} of the events it keys are {b['name']}'s, and {one} of its {n} objects are "
            f"each one object of {b['name']}'s, held again (under another key, or a part of each)")


def _rename(expr_fields: dict, renames: dict) -> dict:
    return {renames.get(f, f): x for f, x in expr_fields.items()}


def merged(keep: dict, drop: dict, agree: list) -> dict:
    """``keep``'s body with ``drop``'s kinds of event read too: its query or'ed in, its key's field and the fields that
    agree with keep's under keep's names, its other fields added, its states joined to keep's."""
    out = hl.body_of(hl.dump(keep))
    kk, kd = hl.key_fields(keep)[0], hl.key_fields(drop)[0]
    renames = {kd: kk, **{y: x for x, y, _ in agree if y != x}}
    qk, qd = str(keep.get("query") or "").strip(), str(drop.get("query") or "").strip()
    out["query"] = f"({qk}) or ({qd})"
    fields = out.setdefault("fields", {})
    for f, decl in (drop.get("fields") or {}).items():
        t = renames.get(f, f)
        if t == "state" and isinstance(decl, dict) and isinstance((fields.get("state") or {}).get("values"), list):
            have = list(fields["state"]["values"])
            fields["state"]["values"] = have + [v for v in decl.get("values") or [] if v not in have]
        elif t not in fields:
            fields[t] = decl
    evs = out.setdefault("events", {})
    for kn, ev in (drop.get("events") or {}).items():
        name, i = kn, 2
        while name in evs:
            name, i = f"{kn}-{i}", i + 1
        evs[name] = _rename(ev, renames) if isinstance(ev, dict) else ev
    return out


APART = 0.1              # a kind of event of the dropped materialization whose objects are this share of the kept one's or
                         # less names other objects (an app, where the kept materialization's are its pods): not merged in
APART_LEAST = 3          # ... of this many objects at least (an app's four names, none a pod's)
NARROW_VALUES = 8        # the most values of an attribute that tells a kind's objects apart (an Event's involved kind)
SAFE_PATH = re.compile(r"^data(\.[A-Za-z_][A-Za-z0-9_]*)+$")


def _shared(a: str, b: str) -> int:
    """How many leading parts two dotted paths share (``data.involved.kind`` and ``data.involved.name``: two)."""
    n = 0
    for x, y in zip(a.split("."), b.split(".")):
        if x != y:
            break
        n += 1
    return n


def own_narrowed(body: dict, fold: dict) -> tuple[dict, list[str]] | None:
    """A materialization whose kinds of event that set no state name other objects besides its own lifecycle's (a pods
    materialization's Events, keyed by the object they involve: its pods, and the ReplicaSets and nodes they are about,
    each of which would enter its first state and be counted as a pod; an app's records keyed by the app's name):
    its body with those kinds narrowed as a merge would take them (``narrowed``), by a field saying what kind of object
    each event is about alone (``KIND_LEAVES``: its ``involvedObject.kind``), its own lifecycle's objects (those a kind
    setting the state moved in the sample) the kept ones; never a kind left out whole, nor narrowed by another field
    (an object whose making came before the sample reads as none of its own). ``(body, what changed, in words)``, or None when
    nothing changes (no lifecycle, or every such kind names its objects alone). A kind none of whose events the sample
    holds is kept as it is."""
    import copy
    evs = body.get("events") or {}
    setting = {k for k, ev in evs.items() if isinstance(ev, dict) and "state" in ev}
    if not setting or len(setting) == len(evs):
        return None
    keep_ids = {fold["obj"][e["id"]] for e in fold["read"] if fold["took"].get(e["id"]) in setting
                and e["id"] in fold["obj"]}
    if len(keep_ids) < SHARED_LEAST:
        return None
    sampled = {fold["took"].get(e["id"]) for e in fold["read"]}
    rest = {**copy.deepcopy(body), "events": {k: v for k, v in evs.items() if k not in setting and k in sampled}}
    taken, _left, said = narrowed({"items": {k: None for k in keep_ids}}, rest, fold, kinds_only=True)
    said = [x for x in said if "none of its events sampled" not in x]
    if not said:
        return None
    out = copy.deepcopy(body)
    out["events"] = {k: (v if k in setting or k not in rest["events"] else taken["events"][k])
                     for k, v in evs.items() if k in setting or k not in rest["events"] or k in taken["events"]}
    return out, said


KIND_LEAVES = ("kind", "objecttype", "resourcetype", "entity")   # a field saying what kind of object an event is about


def narrowed(keep_fold: dict, drop: dict, drop_fold: dict, kinds_only: bool = False) -> tuple[dict, set, list[str]]:
    """``drop``'s body as a merge into the kept materialization takes it: only what names the kept materialization's objects,
    ``(body, the event ids left out, what was left out, in words)``. A merge joins two materializations whose ids are mostly
    shared, but a kind of event of the dropped one may name other objects too: a cluster's Events name the pods the
    kept materialization holds, and also the ReplicaSets, nodes and Deployments they are about (merged whole, each such
    object would enter the kept materialization's first state, and its count of pods would count them). Of each kind of
    event the dropped one reads (``SHARED_LEAST`` objects or more):

    - one whose objects (``APART_LEAST`` or more) are ``APART`` of the kept one's or fewer names none of them (an
      app's name, a service's): left out;
    - one whose objects (``SHARED_LEAST`` or more) are partly the kept one's (a few or most) is narrowed by a field of its events that
      tells them apart (``NARROW_VALUES`` values at most, those whose objects are ``APART`` of the kept one's or fewer
      left out: an Event's ``involvedObject.kind`` about nodes and ReplicaSets), to the other values; of
      several such fields, the one that leaves the most out, then the one beside the path naming the object.

    A kind of event none of whose events the sample holds is left out too (nothing says its objects are the kept
    one's). The events left out are no part of the merge: the record keeps them, for a materialization of their own."""
    import copy
    keep_ids = {str(k) for k in keep_fold["items"]}
    obj, took = drop_fold["obj"], drop_fold["took"]
    by_kind: dict = {}
    for e in drop_fold["read"]:
        kn = took.get(e["id"])
        if kn is not None and e["id"] in obj:
            by_kind.setdefault(kn, []).append(e)
    out = copy.deepcopy(drop)
    evs = out.get("events") or {}
    left, said = set(), []
    for kn in [k for k, ev in evs.items() if isinstance(ev, dict) and k not in by_kind]:
        del evs[kn]                                  # (no object of it in the sample: nothing says they are the kept
        said.append(f"{kn} (none of its events sampled)")   # one's; its events come to a materialization of their own)
    for kn, es in sorted(by_kind.items()):
        if kn not in evs or not isinstance(evs[kn], dict):
            continue
        ids = {obj[e["id"]] for e in es}
        inside = len(ids & keep_ids) / len(ids)
        if inside <= APART and len(ids) >= APART_LEAST and not kinds_only:
            del evs[kn]
            left |= {e["id"] for e in es}
            said.append(f"{kn} (its objects are not the kept one's: {_pct(inside)} of them)")
            continue
        if inside >= 1.0 or len(ids) < SHARED_LEAST:
            continue                                 # (every object the kept one's: nothing to narrow; a few that are
            #                                           not, a cluster's nodes among its pods, still enter its first state)
        kf = hl.key_fields(drop)
        keyed = str(evs[kn].get(kf[0]) or "") if kf else ""
        rows = [(e, flat.flatten({"data": e.get("data")})) for e in es]
        best = None
        for path in {pth for _, r in rows for pth in r}:
            if not SAFE_PATH.match(path):
                continue
            if kinds_only and path.rsplit(".", 1)[-1].lower() not in KIND_LEAVES:
                continue
            val: dict = {}
            ok = True
            for e, r in rows:
                v = r.get(path)
                if not isinstance(v, str):
                    ok = False
                    break
                val.setdefault(v, set()).add(obj[e["id"]])
                if len(val) > NARROW_VALUES:
                    ok = False
                    break
            if not ok or len(val) < 2:
                continue
            good, bad = [], []
            for v in sorted(val):
                vi = val[v]
                sh = len(vi & keep_ids) / len(vi)
                if sh <= APART:
                    bad.append(v)
                else:
                    good.append(v)                   # (half the kept one's or a few: kept, as it was)
            if not ok or not good or not bad:
                continue
            gone = {e["id"] for e, r in rows if r.get(path) in bad}
            near = _shared(path, keyed)                  # (of those alike, the one beside the key: the object's kind)
            if best is None or (len(gone), near, path) > (len(best[2]), best[3], best[0]):
                best = (path, good, gone, near)
        if best is None:
            continue
        path, good, gone, _ = best
        cond = f"{path} == {good[0]!r}" if len(good) == 1 else f"{path} in {sorted(good)!r}"
        w = str(evs[kn].get("when") or "").strip()
        evs[kn]["when"] = f"{w} and {cond}" if w else cond
        left |= gone
        said.append(f"{kn} narrowed to {cond}")
    return out, left, said


def merge_check(sides: list[tuple[str, object]], merged_kind, name: str, evs: list[dict]) -> dict:
    """The blunt invariant check of a merge: the events either side reads coded under the two kinds apart, and under
    the merged one (each event no structure takes, unexplained), each structure's invariant breaks counted
    (``score.blunt``, its reference the two apart). ``{apart, merged, ok, parts}``."""
    folds = [(n, folded(k, evs)) for n, k in sides]
    fm = folded(merged_kind, evs)
    ids = {e["id"] for _, f in folds for e in f["read"]} | {e["id"] for e in fm["read"]}
    pool = [e for e in evs if e["id"] in ids]
    index = {e["id"]: i for i, e in enumerate(pool)}

    def coded(fs: list[tuple[str, dict]]) -> list[tuple]:
        out = [x for n, f in fs for x in entries(n, f, index)]
        took = {x[0] for x in out}
        out += [sc.entry(index[e["id"]], float(e.get("time") or 0.0), family(e)) for e in pool if index[e["id"]] not in took]
        return out
    apart, together = coded(folds), coded([(name, fm)])
    ref = sc.reference(apart)
    ba, bm = sc.blunt(apart, ref), sc.blunt(together, ref)
    a = sum(ba["bad"].values()) + ba["unexplained"]
    m = sum(bm["bad"].values()) + bm["unexplained"]
    return {"apart": round(a, 1), "merged": round(m, 1), "ok": m <= a + max(1.0, 0.01 * len(pool)),
            "parts": bm["parts"], "events": len(pool)}


def relation_name(body: dict, other: str) -> str:
    n = re.sub(r"[^a-z0-9_-]", "_", other.lower()).strip("_-") or "named"
    n = n if n[0].isalpha() else f"n_{n}"
    n = n.replace("-", "_")
    taken = set(body.get("fields") or {}) | set(body.get("relations") or {})
    base, i = (f"{n}_ref", 2) if n in taken else (n, 2)
    n = base
    while n in taken:
        n, i = f"{base}{i}", i + 1
    return n


def related(body: dict, other: str, card: str, stamp: str) -> tuple[dict, str]:
    """``body`` with a relation to ``other``'s objects named by its own key (the same id): a field holding it on each
    kind of event, the relation (no precedence) with its role, its cardinality and stamped inferred."""
    from . import draft as dr
    out = hl.body_of(hl.dump(body))
    kf = hl.key_fields(out)[0]
    name = relation_name(out, other)
    for ev in (out.get("events") or {}).values():
        if isinstance(ev, dict) and isinstance(ev.get(kf), str):
            ev[name] = dr.texted(ev[kf])
    out.setdefault("fields", {})[name] = None
    out.setdefault("relations", {})[name] = {"materialization": other, "precedence": False, "role": "shares its id with",
                                             "cardinality": card, "inferred": stamp}
    return out, name


def cardinality(a: dict, b: dict) -> str:
    """Of the link from A's objects to B's by the same id: one each (1:1), as the ids are keys of both."""
    return "1:1"


def born_first(a: dict, b: dict) -> str:
    """Which of the two materializations' objects come first on most shared ids (``a`` or ``b``): the later one names the
    earlier (a rollout named by its run)."""
    ia = {str(k): it for k, it in a["fold"]["items"].items()}
    ib = {str(k): it for k, it in b["fold"]["items"].items()}
    first: dict = {}
    for f, side in ((a["fold"], "a"), (b["fold"], "b")):
        for e in f["read"]:
            k = f["obj"].get(e["id"])
            if k is not None:
                t = float(e.get("time") or 0.0)
                cur = first.setdefault((side, k), t)
                if t < cur:
                    first[(side, k)] = t
    c = Counter()
    for k in set(ia) & set(ib):
        x, y = first.get(("a", k)), first.get(("b", k))
        if x is not None and y is not None and x != y:
            c["a" if x < y else "b"] += 1
    return "a" if c["a"] >= c["b"] else "b"
