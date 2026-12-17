"""Reflection (design section 7): the metamodel is a graph in the same data model, read with the same steps.

``meta`` holds the metamodel of G; ``meta (Q)`` the same graph with each element counted over Q's slice::

    kind        n (members held), cut (in the start, not held), noun, step
    attribute   (inside its kind) scope, n (held members of the scope with a value), distinct
    value       (inside its attribute) scope, attr, n (held members of the scope with it), step: the scoped where
    relation    from -> kind, to -> kind; n (edges inside the slice), cut_out, cut_in, step
    next        (inside the kind it acts on) every applicable step: text, does (narrows, widens), keeps (exact)
    word, rendering

The containment schema is the relation ``inside`` between kinds. ``meta`` is a start, never a step inside a model
query, so it cannot feed back into the slice it describes."""

from __future__ import annotations

from collections import Counter, defaultdict

from . import meta
from .graph import Graph
from .picture import _value_step, follow_adds

WORDS = {"where": "narrows: keeps the members whose nearest tested member at or above them passes",
         "without": "narrows: removes the named members and what they contain",
         "during": "the query's one window: timed members outside it are not in the start",
         "at": "reads the query as of a moment",
         "between": "narrows: keeps the members on a path between two sets, and their contents",
         "follow": "widens: adds what a relation path reaches, with its contents",
         "as": "draws the slice"}
META_KINDS = ("metamodel", "kind", "attribute", "value", "relation", "next", "word", "rendering")


def meta_graph(g, inner=None) -> Graph:
    from .parse import RENDERINGS
    nodes = [{"id": "meta", "kind": "metamodel", "name": "metamodel", "attrs": {}}]
    contains, rels = [], []
    H = inner.slice.H if inner else frozenset(range(g.n))
    S0 = inner.ctx.S0 if inner else frozenset(range(g.n))

    def add(i, kind, name, parent, **attrs):
        nodes.append({"id": i, "kind": kind, "name": name, "attrs": attrs})
        contains.append([parent, i])

    held = Counter(g.kind[x] for x in H)
    start = Counter(g.kind[x] for x in S0)
    scopes = defaultdict(set)
    for x in range(g.n):
        scopes[g.kind[x]].add(g.scope(x))
    for k in sorted(g.by_kind, key=meta.order_of):
        kid = f"kind:{k}"
        noun = meta.noun_of(k)
        add(kid, "kind", k, "meta", noun=noun, n=held[k], cut=start[k] - held[k], step=noun)
        for p in sorted({g.kind[g.parent[x]] for x in g.by_kind[k] if g.parent[x] >= 0}):
            rels.append([kid, "inside", f"kind:{p}"])
        if held[k]:
            X = set(g.by_kind[k])
            keeps = sum(1 for x in H if any(c in X for c in g.chain(x)))
            add(f"next:{k}", "next", noun, kid, text=noun, does="narrows", keeps=keeps)
        for sc in sorted(scopes[k]):
            values, filled = defaultdict(Counter), Counter()
            for x in H:
                if g.kind[x] == k and g.scope(x) == sc:
                    for a in g.scope_attrs[sc]:
                        v = g.get(x, a)
                        if v is not None:
                            values[a][v if isinstance(v, (str, int, float, bool)) else str(v)] += 1
                            filled[a] += 1
            for a in sorted(g.scope_attrs[sc]):
                aid = f"attr:{k}:{sc}.{a}"
                add(aid, "attribute", a, kid, scope=sc, n=filled[a], distinct=len(values[a]))
                for v, n in sorted(values[a].items(), key=lambda t: str(t[0])):
                    add(f"value:{k}:{sc}.{a}={v}", "value", str(v), aid, scope=sc, attr=a, n=n,
                        step=_value_step(sc, a, v))
    inside, cut = Counter(), Counter()
    for x in H:
        for lab, y in g.out[x]:
            key = (lab, g.kind[x], g.kind[y])
            if y in H:
                inside[key] += 1
            elif y in S0:
                cut[key + ("out",)] += 1
        for lab, y in g.inn[x]:
            if y not in H and y in S0:
                cut[(lab, g.kind[y], g.kind[x], "in")] += 1
    for lab in sorted(g.labels):
        adds_out, _ = follow_adds(g, H, S0, lab, False)
        adds_in, _ = follow_adds(g, H, S0, lab, True)
        for (a, b) in sorted(g.label_kinds[lab]):
            rid = f"rel:{lab}:{a}->{b}"
            add(rid, "relation", lab, "meta", n=inside[(lab, a, b)], cut_out=cut[(lab, a, b, "out")],
                cut_in=cut[(lab, a, b, "in")], step=f"follow {lab}")
            rels.append([rid, "from", f"kind:{a}"])
            rels.append([rid, "to", f"kind:{b}"])
        if adds_out:
            a = sorted(g.label_kinds[lab])[0][0]
            add(f"next:{lab}:out", "next", f"follow {lab}", f"kind:{a}", text=f"follow {lab}", does="widens",
                keeps=len(adds_out))
        if adds_in:
            b = sorted(g.label_kinds[lab])[0][1]
            add(f"next:{lab}:in", "next", f"follow ^{lab}", f"kind:{b}", text=f"follow ^{lab}", does="widens",
                keeps=len(adds_in))
    for w, d in WORDS.items():
        add(f"word:{w}", "word", w, "meta", does=d)
    for r in RENDERINGS:
        add(f"rendering:{r}", "rendering", r, "meta", step=f"as {r}")
    return Graph(nodes, contains, rels, root="meta", timed=())


def union_graph(graphs):
    """The disjoint union of the graphs a group's parts start from (a model and its metamodel), with each graph's
    members' new numbers."""
    nodes, contains, rels, keys = [], [], [], {}
    for gi, g in enumerate(graphs):
        pre = "" if all(k not in keys for k in g.key) else f"{gi}:"
        for i in range(g.n):
            keys[pre + g.key[i]] = (gi, i)
            nodes.append({"id": pre + g.key[i], "kind": g.kind[i], "name": g.name[i], "attrs": g.attrs[i]})
            if g.parent[i] >= 0:
                contains.append([pre + g.key[g.parent[i]], pre + g.key[i]])
            for lab, j in g.out[i]:
                rels.append([pre + g.key[i], lab, pre + g.key[j]])
    timed = frozenset().union(*(g.timed for g in graphs))
    inv = {}
    for g in graphs:
        for k, v in g.inverses.items():
            inv.setdefault(k, set()).update(v)
    u = Graph(nodes, contains, rels, inverses=inv, timed=timed)
    maps = {id(g): {} for g in graphs}
    for k, (gi, i) in keys.items():
        maps[id(graphs[gi])][i] = u.index[k]
    return u, maps


def kinds_of(g) -> list[str]:
    return sorted(g.by_kind, key=meta.order_of)
