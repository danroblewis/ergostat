"""The data model (design section 2): a typed, temporal property graph.

G = (N, kind, name, attrs, C, R, time)
  N        members (nodes), each of one kind
  C        containment edges (container, content): a forest. The record is held as entries: an event folded into two
           items is two members, one inside each, with the event's id as the attribute `event`
  R        relation edges (source, label, target), each label declared in the metamodel with its two kinds
  time     a timestamp for the timed kinds (event, move, reading); the others are untimed
"""
from __future__ import annotations

import json
from collections import defaultdict

GENERIC = ("id", "name", "kind")          # every kind has these (the generic attributes)
TIMED_ATTR = "time"


class Graph:
    def __init__(self, nodes, contains, relations, inverses=None, root=None):
        self.kind, self.name, self.attrs = {}, {}, {}
        self.order = []                              # members in id order: the one default order (finding 22)
        for n in nodes:
            i = n["id"]
            self.kind[i], self.name[i], self.attrs[i] = n["kind"], n["name"], dict(n.get("attrs") or {})
        self.order = sorted(self.kind)
        self.parents, self.children = defaultdict(list), defaultdict(list)
        for a, b in contains:
            if self.parents[b]:
                raise ValueError(f"{b} has two containers ({self.parents[b][0]}, {a}): containment is a forest")
            self.parents[b].append(a)
            self.children[a].append(b)
        self.out, self.inn = defaultdict(list), defaultdict(list)
        self.labels = set()
        self.label_kinds = defaultdict(set)          # label -> {(source kind, target kind)}
        for a, lab, b in relations:
            self.out[a].append((lab, b))
            self.inn[b].append((lab, a))
            self.labels.add(lab)
            self.label_kinds[lab].add((self.kind[a], self.kind[b]))
        self.inverses = dict(inverses or {})         # an inverse name -> the labels it inverts (a set)
        self.roots = [i for i in self.order if not self.parents[i]]
        self.by_kind = defaultdict(list)
        for i in self.order:
            self.by_kind[self.kind[i]].append(i)
        # the attributes each scope declares (a kind, or for items their materialization): fixed by G, never by a
        # slice, so where's tests are fixed sets (L2, L4, L5) *(review 3)*
        self.scope_attrs = defaultdict(set)
        for i in self.order:
            self.scope_attrs[self.scope(i)].update(self.attrs[i])
        for k in self.scope_attrs:
            self.scope_attrs[k].update(GENERIC)
        self.kind_attrs = defaultdict(set)              # by kind (the union over scopes): for meta's attribute list
        for i in self.order:
            self.kind_attrs[self.kind[i]] |= self.scope_attrs[self.scope(i)]
        # the containment schema: which kinds contain which (the metamodel's forest, read from G)
        self.kind_parents = defaultdict(set)
        for b, ps in self.parents.items():
            for a in ps:
                self.kind_parents[self.kind[b]].add(self.kind[a])
        self.root = root or (self.roots[0] if self.roots else None)

    # ---- the member's own attributes ---------------------------------------------------------------------
    def get(self, i, a):
        if a == "id":
            return i
        if a == "name":
            return self.name[i]
        if a == "kind":
            return self.kind[i]
        return self.attrs[i].get(a)

    def time(self, i):
        return self.attrs[i].get(TIMED_ATTR)

    def scope(self, i):
        """An item's scope is its materialization (its fields are that materialization's); any other member's, its kind."""
        if self.kind[i] != "item":
            return self.kind[i]
        cur = i
        while self.parents[cur]:
            cur = self.parents[cur][0]
            if self.kind[cur] == "materialization":
                return self.name[cur]
        return "item"

    def qualified(self, i):
        """A member's names: its name, and its name qualified by what never changes: an item by its materialization
        (never its state, which moves: review 8), anything else by its container (lead.read)."""
        if self.kind[i] == "item":
            return [self.name[i], f"{self.scope(i)}.{self.name[i]}"]
        out = [self.name[i]]
        if self.parents[i] and self.parents[self.parents[i][0]]:
            out.append(f"{self.name[self.parents[i][0]]}.{self.name[i]}")
        return out

    def down(self, xs):
        """xs and everything they contain, in G."""
        out, stack = set(), list(xs)
        while stack:
            x = stack.pop()
            if x not in out:
                out.add(x)
                stack.extend(self.children[x])
        return out

    def extent(self):
        """The record's time extent in G: the window's bounds when the page gives none (a fixed axis: review 6)."""
        ts = [t for i in self.order if (t := self.time(i)) is not None]
        return (min(ts), max(ts)) if ts else (0.0, 0.0)

    # ---- closures in the containment DAG -------------------------------------------------------------------
    def up(self, xs, within):
        """Every ancestor of xs (xs included) inside `within`, walking only through members of `within`."""
        seen, stack = set(), [x for x in xs if x in within]
        while stack:
            x = stack.pop()
            if x in seen:
                continue
            seen.add(x)
            stack.extend(p for p in self.parents[x] if p in within and p not in seen)
        return seen

    def rel_edges(self, i, inverse=False):
        return self.inn[i] if inverse else self.out[i]


def load(path):
    d = json.load(open(path))
    inv = defaultdict(set)
    for m, s in d["schema"].items():
        for r, spec in s["relations"].items():
            if spec.get("inverse"):
                inv[spec["inverse"]].add(r)
    for n in d["nodes"]:                               # the record's "kind of event" is `eventkind`: `kinds` is meta's
        if n["kind"] == "kind":
            n["kind"] = "eventkind"
    return Graph(d["nodes"], d["contains"], d["relations"], inverses=inv, root=d["root"])
