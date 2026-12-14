"""Objects extracted from identifier values, name-blind, in one batch over the sample (no search, no AI): the front end
of materialization inference (docs/MODELLING2.md, *The object-centric front end*; the insight hunt's wave2-2 cards 1 and 3).

Where each identifier value is born and which events mention it says what the record's objects are, which family of
events each kind of object owns, and which families only refer to it. From that, per kind of object: its key, its
lifecycle (activities, states merged by what follows them, end states), its fields typed from their values, and its
relations to other kinds. Field, type and source names are never read to decide anything; they only label what was
found.

The stages, each small and countable:

 0. clocks      each source family's own clock (twin-3's rule): the time-like leaf in 90% of its records, never in the
                future, the smallest spread of arrival minus it; with both of practical-1's guards: a value shared by
                records far apart is an object's attribute (a creation time), and a p90 delay over 20x its p50 a mixture.
                The record is read in source time (arrival order inverts many pairs where sources batch).
 1. identifiers (family, path) whose values are short tokens (no spaces, no times), in 80% of the family's records, 3 or
                more of them, recurring; every list element counts; integers of id-like size count too, and a number
                that recurs across the values of a container field (a repository's issue numbers) is read with it, a
                composite key (container, number). Two paths of a family whose values pair 1:1 are aliases of one
                object: the composite kept over the rest, else the more id-like (never a title or a drifting sha over
                an id, never a name shared across kinds over its uid).
 2. kinds       each family's own key (its home); homes whose values are mostly another's are one kind of object; a
                home whose values split over several other homes, and are not born in it, is a polymorphic reference
                (a k8s Event naming Pods and HPAs), never a kind that merges them. Every other identifier path is a
                reference: it joins the kind holding 80% of its values, and relates to each holding a tenth.
 3. ownership   a family belongs to the kind where it has the fewest events an object; elsewhere it is a relation (its
                events name the other's objects: never their lifecycle, never ``heal.new_kind``'s membership).
 4. lifecycle   per kind: discriminators that make its sequences predictable, neutral and instant activities left out,
                coherence and precedence tests (a kind whose activities follow no order is an entity: attributes only),
                end activities (always last; never followed, never a start), states (activities merged when what
                follows them agrees), and kinds whose every activity recurs on a fixed period per object (snapshot or
                metric streams sharing a name) set apart as entities.

``extract(events)`` returns the object model; ``drafts(events)`` the drafted materializations modelling2's candidate finder
takes (each with its YAML, families, target events, keys and links). Standard library and yaml only.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

import yaml

from . import flat

TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d")
ISO = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+(Z|[+-][\d:]+)?$")
NUMLIKE = re.compile(r"^-?\d+(\.\d+)?$")
SEP = "\x1f"                 # (a composite key's parts, inside one token)

# the rules, each a constant (measured on the generators, OCEL and GitHub: wave2-2 cards 1 and 3)
LIST_IDS = True              # every list element counts as an identifier
POLY = True                  # a home split over several others, not born in it, is a polymorphic reference
RARE_ENDS = True             # rare families whose values are known ids are attached; rare always-last activities ends
STREAMS_NOT_STATES = True    # a kind whose every activity recurs on a fixed period per object is an entity
INT_IDS = True               # integers of id-like size are identifiers
COMPOSITE = True             # a number recurring across a container's values is read with it: (container, number)
CLOCKS = True                # each family read on its source's own clock
INT_ID_LEAST = 1000          # an integer id: 90% of its values this large or more
COMPOSITE_LEAST = 2          # a number seen under this many containers' values or more: a local number
FIELDS_MOST = 25             # fields drafted a kind of event
VALUES_MOST = 20             # a closed list of values: this many or fewer
WRITE_ENDS = False           # end states written as ``finished:``. Off: declared, check's wait-unexplained asks the model
#                              to say why items wait in the first state, and the judge fails every such draft (no
#                              inferred lifecycle can say it); the ends are said on the candidate (``finished``) until the
#                              owner decides how an inferred materialization may declare them


# ---------------------------------------------------------------------------------------------------------------
# Values and paths


def walk(v, pre: str = "data"):
    """Each scalar leaf of an event's data as (path, value), the path in ``flat``'s form (``data.a.b``, a list's
    elements under ``PATH[]``, a key a dotted path cannot say in bracket form)."""
    if isinstance(v, dict):
        for k, x in v.items():
            yield from walk(x, flat.key(pre, k))
    elif isinstance(v, list):
        for x in v[:flat.MAX_LIST]:
            yield from walk(x, pre + "[]")
    elif v is not None and v != "":
        yield pre, v


def token(v) -> bool:
    """A string that can name an object: short, no spaces (never prose or a title), not a time, not a number written
    as text with a point."""
    return (isinstance(v, str) and 0 < len(v) <= 100 and not any(c.isspace() for c in v) and not TIMESTAMP.match(v)
            and not (NUMLIKE.match(v) and "." in v))


def _word(v) -> bool:
    """A value that can name a kind or a step: text, never a time, never prose (four words or more)."""
    return isinstance(v, str) and bool(v) and not TIMESTAMP.match(v) and len(v.split()) <= 3


def fam(e: dict) -> str:
    return f"{e.get('source')}/{e.get('type')}"


def H(c: Counter) -> float:
    n = sum(c.values())
    return -sum(v / n * math.log2(v / n) for v in c.values() if v) if n else 0.0


def median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else None


def _q(xs, f):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(f * len(xs)))]


# ---------------------------------------------------------------------------------------------------------------
# 0. Each source's clock


def _as_time(v, at):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        for scale in (1, 1e3, 1e6, 1e9):
            t = v / scale
            if abs(at - t) < 1e8:
                return t
        return None
    if isinstance(v, str) and 15 <= len(v) <= 35 and v[:2].isdigit() and "T" in v:
        try:
            t = datetime.fromisoformat(v.replace("Z", "+00:00"))
            if t.tzinfo is None:
                t = t.replace(tzinfo=timezone.utc)
            t = t.timestamp()
            return t if abs(at - t) < 1e8 else None
        except ValueError:
            return None
    return None


def _as_int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.isdigit() and len(v) < 19:
        return int(v)
    return None


def _first(d, pre="data"):
    """Leaves with a list's first element only (a clock is one value a record)."""
    if isinstance(d, dict):
        for k, v in d.items():
            yield from _first(v, flat.key(pre, k))
    elif isinstance(d, list):
        if d:
            yield from _first(d[0], pre + "[0]")
    else:
        yield pre, d


def clocks(events: list[dict]) -> dict:
    """Per family (``source/type``): ``{"clock": path | None, "seq": path | None, "delay": (p10, p50, p90),
    "rejected": [(path, why)], "n": records}``: the time-like leaf in 90% or more of its records, never in the future,
    with the smallest spread of arrival minus it; a value shared by records arriving far apart (more than 10x its p90
    delay, a minute at least) is an object's attribute (a creation time), and a p90 delay over 20x its p50 and over 10
    minutes a mixture of event and creation times: both rejected. ``seq``: an integer leaf that rises with it (a
    resource version), the order of records of one instant."""
    fams = defaultdict(list)
    for e in events:
        fams[fam(e)].append(e)
    out = {}
    for fm, evs in fams.items():
        n = len(evs)
        tcand, icand = defaultdict(list), defaultdict(list)
        for i, e in enumerate(evs):
            for p, v in _first(e.get("data") or {}):
                t = _as_time(v, float(e.get("time") or 0.0))
                if t is not None:
                    tcand[p].append((i, float(e.get("time") or 0.0) - t))
                elif (k := _as_int(v)) is not None:
                    icand[p].append((i, k))
        best, rej = None, []
        for p, xs in tcand.items():
            if len(xs) < 0.9 * n:
                continue
            d = [x for _, x in xs]
            if sum(1 for x in d if x >= -1) < 0.99 * len(d):
                continue
            byv = defaultdict(list)
            for i, x in xs:
                byv[round(float(evs[i].get("time") or 0.0) - x, 3)].append(float(evs[i].get("time") or 0.0))
            p90_ = _q(d, 0.9)
            gap = max(60.0, 10 * p90_) if p90_ < 3600 else 60.0
            far = sum(len(v) for v in byv.values() if len(v) > 1 and max(v) - min(v) > gap)
            if far > 0.2 * len(xs):
                rej.append((p, f"recurs: {far} of {len(xs)} records share it with one {gap:.0f} s or more away"))
                continue
            p50, p90 = _q(d, 0.5), _q(d, 0.9)
            if p90 > 600 and p90 > 20 * max(p50, 1.0):
                rej.append((p, f"delay p50 {p50:.0f} s, p90 {p90:.0f} s: a mixture"))
                continue
            key = (_q(d, 0.9) - _q(d, 0.1), _q(d, 0.5))
            if best is None or key < best[0]:
                best = (key, p, d)
        clock = seq = delay = None
        if best:
            _, clock, d = best
            delay = (round(_q(d, .1), 1), round(_q(d, .5), 1), round(_q(d, .9), 1))
            tmap = dict(tcand[clock])
            bestrise = None
            for p, xs in icand.items():
                if len(xs) < 0.9 * n or len({k for _, k in xs}) < 0.9 * len(xs):
                    continue
                order = sorted((float(evs[i].get("time") or 0.0) - tmap[i], k) for i, k in xs if i in tmap)
                ks = [k for _, k in order]
                rise = 1 - sum(1 for a, b in zip(ks, ks[1:]) if b < a) / max(1, len(ks) - 1)
                if rise >= 0.95 and (bestrise is None or rise > bestrise):
                    seq, bestrise = p, rise
        out[fm] = {"clock": clock, "seq": seq, "delay": delay, "rejected": rej, "n": n}
    return out


def _get(d: dict, path: str):
    cur = {"data": d}
    for part in flat.split(path):
        q = flat.quoted(part)
        m = re.match(r"^(.*)\[0\]$", part)
        if q is not None:
            cur = cur.get(q) if isinstance(cur, dict) else None
        elif m:
            cur = cur.get(m.group(1)) if isinstance(cur, dict) else None
            cur = cur[0] if isinstance(cur, list) and cur else None
        else:
            cur = cur.get(part) if isinstance(cur, dict) else None
        if cur is None:
            return None
    return cur


def retime(events: list[dict], clk: dict) -> list[tuple[float, dict]]:
    """The events in their sources' order: (source time, the event), sorted by (source time, sequence, arrival).
    Families with no clock keep their arrival."""
    rows = []
    for e in events:
        c = clk.get(fam(e)) or {}
        at = float(e.get("time") or 0.0)
        t = s = None
        if c.get("clock"):
            t = _as_time(_get(e.get("data") or {}, c["clock"]), at)
        if c.get("seq"):
            s = _as_int(_get(e.get("data") or {}, c["seq"]))
        rows.append(((t if t is not None else at), (s if s is not None else float("inf")), at, e))
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return [(t + 1e-6 * (k % 1000), e) for k, (t, _s, _a, e) in enumerate(rows)]


# ---------------------------------------------------------------------------------------------------------------
# 1. Identifiers: integers of id-like size, and composites of a container and a local number


class _UF:
    def __init__(self, xs):
        self.p = {x: x for x in xs}

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def numbering(evs: list[dict], flat_of: list[dict]) -> tuple[set, dict]:
    """``(int_paths, composite)``. ``int_paths``: the (family, path) whose integers are ids: 90% of them
    ``INT_ID_LEAST`` or more, never a time, and a fifth of them seen under another family or path too (an id joins
    records; a byte count or a price does not). ``composite``: ``{(family, path): container path}`` for numbers local
    to a container (a repository's issue numbers): a token field in 95% of the same records, far coarser (a third of
    the number's values or fewer), under whose values the numbers are sparse (half of each container's range or less
    taken: no count from 0 to 10), the number nearly an id of its own records (as many values as a fifth of them), the
    (container, number) pairs seen in another family too (5% of them, 3 at least: what joins a pull request's review
    and its comments), and some number seen under two containers' values or more (``COMPOSITE_LEAST``, pooled over
    the families so joined): a number that is no id without its container."""
    ints = defaultdict(list)
    n_fam = Counter(fam(e) for e in evs)
    for e, f in zip(evs, flat_of):
        fm = fam(e)
        at = float(e.get("time") or 0.0)
        for p, v in f.items():
            if isinstance(v, int) and not isinstance(v, bool) and _as_time(v, at) is None:
                ints[(fm, p)].append((v, f))
    where = defaultdict(set)
    for k, xs in ints.items():
        for v, _ in xs:
            where[v].add(k)
    int_paths, cands = set(), {}
    for (fm, p), xs in ints.items():
        vs = [v for v, _ in xs]
        dv = set(vs)
        d = len(dv)
        if len(vs) < 3 or d < 3:
            continue
        if INT_IDS and sum(1 for v in vs if abs(v) >= INT_ID_LEAST) >= 0.9 * len(vs) and \
                sum(1 for v in dv if len(where[v]) >= 2) >= 0.2 * d:
            int_paths.add((fm, p))
        if not COMPOSITE or d < 0.2 * n_fam[fm] or sum(1 for v in vs if v >= 1) < 0.9 * len(vs):
            continue
        cont = defaultdict(list)
        for v, f in xs:
            for q, c in f.items():
                if q != p and isinstance(c, str) and token(c):
                    cont[q].append((c, v))
        for q, pairs in cont.items():
            cs = {c for c, _ in pairs}
            if len(pairs) < 0.95 * len(xs) or not 2 <= len(cs) <= d / 3:
                continue
            per = defaultdict(set)
            for c, v in pairs:
                per[c].add(v)
            dens = [len(ns) / (max(ns) - min(ns) + 1) for ns in per.values() if len(ns) >= 3]
            if not dens or median(dens) > 0.5:
                continue
            under = defaultdict(set)
            for c, v in pairs:
                under[v].add(c)
            hits = sum(1 for x in under.values() if len(x) >= 2)
            # (the container constant for a number nearly always: an object's repository, never its action or
            #  status, which a number moves through)
            if hits > 0.05 * len(under):
                continue
            cands[(fm, p, q)] = ({f"{c}{SEP}{v}" for c, v in pairs}, hits)
    # joined across families by their pairs, the collisions pooled over the families so joined
    keys = list(cands)
    uf = _UF(keys)
    joined = set()
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = keys[i], keys[j]
            if a[0] == b[0] or a[2] != b[2]:
                continue                                # (a container every family carries at one place: the record's
            #                                             envelope, a repository; never an author or a status)
            ta, tb = cands[a][0], cands[b][0]
            n = len(ta & tb)
            if n >= 3 and (n >= 0.05 * len(ta) or n >= 0.05 * len(tb)):
                uf.union(a, b)
                joined |= {a, b}
    pooled, fams_in = Counter(), defaultdict(set)
    for k in joined:
        pooled[uf.find(k)] += cands[k][1]
        fams_in[uf.find(k)].add(k[0])
    # (each number's container: the one whose group joins the most families, then shows most collisions pooled)
    comp, best = {}, {}
    for k in joined:
        r = uf.find(k)
        score = (len(fams_in[r]), pooled[r], len(cands[k][0]))
        if pooled[r] >= COMPOSITE_LEAST and ((k[0], k[1]) not in best or score > best[(k[0], k[1])]):
            best[(k[0], k[1])] = score
            comp[(k[0], k[1])] = k[2]
    return int_paths, comp


def idlike(values) -> float:
    """How much values look like generated ids rather than names: the share of each value its sorted neighbour does
    not share as a prefix (a uuid: almost all of it; an image tag or a name with a suffix: little)."""
    vs = sorted(values)
    if len(vs) < 2:
        return 0.0
    out = 0.0
    for a, b in zip(vs, vs[1:]):
        k = 0
        while k < min(len(a), len(b)) and a[k] == b[k]:
            k += 1
        out += 1 - k / max(1, len(b))
    # (generated ids are long too: a few short names, api, web, worker, share no prefix either)
    mean = sum(len(v) for v in vs) / len(vs)
    return out / (len(vs) - 1) * min(1.0, mean / 16)


# ---------------------------------------------------------------------------------------------------------------
# 2-4. Kinds of object, ownership, lifecycles


def kind_fields(evs: list[dict], flat_of: list[dict]) -> dict:
    """Per family, the field (if any) whose values carry records of different shapes: 2..20 string values covering
    95% of the family's records, whose usual path sets (the paths in half a value's records or more) overlap little
    (k8s.watch's kind, a webhook's object type): each value's records a family of their own."""
    by = defaultdict(list)
    for i, e in enumerate(evs):
        by[fam(e)].append(i)
    out = {}
    for fm, idx in by.items():
        if len(idx) < 50:
            continue
        sample = idx[:: max(1, len(idx) // 3000)]
        cands = defaultdict(Counter)
        for i in sample:
            for p, v in flat_of[i].items():
                if _word(v) and len(v) <= 40:
                    cands[p][v] += 1
        best = None
        for p, c in cands.items():
            if not 2 <= len(c) <= 20 or sum(c.values()) < 0.95 * len(sample):
                continue
            shapes = {}
            for v in c:
                rows = [i for i in sample if flat_of[i].get(p) == v]
                pc = Counter(q for i in rows for q in flat_of[i])
                shapes[v] = {q for q, n in pc.items() if n >= 0.5 * len(rows)}
            vs = [v for v in shapes if c[v] >= 3]
            if len(vs) < 2:
                continue
            sims = [len(shapes[a] & shapes[b]) / max(1, len(shapes[a] | shapes[b]))
                    for k, a in enumerate(vs) for b in vs[k + 1:]]
            sim = sum(sims) / len(sims)
            if sim < 0.7 and (best is None or (len(c), -sim) > (best[1], -best[0])):
                best = (sim, len(c), p)
        if best:
            out[fm] = best[2]
    return out


def _act(fm: str, f: dict, disc: dict) -> str:
    return fm + (f"[{f.get(disc[fm])}]" if fm in disc else "")


def _cond_entropy(seqs, flat_of, disc):
    dfg = Counter()
    for s in seqs.values():
        prev = None
        for _, i, fm in s:
            a = _act(fm, flat_of[i], disc)
            if prev is not None:
                dfg[(prev, a)] += 1
            prev = a
    tot = sum(dfg.values())
    by = defaultdict(Counter)
    for (a, b), c in dfg.items():
        by[a][b] = c
    return sum(sum(c.values()) / tot * H(c) for c in by.values()) if tot else 0.0


def _act_consistency(aseq) -> dict:
    """Per activity: how consistently its first occurrence in an object comes before or after each other activity's."""
    before = Counter()
    for s in aseq.values():
        firsts = {}
        for tm, _, a in s:
            firsts.setdefault(a, tm)
        fa = sorted(firsts, key=firsts.get)
        for k in range(len(fa)):
            for j in range(k + 1, len(fa)):
                before[(fa[k], fa[j])] += 1
    num, den = Counter(), Counter()
    for (a, b), n in before.items():
        m = max(n, before[(b, a)])
        tot = n + before[(b, a)]
        for x in (a, b):
            num[x] += m * n / tot
            den[x] += n
    return {a: num[a] / den[a] for a in den if den[a] >= 5}


def _consistent(seqs, flat_of, disc) -> int:
    aseq = {v: [(tm, i, _act(fm, flat_of[i], disc)) for tm, i, fm in s] for v, s in seqs.items()}
    return sum(1 for c in _act_consistency(aseq).values() if c >= 0.9)


def _tv(a: Counter, b: Counter) -> float:
    na, nb = sum(a.values()), sum(b.values())
    if not na or not nb:
        return 1.0
    return 0.5 * sum(abs(a[k] / na - b[k] / nb) for k in set(a) | set(b))


def extract(events: list[dict], extra: dict | None = None) -> dict:
    """The object model of a record's events (``{id, time, source, type, data}``): ``types`` (kinds of object with a
    lifecycle: their families, key paths, activities, ends, states, each object's sequence), ``entities`` (kinds with
    attributes only, or snapshot streams), ``relations`` (a family's path naming another kind's objects), ``aliases``,
    ``poly`` (polymorphic references), ``composite`` (local numbers and their containers), ``clocks``."""
    events = [e for e in events if not str(e.get("type") or "").startswith("ergostat.")]
    if not events:
        return {"types": {}, "entities": {}, "relations": [], "aliases": [], "poly": [], "composite": {},
                "clocks": {}, "evs": [], "times": [], "flat": [], "path_of": {}, "kind_split": {}, "owner": {},
                "all_types": {}}
    clk = clocks(events) if CLOCKS else {}
    if clk and any(c["clock"] for c in clk.values()):
        timed = retime(events, clk)
    else:
        timed = sorted(((float(e.get("time") or 0.0), e) for e in events), key=lambda x: x[0])
    times = [t for t, _ in timed]
    evs = [e for _, e in timed]
    T0, T1 = times[0], times[-1]
    flat_of = [dict(walk(e.get("data") or {})) for e in evs]
    if extra:                                     # (the fields derived from a message: its template, its tokens)
        for e, f in zip(evs, flat_of):
            f.update(extra.get(e.get("id")) or {})
    split = kind_fields(evs, flat_of)
    if split:
        evs = [dict(e, type=f"{e.get('type')}{{{f.get(split[fam(e)])}}}") if fam(e) in split else e
               for e, f in zip(evs, flat_of)]
    fams = Counter(fam(e) for e in evs)
    int_paths, comp = numbering(evs, flat_of)

    def ident(fm, p, v, f):
        """The identifier a leaf names, or None."""
        if isinstance(v, str):
            return v if token(v) else None
        if isinstance(v, int) and not isinstance(v, bool):
            c = comp.get((fm, p))
            if c is not None:
                cv = f.get(c)
                return f"{cv}{SEP}{v}" if token(cv) else None
            return str(v) if (fm, p) in int_paths else None
        return None
    # 1. identifier nodes
    vals = defaultdict(lambda: defaultdict(list))         # (fam, path) -> value -> [event index]
    glob = Counter()
    for i, (e, f) in enumerate(zip(evs, flat_of)):
        fm = fam(e)
        seen = set()
        leaves = list(walk(e.get("data") or {})) if LIST_IDS else list(f.items())
        if extra:
            leaves += [(p, v) for p, v in (extra.get(e.get("id")) or {}).items() if "~tpl" in p and not p.endswith("~tpl")]
        for p, v in leaves:
            x = ident(fm, p, v, f)
            if x is not None:
                vals[(fm, p)][x].append(i)
                seen.add(x)
        for x in seen:
            glob[x] += 1
    nodes, weak, rare = {}, {}, {}
    for (fm, p), vv in vals.items():
        n_ev = sum(len(x) for x in vv.values())
        if n_ev < 0.8 * fams[fm]:
            continue
        if len(vv) < 3:
            if RARE_ENDS and fams[fm] < 3:                # a rare family: kept when its values are known ids
                rare[(fm, p)] = set(vv)
            continue
        rec = sum(1 for v in vv if glob[v] >= 2) / len(vv)
        if rec < 0.5:
            weak[(fm, p)] = set(vv)
            continue
        nodes[(fm, p)] = set(vv)
    # (a node whose values mostly do not recur is kept when a fifth of them are another node's: wk-11..30 registered
    # and never seen again, beside wk-01..10 that are)
    known = set().union(*nodes.values()) if nodes else set()
    for k, vv in weak.items():
        if sum(1 for v in vv if v in known) >= 0.2 * len(vv):
            nodes[k] = vv
    for k, vv in rare.items():
        if vv <= known:
            nodes[k] = vv
    # 1b. aliases: two identifier paths of one family whose values pair 1:1 name one object: the composite kept (the
    # record's own numbering, the one other families join by), else the more id-like (never names shared across kinds)
    by_fam = defaultdict(list)
    for k in nodes:
        by_fam[k[0]].append(k)
    drop = set()
    for fm, ks_ in by_fam.items():
        if len(ks_) < 2:
            continue
        rows = defaultdict(dict)
        for k in ks_:
            for v, idx in vals[k].items():
                for i in idx:
                    rows[i][k] = v
        for x in range(len(ks_)):
            for y in range(x + 1, len(ks_)):
                a, b = ks_[x], ks_[y]
                ab, ba = defaultdict(set), defaultdict(set)
                n = 0
                for r in rows.values():
                    if a in r and b in r:
                        ab[r[a]].add(r[b])
                        ba[r[b]].add(r[a])
                        n += 1
                if n < 10 or not ab:
                    continue
                one = sum(1 for v in ab.values() if len(v) == 1) / len(ab)
                other = sum(1 for v in ba.values() if len(v) == 1) / len(ba)
                if one >= 0.95 and other >= 0.95 and n >= 0.8 * min(sum(map(len, vals[a].values())),
                                                                  sum(map(len, vals[b].values()))):
                    ka = ((fm, a[1]) in comp, idlike(nodes[a]))
                    kb = ((fm, b[1]) in comp, idlike(nodes[b]))
                    drop.add(b if ka >= kb else a)
    aliases = sorted(drop)
    for k in drop:
        nodes.pop(k, None)
    # 2. kinds: each family's own key (the identifier its records carry most, with the fewest records per value) is a
    # home; homes whose values are mostly another's are one kind (a job's failed records within its submitted ones)
    # (its records counted once each: a list's elements, a pod's conditions, never make a home of their own)
    cover = {k: len({i for x in vals[k].values() for i in x}) for k in nodes}
    own = {}
    for k in nodes:
        fm = k[0]
        # (then the more specific: its values in the fewest of the record's events each, an order over its customer)
        spec_ = -sum(glob[v] for v in nodes[k]) / len(nodes[k])
        key_ = (round(20 * cover[k] / fams[fm]) / 20, -cover[k] / len(nodes[k]), spec_)   # (cover within 5%: equal)
        if fm not in own or key_ > own[fm][0]:
            own[fm] = (key_, k)
    homes = [x[1] for x in own.values()]
    poly = set()
    if POLY:
        for h in homes:
            A = nodes[h]
            others = [o for o in homes if o != h and o[0] != h[0]]
            uf = _UF(others)
            for i_ in range(len(others)):
                for j_ in range(i_ + 1, len(others)):
                    X, Y = nodes[others[i_]], nodes[others[j_]]
                    if len(X & Y) >= 0.1 * min(len(X), len(Y)):
                        uf.union(others[i_], others[j_])
            cu = defaultdict(set)
            for o in others:
                cu[uf.find(o)] |= nodes[o]
            sh = sorted((len(A & u) / len(A) for u in cu.values()), reverse=True)
            # (two or more kinds' objects named, each a tenth or more: a k8s Event names Pods, and Nodes)
            if len(sh) >= 2 and sh[1] >= 0.1 and sum(x for x in sh if x >= 0.1) >= 0.8:
                # ... unless its values are born in it: the home where most of its values are first seen creates them
                born = 0
                inother = [v for v in A if any(v in u for u in cu.values())]
                for v in inother:
                    first_h = min(vals[h][v])
                    first_o = min((min(vals[o][v]) for o in others if v in vals[o]), default=10 ** 12)
                    born += first_h <= first_o
                if born < 0.5 * max(1, len(inother)):
                    poly.add(h)
        homes = [h for h in homes if h not in poly]
        for h in poly:
            own.pop(h[0], None)
    own_life = {}

    def lives(h):
        """Whether a home's family carries its objects' lifecycle on its own: a word field (2 to 15 values) whose
        value changes within one object's records of it, in half its objects of two records or more (a CI run's
        queued, running, passed; a rollout's Progressing, Complete)."""
        if h not in own_life:
            fm, p = h
            per = defaultdict(list)
            for v, idx in vals[h].items():
                for i in idx:
                    per[v].append(i)
            multi = [ix for ix in per.values() if len(ix) >= 2]
            ok = False
            if multi and len(multi) >= 0.3 * len(per):
                cand = defaultdict(set)
                for ix in multi[:300]:
                    for i in ix:
                        for q, x in flat_of[i].items():
                            if isinstance(x, str) and q != p:
                                cand[q].add(x)
                for q, xs in cand.items():
                    if not 2 <= len(xs) <= 15:
                        continue
                    moved = sum(1 for ix in multi[:300] if len({flat_of[i].get(q) for i in ix}) >= 2)
                    if moved >= 0.5 * len(multi[:300]):
                        ok = True
                        break
            own_life[h] = ok
        return own_life[h]
    uf = _UF(homes)
    for i in range(len(homes)):
        for j in range(i + 1, len(homes)):
            A, B = nodes[homes[i]], nodes[homes[j]]
            inter = len(A & B)
            # (two homes keyed by one container's numbering are one numbering: a fifth of the fewer's objects in both,
            #  far beyond chance for (repository, number) pairs, joins a pull request's reviews and its comments)
            local = comp.get(homes[i]) is not None and comp.get(homes[i]) == comp.get(homes[j])
            # (else a third of the fewer's values in both, three at least: a lifecycle longer than the record's window,
            #  its flags created there mostly not done yet, those done mostly created before it; unless each family
            #  carries a lifecycle of its own: a CI run and the rollout named by it are two kinds naming one another)
            if not inter or (not local and lives(homes[i]) and lives(homes[j])):
                continue
            if inter >= (0.2 if local else 0.8) * min(len(A), len(B)) or \
                    (inter >= 3 and inter >= 0.3 * min(len(A), len(B))):
                uf.union(homes[i], homes[j])
    hv = defaultdict(set)
    for k in homes:
        hv[uf.find(k)] |= nodes[k]
    groups = defaultdict(list)
    for k in homes:
        groups[uf.find(k)].append(k)
    homeset = set(homes)
    refs_to = defaultdict(list)
    orphans = []
    for k in nodes:
        if k in homeset:
            continue
        vs = nodes[k]
        shares = sorted(((len(vs & hv[r]) / len(vs), r) for r in hv), reverse=True)
        if k in poly:                                 # (a polymorphic reference relates to each kind it names)
            rel_ = [(r, sh) for sh, r in shares if sh >= 0.1]
            if rel_:
                refs_to[k] = rel_
            continue
        if shares and shares[0][0] >= 0.8:
            groups[shares[0][1]].append(k)
        else:
            rel_ = [(r, sh) for sh, r in shares if sh >= 0.1]
            if rel_:
                refs_to[k] = rel_
            else:
                orphans.append(k)
    ou = _UF(orphans)
    for i in range(len(orphans)):
        for j in range(i + 1, len(orphans)):
            A, B = nodes[orphans[i]], nodes[orphans[j]]
            inter = len(A & B)
            if inter and inter >= 0.8 * min(len(A), len(B)):
                ou.union(orphans[i], orphans[j])
    for k in orphans:
        groups[("orphan", ou.find(k))].append(k)
    types, tname = {}, {}
    for gi, (root, members) in enumerate(sorted(groups.items(), key=lambda x: (-len(x[1]), str(x[0])))):
        types[f"T{gi}"] = members
        tname[root] = f"T{gi}"
    # 3. ownership: a family belongs to the kind where it has the fewest events an object
    mult = {}
    for t, members in types.items():
        for fm, p in members:
            vv = vals[(fm, p)]
            mult[(t, fm)] = min(mult.get((t, fm), 9e9), sum(len(x) for x in vv.values()) / len(vv))
    owner = {}
    home_of = {fm: x[1][1] for fm, x in own.items()}
    for fm in fams:
        # (the fewest events an object; of equals, the kind holding the family's own key)
        cands = [(m, 0 if (fm, home_of.get(fm)) in types[t] else 1, t) for (t, f), m in mult.items() if f == fm]
        if cands:
            owner[fm] = min(cands)[2]
    path_of = {(t, fm): p for t, members in types.items() for fm, p in members}
    out_types, entities, relations = {}, {}, []
    for t, members in types.items():
        owned = [fm for fm, _ in members if owner.get(fm) == t]
        part_only = not owned
        if part_only and len({v for fm, p in members for v in vals[(fm, p)]}) < 20:
            continue                                  # a label shared by few values (a route, a client), not objects
        use = [fm for fm, _ in members] if part_only else owned
        for fm, _ in members:
            if owner.get(fm) not in (t, None) and not part_only:
                relations.append({"from": owner[fm], "to": t, "at": fm, "path": path_of[(t, fm)]})
        seqs = defaultdict(list)                     # object -> [(time, index, family)]
        for fm in use:
            p = path_of[(t, fm)]
            for v, idx in vals[(fm, p)].items():
                for i in idx:
                    seqs[v].append((times[i], i, fm))
        for v in seqs:
            seqs[v].sort()
        # 4. discriminators: a family split by a low-cardinality string field when that makes the lifecycle predictable
        disc = {}
        for fm in use:
            per_obj = sum(1 for v in seqs for x in seqs[v] if x[2] == fm) / max(1, len(seqs))
            if not part_only and per_obj < 1.3:
                continue
            fields = defaultdict(Counter)
            for v in seqs:
                for _, i, f2 in seqs[v]:
                    if f2 == fm:
                        for p, x in flat_of[i].items():
                            if _word(x) and p != path_of[(t, fm)]:
                                fields[p][x] += 1
            best = None
            n_fm = sum(1 for v in seqs for x in seqs[v] if x[2] == fm)
            for p, c in fields.items():
                if 2 <= len(c) <= 15 and sum(c.values()) >= 0.9 * n_fm:
                    h = _cond_entropy(seqs, flat_of, {**disc, fm: p})
                    k = _consistent(seqs, flat_of, {**disc, fm: p})
                    if best is None or (k, -h) > (best[2], -best[0]):
                        best = (h, p, k)
            # (or, for a kind read from one family alone (a k8s watch: ADDED, MODIFIED, DELETED in one type), the field
            #  that orders its lives most consistently: one activity has no entropy to lower)
            if best is not None and (best[0] < _cond_entropy(seqs, flat_of, disc) - 0.05
                                     or ((part_only or len(use) == 1)
                                         and best[2] >= _consistent(seqs, flat_of, disc) + 2)):
                disc[fm] = best[1]
        aseq = {v: [(tm, i, _act(fm, flat_of[i], disc)) for tm, i, fm in s] for v, s in seqs.items()}
        # neutral activities leave the state as it is (repeated within one life, or at any point of one); instant ones
        # are followed within 2 s by the object's next event (a request received, then served)
        neutral = set()
        if part_only:
            per = defaultdict(Counter)
            for v, s_ in aseq.items():
                for _, _, a in s_:
                    per[a][v] += 1
            neutral |= {a for a, c in per.items() if sum(c.values()) / len(c) > 1.5}
        if part_only or disc:
            rest = {v: [x for x in s_ if x[2] not in neutral] for v, s_ in aseq.items()}
            neutral |= {a for a, c in _act_consistency(rest).items() if c < 0.75}
        gapn = defaultdict(list)
        for s_ in aseq.values():
            for (t1, _, a), (t2, _, _) in zip(s_, s_[1:]):
                gapn[a].append(t2 - t1)
        nact = Counter(a for s_ in aseq.values() for _, _, a in s_)
        instant = {a for a, g in gapn.items() if len(g) >= 0.8 * nact[a] and median(g) < 2.0}
        dropa = neutral | instant
        if dropa and len(set(nact) - dropa) >= 2:
            aseq = {v: [x for x in s_ if x[2] not in dropa] for v, s_ in aseq.items()}
            aseq = {v: s_ for v, s_ in aseq.items() if s_}
        nxt, cur, dfg = Counter(), Counter(), Counter()
        for s in aseq.values():
            for (_, _, a), (_, _, b) in zip(s, s[1:]):
                dfg[(a, b)] += 1
                cur[a] += 1
                nxt[b] += 1
        acts = Counter(a for s in aseq.values() for _, _, a in s)
        if len(acts) < 2 or len(aseq) < 3:
            if len(aseq) >= 2 and not part_only:      # an entity without a lifecycle in the record (attributes only)
                entities[t] = {"members": members, "objects": len(aseq), "owned": use, "why": "attributes"}
            continue
        hn = H(nxt)
        hc = sum(cur[a] / max(1, sum(cur.values())) * H(Counter({b: c for (x, b), c in dfg.items() if x == a}))
                 for a in cur)
        coherence = hc / hn if hn > 0 else 0.0
        before = Counter()
        for s in aseq.values():
            firsts = {}
            for tm, _, a in s:
                firsts.setdefault(a, tm)
            fa = sorted(firsts, key=firsts.get)
            for k in range(len(fa)):
                for j in range(k + 1, len(fa)):
                    before[(fa[k], fa[j])] += 1
        pairs = {tuple(sorted(p)) for p in before}
        tot = sum(before[p] + before[p[::-1]] for p in pairs)
        prec = sum(max(before[p], before[p[::-1]]) for p in pairs) / tot if tot else 1.0
        if coherence >= 0.8 and not (prec >= 0.95 and len(aseq) >= 20):
            if not part_only:
                entities[t] = {"members": members, "objects": len(aseq), "owned": use, "why": "no order"}
            continue
        # end activities (always last, before the record's last tenth; or never followed and never a start; or rare
        # and always last) and states (activities merged when what follows and precedes them agrees)
        late = T1 - 0.1 * (T1 - T0)
        last_n, occ_n = Counter(), Counter()
        for s in aseq.values():
            for k, (tm, _, a) in enumerate(s):
                if tm > late:
                    continue
                occ_n[a] += 1
                if k == len(s) - 1:
                    last_n[a] += 1
        starts = Counter(s[0][2] for s in aseq.values())
        succ_any = Counter(a for (a, b), c in dfg.items())
        ends = {a for a in acts if occ_n[a] >= 3 and last_n[a] >= 0.9 * occ_n[a]}
        if RARE_ENDS:
            ends |= {a for a in acts if acts[a] >= 3 and not succ_any[a] and starts[a] == 0}
            ends |= {a for a in acts if 1 <= occ_n[a] < 3 and last_n[a] == occ_n[a] and starts[a] == 0}
        succ = {a: Counter({b: c for (x, b), c in dfg.items() if x == a}) for a in acts}
        pred = {a: Counter({x: c for (x, b), c in dfg.items() if b == a}) for a in acts}
        state = {}
        for a in sorted(acts, key=lambda a: (-acts[a], a)):
            if a in ends:
                state[a] = a
                continue
            for s0 in sorted(set(state.values())):
                if s0 in ends:
                    continue
                pa, p0 = pred[a], pred[s0]
                start_only = sum(pa.values()) <= 0.2 * acts[a] or sum(p0.values()) <= 0.2 * acts[s0]
                if _tv(succ[a], succ[s0]) < 0.25 and sum(succ[a].values()) >= 3 and \
                        (start_only or _tv(pa, p0) < 0.5):
                    state[a] = s0
                    break
            else:
                state[a] = a
        out_types[t] = {"members": members, "owned": use, "participant_only": part_only, "disc": disc,
                        "acts": dict(acts), "dfg": {f"{a} -> {b}": c for (a, b), c in dfg.items()},
                        "starts": dict(starts), "ends": sorted(ends), "state": state,
                        "coherence": round(coherence, 3), "seqs": aseq, "objects": len(aseq)}
    for k, rel_ in refs_to.items():
        src = next((t for t, m in types.items() if any(f == k[0] for f, _ in m) and own.get(k[0], (0, None))[1] in m),
                   None)
        for r, sh in rel_:
            if src and tname.get(r) and tname[r] != src:
                relations.append({"from": src, "to": tname[r], "at": k[0], "path": k[1], "share": round(sh, 2)})
    oc = {"types": out_types, "entities": entities, "relations": relations, "aliases": aliases, "poly": sorted(poly),
          "composite": {f"{fm}:{p}": c for (fm, p), c in comp.items()}, "comp": comp, "int_paths": int_paths,
          "clocks": clk, "all_types": types, "path_of": path_of, "kind_split": split, "owner": owner, "evs": evs,
          "times": times, "flat": flat_of, "T0": T0, "T1": T1, "vals": vals}
    if STREAMS_NOT_STATES:
        # a kind whose every activity recurs on a fixed period for each object (snapshot or metric streams keyed by
        # the same name) has no lifecycle: its "states" would be which stream spoke last. It is an entity.
        for t in list(oc["types"]):
            x = oc["types"][t]
            per = defaultdict(lambda: defaultdict(list))
            for o, sq in x["seqs"].items():
                for tm, _i, a in sq:
                    per[a][o].append(tm)
            periodic = 0
            for a, objs in per.items():
                cvs = []
                for o, ts in objs.items():
                    g = [b - a_ for a_, b in zip(ts, ts[1:])]
                    if len(g) >= 4:
                        m = sum(g) / len(g)
                        sd = (sum((y - m) ** 2 for y in g) / len(g)) ** 0.5
                        cvs.append(sd / m if m > 0 else 9)
                if cvs and sorted(cvs)[len(cvs) // 2] < 0.25:
                    periodic += 1
            if periodic >= 2 and periodic >= 0.5 * len(per):
                oc["entities"][t] = {"members": x["members"], "objects": x["objects"], "owned": x["owned"],
                                     "why": "streams"}
                del oc["types"][t]
    return oc


# ---------------------------------------------------------------------------------------------------------------
# Drafting: each kind of object as a materialization, in modelling2's draft form


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", str(s)).lower()).strip("-") or "x"


def _fam_parts(fm: str):
    """'source/type{kind}' -> (source, type, kind | None)."""
    src, _, rest = fm.partition("/")
    m = re.match(r"^(.*)\{(.*)\}$", rest)
    src = None if src == "None" else src
    t, k = (m.group(1), m.group(2)) if m else (rest, None)
    return src, (None if t == "None" else t), k


def _lit(v) -> str:
    return "null" if v is None else repr(v)


def _when(src, typ) -> str:
    return f"source == {_lit(src)} and type == {_lit(typ)}"


def field_type(vs: list, keys_of: dict, me: str, changing: bool = False):
    """``({spec} | None, kind it refers to | None)``: a field's type read off its values; a field whose values are
    another kind's keys (90%) refers to it (a relation, no type of its own). A closed list of values only when it has
    stopped growing (the later half brings none the earlier half did not), its values no ids (8 characters or more
    with a digit), and it does not change within one object: else a new value would be refused and its event lost."""
    vs = [v for v in vs if v is not None]
    if not vs:
        return None, None
    if all(isinstance(v, bool) for v in vs):
        return {"type": "boolean"}, None
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vs):
        return {"type": "number"}, None
    if all(isinstance(v, str) for v in vs):
        for t, ks in keys_of.items():
            if t != me and ks and sum(1 for v in vs if v in ks) >= 0.9 * len(vs):
                return None, t
        if all(ISO.match(v) for v in vs[:200]):
            return {"type": "time"}, None
        d = set(vs)
        h = len(vs) // 2
        closed = (len(d) <= VALUES_MOST and len(vs) >= 5 * len(d) and not (set(vs[h:]) - set(vs[:h]))
                  and not any(len(v) >= 8 and any(c.isdigit() for c in v) for v in d) and not changing)
        return ({"values": sorted(d)} if closed else {"type": "text"}), None
    return None, None


def _fname(path: str, taken: set) -> str:
    """A field's name from its path (``draft.field_name``: a message's token by the word before it)."""
    from .draft import field_name
    return field_name(path, taken)


def _expr(path: str) -> str | None:
    from .draft import expr_of
    return expr_of(path)


def _cond(path: str, v) -> str | None:
    """``path == v`` in the materialization language; a message's template (``F~tpl`` = ``tK``) as its constant tokens
    and its length; None when it cannot be said."""
    from . import templates as tp
    if tp.is_template(path):
        base = _expr(path[:-4])
        tpls = tp.ACTIVE.get(path[:-4]) or {}
        k = str(v)[1:]
        t = tpls.get(int(k)) if k.isdigit() else None
        if base is None or "each(" in base or not t:
            return None
        return " and ".join(tp.when(base, t))
    e = _expr(path)
    return None if e is None or "each(" in e else f"{e} == {_lit(v)}"


def _hid(*parts) -> str:
    return hashlib.sha1("\x1f".join(str(p) for p in parts).encode()).hexdigest()[:12]


def _measured(x: dict, oc: dict, by_fam: dict) -> bool:
    """A kind with no lifecycle whose events are measurements: most of their values numbers (a count, a ratio, a
    latency), several events an object (modelling2's ``measured``, read off the kind's own records)."""
    from .infer import QTY_RE, numeric
    share, n = [], 0
    for fm in x["owned"]:
        kp = oc["path_of"].get((x.get("_t"), fm))
        for i in (by_fam.get(fm) or [])[:2000]:
            vals = [v for p, v in oc["flat"][i].items() if p != kp and not p.endswith("~tpl")]
            n += 1
            if vals:
                share.append(sum(1 for v in vals if not isinstance(v, bool) and (numeric(v) or (
                    isinstance(v, str) and QTY_RE.match(v)))) / len(vals))
    return bool(share) and n >= 2 * max(1, x.get("objects") or 1) and sum(share) / len(share) >= 0.4


def _periodic(ts: list[float]) -> bool:
    g = [b - a for a, b in zip(ts, ts[1:]) if b > a]
    if len(g) < 4:
        return False
    m = sum(g) / len(g)
    sd = (sum((y - m) ** 2 for y in g) / len(g)) ** 0.5
    return m > 0 and sd / m < 0.5


def drafts(events: list[dict], oc: dict | None = None, extra: dict | None = None) -> dict:
    """The record's kinds of object drafted as materializations, ``{ident: draft}`` in modelling2's form (``search``'s
    drafts: ``name``, ``why`` (None, or why it is no candidate: readings, records), ``variants`` (``full``: its YAML;
    ``nostate`` when it has states), ``key``, ``families``, ``kinds``, ``states``, ``fields``, ``items``, ``events``,
    ``target`` (its events' ids), ``keys`` (its objects' keys), ``links`` (``{field, path, to, relation, why}``:
    a field of its own naming another draft's objects), ``finished``, ``classes``, ``state_path``, ``ended``)."""
    oc = oc if oc is not None else extract(events, extra)
    evs, flat_of, times = oc["evs"], oc["flat"], oc["times"]
    kindf = oc.get("kind_split") or {}
    comp = oc.get("comp") or {}
    names, keys_of, used = {}, {}, set()
    allk = {**{t: x for t, x in oc["types"].items()}, **{t: x for t, x in oc["entities"].items()}}
    by_fam = defaultdict(list)
    for i, e in enumerate(evs):
        by_fam[fam(e)].append(i)
    for t, x in sorted(allk.items(), key=lambda kv: (-len(kv[1]["owned"]), kv[0])):
        kinds = {_fam_parts(fm)[2] for fm in x["owned"]}
        paths = sorted(p for p in (oc["path_of"].get((t, fm)) for fm in x["owned"]) if p)
        base = None
        if len(kinds) == 1 and None not in kinds:
            k_ = next(iter(kinds))
            sf = kindf.get(x["owned"][0].split("{")[0]) or ""
            if sf.endswith("~tpl"):                       # (a message's template: its words)
                from . import templates as tp
                base = tp.words(sf, int(k_[1:])) if k_[1:].isdigit() else None
            else:
                base = k_
        if not base and paths:
            base = _fname(paths[0], set())
            base = re.sub(r"_(id|uid|name|number|key)_?$", "", base) or base
            if base.rstrip("_") in ("id", "uid", "name", "key", "number", "ref", "value"):
                # (a generic word: the word its families' types share, flag of flag.created)
                heads = {str(_fam_parts(fm)[1] or "").split(".")[0] for fm in x["owned"]}
                if len(heads) == 1 and next(iter(heads)):
                    base = next(iter(heads))
        base = base or "object"
        n = _slug(base)
        while n in used:
            n += "-x"
        used.add(n)
        names[t] = n
        keys_of[t] = {v for fm in x["owned"] for v in oc["vals"][(fm, oc["path_of"][(t, fm)])]}
    out = {}
    covered = set()
    for t, x in allk.items():
        x["_t"] = t
        pn = names[t]
        lifecycle = t in oc["types"]
        state = x.get("state") or {}
        ends = set(x.get("ends") or ())
        sname, taken = {}, set()
        if lifecycle:
            pos = defaultdict(list)                      # (lifecycle order: each state's mean place in its objects' lives)
            for sq in x["seqs"].values():
                for k_, (_tm, _i, a_) in enumerate(sq):
                    pos[a_].append(k_ / max(1, len(sq) - 1))
            for a in sorted(set(state.values()), key=lambda a: (a in ends, sum(pos[a]) / max(1, len(pos[a])), a)):
                src, typ, kind = _fam_parts(re.sub(r"\[[^\]]*\]$", "", a))
                dv = re.search(r"\[([^\]]*)\]$", a)
                s = _slug(dv.group(1) if dv else str(typ).split(".")[-1])
                while s in taken:
                    s += "-x"
                taken.add(s)
                sname[a] = s
        acts_by_fam = defaultdict(set)
        for a in x.get("acts") or {}:
            acts_by_fam[re.sub(r"\[[^\]]*\]$", "", a)].add(a)
        handlers, fvals, fchange, fpath_of = {}, defaultdict(list), set(), {}
        ftaken = {pn, "state"}
        target, families, keys = set(), [], set()
        links, keypaths = [], {}
        # its key: one field, or (container, number) when its families' keys are local numbers
        kps = {fm: oc["path_of"].get((t, fm)) for fm in x["owned"]}
        conts = sorted({comp[(fm, kp)] for fm, kp in kps.items() if kp and (fm, kp) in comp})
        if conts:
            key_fields = [_fname(conts[0], ftaken), pn]
            ftaken |= set(key_fields)
        else:
            key_fields = [pn]
        for fm in sorted(x["owned"]):
            src, typ, kind = _fam_parts(fm)
            kp = kps.get(fm)
            if not kp:
                continue
            cont = comp.get((fm, kp))
            if bool(cont) != bool(conts):
                continue                                # (a family keyed otherwise than its kind's composite)
            kexpr = _expr(kp)
            cexpr = _expr(cont) if cont else None
            if kexpr is None or (cont and (cexpr is None or "each(" in cexpr or "each(" in kexpr)):
                continue
            kexpr = kexpr if "each(" in kexpr else f"str({kexpr})"
            base_when = _when(src, typ)
            if kind is not None and kindf.get(fm.split("{")[0]):
                kx = _cond(kindf[fm.split("{")[0]], kind)
                if kx is None:
                    continue
                base_when += f" and {kx}"
            idx = by_fam.get(fm) or []
            covered.add(fm)
            families.append([src, typ])
            keypaths[f"{src}/{typ}"] = "+".join([cont, kp] if cont else [kp])
            for i in idx:
                target.add(evs[i]["id"])
            for v in oc["vals"][(fm, kp)]:
                keys.add(v.replace(SEP, "/"))
            cnt = Counter(p for i in idx for p in flat_of[i])
            fpaths = [p for p, c in cnt.most_common() if c >= 0.5 * len(idx) and p != kp and p != cont
                      and "[]" not in p and not p.endswith("~tpl")][:FIELDS_MOST]
            # (a field that changes within one object: never a closed list)
            per_obj = defaultdict(lambda: defaultdict(set))
            for i in idx:
                f = flat_of[i]
                o = f.get(kp)
                for p in fpaths:
                    fvals[p].append(f.get(p))
                    per_obj[p][o].add(str(f.get(p)))
            for p in fpaths:
                if sum(1 for s in per_obj[p].values() if len(s) > 1) > 0.1 * max(1, len(per_obj[p])):
                    fchange.add(p)
            disc = (x.get("disc") or {}).get(fm)
            variants = set(acts_by_fam.get(fm) or {fm})
            if disc:                                    # (every value of its discriminator a kind of event: those that
                #                                         leave the state as it is too, read with no state)
                variants |= {f"{fm}[{flat_of[i].get(disc)}]" for i in idx if isinstance(flat_of[i].get(disc), str)}
            variants = sorted(variants)
            for a in variants:
                when = base_when
                dv = re.search(r"\[([^\]]*)\]$", a)
                if disc and dv:
                    dc = _cond(disc, dv.group(1))
                    if dc is None:
                        continue
                    when += f" and {dc}"
                h = {"when": when}
                if cont:
                    h[key_fields[0]] = f"str({cexpr})"
                    h[key_fields[1]] = kexpr
                else:
                    h[key_fields[0]] = kexpr
                if a in state:
                    h["state"] = f"set('{sname[state[a]]}')"
                for p in fpaths:
                    e_ = _expr(p)
                    if e_ is None or "each(" in e_:
                        continue
                    fn = fpath_of.get(p) or _fname(p, ftaken)
                    if p not in fpath_of:
                        fpath_of[p] = fn
                        ftaken.add(fn)
                    if fn not in key_fields:
                        h[fn] = e_
                hn = _slug(str(typ).split(".")[-1] + ("-" + kind if kind else "") + ("-" + dv.group(1) if dv else ""))
                while hn in handlers:
                    hn += "-x"
                handlers[hn] = h
        if not handlers:
            continue
        fspec: dict = {}
        for p, fn in fpath_of.items():
            spec, ref = field_type(fvals[p], keys_of, t, changing=p in fchange)
            if ref is not None:
                links.append({"field": fn, "path": p, "to": ref, "relation": "reference",
                              "why": "its values are the other's objects' keys"})
                fspec[fn] = None
            else:
                fspec[fn] = spec
        sts = list(dict.fromkeys(sname.values()))
        fin = sorted({sname[state[a]] for a in ends if a in state})
        q = " or ".join(f"({_when(s_, t_)})" for s_, t_ in
                        sorted({(s_, t_) for s_, t_ in families}, key=lambda st_: (str(st_[0]), str(st_[1]))))
        fields = {k: None for k in key_fields}
        if lifecycle and sts:
            fields["state"] = {"values": sts}
        fields.update(fspec)
        ident = "oc-" + _hid(*sorted(map(tuple, families)), *key_fields)
        body = {"description": "inferred from the record by modelling2's object-centric front end (no AI): objects "
                               "keyed by " + ", ".join(sorted({str(h.get(key_fields[-1])) for h in handlers.values()})),
                "query": q, "key": key_fields if len(key_fields) > 1 else key_fields[0], "fields": fields,
                **({"finished": fin} if fin and WRITE_ENDS else {}), "events": handlers}
        variants = {"full": yaml.safe_dump(body, sort_keys=False, width=200, allow_unicode=True)}
        if lifecycle and sts:
            nb = {**body, "fields": {k: v for k, v in fields.items() if k != "state"},
                  "events": {k: {kk: vv for kk, vv in h.items() if kk != "state"} for k, h in handlers.items()}}
            nb.pop("finished", None)
            variants["nostate"] = yaml.safe_dump(nb, sort_keys=False, width=200, allow_unicode=True)
        why = None
        if not lifecycle:
            ts = sorted(times[i] for fm in x["owned"] for i in by_fam.get(fm) or [])
            if x.get("why") == "streams":
                why = ("readings: its events recur at a steady interval for each of its objects (snapshot or metric "
                       "streams), not objects with a lifecycle")
            elif _measured(x, oc, by_fam):
                why = ("readings: its events carry measurements (most of their values numbers) and nothing that "
                       "changes state: a metric series, not objects with a lifecycle")
            # (else an entity: drafted without states, its attributes kept)
        out[ident] = {"id": ident, "name": pn, "why": why, "variants": variants, "key": key_fields,
                      "families": families, "kinds": sorted(handlers), "states": sts, "fields": sorted(fspec),
                      "items": len(keys), "events": len(target), "state_path": None, "ended": bool(fin),
                      "watch": False, "target": sorted(target)[:5000], "classes": sorted(x["owned"])[:20],
                      "group": t, "keys": sorted(keys)[:3000], "links": links, "finished": fin, "_type": t,
                      "_keypaths": keypaths,
                      "_lifecycle": lifecycle}
    # links' targets as drafts' ids
    by_t = {d["_type"]: ident for ident, d in out.items()}
    for d in out.values():
        d["links"] = [{**l, "to": by_t[l["to"]]} for l in d["links"] if l["to"] in by_t and by_t[l["to"]] != d["id"]]
    # the families no kind owns: records (one event each, named nowhere) or readings (a steady interval)
    for fm, idx in by_fam.items():
        if fm in covered or not idx:
            continue
        src, typ, _k = _fam_parts(fm)
        if [src, typ] in [f for d in out.values() for f in d["families"]]:
            continue
        ts = [times[i] for i in idx]
        why = ("readings: its events recur at a steady interval (a metric series), not objects with a lifecycle"
               if _periodic(ts) else "one event each, named nowhere else: records, not objects")
        ident = "oc-" + _hid("records", src, typ)
        if ident in out:
            continue
        out[ident] = {"id": ident, "name": _slug(str(typ).split(".")[-1]), "why": why, "variants": {}, "key": [],
                      "families": [[src, typ]], "kinds": [], "states": [], "fields": [], "items": 0,
                      "events": len(idx), "state_path": None, "ended": False, "watch": False,
                      "target": sorted(evs[i]["id"] for i in idx)[:5000], "classes": [fm], "group": None,
                      "keys": [], "links": [], "finished": [], "_type": None, "_lifecycle": False}
    return out


def report(oc: dict) -> dict:
    """What a person or an AI agent would check: the clocks, the kinds, their relations, aliases, polymorphic
    references and composite keys."""
    return {"clocks": {f: c for f, c in oc["clocks"].items() if c["clock"] or c["rejected"]},
            "types": {t: {"owned": x["owned"], "acts": x["acts"], "ends": x["ends"], "objects": x["objects"],
                          "disc": x["disc"]} for t, x in oc["types"].items()},
            "entities": {t: {"owned": x["owned"], "objects": x["objects"], "why": x.get("why")}
                         for t, x in oc["entities"].items()},
            "relations": oc["relations"], "aliases": oc["aliases"], "poly": oc["poly"], "composite": oc["composite"]}
