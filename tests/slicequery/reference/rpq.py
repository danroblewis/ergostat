"""Regular path expressions over relation labels (design 3.4), evaluated by the standard product construction
(Mendelzon and Wood; Angles et al. 2017 section 4): the expression becomes an NFA (Thompson), the graph times the
NFA is searched breadth-first, and a member is reached when some (member, final state) pair is. Endpoint (walk)
semantics: polynomial, exact, never an enumeration of paths and never a hop limit.

  path  = seq ("," seq)*            alternation
  seq   = unary ("/" unary)*        concatenation
  unary = atom ["*" | "+" | "?" | "{n,m}"]
  atom  = LABEL | "^" LABEL | INVERSE-NAME | "contains" | "in" | "(" path ")"
"""
from __future__ import annotations

import re
from collections import deque

TOKEN = re.compile(r"\s*(\{\d+(?:,\d*)?\}|[(),/*+?^]|[A-Za-z_][\w.\-]*)")
CONTAIN = "contains"


class PathError(ValueError):
    pass


def tokens(text):
    out, pos = [], 0
    text = text.strip()
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise PathError(f"cannot read the path at {text[pos:]!r}")
        out.append(m.group(1))
        pos = m.end()
    return out


class NFA:
    """States are ints; trans[s] is a list of (atom, t) with atom None for epsilon; an atom is (label, inverse)."""

    def __init__(self):
        self.trans = []

    def new(self):
        self.trans.append([])
        return len(self.trans) - 1

    def edge(self, a, atom, b):
        self.trans[a].append((atom, b))


def parse(text, g):
    """The expression's NFA: (nfa, start, final, atoms used, notes). An expression that cannot be read reaches nothing,
    with a note: a query never refuses *(review 5)*. An atom is (label, inverse, qualifier)."""
    try:
        return _parse(text, g)
    except PathError as e:
        nfa = NFA()
        s, f = nfa.new(), nfa.new()
        return nfa, s, f, set(), [f"{e}: the path reaches nothing"]


def _parse(text, g):
    toks, pos = tokens(text), [0]
    nfa, notes, atoms_used = NFA(), [], set()

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def take(t=None):
        tok = peek()
        if tok is None or (t and tok != t):
            raise PathError(f"expected {t or 'a relation'} in the path {text!r}")
        pos[0] += 1
        return tok

    def atom_frag(atoms):
        s, f = nfa.new(), nfa.new()
        for a in atoms:
            nfa.edge(s, a, f)
            atoms_used.add(a)
        return s, f

    def resolve(name, inverse):
        if name in (CONTAIN, "in"):
            return [(CONTAIN, inverse != (name == "in"), None)]
        if name in g.labels:
            return [(name, inverse, None)]
        if name in g.inverses:                          # a declared inverse name: the union of what it inverts
            return [(lab, not inverse, None) for lab in sorted(g.inverses[name])]
        if "." in name:                                 # a qualified name: Q.l, edges whose source is of scope Q
            q, lab = name.rsplit(".", 1)
            if lab in g.labels:
                return [(lab, inverse, q)]
        return [(name, inverse, None)]                  # an unknown name reaches nothing (said by the caller)

    def p_atom():
        tok = take()
        if tok == "(":
            fr = p_alt()
            take(")")
            return fr
        if tok == "^":
            return atom_frag(resolve(take(), True))
        return atom_frag(resolve(tok, False))

    def p_unary():
        start = pos[0]
        s, f = p_atom()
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
            lo, hi = (body.split(",") + [None])[:2] if "," in body else (body, body)
            lo, hi = int(lo), (int(hi) if hi not in (None, "") else None)
            end = pos[0]

            def make():                               # a fresh copy of the atom's fragment
                pos[0] = start
                fr = p_atom()
                pos[0] = end
                return fr
            S, F = nfa.new(), nfa.new()
            if hi is not None and hi < lo:
                notes.append(f"{{{lo},{hi}}}: at most {hi} is fewer than at least {lo}; it matches nothing")
                return S, F                            # no edge from S to F: the empty language
            cur = S
            for _ in range(lo):                        # lo required copies
                a, b = make()
                nfa.edge(cur, None, a)
                cur = b
            nfa.edge(cur, None, F)
            if hi is None:                             # then any number more
                a, b = make()
                nfa.edge(cur, None, a)
                nfa.edge(b, None, a)
                nfa.edge(b, None, F)
            else:                                      # then up to hi - lo optional ones
                for _ in range(hi - lo):
                    a, b = make()
                    nfa.edge(cur, None, a)
                    nfa.edge(b, None, F)
                    cur = b
            return S, F
        return s, f

    def p_seq():
        s, f = p_unary()
        while peek() == "/":
            take()
            s2, f2 = p_unary()
            nfa.edge(f, None, s2)
            f = f2
        return s, f

    def p_alt():
        s, f = p_seq()
        if peek() != ",":
            return s, f
        S, F = nfa.new(), nfa.new()
        nfa.edge(S, None, s)
        nfa.edge(f, None, F)
        while peek() == ",":
            take()
            s2, f2 = p_seq()
            nfa.edge(S, None, s2)
            nfa.edge(f2, None, F)
        return S, F

    if not toks:
        raise PathError("an empty path")
    s, f = p_alt()
    if peek() is not None:
        raise PathError(f"unexpected {peek()!r} in the path {text!r}")
    return nfa, s, f, atoms_used, notes


def closure(nfa, states):
    out, stack = set(states), list(states)
    while stack:
        q = stack.pop()
        for a, t in nfa.trans[q]:
            if a is None and t not in out:
                out.add(t)
                stack.append(t)
    return out


def step_edges(g, x, atom, allowed):
    lab, inverse, qual = atom
    if lab == CONTAIN:
        ys = g.parents[x] if inverse else g.children[x]
        return [y for y in ys if y in allowed]
    ys = [y for (l, y) in g.rel_edges(x, inverse) if l == lab and y in allowed]
    if qual:                                           # the edge's source (x forward, y backward) is of scope Q
        src_ok = lambda m: g.scope(m) == qual or g.kind[m] == qual
        ys = [y for y in ys if src_ok(y if inverse else x)]
    return ys


def reach(g, nfa, start, final, sources, allowed, backward=False, nonempty=False):
    """The (member, state) pairs reachable from sources x {start} (forward), or co-reachable to sources x {final}."""
    if backward:                                     # reverse the automaton and the edges
        rev = [[] for _ in nfa.trans]
        for q, ts in enumerate(nfa.trans):
            for a, t in ts:
                rev[t].append(((a[0], not a[1], a[2]) if a else None, q))
        trans, s0 = rev, final
    else:
        trans, s0 = nfa.trans, start

    class R:
        pass
    r = R()
    r.trans = trans
    init = closure(r, {s0})
    start_pairs = {(x, q) for x in sources if x in allowed for q in init}
    seen, after = set(start_pairs), set()             # after: the pairs reached by at least one edge
    queue = deque(start_pairs)
    while queue:
        x, q = queue.popleft()
        for a, t in trans[q]:
            if a is None:
                continue
            for y in step_edges(g, x, a, allowed):
                for t2 in closure(r, {t}):
                    if (y, t2) not in after:
                        after.add((y, t2))
                        if (y, t2) not in seen:
                            seen.add((y, t2))
                        queue.append((y, t2))
    return after if nonempty else seen | after


def endpoints(g, text, sources, allowed):
    """The members some non-empty walk from a source reaches in a final state: `follow` adds what a relation reaches,
    never the slice itself by the empty walk *(review 1)*."""
    nfa, s, f, used, notes = parse(text, g)
    pairs = reach(g, nfa, s, f, sources, allowed, nonempty=True)
    return {x for x, q in pairs if q == f}, used, notes
