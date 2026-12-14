"""Infer fold-up materializations from a raw event record, with no AI: the owner's manual workflow as a program.

The record is one mush of events. Nothing is assumed about which field is a key; the event's `type`, `source` and
ergostat's `item` are fields like the rest. The stages, each small and countable:

 1. classes     split the record into event classes: (source, type) and, inside, the few low-cardinality fields that
                best explain which fields an event has (its shape): detail-type, eventName, kind, a webhook's type.
 2. subjects    per class, the field (or composite of fields) the events are about: the highest-cardinality
                identifier-shaped field whose values recur in other events of the record (an id seen once is the
                event's own id, never an object's); refined by a second field when that field splits each object's
                events into consecutive objects (a version within a service) or interleaved ones (a name reused in
                two namespaces), and kept apart from a state field (whose values every object passes through).
 3. materializations join the classes whose subjects share values (the id found under any field name: the owner's "expand
                the id across all events"); a class whose values belong to several materializations (an event about a pod
                or a node) is a mention class and each of its rows goes to the materialization that owns its value.
 4. folds       per materialization: scope fields (constant per object, few values: account, region, namespace: the
                composite key's prefix), attributes (constant per object), changing fields (set by later events),
                readings (periodic numeric classes), the state signal (a class label or a field), start and finished
                states, links to other materializations (a field whose values are another materialization's keys).
 5. validation  invariants checked on the folded items: one start, nothing after a finished state, transitions seen
                before, attributes constant, at-least-once duplicates.

Standard library only. `infer(times, rows)` returns the materializations as plain dicts.
"""

import math
import re
from collections import Counter, defaultdict

from flat import values

TIME_RE = re.compile(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d")
NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")


# ---------------------------------------------------------------------------------------------------------------
# Value shapes


def keyable(v) -> bool:
    """Could this value name an object: a short token, an integer or an id; never a float, a time or prose."""
    if isinstance(v, bool) or isinstance(v, float):
        return False
    if isinstance(v, int):
        return not (v > 10**9)          # an epoch is a time
    if not isinstance(v, str) or not v or len(v) > 100:
        return False
    if any(c.isspace() for c in v):
        return False
    if TIME_RE.match(v):
        return False
    if NUM_RE.match(v) and "." in v:
        return False
    return True


def token_like(v) -> bool:
    """A discriminator's value: a short word-like string (a verb, a kind), not an id or a number."""
    return (isinstance(v, str) and 0 < len(v) <= 48 and not NUM_RE.match(v) and not TIME_RE.match(v)
            and sum(c.isdigit() for c in v) <= 2)


def numeric(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) or (isinstance(v, str) and bool(NUM_RE.match(v)))


def scalar(v):
    """A field's single value, or None for a list of several."""
    if isinstance(v, tuple):
        s = set(v)
        return v[0] if len(s) == 1 else None
    return v


def entropy(counter: Counter) -> float:
    n = sum(counter.values())
    return -sum(c / n * math.log2(c / n) for c in counter.values() if c) if n else 0.0


# ---------------------------------------------------------------------------------------------------------------
# Stage 1: event classes


def split_classes(rows: list[dict], idx: list[int], depth: int = 0, max_depth: int = 3,
                  min_gain: float = 0.3, min_part: int = 5) -> list[tuple[tuple, list[int]]]:
    """Partition rows idx by the discriminator that best explains their shapes; recurse inside each part."""
    shapes = Counter(frozenset(rows[i]) for i in idx)
    h = entropy(shapes)
    if depth >= max_depth or h < 0.05 or len(idx) < 2 * min_part:
        return [((), idx)]
    n = len(idx)
    present = Counter(p for i in idx for p in rows[i])
    best, best_gain = None, 0.0
    for p, c in present.items():
        if c < 0.9 * n or "[]" in p:
            continue
        vals = Counter(rows[i].get(p) for i in idx)
        if not 2 <= len(vals) <= 25 or not all(v is None or token_like(v) for v in vals):
            continue
        big = {v for v, k in vals.items() if k >= min_part}
        if len(big) < 2:
            continue
        cond = 0.0
        by = defaultdict(Counter)
        for i in idx:
            v = rows[i].get(p)
            by[v if v in big else "(other)"][frozenset(rows[i])] += 1
        for v, sc in by.items():
            cond += sum(sc.values()) / n * entropy(sc)
        gain = max((h - cond) / h, (h - cond) / 0.8)     # a share of the shapes explained, or 0.25 bit of them
        if gain > best_gain + 1e-9 or (abs(gain - best_gain) < 1e-9 and best and len(p) < len(best)):
            best, best_gain = p, gain
    if best is None or best_gain < min_gain:
        return [((), idx)]
    cnt = Counter(rows[i].get(best) for i in idx)
    parts = defaultdict(list)
    for i in idx:
        v = rows[i].get(best)
        parts[v if cnt[v] >= min_part else "(other)"].append(i)
    out = []
    for v, sub in parts.items():
        for label, ss in split_classes(rows, sub, depth + 1, max_depth, min_gain, min_part):
            out.append((((best, v),) + label, ss))
    return out


def classes(rows: list[dict]) -> dict[str, list[int]]:
    """The record's event classes: name -> row indexes."""
    top = defaultdict(list)
    for i, r in enumerate(rows):
        top[(r.get("source"), r.get("type"))].append(i)
    out = {}
    for (src, typ), idx in top.items():
        for label, ss in split_classes(rows, idx):
            name = f"{src}/{typ}" + "".join(f"[{p.split('.')[-1]}={v}]" for p, v in label)
            out[name] = ss
            LABELS[name] = (f"{src}/{typ}", label)
    return out


LABELS: dict = {}
EVENT_IDS: set = set()
COARSE: dict = {}


def unsplit(rows, times, cls, subj, vc, envelope):
    """Classes split by a field that turns out to name the objects (a series per service): siblings each about one
    object only (a subject of one value, or none) are put back together, and their subject found again."""
    by = defaultdict(list)
    for c in cls:
        fam, label = LABELS.get(c, (c, ()))
        if not label:
            continue
        s = subj.get(c)
        if s is None or s["card"] <= 1:
            by[(fam, label[:-1], label[-1][0])].append(c)
    for (fam, parent, path), cs in by.items():
        if len(cs) < 2:
            continue
        name = fam + "".join(f"[{p.split('.')[-1]}={v}]" for p, v in parent) + f"[{path.split('.')[-1]}=*]"
        idx = sorted(i for c in cs for i in cls[c])
        for c in cs:
            del cls[c]
            subj.pop(c, None)
        cls[name] = idx
        LABELS[name] = (fam, parent)
        s = subject(rows, times, idx, vc, envelope)
        if s:
            subj[name] = s


# ---------------------------------------------------------------------------------------------------------------
# Stage 2: each class's subject


def value_counts(rows: list[dict]) -> Counter:
    """How many events hold each keyable value, in any field (the "search for this id across all events")."""
    vc = Counter()
    for r in rows:
        seen = set()
        for p, v in r.items():
            for x in values(v):
                if keyable(x):
                    seen.add(vkey(p, x))
        vc.update(seen)
    return vc


def vkey(p: str, x) -> str:
    """A value as the index holds it: a word or id as itself, wherever it is; a bare number with its field's last
    name (numbers collide by chance across fields: a byte count is not a resource version)."""
    x = str(x)
    if NUM_RE.match(x):
        parts = [q.rstrip("[]") for q in p.split(".")]
        leaf = parts[-1]
        if leaf in ("id", "number", "key") and len(parts) > 1:
            leaf = parts[-2]
        elif leaf.endswith("_id") or leaf.endswith("Id"):
            leaf = leaf[:-3] if leaf.endswith("_id") else leaf[:-2]
        return leaf.lower() + "=" + x
    return x


def fd_strength(rows, idx, key, f) -> float:
    """How nearly key -> f holds on rows idx: the share of rows that agree with their group's commonest f (g3)."""
    by = defaultdict(Counter)
    for i in idx:
        k = tuple(str(scalar(rows[i].get(p))) for p in key)
        by[k][str(rows[i].get(f))] += 1
    return sum(c.most_common(1)[0][1] for c in by.values()) / max(1, len(idx))


def runs_no_return(seq: list) -> bool:
    """Each value of seq forms one consecutive run (a value, once left, never comes back)."""
    seen, last = set(), object()
    for v in seq:
        if v != last:
            if v in seen:
                return False
            seen.add(v)
            last = v
    return True


def fd_multi(rows, idx, key, f) -> float:
    """key -> f's agreement counted over the rows of groups with two rows or more (a group of one agrees trivially)."""
    by = defaultdict(Counter)
    for i in idx:
        by[str(scalar(rows[i].get(key)))][str(rows[i].get(f))] += 1
    tot = agree = 0
    for c in by.values():
        n = sum(c.values())
        if n >= 2:
            tot += n
            agree += c.most_common(1)[0][1]
    return agree / tot if tot else 1.0


def lifecycle(rows, idx, path, tokens) -> bool:
    """Some token field changes within a third or more of path's groups of two rows or more."""
    groups = defaultdict(list)
    for i in idx:
        groups[str(scalar(rows[i].get(path)))].append(i)
    multi = [g for g in groups.values() if len(g) >= 2]
    if not multi:
        return False
    for t in tokens:
        if t == path:
            continue
        if sum(1 for g in multi if len({str(rows[i].get(t)) for i in g}) > 1) >= len(multi) / 3:
            return True
    return False


def cadence(rows, times, idx, path, most=60) -> float:
    """The share of a field's values that recur at a steady interval: a series' name (a volume's metrics each
    minute) is an identifier even when no attribute of the class depends on it; a reading that repeats by chance
    is not."""
    at = defaultdict(set)
    for i in idx:
        at[str(scalar(rows[i].get(path)))].add(times[i])
    vals = [v for v, ts in at.items() if len(ts) >= 5][:most]
    if not vals:
        return 0.0
    steady = 0
    for v in vals:
        ts = sorted(at[v])
        g = sorted(b - a for a, b in zip(ts, ts[1:]))
        med = g[len(g) // 2]
        if med > 0 and (g[3 * len(g) // 4] - g[len(g) // 4]) / med < 0.5:
            steady += 1
    return steady / len(vals)


def subject(rows, times, idx, vc, envelope=frozenset(), prefer=()) -> dict | None:
    """The field(s) class idx is about, with the evidence for it."""
    n = len(idx)
    present = Counter(p for i in idx for p in rows[i])
    cands = []
    for p, c in present.items():
        if c < 0.9 * n or p in ("source", "type"):
            continue
        vals = [scalar(rows[i].get(p)) for i in idx]
        if any(not keyable(v) for v in vals if v is not None):
            continue
        vals = [str(v) for v in vals if v is not None]
        if len(vals) < 0.9 * n:
            continue
        distinct = set(vals)
        if EVENT_IDS and sum(1 for v in distinct if v in EVENT_IDS) >= 0.5 * len(distinct):
            continue          # it names another event (caused-by): a link between events, not an object
        if all(NUM_RE.match(v) for v in distinct) and sorted(len(v) for v in distinct)[len(distinct) // 2] < 3:
            continue          # small whole numbers: counts, not names
        rec = sum(1 for v in vals if vc[vkey(p, v)] >= 2) / len(vals)
        once = len(distinct) >= 0.98 * len(vals) and len(vals) >= 3 and p not in envelope
        if rec < 0.5 and not once:
            continue          # the event's own id: seen once, it names no object
        cands.append({"path": p, "card": len(distinct), "rec": rec, "once": rec < 0.5,
                      "reach": sum(vc[vkey(p, v)] for v in distinct) / len(distinct)})
    if not cands:
        return None
    # an identifier determines its object's attributes: some few-valued field of the class (an app, an image, a
    # node) agrees within each of its groups; a measurement that recurs by chance (a byte count, a memory reading)
    # leaves every such field mixed
    probes = []
    for p, c in present.items():
        if c < 0.9 * n or p in ("source", "type"):
            continue
        cnt = Counter(str(rows[i].get(p)) for i in idx)
        if 2 <= len(cnt) <= min(50, n / 4) and cnt.most_common(1)[0][1] <= 0.9 * n:
            probes.append(p)
    for c in cands:
        ps = [p for p in probes if p != c["path"]]
        c["det"] = max((fd_multi(rows, idx, c["path"], p) for p in ps), default=1.0)
    for c in cands:
        c["cadence"] = cadence(rows, times, idx, c["path"]) if c["det"] < 0.98 and not c["once"] else 0.0
    cands = [c for c in cands if c["det"] >= 0.98 or c["card"] <= 1 or c["once"] or c["cadence"] >= 0.6]
    if not cands:
        return None
    multi = [c for c in cands if c["card"] >= 2]
    pool = multi or cands
    # an object with a lifecycle in this class (its rows move through a verb or status) is what the class is about,
    # rather than each row's own one-event id (a webhook delivery's id beside its incident's id)
    tokens = [p for p, c in present.items() if c >= 0.9 * n and p not in ("source", "type")
              and 2 <= len({str(rows[i].get(p)) for i in idx}) <= 12
              and all(token_like(rows[i].get(p)) for i in idx[:200] if rows[i].get(p) is not None)]
    # highest cardinality; on a tie the value reaching more events (it is found elsewhere), then the shorter path
    pool.sort(key=lambda c: (-c["card"], c["once"], -c["reach"], len(c["path"]), c["path"]))
    if pool[0]["once"] and any(not c["once"] and lifecycle(rows, idx, c["path"], tokens) for c in pool):
        pool = [c for c in pool if not c["once"]]
    s = pool[0]
    for c in pool:
        if c["path"] in prefer and c["card"] >= 0.8 * s["card"]:
            s = c                        # the subject its bigger siblings agreed on
            break
    equivalent = [c["path"] for c in pool[1:] if c["card"] == s["card"]
                  and fd_strength(rows, idx, [s["path"]], c["path"]) > 0.99
                  and fd_strength(rows, idx, [c["path"]], s["path"]) > 0.99]
    key = [s["path"]]
    refined = None
    # a second field that splits each object's events into several objects
    groups = defaultdict(list)
    for i in idx:
        groups[str(scalar(rows[i].get(s["path"])))].append(i)
    if len(groups) < n:
        for c in sorted(cands, key=lambda c: -c["card"]):
            t = c["path"]
            if t in key or t in equivalent or c["card"] < 2 or c["once"]:
                continue
            if fd_strength(rows, idx, key, t) > 0.97:
                continue                 # constant within the object: an attribute
            split = [g for g in groups.values() if len({str(rows[i].get(t)) for i in g}) > 1]
            if len(split) < max(2, 0.2 * len(groups)):
                continue
            # how many objects a t value is seen in: a state's values are in most, a key part's in few
            occ = Counter(v for g in groups.values() for v in {str(rows[i].get(t)) for i in g})
            wide = {v for v, k in occ.items() if k > 0.3 * len(groups)}
            share = sum(1 for i in idx if str(rows[i].get(t)) in wide) / n
            if share > 0.3 and len(groups) >= 3:
                continue          # most rows carry a value most objects pass through: a state, not a key
            no_return = sum(runs_no_return([str(rows[i].get(t)) for i in sorted(g, key=lambda i: times[i])])
                            for g in split) / len(split)
            sub = defaultdict(list)
            for i in idx:
                sub[(str(scalar(rows[i].get(s["path"]))), str(rows[i].get(t)))].append(i)
            if len(sub) <= len(groups) or sum(len(v) for v in sub.values()) / len(sub) < 1.5:
                continue
            refined = {"path": t, "no_return": no_return, "share": share}
            key = [s["path"], t]
            break
    return {"key": key, "equivalent": equivalent, "card": s["card"], "rec": s["rec"], "refined": refined,
            "cands": cands}


def rows_has(v) -> bool:
    return v is not None


# ---------------------------------------------------------------------------------------------------------------
# Stage 3: materializations


def alone(d, names, a, subj=None):
    """a's group holds only a, or only siblings of a's family keyed by the same field."""
    r = d.find(a)
    fam, key = a.split("[")[0], subj[a]["key"][0] if subj else None
    return all(x.split("[")[0] == fam and (subj is None or subj[x]["key"][0] == key)
               for x in names if d.find(x) == r)


class DSU:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def names_of(row, s):
    """The row's values for its class's key and the key's derived names (X~last, X[0]) equivalent to it."""
    out = []
    base = s["key"][0].replace("~last", "").replace("[0]", "[]")
    for p in [s["key"][0]] + [q for q in s["equivalent"] if q.replace("~last", "").replace("[0]", "[]") == base]:
        v = scalar(row.get(p))
        if v is not None and keyable(v):
            out.append(vkey(p, v))
    return out


def coreval(row, key):
    return vkey(key[0], scalar(row.get(key[0])))


def keyval(row, key):
    return tuple(str(scalar(row.get(p))) for p in key)


def join(rows, cls, subj, min_mutual=0.3):
    """Materializations: classes joined where their subjects' values overlap both ways; mention classes routed by value."""
    # a class's values: those of its key and of the key's own derived names (an item and the id inside it, a list and
    # its first), so that two classes keyed by different names of one id still meet
    core = {c: {v for i in cls[c] for v in names_of(rows[i], subj[c])} for c in subj}
    names = sorted(subj)
    d = DSU()
    for c in names:
        d.find(c)
    inv = defaultdict(set)
    for c in names:
        for v in core[c]:
            inv[v].add(c)
    pairs = Counter()
    for v, cs in inv.items():
        if len(cs) > 1:
            cs = sorted(cs)
            for a in range(len(cs)):
                for b in range(a + 1, len(cs)):
                    pairs[(cs[a], cs[b])] += 1
    edges = {}
    for (a, b), k in pairs.items():
        ca, cb = k / len(core[a]), k / len(core[b])
        edges[(a, b)] = (ca, cb)
        if min(len(core[a]), len(core[b])) >= 2 and ((ca >= min_mutual and cb >= min_mutual) or max(ca, cb) >= 0.8):
            d.union(a, b)
    # siblings: classes of one source and type split by a discriminator, keyed by the same field, and of nearly the
    # same shape, are one kind of object (an alert per alert name), even when no value is shared
    shape = {c: set().union(*(rows[i].keys() for i in cls[c][:200])) for c in names}
    for a in names:
        for b in names:
            if a < b and a.split("[")[0] == b.split("[")[0] and subj[a]["key"][0] == subj[b]["key"][0] \
                    and (d.find(a) == d.find(b) or (alone(d, names, a, subj) and alone(d, names, b, subj))) \
                    and len(core[a]) >= 2 and len(core[b]) >= 2 \
                    and len(shape[a] & shape[b]) / len(shape[a] | shape[b]) >= 0.7:
                d.union(a, b)
    groups = defaultdict(list)
    for c in names:
        groups[d.find(c)].append(c)
    # a class whose values fall into another group's values as well is a mention class there too
    gvals = {g: set().union(*(core[c] for c in cs)) for g, cs in groups.items()}
    mention = defaultdict(set)      # class -> other groups it reaches
    for c in names:
        g0 = d.find(c)
        for g, vs in gvals.items():
            if g == g0:
                continue
            own = set().union(*(core[x] for x in groups[g]))
            hit = len(core[c] & own)
            if hit >= 2 and hit >= 0.05 * len(core[c]):
                mention[c].add(g)
    return groups, core, edges, mention


# ---------------------------------------------------------------------------------------------------------------
# Stage 4: folds


def is_reading(rows, times, idx_by_item) -> bool:
    """A periodic class: many events per object at a steady interval (a metric, not a lifecycle)."""
    gaps, per = [], []
    for ix in idx_by_item.values():
        per.append(len(ix))
        ts = sorted(times[i] for i in ix)
        gaps += [b - a for a, b in zip(ts, ts[1:]) if b > a]
    if not gaps or sorted(per)[len(per) // 2] < 8:
        return False
    gaps.sort()
    med = gaps[len(gaps) // 2]
    q1, q3 = gaps[len(gaps) // 4], gaps[3 * len(gaps) // 4]
    return med > 0 and (q3 - q1) / med < 0.6


def fold(rows, times, cls, subj, group_classes, item_rows, labels, span_end, links_from):
    """Describe one materialization from its items' rows."""
    # fields seen, per class, per item
    nitems = len(item_rows)
    life = [c for c in group_classes if not labels[c]["reading"]]
    readings = [c for c in group_classes if labels[c]["reading"]]
    life_set = set(life)
    fields = Counter()
    const = Counter()
    varies = Counter()
    gcard = defaultdict(set)
    for it, ix in item_rows.items():
        seen = defaultdict(set)
        for i in ix:
            if labels[cls_of_row[i]]["reading"]:
                continue
            for p, v in rows[i].items():
                if p in ("source", "type"):
                    continue
                seen[p].add(str(v))
                gcard[p].add(str(v))
        for p, vs in seen.items():
            fields[p] += 1
            if len(vs) == 1:
                const[p] += 1
            else:
                varies[p] += 1
    attrs, changing, scope = [], [], []
    for p, k in fields.items():
        if k < max(2, 0.2 * nitems):
            continue
        if const[p] >= 0.95 * k:
            if len(gcard[p]) == 1:
                continue                 # one value for every object: a constant of the record, not a field
            if len(gcard[p]) <= 10 and k >= 0.9 * nitems:
                scope.append(p)
            attrs.append(p)
        elif varies[p] >= 0.2 * k:
            changing.append(p)
    # the state signal: the class label sequence, or a changing token field with few values
    seqs = {}
    for it, ix in item_rows.items():
        seq = [cls_of_row[i] for i in sorted(ix, key=lambda i: (times[i], i)) if cls_of_row[i] in life_set]
        if seq:
            seqs[it] = seq
    # a class split by a field that is an attribute of the object (a ticket's category, a run's author) is one kind
    # of event: its states are named without it
    for c in group_classes:
        fam, label = LABELS.get(c, (c, ()))
        keep = [(p, v) for p, v in label if p not in attrs]
        COARSE[c] = fam + "".join(f"[{p.split('.')[-1]}={v}]" for p, v in keep)
    # the state signal: the event class sequence, or a changing token field with few values; the one whose
    # transitions are the most regular (each state's commonest next state takes most of its exits), with a start
    # and a finished state, over the most of the lifecycle events
    life_rows = [i for ix in item_rows.values() for i in ix if cls_of_row[i] in life_set]
    options = [None] + [p for p in changing if 2 <= len(gcard[p]) <= 12 and all(token_like(v) for v in gcard[p])]
    scored = []
    for p in options:
        st = state_stats(rows, times, item_rows, life_set, span_end, p)
        cover = 1.0 if p is None else sum(1 for i in life_rows if rows[i].get(p) is not None) / max(1, len(life_rows))
        out = defaultdict(Counter)
        for k, c in st["dfg"].items():
            a, b = k.split(" -> ")
            out[a][b] += c
        tot = sum(sum(c.values()) for c in out.values())
        det = sum(c.most_common(1)[0][1] for c in out.values()) / tot if tot else 0.0
        nstates = len(st["first"].keys() | st["last"].keys() | {x for k in st["dfg"] for x in k.split(" -> ")})
        score = (det * cover ** 0.5 * st["moved"] * (0.5 + 0.25 * bool(st["start"]) + 0.25 * bool(st["finished"]))
                 * (1 + 0.05 * min(nstates, 10)))
        st["score"] = round(score, 3)
        scored.append((score, p is None, p, st))
    scored.sort(key=lambda x: (-x[0], not x[1]))
    _, _, state_field, states = scored[0]
    cls_states = next(st for _, _, p, st in scored if p is None)
    alternatives = [{"field": p, "score": sc} for sc, _, p, _ in scored[1:4]]
    links = links_from
    return {"items": nitems, "lifecycle_classes": life, "reading_classes": readings, "scope": sorted(scope),
            "attributes": sorted(attrs), "changing": sorted(changing), "state_field": state_field,
            "state_alternatives": alternatives,
            "states": states, "class_states": cls_states, "links": links}


cls_of_row: list = []


def state_stats(rows, times, item_rows, life_set, span_end, field):
    """Start and finished states, the directly-follows counts, and how items end: by the class label, or field."""
    first, last, occ, dfg = Counter(), Counter(), Counter(), Counter()
    moved = 0
    tail_gap = defaultdict(list)       # state -> how long before the record's end the item's last event was
    for it, ix in item_rows.items():
        ix = [i for i in sorted(ix, key=lambda i: (times[i], i)) if cls_of_row[i] in life_set]
        if field:
            seq = [str(rows[i][field]) for i in ix if rows[i].get(field) is not None]
        else:
            seq = [COARSE.get(cls_of_row[i], cls_of_row[i]) for i in ix]
        if not seq:
            continue
        comp = [v for k, v in enumerate(seq) if k == 0 or seq[k - 1] != v]
        moved += len(comp) > 1
        first[comp[0]] += 1
        last[comp[-1]] += 1
        for v in set(comp):
            occ[v] += 1
        for a, b in zip(comp, comp[1:]):
            dfg[(a, b)] += 1
        tail_gap[comp[-1]].append(span_end - times[ix[-1]])
    n = sum(first.values())
    start = [v for v, c in first.items() if c >= 0.1 * n and c >= 0.9 * occ[v]]
    finished = []
    for v, c in last.items():
        out = sum(k for (a, b), k in dfg.items() if a == v)
        if c >= 3 and out <= 0.05 * occ[v] and c >= 0.8 * occ[v]:
            finished.append(v)
    return {"start": sorted(start), "finished": sorted(finished), "first": dict(first), "last": dict(last),
            "dfg": {f"{a} -> {b}": k for (a, b), k in dfg.most_common(40)}, "n": n, "moved": moved / n if n else 0.0}


# ---------------------------------------------------------------------------------------------------------------
# Stage 5: validation


def validate(rows, times, item_rows, fold_, life_set):
    st = fold_["states"] if fold_["state_field"] else fold_["class_states"]
    field = fold_["state_field"]
    starts, fins = set(st["start"]), set(st["finished"])
    allowed = {tuple(k.split(" -> ")) for k, c in st["dfg"].items() if c >= 2}
    bad = Counter()
    n = 0
    for it, ix in item_rows.items():
        ix = [i for i in sorted(ix, key=lambda i: (times[i], i)) if cls_of_row[i] in life_set]
        seq = [str(rows[i][field]) if field else COARSE.get(cls_of_row[i], cls_of_row[i])
               for i in ix if not field or rows[i].get(field) is not None]
        if not seq:
            continue
        n += 1
        comp = [v for k, v in enumerate(seq) if k == 0 or seq[k - 1] != v]
        if starts and sum(1 for v in comp if v in starts) > 1:
            bad["more than one start (an episode key?)"] += 1
        if fins and any(v in fins for v in comp[:-1]):
            bad["events after a finished state"] += 1
        if any((a, b) not in allowed for a, b in zip(comp, comp[1:])):
            bad["a transition seen once only"] += 1
        for p in fold_["attributes"]:
            vs = {str(rows[i].get(p)) for i in ix if rows[i].get(p) is not None}
            if len(vs) > 1:
                bad[f"attribute {p} changed"] += 1
                break
    return {"items_checked": n, "violations": dict(bad)}


# ---------------------------------------------------------------------------------------------------------------
# The whole


def infer(times: list[float], rows: list[dict], log=None) -> dict:
    import time as _t
    tm = {}
    t0 = _t.perf_counter()
    cls = classes(rows)
    global cls_of_row
    cls_of_row = [None] * len(rows)
    for c, ix in cls.items():
        for i in ix:
            cls_of_row[i] = c
    tm["classes"] = _t.perf_counter() - t0

    t0 = _t.perf_counter()
    vc = value_counts(rows)
    tm["value index"] = _t.perf_counter() - t0

    t0 = _t.perf_counter()
    # the envelope: fields in most classes of a source (an event's own id, its time): never a one-event object's id
    by_src = defaultdict(list)
    for c, ix in cls.items():
        by_src[c.split("/")[0]].append(ix)
    envelope = {"id"}                     # the record's own id is every event's: never an object's
    EVENT_IDS.clear()
    EVENT_IDS.update(str(r["id"]) for r in rows if "id" in r)
    for src, ixs in by_src.items():
        if len(ixs) < 2:
            continue
        have = Counter(p for ix in ixs for p in set().union(*(rows[i].keys() for i in ix[:50])))
        envelope |= {p for p, k in have.items() if k >= 0.5 * len(ixs)}
    subj = {}
    votes = defaultdict(Counter)          # (source, type) -> subject paths chosen, by rows
    for c, ix in sorted(cls.items(), key=lambda kv: -len(kv[1])):
        fam = c.split("[")[0]
        s = subject(rows, times, ix, vc, frozenset(envelope), [p for p, _ in votes[fam].most_common()])
        if s:
            subj[c] = s
            votes[fam][s["key"][0]] += len(ix)
    unsplit(rows, times, cls, subj, vc, frozenset(envelope))
    for c, ix in cls.items():
        for i in ix:
            cls_of_row[i] = c
    tm["subjects"] = _t.perf_counter() - t0

    t0 = _t.perf_counter()
    groups, core, edges, mention = join(rows, cls, subj)
    tm["join"] = _t.perf_counter() - t0

    t0 = _t.perf_counter()
    span_end = max(times) if times else 0.0
    # each group's owning values: those of its classes that are not mention classes of another group
    owner = {}
    for g, cs in groups.items():
        for c in cs:
            if not mention.get(c):
                for v in core[c]:
                    owner.setdefault(v, g)
    materializations = []
    for g, cs in sorted(groups.items(), key=lambda kv: -sum(len(cls[c]) for c in kv[1])):
        item_rows = defaultdict(list)
        used = defaultdict(int)
        # one object under several names (an item, the id inside it): the names a row gives together are one object
        same = DSU()
        for c in cs:
            for i in cls[c]:
                ns = names_of(rows[i], subj[c])
                for x in ns[1:]:
                    same.union(x, ns[0])
        for c in cs:
            key = subj[c]["key"]
            for i in cls[c]:
                v = coreval(rows[i], key)
                if mention.get(c) and owner.get(v, g) != g:
                    continue
                item_rows[(same.find(v),) + keyval(rows[i], key[1:])].append(i)
                used[c] += 1
        # mention rows from other groups' classes whose value this group owns
        for c2, gs in mention.items():
            if g in gs:
                for i in cls[c2]:
                    v = coreval(rows[i], subj[c2]["key"])
                    if owner.get(v) == g:
                        item_rows[(same.find(v),) + keyval(rows[i], subj[c2]["key"][1:])].append(i)
                        used[c2] += 1
        labels = {}
        for c in used:
            per = defaultdict(list)
            for it, ix in item_rows.items():
                for i in ix:
                    if cls_of_row[i] == c:
                        per[it].append(i)
            labels[c] = {"reading": is_reading(rows, times, per), "rows": used[c]}
        # links: a field of this group's rows whose values are another group's owned keys
        links = Counter()
        for c in used:
            key = subj[c]["key"]
            for i in cls[c][:2000]:
                for p, v in rows[i].items():
                    if p in key:
                        continue
                    for x in values(v):
                        o = owner.get(vkey(p, x))
                        if o is not None and o != g:
                            links[(p, o)] += 1
        named = {}
        f = fold(rows, times, cls, subj, list(used), item_rows, labels, span_end,
                 [{"field": p, "to": o, "rows": k} for (p, o), k in links.most_common(8) if k >= 3])
        f["validation"] = validate(rows, times, item_rows, f, {c for c in used if not labels[c]["reading"]})
        f["id"] = g
        f["classes"] = {c: {"key": subj[c]["key"], "equivalent": subj[c]["equivalent"], "rows": used[c],
                            "of": len(cls[c]), "reading": labels[c]["reading"], "refined": subj[c]["refined"],
                            "mention": sorted(mention.get(c, ()))} for c in used}
        f["events"] = sum(used.values())
        f["item_keys"] = list(item_rows)[:5]
        f["_item_rows"] = item_rows
        materializations.append(f)
    tm["folds"] = _t.perf_counter() - t0
    unexplained = [c for c in cls if c not in subj]
    return {"classes": {c: len(ix) for c, ix in cls.items()}, "subjects": subj, "materializations": materializations,
            "unkeyed": unexplained, "timing": tm, "edges": edges}
