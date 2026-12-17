"""The slice picture's data (design section 5): a defined function of the answer (the held members, the window and the
trail). Every number is exact: a count over the held members, never over rows read."""
from __future__ import annotations

from collections import Counter, defaultdict

from . import core


def top(g, x):
    """The member just below x's root (a part, a materialization), or x itself when it is a root *(review 6)*."""
    cur = x
    while g.parents[cur] and g.parents[g.parents[cur][0]]:
        cur = g.parents[cur][0]
    return cur


def follow_adds(g, H, S0, lab, inverse):
    """Exactly what `follow lab` (or `follow ^lab`) adds to H: the reached members' contents in S0, not held."""
    T = {y for x in H for (l, y) in (g.inn[x] if inverse else g.out[x]) if l == lab and y in S0}
    return (S0 & g.down(T)) - H, T


def picture(ans, buckets=24):
    g, H, W, S0 = ans.ctx.g, ans.slice.H, ans.slice.W, ans.ctx.S0
    ctx = core.context(g, H)
    held = Counter(g.kind[x] for x in H)
    vol = defaultdict(Counter)                          # vol[a][k]: held members of kind k inside a, at any depth
    for x in H:
        cur = x
        while g.parents[cur]:
            cur = g.parents[cur][0]
            vol[cur][g.kind[x]] += 1
    tree = {a: {"kind": g.kind[a], "name": g.name[a], "held": a in H,
                "children": sorted(c for c in g.children[a] if c in H or c in ctx), "volume": dict(vol[a])}
            for a in (H | ctx) if vol[a]}
    tops = {x: top(g, x) for x in H}
    inside = Counter()
    for x in H:
        for lab, y in g.out[x]:
            if y in H:
                inside[(lab, g.kind[x], g.kind[y], tops[x], tops[y])] += 1
    rows, bundles = {}, Counter()
    for x in H:
        for inverse, edges in ((False, g.out[x]), (True, g.inn[x])):
            for lab, y in edges:
                if y in S0 and y not in H:
                    bundles[(lab, "in" if inverse else "out", g.kind[x], tops[x], g.kind[y])] += 1
                    rows.setdefault((lab, inverse), None)
    boundary = []
    for (lab, inverse) in sorted(rows):
        adds, T = follow_adds(g, H, S0, lab, inverse)
        edges = sum(1 for x in H for (l, y) in (g.inn[x] if inverse else g.out[x]) if l == lab and y in S0 and y not in H)
        boundary.append({"relation": lab, "direction": "in" if inverse else "out", "edges": edges,
                         "far_members": len(T - H), "adds": len(adds), "adds_by_kind": dict(Counter(g.kind[a] for a in adds)),
                         "step": f"follow ^{lab}" if inverse else f"follow {lab}"})
    lo, hi = W                                          # the window is always bounded: the axis is the query's
    width = (hi - lo) / buckets if hi > lo else 1.0
    hist = [0] * buckets
    for x in H:
        t = g.time(x)
        if t is not None:
            hist[min(buckets - 1, max(0, int((t - lo) / width)))] += 1
    steps = []
    for (t0, a), (t1, b) in zip(ans.trail, ans.trail[1:]):
        steps.append({"step": t1,
                      "kept": dict(Counter(g.kind[x] for x in b.H & a.H)),
                      "cut": dict(Counter(g.kind[x] for x in a.H - b.H)),
                      "added": dict(Counter(g.kind[x] for x in b.H - a.H))})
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
    return {"held": dict(held), "distinct_events": distinct, "context": sorted(ctx), "window": W, "tree": tree,
            "relations": [{"relation": k[0], "from_kind": k[1], "to_kind": k[2], "from": k[3], "to": k[4], "edges": n}
                          for k, n in sorted(inside.items())],
            "boundary": boundary,
            "bundles": [{"relation": k[0], "direction": k[1], "near_kind": k[2], "near": k[3], "far_kind": k[4],
                         "edges": n} for k, n in sorted(bundles.items())],
            "time": {"from": lo, "to": hi, "buckets": buckets, "counts": hist}, "steps": steps,
            "components": sorted(comps.values(), reverse=True), "notes": list(ans.ctx.notes)}
