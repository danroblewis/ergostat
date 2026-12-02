"""Domains: fields grouped by what their values are, never by what they are called. Two fields are of one domain when
their value sets hold each other (one way or both) beyond chance; a domain is ergostat's own index of what a field
means, and the inference's keys and joins read it instead of names.

The tests, on two fields' profiles (``profile.Profile``: coordinated value sketches with times):

- **words and ids** (keyable text): how many of the values sampled from the union of the two sets (the ``K`` of
  smallest hash) are in both, against what two random sets of those sizes drawn from the observed universe (every
  keyable text value seen, in any field) would share: a binomial tail.
- **numbers** (integers): numbers coincide by chance (an amount drawn from the ids' own range holds the ids' values),
  so their overlap says little. Values that name the same objects appear in both fields *at related times* (an invoice
  issued, then sent, then paid: each number's first appearance in one field follows its first in the other), and
  numbers that coincide by chance appear at unrelated times. The test: the rank correlation of each shared value's
  first time in each field, against none (a normal tail).

Every pair of fields sharing a sketched value is tested, and the pairs kept are those that pass at a false discovery
rate (Benjamini-Hochberg) over all the pairs tested. Domains are the connected groups of kept pairs. Small numbers
(two digits or fewer: counts, levels) and fields of few values are never in a domain.

Standard library only."""

from __future__ import annotations

import math
from collections import defaultdict

from .profile import K, Profile, Profiler

Q = 0.01                   # the false discovery rate over every pair tested
LEAST = 5                  # distinct values a field needs to be in a domain
SHARED = 5                 # shared values the time test needs
CROWD = 64                 # a value held by more fields than this pairs none (it is everywhere: a constant)


def eligible(p: Profile) -> str | None:
    k = p.kind()
    if k is None or p.distinct() < LEAST:
        return None
    if k == "num" and p.median_len() < 3:
        return None
    return k


def binom_tail(x: int, m: int, q: float) -> float:
    """P(X >= x) for X ~ Binomial(m, q)."""
    if x <= 0:
        return 1.0
    if q <= 0:
        return 0.0
    if q >= 1:
        return 1.0
    lq, l1 = math.log(q), math.log1p(-q)
    tot = 0.0
    for k in range(x, m + 1):
        tot += math.exp(math.lgamma(m + 1) - math.lgamma(k + 1) - math.lgamma(m - k + 1) + k * lq + (m - k) * l1)
    return min(1.0, tot)


def ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0
        i = j + 1
    return r


def spearman(a: list[float], b: list[float]) -> float:
    ra, rb = ranks(a), ranks(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    sab = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    saa = sum((x - ma) ** 2 for x in ra)
    sbb = sum((y - mb) ** 2 for y in rb)
    return sab / math.sqrt(saa * sbb) if saa > 0 and sbb > 0 else 0.0


def overlap_test(a: Profile, b: Profile, universe: float) -> tuple[float, dict]:
    union = sorted(set(a.kmv) | set(b.kmv))[:K]
    m = len(union)
    x = sum(1 for h in union if h in a.kmv and h in b.kmv)
    da, db = a.distinct(), b.distinct()
    u = max(universe, da, db, 1.0)
    pa, pb = min(1.0, da / u), min(1.0, db / u)
    q = pa * pb / max(1e-12, pa + pb - pa * pb)
    p = binom_tail(x, m, q)
    shared_est = (x / m) * (da + db) / (1 + x / m) if m else 0.0      # |A n B| from the Jaccard estimate
    return p, {"test": "overlap", "sampled": m, "both": x, "chance": round(q * m, 3),
               "contained": [round(min(1.0, shared_est / max(1.0, da)), 3), round(min(1.0, shared_est / max(1.0, db)), 3)]}


def time_test(a: Profile, b: Profile) -> tuple[float, dict]:
    shared = [h for h in a.kmv if h in b.kmv]
    n = len(shared)
    if n < SHARED:
        return 1.0, {"test": "time", "shared": n}
    r = spearman([a.kmv[h][0] for h in shared], [b.kmv[h][0] for h in shared])
    z = r * math.sqrt(n - 1)
    p = 0.5 * math.erfc(z / math.sqrt(2))
    return p, {"test": "time", "shared": n, "rho": round(r, 3)}


class DSU:
    def __init__(self):
        self.p: dict = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if rb < ra:
                ra, rb = rb, ra
            self.p[rb] = ra


def domains(profiles: dict[str, Profile], q: float = Q) -> tuple[dict[str, str], list[dict]]:
    """``{path: its domain}`` (a domain named by its least path: a label, never a meaning) for each field in a domain
    with another, and the pairs kept, each with its evidence."""
    kinds = {}
    for path, p in profiles.items():
        if path.startswith("\x00"):
            continue
        k = eligible(p)
        if k:
            kinds[path] = k
    universe = {k: profiles[u].distinct() if u in profiles else 0.0 for k, u in Profiler.UNIVERSE.items()}
    inv: dict[tuple, list] = defaultdict(list)
    for path, k in kinds.items():
        for h in profiles[path].kmv:
            inv[(k, h)].append(path)
    pairs: set = set()
    for (k, h), ps in inv.items():
        if 2 <= len(ps) <= CROWD:
            ps = sorted(ps)
            for i in range(len(ps)):
                for j in range(i + 1, len(ps)):
                    pairs.add((ps[i], ps[j]))
    tested = []
    for a, b in sorted(pairs):
        k = kinds[a]
        if k == "num":
            p, ev = time_test(profiles[a], profiles[b])
        else:
            p, ev = overlap_test(profiles[a], profiles[b], universe["str"])
        tested.append((p, a, b, ev))
    tested.sort(key=lambda x: (x[0], x[1], x[2]))
    m = len(tested)
    cut = 0
    for i, (p, *_rest) in enumerate(tested, 1):
        if p <= q * i / m:
            cut = i
    d = DSU()
    kept = []
    for p, a, b, ev in tested[:cut]:
        d.union(a, b)
        kept.append({"fields": [a, b], "p": p, **ev})
    rep = {}
    for p, a, b, _ in tested[:cut]:
        rep[a], rep[b] = d.find(a), d.find(b)
    return rep, kept
