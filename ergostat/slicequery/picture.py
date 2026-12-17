"""The slice picture's data (design section 5): ``Pic(q)``, a function of the answer's slice ``(H, W)`` and its trail.
Every number is exact: a count over the held members, never over rows read (L10).

``picture`` is the data contract, part by part as section 5 defines it; ``view`` is the same data as the page draws it
(the containment opened to the items, each item a dot with the step that cut it, the boundary's stubs, the trail, the
time strip, the fields' commonest values), every name with the step a click on it appends (rule 3)."""

from __future__ import annotations

from collections import Counter, defaultdict

from . import meta
from .slice import context

BUCKETS = 24              # the time strip's buckets: a drawing option, shown, never feeding a number
DOTS = 2400               # a box's items drawn one dot each up to this many (else its area, its count said)
VALUES = 6                # a field's commonest values drawn (the rest said as "N more"; every count exact)


def follow_adds(g, H, S0, lab: str, inverse: bool):
    """Exactly what ``follow lab`` (or ``follow ^lab``) adds to H: the reached members' contents in S0, not held."""
    T = {y for x in H for (lb, y) in (g.inn[x] if inverse else g.out[x]) if lb == lab and y in S0}
    if not T:
        return set(), T
    add = set()
    for a, b in g.ranges(T):
        add.update(i for i in range(a, b) if i in S0 and i not in H)
    return add, T


def bucket_of(t: float, lo: float, hi: float, buckets: int) -> int:
    width = (hi - lo) / buckets if hi > lo else 1.0
    return min(buckets - 1, max(0, int((t - lo) / width)))


def picture(ans, buckets: int = BUCKETS) -> dict:
    g, H, W, S0 = ans.g, ans.slice.H, ans.slice.W, ans.ctx.S0
    ctx = context(g, H)
    held = Counter(g.kind[x] for x in H)
    vol: dict[int, Counter] = defaultdict(Counter)      # vol[a][k]: held members of kind k inside a, at any depth
    par = g.parent
    for x in H:
        p = par[x]
        k = g.kind[x]
        while p >= 0:
            vol[p][k] += 1
            p = par[p]
    tree = {a: {"kind": g.kind[a], "name": g.name[a], "held": a in H, "volume": dict(vol[a])}
            for a in (H | ctx) if vol[a]}
    tops = {}
    inside = Counter()
    for x in H:
        for lab, y in g.out[x]:
            if y in H:
                tx = tops.get(x) if x in tops else tops.setdefault(x, g.top(x))
                ty = tops.get(y) if y in tops else tops.setdefault(y, g.top(y))
                inside[(lab, g.kind[x], g.kind[y], tx, ty)] += 1
    rows, bundles = {}, Counter()
    for x in H:
        for inverse, edges in ((False, g.out[x]), (True, g.inn[x])):
            for lab, y in edges:
                if y in S0 and y not in H:
                    tx = tops.get(x) if x in tops else tops.setdefault(x, g.top(x))
                    bundles[(lab, "in" if inverse else "out", g.kind[x], tx, g.kind[y])] += 1
                    rows[(lab, inverse)] = rows.get((lab, inverse), 0) + 1
    boundary = []
    for (lab, inverse) in sorted(rows):
        adds, T = follow_adds(g, H, S0, lab, inverse)
        boundary.append({"relation": lab, "direction": "in" if inverse else "out", "edges": rows[(lab, inverse)],
                         "far_members": len(T - H), "adds": len(adds),
                         "adds_by_kind": dict(Counter(g.kind[a] for a in adds)),
                         "step": f"follow ^{lab}" if inverse else f"follow {lab}"})
    lo, hi = W
    hist = [0] * buckets
    for x in H:
        t = g.time[x]
        if t is not None:
            hist[bucket_of(t, lo, hi, buckets)] += 1
    trail = []
    for (_, a), (t1, b) in zip(ans.trail, ans.trail[1:]):
        trail.append({"step": t1,
                      "kept": dict(Counter(g.kind[x] for x in b.H & a.H)),
                      "cut": dict(Counter(g.kind[x] for x in a.H - b.H)),
                      "added": dict(Counter(g.kind[x] for x in b.H - a.H)),
                      "cut_by_top": dict(Counter(g.key[g.top(x)] for x in a.H - b.H)),
                      "added_by_top": dict(Counter(g.key[g.top(x)] for x in b.H - a.H)),
                      "window": list(b.W)})
    parent = {x: x for x in H}                          # separable parts (invariant 8): union-find over held edges

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for x in H:
        for _, y in g.out[x]:
            if y in H:
                parent[find(x)] = find(y)
    comps = Counter(find(x) for x in H)
    distinct = len({g.get(x, "event") for x in H if g.kind[x] == "event" and g.get(x, "event") is not None})
    return {"held": dict(held), "distinct_events": distinct, "context": sorted(ctx), "window": list(W), "tree": tree,
            "relations": [{"relation": k[0], "from_kind": k[1], "to_kind": k[2], "from": k[3], "to": k[4], "edges": n}
                          for k, n in sorted(inside.items())],
            "boundary": boundary,
            "bundles": [{"relation": k[0], "direction": k[1], "near_kind": k[2], "near": k[3], "far_kind": k[4],
                         "edges": n} for k, n in sorted(bundles.items())],
            "time": {"from": lo, "to": hi, "buckets": buckets, "counts": hist}, "steps": trail,
            "components": sorted(comps.values(), reverse=True), "notes": list(ans.ctx.notes)}


# ---- the page's drawing data ------------------------------------------------------------------------------------


def _noun_step(g, i: int) -> str:
    """The step a click on member i appends: its noun and its name, qualified when the bare name is ambiguous in the
    model (an item by its materialization, never its state: review 8)."""
    k = g.kind[i]
    names = g.qualified(i)
    nm = names[0]
    if k == "item" or len(g.named.get((k, nm), ())) > 1:
        nm = names[-1]
    return f"{meta.noun_of(k)} {_quoted(nm)}"


def _quoted(v) -> str:
    s = str(v)
    return s if s and all(c not in s for c in ' ,|();"=<>~!') and s.strip() == s else '"' + s.replace('"', "") + '"'


def _value_step(scope: str, attr: str, v) -> str:
    vt = str(v).lower() if isinstance(v, bool) else v
    return f"where {scope}.{attr} = {_quoted(vt)}"


def view(ans, pic: dict | None = None, buckets: int = BUCKETS, start_answer=None) -> dict:
    """What the page draws (the slice picture component's data): ``pic`` and, for the tops holding held members, their
    containment opened to the items (each a dot: held, cut by the last step, or cut before), the fields' commonest
    values, the time strip per box; the whole system small; every name with its step."""
    g, H, S0 = ans.g, ans.slice.H, ans.ctx.S0
    pic = pic or picture(ans, buckets)
    lo, hi = ans.slice.W
    trail = ans.trail
    first = trail[0][1].H
    # when each start member was cut: the index of the step that took it out (the last step: "by this step")
    cut_at: dict[int, int] = {}
    for i, ((_, a), (_, b)) in enumerate(zip(trail, trail[1:]), start=1):
        for x in a.H - b.H:
            cut_at[x] = i
        for x in b.H - a.H:
            cut_at.pop(x, None)
    last = len(trail) - 1
    ctx = context(g, H)
    shown = H | ctx
    # the boxes: each top below a root that holds held members, or is held, largest first
    tops: dict[int, Counter] = defaultdict(Counter)
    for x in H:
        tops[g.top(x)][g.kind[x]] += 1
    roots = sorted({r for r in (_root(g, t) for t in tops)}, key=lambda r: g.key[r])
    boxes = []
    for t in sorted(tops, key=lambda t: (-sum(tops[t].values()), g.key[t])):
        if g.kind[t] in ("materialization",) or any(g.children[t]):
            boxes.append(_box(g, ans, t, H, first, cut_at, last, lo, hi, buckets, tops[t]))
    parts = []
    for i in range(g.n):
        if g.parent[i] >= 0 and g.parent[g.parent[i]] < 0 and (i in first or i in H) and g.kind[i] in meta.PARTS:
            parts.append({"key": g.key[i], "kind": g.kind[i], "name": g.name[i], "held": i in H,
                          "cut": cut_at.get(i), "step": _noun_step(g, i)})
    mats = []
    for i in g.by_kind.get("materialization", ()):
        if i in first or i in shown:
            n_items = sum(1 for _ in _items_of(g, i, first))
            mats.append({"key": g.key[i], "name": g.name[i], "held": i in H, "context": i in ctx,
                         "items": n_items, "held_items": tops.get(i, Counter()).get("item", 0),
                         "volume": dict(tops.get(i, Counter())), "step": _noun_step(g, i)})
    steps = []
    prefix = trail[0][0]
    for k, (text, sl) in enumerate(trail):
        if k:
            prefix = f"{prefix} | {text}"
        d = pic["steps"][k - 1] if k else None
        steps.append({"step": text, "query": prefix, "held": dict(Counter(g.kind[x] for x in sl.H)),
                      "total": len(sl.H), **({"cut": d["cut"], "added": d["added"]} if d else {})})
    bundles_by = defaultdict(list)
    for b in pic["bundles"]:
        bundles_by[(b["relation"], b["direction"])].append(
            {"near_kind": b["near_kind"], "near": g.key[b["near"]], "near_name": g.name[b["near"]], "far_kind": b["far_kind"],
             "edges": b["edges"]})
    boundary = [{**b, "bundles": bundles_by[(b["relation"], b["direction"])]} for b in pic["boundary"]]
    inside = [{**r, "from": g.key[r["from"]], "to": g.key[r["to"]], "from_name": g.name[r["from"]],
               "to_name": g.name[r["to"]]} for r in pic["relations"]]
    return {
        "shape": "slice", "panel": "slice-picture", "engine": "slice",
        "query": ans.query.text, "now": ans.now, "window": [lo, hi],
        "held": pic["held"], "total": len(H), "distinct_events": pic["distinct_events"],
        "start_total": len(first), "kinds": [k for k in meta.KINDS if k in pic["held"]] +
        sorted(k for k in pic["held"] if k not in meta.KINDS),
        "nouns": {k: meta.noun_of(k) for k in meta.KINDS},
        "context": [{"key": g.key[c], "kind": g.kind[c], "name": g.name[c]} for c in sorted(ctx)],
        "roots": [{"key": g.key[r], "kind": g.kind[r], "name": g.name[r], "held": r in H} for r in roots],
        "boxes": boxes, "parts": parts, "materializations": mats,
        "relations": inside, "boundary": boundary, "time": pic["time"], "steps": steps,
        "components": {"count": len(pic["components"]), "largest": pic["components"][:12]}, "notes": pic["notes"],
    }


def _root(g, i: int) -> int:
    while g.parent[i] >= 0:
        i = g.parent[i]
    return i


def _items_of(g, m: int, among):
    for i in range(m, g.end[m]):
        if g.kind[i] == "item" and i in among:
            yield i


def _box(g, ans, t: int, H, first, cut_at, last, lo, hi, buckets, vol: Counter) -> dict:
    """A top's box: its states (or its items, without states), each with its items as dots, its time strip; its
    schema's counts; its items' fields' commonest values (each a step)."""
    rows = []
    kids = g.children[t]
    states = [c for c in kids if g.kind[c] == "state"]
    hist = [0] * buckets
    distinct = set()
    for x in range(t, g.end[t]):
        if x in H and g.time[x] is not None:
            hist[bucket_of(g.time[x], lo, hi, buckets)] += 1
            if g.kind[x] == "event" and g.get(x, "event") is not None:
                distinct.add(g.get(x, "event"))

    def row(c: int | None, label: str, members) -> dict:
        its = [i for i in members if i in first or i in H]
        held = sum(1 for i in its if i in H)
        r = {"key": g.key[c] if c is not None else None, "name": label, "held": held, "items": len(its),
             "step": _noun_step(g, c) if c is not None else None, "state_held": c in H if c is not None else None}
        h = [0] * buckets
        for i in its:
            if i in H:
                for x in range(i + 1, g.end[i]):
                    if x in H and g.time[x] is not None:
                        h[bucket_of(g.time[x], lo, hi, buckets)] += 1
        r["time"] = h
        if len(its) <= DOTS:
            r["dots"] = [[g.name[i], 0 if i in H else (1 if cut_at.get(i) == last else 2), _noun_step(g, i)]
                         for i in sorted(its, key=lambda i: (i not in H, g.key[i]))]
        return r
    if states:
        for s in states:
            rows.append(row(s, g.name[s], [i for i in g.children[s] if g.kind[i] == "item"]))
    items_direct = [i for i in kids if g.kind[i] == "item"]
    if items_direct:
        rows.append(row(None, "(no state)" if states else "items", items_direct))
    fields = _fields(g, t, H)
    return {"key": g.key[t], "kind": g.kind[t], "name": g.name[t], "held": t in H, "step": _noun_step(g, t),
            "volume": dict(vol), "distinct_events": len(distinct), "rows": rows, "time": hist,
            "schema": {k: sum(1 for c in kids if g.kind[c] == k and c in H) for k in ("state", "field", "eventkind")},
            "fields": fields}


def _fields(g, t: int, H) -> list[dict]:
    """The held items' fields of this materialization, each its commonest values with their exact counts (the counts
    over every held item of it), each value a step that keeps exactly that count of its scope (review 3)."""
    if g.kind[t] != "materialization":
        return []
    scope = g.name[t]
    vals: dict[str, Counter] = defaultdict(Counter)
    for i in range(t, g.end[t]):
        if g.kind[i] == "item" and i in H:
            for a, v in g.attrs[i].items():
                if a in ("materialization", "first", "last") or isinstance(v, (dict, list)) or v is None:
                    continue
                vals[a][v] += 1
    out = []
    for a in sorted(vals, key=lambda a: (a != "state", a)):
        c = vals[a]
        top = sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0])))
        out.append({"name": a, "distinct": len(c), "n": sum(c.values()),
                    "values": [[str(v).lower() if isinstance(v, bool) else v, n, _value_step(scope, a, v)]
                               for v, n in top[:VALUES]],
                    "more": max(0, len(top) - VALUES)})
    return out
