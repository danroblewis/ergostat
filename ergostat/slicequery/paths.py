"""Path expressions and what lies between (design 3.1, 3.2).

A path expression is a regular expression over relation labels, their inverses (``^l``) and containment (``contains``
down, ``in`` up)::

    path  = seq ("," seq)*            alternation
    seq   = unary ("/" unary)*        concatenation
    unary = atom ["*" | "+" | "?" | "{n}" | "{n,}" | "{n,m}"]
    atom  = LABEL | "^" LABEL | INVERSE-NAME | SCOPE "." LABEL | "contains" | "in" | "(" path ")"

It becomes an NFA (Thompson), and the graph times the NFA is searched breadth-first from ``sources x {start}``
(Mendelzon and Wood 1995): a member is reached when some (member, final state) pair is reached by at least one edge.
Endpoint semantics: exact, ``O((|N| + |R|) |Q|)``, each (member, state) pair visited once, so no hop limit is needed
and none is applied. ``r{n,m}`` is n required copies of r's automaton then m - n optional ones; m < n matches nothing
and says so (review 4).

``between`` keeps the members on a simple path between two sets in the undirected relation graph, each end member
taken with its contents as one node (a quotient), decided for all pairs at once by the blocks (biconnected
components) on the path between two virtual ends in the block-cut tree (Hopcroft and Tarjan 1973)."""

from __future__ import annotations

import re
from collections import deque

TOKEN = re.compile(r"\s*(\{\d+(?:,\d*)?\}|[(),/*+?^]|[A-Za-z_][\w.\-]*)")
CONTAIN = "contains"


class PathError(ValueError):
    pass


def tokens(text: str) -> list[str]:
    out, pos, text = [], 0, text.strip()
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise PathError(f"cannot read the path at {text[pos:]!r}")
        out.append(m.group(1))
        pos = m.end()
    return out


class NFA:
    """States are ints; ``trans[s]`` a list of ``(atom, t)``, atom None for an empty move; an atom is
    ``(label, inverse, scope)``."""

    def __init__(self):
        self.trans: list[list] = []

    def new(self) -> int:
        self.trans.append([])
        return len(self.trans) - 1

    def edge(self, a: int, atom, b: int) -> None:
        self.trans[a].append((atom, b))


def parse(text: str, g):
    """The expression's NFA: ``(nfa, start, final, atoms used, notes)``. One that cannot be read reaches nothing, with
    a note: a query never refuses (review 5)."""
    try:
        return _parse(text, g)
    except PathError as e:
        nfa = NFA()
        s, f = nfa.new(), nfa.new()
        return nfa, s, f, set(), [f"{e}: the path reaches nothing"]


def resolve(name: str, inverse: bool, g) -> list[tuple]:
    if name in (CONTAIN, "in"):
        return [(CONTAIN, inverse != (name == "in"), None)]
    if name in g.labels:
        return [(name, inverse, None)]
    if name in g.inverses:                             # a declared inverse name: the union of what it inverts
        return [(lab, not inverse, None) for lab in sorted(g.inverses[name])]
    if "." in name:                                    # SCOPE.REL: the edges whose source is of that scope (review 5)
        q, lab = name.rsplit(".", 1)
        if lab in g.labels:
            return [(lab, inverse, q)]
    return [(name, inverse, None)]                     # a name the model lacks: reaches nothing (said by the caller)


def _parse(text: str, g):
    toks, pos = tokens(text), [0]
    nfa, notes, used = NFA(), [], set()

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def take(t=None):
        tok = peek()
        if tok is None or (t and tok != t):
            raise PathError(f"expected {t or 'a relation'} in the path {text!r}")
        pos[0] += 1
        return tok

    def frag(atoms):
        s, f = nfa.new(), nfa.new()
        for a in atoms:
            nfa.edge(s, a, f)
            used.add(a)
        return s, f

    def atom():
        tok = take()
        if tok == "(":
            fr = alt()
            take(")")
            return fr
        if tok == "^":
            return frag(resolve(take(), True, g))
        if tok in ("*", "+", "?", ",", "/", ")") or tok.startswith("{"):
            raise PathError(f"unexpected {tok!r} in the path {text!r}")
        return frag(resolve(tok, False, g))

    def unary():
        begin = pos[0]
        s, f = atom()
        op = peek()
        if op in ("*", "+", "?"):
            take()
            if op in ("*", "+"):
                nfa.edge(f, None, s)
            if op in ("*", "?"):
                nfa.edge(s, None, f)
            return s, f
        if op and op.startswith("{"):
            take()
            body = op[1:-1]
            if "," in body:
                a, b = body.split(",", 1)
                lo, hi = int(a), (int(b) if b != "" else None)
            else:
                lo = hi = int(body)
            after = pos[0]

            def copy():                                # a fresh copy of the atom's fragment
                pos[0] = begin
                fr = atom()
                pos[0] = after
                return fr
            S, F = nfa.new(), nfa.new()
            if hi is not None and hi < lo:
                notes.append(f"{{{lo},{hi}}}: at most {hi} is fewer than at least {lo}; it matches nothing")
                return S, F
            cur = S
            for _ in range(lo):
                a, b = copy()
                nfa.edge(cur, None, a)
                cur = b
            nfa.edge(cur, None, F)
            if hi is None:
                a, b = copy()
                nfa.edge(cur, None, a)
                nfa.edge(b, None, a)
                nfa.edge(b, None, F)
            else:
                for _ in range(hi - lo):
                    a, b = copy()
                    nfa.edge(cur, None, a)
                    nfa.edge(b, None, F)
                    cur = b
            return S, F
        return s, f

    def seq():
        s, f = unary()
        while peek() == "/":
            take()
            s2, f2 = unary()
            nfa.edge(f, None, s2)
            f = f2
        return s, f

    def alt():
        s, f = seq()
        if peek() != ",":
            return s, f
        S, F = nfa.new(), nfa.new()
        nfa.edge(S, None, s)
        nfa.edge(f, None, F)
        while peek() == ",":
            take()
            s2, f2 = seq()
            nfa.edge(S, None, s2)
            nfa.edge(f2, None, F)
        return S, F

    if not toks:
        raise PathError("an empty path")
    s, f = alt()
    if peek() is not None:
        raise PathError(f"unexpected {peek()!r} in the path {text!r}")
    return nfa, s, f, used, notes


def _closures(trans) -> list[frozenset]:
    out = []
    for q0 in range(len(trans)):
        seen, stack = {q0}, [q0]
        while stack:
            q = stack.pop()
            for a, t in trans[q]:
                if a is None and t not in seen:
                    seen.add(t)
                    stack.append(t)
        out.append(frozenset(seen))
    return out


def step_edges(g, x: int, atom, allowed) -> list[int]:
    lab, inverse, qual = atom
    if lab == CONTAIN:
        if inverse:
            p = g.parent[x]
            return [p] if p >= 0 and p in allowed else []
        return [y for y in g.children[x] if y in allowed]
    ys = [y for (lb, y) in (g.inn[x] if inverse else g.out[x]) if lb == lab and y in allowed]
    if qual:                                           # the edge's source (x forward, y backward) is of scope Q
        ok = lambda m: g.scope(m) == qual or g.kind[m] == qual   # noqa: E731
        ys = [y for y in ys if ok(y if inverse else x)]
    return ys


def reach(g, nfa, start: int, final: int, sources, allowed, backward: bool = False, nonempty: bool = False) -> set:
    """The (member, state) pairs reached from ``sources x {start}`` (forward), or co-reached to ``sources x {final}``
    (backward), walking only through ``allowed``; with ``nonempty``, only the pairs reached by at least one edge."""
    if backward:
        rev = [[] for _ in nfa.trans]
        for q, ts in enumerate(nfa.trans):
            for a, t in ts:
                rev[t].append(((a[0], not a[1], a[2]) if a else None, q))
        trans, s0 = rev, final
    else:
        trans, s0 = nfa.trans, start
    clo = _closures(trans)
    start_pairs = {(x, q) for x in sources if x in allowed for q in clo[s0]}
    after: set = set()
    queue = deque(start_pairs)
    while queue:
        x, q = queue.popleft()
        for a, t in trans[q]:
            if a is None:
                continue
            for y in step_edges(g, x, a, allowed):
                for t2 in clo[t]:
                    if (y, t2) not in after:
                        after.add((y, t2))
                        queue.append((y, t2))
    return after if nonempty else start_pairs | after


def endpoints(g, text: str, sources, allowed):
    """``E+_r[sources]``: the members a non-empty walk from a source reaches in a final state (``follow`` adds what a
    relation reaches, never the slice itself by the empty walk: review 1); with the atoms used and the notes."""
    nfa, s, f, used, notes = parse(text, g)
    pairs = reach(g, nfa, s, f, sources, allowed, nonempty=True)
    return {x for x, q in pairs if q == f}, used, notes


def along(g, text: str, A, B, H):
    """The members on a walk in G[H] from A to B whose labels spell a word of L(r): forward reachability from A in the
    product, intersected with backward reachability from B (each pair on some accepting walk)."""
    nfa, s, f, used, notes = parse(text, g)
    fwd = reach(g, nfa, s, f, A, H)
    bwd = reach(g, nfa, s, f, B, H, backward=True)
    return {x for (x, q) in fwd if (x, q) in bwd}, used, notes


def on_simple_paths(adj: dict, s, t) -> set:
    """The vertices on some simple s-t path of an undirected graph: the blocks (biconnected components) on the path
    from s to t in the block-cut tree (Hopcroft and Tarjan 1973; Diestel, ch. 3). Iterative, O(V + E)."""
    if s not in adj or t not in adj:
        return set()
    index, low, blocks, estack, counter = {s: 0}, {s: 0}, [], [], 1
    it = [(s, None, iter(adj[s]))]
    while it:
        v, parent, nbrs = it[-1]
        advanced = False
        for w in nbrs:
            if w == parent:
                continue
            if w not in index:
                estack.append((v, w))
                index[w] = low[w] = counter
                counter += 1
                it.append((w, v, iter(adj[w])))
                advanced = True
                break
            if index[w] < index[v]:
                estack.append((v, w))
                low[v] = min(low[v], index[w])
        if advanced:
            continue
        it.pop()
        if parent is not None:
            low[parent] = min(low[parent], low[v])
            if low[v] >= index[parent]:                 # parent separates v's subtree: one block
                comp = set()
                while True:
                    e = estack.pop()
                    comp.update(e)
                    if e == (parent, v):
                        break
                blocks.append(comp)
    if t not in index:
        return set()
    member_blocks: dict = {}
    for k, b in enumerate(blocks):
        for v in b:
            member_blocks.setdefault(v, []).append(k)
    prev, queue, seen = {}, [("v", s)], {("v", s)}
    while queue:                                       # breadth-first in the block-cut tree from s to t
        nxt = []
        for node in queue:
            kind, val = node
            ns = [("b", k) for k in member_blocks.get(val, [])] if kind == "v" else [("v", v) for v in blocks[val]]
            for m in ns:
                if m not in seen:
                    seen.add(m)
                    prev[m] = node
                    nxt.append(m)
        queue = nxt
    out, cur = set(), ("v", t)
    if cur not in prev:
        return set()
    while cur != ("v", s):
        if cur[0] == "b":
            out |= blocks[cur[1]]
        cur = prev[cur]
    return out
