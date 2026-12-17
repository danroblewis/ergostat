"""The data model (design section 2): a typed, temporal property graph

    G = (N, kind, name, A, parent, R, time)

Members are numbered 0..n-1 in the containment forest's preorder (roots, then each member's contents, both in the
order of their ids), so a member's contents are exactly the numbers ``i .. end[i] - 1``: ``down(X)`` is a union of
ranges, and ``x`` is inside ``a`` iff ``a <= x < end[a]``. Each member keeps its id (``key``: ``stock.leads-wanted``,
``item.lead/x``, ``event.lead/x#EV``), the one default order of rows (audit 22).

- ``kind[i]``, ``name[i]``; ``attrs[i]`` its stored attributes (a missing one is unknown, as SQL's null); ``id``,
  ``name`` and ``kind`` are attributes of every member, a stored field of the same name read first (review 8);
- ``scope(i)``: the kind, except an item's, which is its materialization's name; ``scope_attrs[s]`` what that scope
  declares (fixed by G: never by a slice, so ``where``'s tests are fixed sets);
- ``parent[i]`` its one container (-1 at a root); containment is a forest, and a second container is refused;
- ``out[i]`` / ``inn[i]``: the relation edges ``(label, other)``;
- ``time[i]``: defined exactly on the timed kinds (meta.TIMED, and what a graph declares timed)."""

from __future__ import annotations

from collections import defaultdict

from . import meta

GENERIC = ("id", "name", "kind")


class Graph:
    def __init__(self, nodes, contains, relations, inverses=None, root=None, timed=meta.TIMED, own=None):
        """``nodes``: ``{id, kind, name, attrs}``; ``contains``: ``[container id, content id]``; ``relations``:
        ``[from id, label, to id]``; ``inverses``: an inverse name -> the labels it inverts; ``own``: what else the
        builder knows (the store's notes, the system's name)."""
        raw = {}
        for nd in nodes:
            raw[nd["id"]] = nd
        par: dict[str, str] = {}
        kids: dict[str, list] = defaultdict(list)
        for a, b in contains:
            if b in par and par[b] != a:
                raise ValueError(f"{b} has two containers ({par[b]}, {a}): containment is a forest")
            if b in par:
                continue
            par[b] = a
            kids[a].append(b)
        order: list[str] = []                          # the preorder: roots by id, each member's contents by id
        stack = sorted((k for k in raw if k not in par), reverse=True)
        while stack:
            k = stack.pop()
            order.append(k)
            stack.extend(sorted(kids.get(k, ()), reverse=True))
        if len(order) != len(raw):
            raise ValueError("containment has a cycle")
        self.n = n = len(order)
        self.index = {k: i for i, k in enumerate(order)}
        self.key = order
        self.kind = [raw[k]["kind"] for k in order]
        self.name = [str(raw[k].get("name", k)) for k in order]
        self.attrs = [dict(raw[k].get("attrs") or {}) for k in order]
        self.timed = frozenset(timed)
        self.time = [(a.get("time") if kd in self.timed else None) for kd, a in zip(self.kind, self.attrs)]
        self.parent = [self.index[par[k]] if k in par else -1 for k in order]
        self.children: list[list[int]] = [[] for _ in range(n)]
        for i, p in enumerate(self.parent):
            if p >= 0:
                self.children[p].append(i)
        self.end = list(range(1, n + 1))               # the end of each member's range of contents
        for i in range(n - 1, -1, -1):
            if self.children[i]:
                self.end[i] = self.end[self.children[i][-1]]
        self.out: list[list[tuple[str, int]]] = [[] for _ in range(n)]
        self.inn: list[list[tuple[str, int]]] = [[] for _ in range(n)]
        self.labels: set[str] = set()
        self.label_kinds: dict[str, set] = defaultdict(set)
        for a, lab, b in relations:
            ia, ib = self.index.get(a), self.index.get(b)
            if ia is None or ib is None:
                continue
            self.out[ia].append((lab, ib))
            self.inn[ib].append((lab, ia))
            self.labels.add(lab)
            self.label_kinds[lab].add((self.kind[ia], self.kind[ib]))
        self.inverses = {k: set(v) for k, v in (inverses or {}).items()}
        self.roots = [i for i in range(n) if self.parent[i] < 0]
        self.root = self.index.get(root) if root is not None else (self.roots[0] if self.roots else None)
        self.by_kind: dict[str, list[int]] = defaultdict(list)
        for i in sorted(range(n), key=lambda i: order[i]):
            self.by_kind[self.kind[i]].append(i)
        self._scope = [self._scope_of(i) for i in range(n)]
        self.scope_attrs: dict[str, set] = defaultdict(set)
        for i in range(n):
            self.scope_attrs[self._scope[i]].update(self.attrs[i])
        for s in list(self.scope_attrs):
            self.scope_attrs[s].update(GENERIC)
        self.kind_attrs: dict[str, set] = defaultdict(set)
        for i in range(n):
            self.kind_attrs[self.kind[i]] |= self.scope_attrs[self._scope[i]]
        self.named: dict[tuple[str, str], list[int]] = defaultdict(list)   # (kind, a name or qualified name) -> members
        for i in range(n):
            for nm in self.qualified(i):
                self.named[(self.kind[i], nm)].append(i)
        self.own = dict(own or {})

    # ---- a member's own attributes ------------------------------------------------------------------------------
    def get(self, i: int, a: str):
        at = self.attrs[i]
        if a in at:                                    # a stored field of the same name first (review 8)
            return at[a]
        if a == "id":
            return self.key[i]
        if a == "name":
            return self.name[i]
        if a == "kind":
            return self.kind[i]
        return None

    def _scope_of(self, i: int) -> str:
        if self.kind[i] != "item":
            return self.kind[i]
        p = self.parent[i]
        while p >= 0:
            if self.kind[p] == "materialization":
                return self.name[p]
            p = self.parent[p]
        return "item"

    def scope(self, i: int) -> str:
        """An item's scope is its materialization (its fields are that materialization's); any other member's its kind."""
        return self._scope[i]

    def qualified(self, i: int) -> list[str]:
        """A member's names: its name, and its name qualified by what never changes: an item by its materialization
        (never its state, which moves: review 8), anything else by its container (``lead.read``) below a root."""
        if self.kind[i] == "item":
            return [self.name[i], f"{self._scope[i]}.{self.name[i]}"]
        out = [self.name[i]]
        p = self.parent[i]
        if p >= 0 and self.parent[p] >= 0:
            out.append(f"{self.name[p]}.{self.name[i]}")
        return out

    def chain(self, i: int):
        """i and its containers, nearest first."""
        while i >= 0:
            yield i
            i = self.parent[i]

    def inside(self, x: int, a: int) -> bool:
        """Whether x is a or inside a."""
        return a <= x < self.end[a]

    def down(self, xs) -> set[int]:
        """xs and everything they contain."""
        out: set[int] = set()
        last = -1
        for x in sorted(xs):
            if x < last:
                continue                               # inside one already taken
            e = self.end[x]
            out.update(range(x, e))
            last = e
        return out

    def ranges(self, xs) -> list[tuple[int, int]]:
        """down(xs) as sorted, disjoint ranges [a, b)."""
        out: list[tuple[int, int]] = []
        last = -1
        for x in sorted(xs):
            if x < last:
                continue
            out.append((x, self.end[x]))
            last = self.end[x]
        return out

    def extent(self) -> tuple[float, float]:
        """The record's time extent in G: the window when the page gives none (one axis for every picture: review 6)."""
        ts = [t for t in self.time if t is not None]
        return (min(ts), max(ts)) if ts else (0.0, 0.0)

    def top(self, i: int) -> int:
        """The member just below i's root (a part, a materialization), or i itself when it is a root (review 6)."""
        cur = i
        while self.parent[cur] >= 0 and self.parent[self.parent[cur]] >= 0:
            cur = self.parent[cur]
        return cur

    def select(self, kind: str, names=()) -> set[int]:
        """X_G: the members of G of the kind, named by any of their names (qualified or not): over G, not a slice."""
        if not names:
            return set(self.by_kind.get(kind, ()))
        out: set[int] = set()
        for nm in names:
            out.update(self.named.get((kind, nm), ()))
        return out
