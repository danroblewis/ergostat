"""Infer fold-up materializations from a raw event record, with no AI: the owner's manual workflow as a program
(productionised from research/materialization-inference/infer.py for the modelling2 template; run on a bounded sample of
the record kept by ``store.py``, never on the whole record).

The record is one mush of events. Nothing is assumed about which field is a key; the event's `type`, `source` and
ergostat's `item` are fields like the rest. The stages, each small and countable:

 1. classes     split the record into event classes: (source, type) and, inside, the few low-cardinality fields that
                best explain which fields an event has (its shape): detail-type, eventName, kind, a webhook's type.
 2. subjects    per class, the field (or fields) the events are about: an identifier-shaped field whose values recur
                in other events of the record (an id seen once is the event's own id, never an object's), the most
                values; else, or when it is too coarse or seen in one kind of event only, a key of several fields
                found level by level (keys.py: pairs, triples, at most four, as
                HyUCC and TANE search unique column combinations); refined by a second field when that field splits
                each object's events into consecutive objects (a version within a service).
 3. materializations the classes as kinds of object by inclusion dependencies between their keys' values, found from
                the values, beyond chance (joins.py: the id found under any field name, the owner's "expand the id
                across all events"); a kind contained one way in another is a step of its objects or another kind of
                object named by its ids (a relation, a link); a field naming another kind's objects makes the event
                about them too (an assignment about an order, its courier and its vehicle: in several materializations),
                or is a link.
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

from . import templates as tp
from . import flat
from .flat import values

TIME_RE = re.compile(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d")
NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")
QTY_RE = re.compile(r"^-?\d+(\.\d+)?(n|u|m|k|Ki|Mi|Gi|Ti|K|M|G|T|ms|s|%)$")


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
    if QTY_RE.match(v):
        return False                    # a quantity with its unit (128Mi, 250m, 12ms): a measurement, never a name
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


def depth_of(path: str) -> int:
    """How deep a path is nested (its structure, which hashing its names keeps): never what it is called."""
    return path.count(".") + path.count("[") + path.count("~")


def fingerprint(vals) -> str:
    """A tie between two fields broken by their values, never their names: the same choice whatever they are called."""
    import hashlib
    return hashlib.blake2b("\x1f".join(sorted({str(v) for v in vals})).encode(), digest_size=8).hexdigest()


def spread(seq, n: int) -> list:
    """At most ``n`` of ``seq``, spread evenly over all of it (a time-sorted list read across its whole span, never only
    its oldest part)."""
    seq = list(seq)
    if len(seq) <= n:
        return seq
    return [seq[k * len(seq) // n] for k in range(n)]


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
    best, best_gain, best_vals = None, 0.0, None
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
        if gain > best_gain + 1e-9 or (abs(gain - best_gain) < 1e-9 and best and
                                       (depth_of(p), fingerprint(vals)) < (depth_of(best), fingerprint(best_vals))):
            best, best_gain, best_vals = p, gain, vals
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
            name = f"{src}/{typ}" + "".join(f"[{flat.split(p)[-1]}={v}]" for p, v in label)
            out[name] = ss
            LABELS[name] = (f"{src}/{typ}", label)
            FAM_ST[f"{src}/{typ}"] = (src, typ)
    return out


CHANCE = True              # the key test against chance and the lifetime test (off: the spike's FD gate alone)
# (switches for measuring each part of the key search alone on the benchmark; all on in use)
SEVERAL = True             # keys of several fields by the level-wise search (keys.py)
STRICT = True              # a constant never a key, no pass by groups of one row (off: as before step 3)
# a materialization's state field (or none) chosen by the score (score.py: prior and held-out code length) instead of fold's
# formula. Off: measured on the benchmark, 2026-12-02, each dataset alone, it lost a kind of the tuning suite (longlife's
# documents, taken before by a candidate whose formula-chosen state field kept it from being read as measurements), 4
# finished states and 2 states, mean event F1 0.850 -> 0.847. A class's key chosen by the score among the fields that
# pass was measured too, and was worse still (keys right 73 -> 67 of 98, aws-sim's worst): removed; the key search's
# own tests against chance decide keys.
SCORE_STATE = False
DERIVED_SECOND = True      # an id inside a message a class's key only when none of its own fields is (templates.py).
                           # Measured off against on, 2026-12-02 (tuning, extra, extra2): on finds +3/+7/+0 kinds and
                           # +1/+3..5/0..-2 keys right, event F1 -0.003 to -0.012 (a Kubernetes Event about a
                           # ReplicaSet saying "Created pod: X" stays the ReplicaSet's)
KEY_EVIDENCE = None        # bits of object-ness evidence (score.objectness) a passing field needs over the chosen one
                           # to be the class's key instead (None: off). Measured on the benchmark, 2026-12-02, at 2:
                           # tuning keys right +3/+4 a suite, F1 unchanged or better; held-out keys +1/+2 but mix-202
                           # name-blind lost a kind (overlap's vehicle merged into its courier) and 3 states: off
KEY_CHANCE = 1.0           # ... only when the chosen one's own evidence is this many bits or fewer (no better than a
                           # random field's)
KEY_VOTE = None            # a learned vote on the key among the fields that passed, (rows, times, idx, pool, chosen) ->
                           # chosen (numbers/ensemble.py: modelling_adaboost, modelling_random_forest); None: modelling2's
STATUS_OBJECT = True       # a periodic class whose objects report a status (reports_status) is no reading
RUN = 2                    # events a status's value holds for in a row, on average, at least (status_stats)
SAME_NAMES = True          # a coarse key traded for an equivalent name of the object that is not coarse (subject())
WINDOW: tuple | None = None   # the record read's first and last times (the store's span): its edges censor lives
LABELS: dict = {}
FAM_ST: dict = {}          # a family's name -> (source, type)
EVENT_IDS: set = set()
FORCE: dict = {}           # class -> the field forced as its key (empty in modelling2; the relaxed searches' rounded key choice)
COARSE: dict = {}
UNIT = None                # the record's classes by source, for the key search over combinations (keys.Unit)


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
        name = fam + "".join(f"[{flat.split(p)[-1]}={v}]" for p, v in parent) + f"[{flat.split(path)[-1]}=*]"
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


SEP = "\x1f"


def vkey(p: str, x, dom: dict | None = None) -> str:
    """A value as the index holds it: a word or id as itself, wherever it is; a number with its field's domain
    (``domains.py``: the fields whose values are the same kind of thing, found from the values), else its field
    (numbers collide by chance across fields: a byte count is not a resource version). ``dom``: the domains (the
    store indexes numbers by field, ``{}``; the inference reads them by domain)."""
    x = str(x)
    if NUM_RE.match(x):
        q = p.replace("[0]", "[]")
        d = DOMAIN if dom is None else dom
        return d.get(q, q) + SEP + x
    return x


def by_domain(vc: Counter) -> Counter:
    """The store's value index (numbers by field) as the inference reads it (numbers by domain)."""
    if not DOMAIN:
        return vc
    out = Counter()
    for k, n in vc.items():
        if SEP in k:
            q, x = k.split(SEP, 1)
            k = DOMAIN.get(q, q) + SEP + x
        out[k] += n
    return out


def fd_strength(rows, idx, key, f) -> float:
    """How nearly key -> f holds on rows idx: the share of rows that agree with their group's commonest f (g3)."""
    by = defaultdict(Counter)
    for i in idx:
        k = tuple(str(scalar(rows[i].get(p))) for p in key)
        by[k][str(rows[i].get(f))] += 1
    return sum(c.most_common(1)[0][1] for c in by.values()) / max(1, len(idx))


def chance(rows, idx, key, f) -> tuple[float, float]:
    """key -> f's agreement (``fd_multi``), and the agreement of the same group sizes drawn at random: the key's
    values shuffled over the rows (seeded, so a decision is the same every time it is made on the same rows)."""
    import random
    d = fd_multi(rows, idx, key, f)
    ks = [str(scalar(rows[i].get(key))) for i in idx]
    random.Random(len(ks)).shuffle(ks)
    by = defaultdict(Counter)
    for k, i in zip(ks, idx):
        by[k][str(rows[i].get(f))] += 1
    tot = agree = 0
    for c in by.values():
        m = sum(c.values())
        if m >= 2:
            tot += m
            agree += c.most_common(1)[0][1]
    return d, (agree / tot if tot else 1.0)


def margin(gaps: list) -> float:
    """How near an edge of the record read an object's first or last event must be for its life to be censored there:
    the 90th percentile of the gaps between one object's events (a next event is likely within it); 0 with no gaps."""
    g = sorted(x for x in gaps if x > 0)
    return g[min(len(g) - 1, 9 * len(g) // 10)] if g else 0.0


def edges(times, idx) -> tuple[float, float]:
    """The record read's first and last times (``WINDOW``, the store's span), else those of the rows."""
    if WINDOW:
        return WINDOW
    ts = [times[i] for i in idx]
    return (min(ts), max(ts)) if ts else (0.0, 0.0)


def lifetimes(rows, times, idx, path, span) -> tuple[float | None, float | None]:
    """The median share of the class's span one of the field's values (seen twice or more) lives: over the values whose
    lives are seen whole (neither first nor last seen within a typical gap of the record read's edges: censoring), and
    over all (a lower bound for those cut by an edge). None when none recurs or the class has no span."""
    if span <= 0:
        return None, None
    at = {}
    for i in idx:
        v = str(scalar(rows[i].get(path)))
        a = at.get(v)
        at[v] = [times[i], times[i], 1, [times[i]]] if a is None else \
            [min(a[0], times[i]), max(a[1], times[i]), a[2] + 1, a[3] + [times[i]]]
    gaps = []
    for a in at.values():
        ts = sorted(a[3])
        gaps += [y - x for x, y in zip(ts, ts[1:])]
    mg = margin(gaps)
    lo, hi = edges(times, idx)
    lives = sorted((b - a) / span for a, b, k, _ in at.values() if k >= 2)
    whole = sorted((b - a) / span for a, b, k, _ in at.values() if k >= 2 and a - lo >= mg and hi - b >= mg)
    return (whole[len(whole) // 2] if whole else None), (lives[len(lives) // 2] if lives else None)


def lifetime(rows, times, idx, path, span) -> float | None:
    """The median share of the class's span one of the field's uncensored values lives (``lifetimes``)."""
    return lifetimes(rows, times, idx, path, span)[0]


def sequential(rows, times, idx, coarse, fine) -> float:
    """The share of the coarse field's groups whose fine values follow one another in time (each one's events after
    the last of the one before: versions in turn), rather than live at once (several objects)."""
    spans = defaultdict(dict)
    for i in idx:
        g, v = str(scalar(rows[i].get(coarse))), str(scalar(rows[i].get(fine)))
        a = spans[g].get(v)
        spans[g][v] = (times[i], times[i]) if a is None else (min(a[0], times[i]), max(a[1], times[i]))
    multi = [sorted(vs.values()) for vs in spans.values() if len(vs) >= 2]
    if not multi:
        return 0.0
    ok = sum(1 for vs in multi if all(b[0] >= a[1] for a, b in zip(vs, vs[1:])))
    return ok / len(multi)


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


def by_evidence(rows, times, idx, pool, s) -> dict:
    """The field among those that passed whose values are objects by the most evidence against chance (score.evidence:
    lives bounded, attributes determined, the same in each window; ``score.objectness``'s parts for them, in bits),
    taken over the one chosen only by ``KEY_EVIDENCE`` bits or more (a Bayes factor of ``2 ** KEY_EVIDENCE``): a
    random field holding more values (an editor of a document, a courier beside a vehicle) is not its key."""
    from . import score as sc
    opts = [c for c in pool if not c["once"] and not c.get("forced") and c["card"] >= 2]
    if s not in opts or len(opts) < 2:
        return s
    vals = {}
    bits = {}
    for c in opts:
        p = c["path"]
        st = []
        for i in idx:
            v = rows[i].get(p)
            if v is None:
                continue
            if i not in vals:
                vals[i] = {k: str(x) for k, x in rows[i].items() if not isinstance(x, tuple)}
            st.append((times[i], str(scalar(v)), "", None, vals[i]))
        ev = sc.evidence(st, {p})
        ob = sc.objectness(ev, None)
        bits[p] = -math.inf if ob is None else sum(ob["parts"][k] for k in ("life", "fd", "stab"))
        c["evidence_bits"] = None if ob is None else round(bits[p], 2)
        if c is s and (ob is None or (ev.get("multi") or 0) < 0.5 * ev["objects"]):
            return s       # (the chosen field's objects are mostly of one event here: it cannot show evidence, so none
                           # against it; another field's groups of several would win only by being groups)
    if bits[s["path"]] > KEY_CHANCE:
        return s           # (the chosen field's objects show evidence of their own: objects, if not these)
    best = max(opts, key=lambda c: (bits[c["path"]], c["card"], c["path"]))
    if best is not s and bits[best["path"]] - bits[s["path"]] >= KEY_EVIDENCE:
        return best
    return s


def pick(rows, times, idx, pool, tokens, prefer) -> dict:
    """The single field chosen among those that passed: the one its family's bigger kinds of event agreed on, else the
    most values (on a tie the value reaching more events, then the shallower path, then by its values, never its
    name); a lifecycle's key before an event's own id; and a field whose values live as long as the record, each
    holding the chosen one's values in turn (versions), before it."""
    n = len(idx)
    pool = sorted(pool, key=lambda c: (not c.get("forced"), -c["card"], c["once"], -c["reach"], c["depth"], c["fp"],
                                       c["path"]))
    if pool[0]["once"] and any(not c["once"] and lifecycle(rows, idx, c["path"], tokens) for c in pool):
        pool = [c for c in pool if not c["once"]]
    s = pool[0]
    for c in pool:
        if c["path"] in prefer and c["card"] >= 0.8 * s["card"]:
            s = c                        # the subject its bigger siblings agreed on
            break
    if KEY_EVIDENCE is not None:
        s = by_evidence(rows, times, idx, pool, s)
    if KEY_VOTE is not None:
        s = KEY_VOTE(rows, times, idx, pool, s)
    # the lifetime test (the spike's improvement 2, its error 5): a coarser candidate whose values live as long as the
    # record, which the chosen one's values (that come and go) each fall in, is the object; the chosen, its versions
    if s["lifetime"] is not None and s["lifetime"] < 0.5 and n >= 3 * max(1, s["card"]):   # (versions: many events each)
        for c in pool:
            if c is s or c["card"] < 2 or c["card"] >= s["card"] or c["once"] or c["lifetime_seen"] is None:
                continue
            if c["lifetime_seen"] >= 0.8 and fd_strength(rows, idx, [s["path"]], c["path"]) > 0.99 \
                    and sequential(rows, times, idx, c["path"], s["path"]) >= 0.8 \
                    and not lifecycle(rows, idx, s["path"], tokens):   # versions in turn, with no life of their own
                s = c
                break
    return s


def subject(rows, times, idx, vc, envelope=frozenset(), prefer=(), forced: str | None = None) -> dict | None:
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
        if rec < 0.5 and not once and p != forced:
            continue          # the event's own id: seen once, it names no object
        cands.append({"path": p, "card": len(distinct), "rec": rec, "once": rec < 0.5 and p != forced,
                      "forced": p == forced,
                      "numeric": all(NUM_RE.match(v) for v in distinct),
                      "boolean": distinct <= {"true", "false"},
                      "reach": sum(vc[vkey(p, v)] for v in distinct) / len(distinct),
                      "depth": depth_of(p), "fp": fingerprint(distinct)})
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
    span = (max(times[i] for i in idx) - min(times[i] for i in idx)) if idx else 0.0
    for c in cands:
        ps = [p for p in probes if p != c["path"]]
        # evidence against chance (the spike's improvement 2): the agreement of each probe within the candidate's
        # groups, against the same groups drawn at random (the candidate's values shuffled over its rows)
        best = (1.0, 0.0, 1.0) if not ps else max(
            ((d, b, (d - b) / max(1e-9, 1 - b)) for p in ps for d, b in [chance(rows, idx, c["path"], p)]),
            key=lambda x: x[2])
        c["det"], c["base"], c["gain"] = best
        c["vacuous"] = not ps            # (no other few-valued field to agree on: its agreement says nothing)
        c["multi"] = sum(1 for k in Counter(str(scalar(rows[i].get(c["path"]))) for i in idx).values() if k >= 2)
        c["lifetime"], c["lifetime_seen"] = lifetimes(rows, times, idx, c["path"], span)
        c["rows"] = n
    for c in cands:
        c["cadence"] = cadence(rows, times, idx, c["path"]) if c["det"] < 0.98 and not c["once"] else 0.0
    tried = []
    for c in cands:
        why = None
        if c["card"] <= 1 and STRICT:
            pass                        # one value for every event: a constant of these events, never a key
        elif c.get("forced"):
            why = "the key its family of types shares (each kind of event of it names the same objects by it)"
        elif c["once"]:
            why = "one event each, its own: a record"
        elif (c["multi"] >= 2 or not STRICT) and c["det"] >= 0.98 or c["card"] <= 1:
            why = "its groups agree on the class's other fields"
        elif c["multi"] < 2 and c["rec"] >= 0.9:
            why = "its values recur in other events: each object once here"   # (no pass by groups of one row each)
        elif CHANCE and c["det"] >= 0.9 and c["gain"] >= 0.8 and "[]" not in c["path"]:
            why = f"its groups agree beyond chance ({c['det']:.2f} against {c['base']:.2f})"
        elif c["cadence"] >= 0.6:
            why = "its values recur at a steady interval: a series' name"
        elif CHANCE and c["lifetime"] is not None and c["lifetime"] <= 0.5 and c["card"] >= 3 and c["rec"] >= 0.9 \
                and "[]" not in c["path"] and not c.get("numeric"):
            why = f"its values come and go (each lives {c['lifetime']:.2f} of the record) and recur: objects"
        if why is None and c["path"] in prefer and c["rec"] >= 0.9 and not c.get("numeric") and c["card"] >= 2:
            why = "the field its source's other kinds of event are keyed by, its values recurring there"
        c["passed"], c["why"] = why is not None, why or (
            "a constant of these events" if c["card"] <= 1 else
            f"its groups agree no more than chance ({c['det']:.2f} against {c['base']:.2f})")
        tried.append(c)
    cands = [c for c in cands if c["passed"]]
    # an id inside a message (templates.py) names what the message mentions; a field of the event's own that passes,
    # its groups agreeing on the class's other fields, names what the event is about: the message's id is no key then
    if DERIVED_SECOND and any(tp.slot(c["path"]) for c in cands):
        own_ = [c for c in cands if not tp.slot(c["path"]) and "~tpl" not in c["path"] and c["card"] >= 2
                and not c["once"] and not c.get("vacuous") and c["rec"] >= 0.9]
        if own_:
            cands = [c for c in cands if not tp.slot(c["path"])]
    # an object with a lifecycle in this class (its rows move through a verb or status) is what the class is about,
    # rather than each row's own one-event id (a webhook delivery's id beside its incident's id)
    tokens = [p for p, c in present.items() if c >= 0.9 * n and p not in ("source", "type")
              and 2 <= len({str(rows[i].get(p)) for i in idx}) <= 12
              and all(token_like(rows[i].get(p)) for i in spread(idx, 200) if rows[i].get(p) is not None)]
    pool = [c for c in cands if c["card"] >= 2] or cands
    s = pick(rows, times, idx, pool, tokens, prefer) if pool else None
    # keys of several fields (keys.py, the level-wise search) when no single field names the class's objects cleanly:
    # none passed, or the one chosen is too coarse (its groups hold several objects: the kinds of event come back)
    comp = None
    if SEVERAL and UNIT is not None and idx:
        from . import keys as ks
        src = str(rows[idx[0]].get("source"))
        lo, hi = WINDOW or edges(times, idx)
        args = (hi - lo, (lo, hi), margin)
        one = None if s is None or s["once"] or s.get("forced") else ks.evaluate(UNIT, src, (s["path"],), *args)
        # (a single field seen with one kind of event only shows no life: a key of several fields whose events are of
        # several kinds, in order, is better evidence of objects)
        if s is None or one is not None and (one.get("coarse", 0.0) >= ks.COARSE or one["kinds"] < 2):
            got = ks.search(UNIT, src, idx, *args, keyable, fingerprint, EVENT_IDS)
            comp = got["key"]
            if comp is not None and s is not None and one["coarse"] < ks.COARSE and comp["kinds"] < 2:
                comp = None                       # (no better evidence than the single field's)
            for e in [x for lv in got["levels"][1:] for x in lv][:12]:
                tried.append({"path": "+".join(e["combo"]), "fields": list(e["combo"]), "card": e["groups"],
                              "rows": e["rows"], "passed": e is comp, "det": e.get("gain", 0.0),
                              "base": round(e.get("p", 1.0), 6), "lifetime": e.get("life"),
                              "why": e.get("why") or "not tried: a part of it is enough"})
            if SAME_NAMES and comp is not None and one is not None and one.get("coarse", 0.0) >= ks.COARSE:
                # one object, several names (a name, a uid, a label), each fixing the others here: the name also given
                # to other kinds' objects of the source (an autoscaler and its deployment both called web) is coarse
                # across them; a name of its own is not, and is the key before the key of several fields found (which
                # would cut each object at its changing status: an episode, not an object)
                for c in pool:
                    if c is s or c["card"] != s["card"] or c["once"] or c.get("forced"):
                        continue
                    if fd_strength(rows, idx, [s["path"]], c["path"]) <= 0.99 or \
                            fd_strength(rows, idx, [c["path"]], s["path"]) <= 0.99:
                        continue
                    e = ks.evaluate(UNIT, src, (c["path"],), *args)
                    if not e["per_event"] and e.get("coarse", 0.0) < ks.COARSE and e["kinds"] >= 2:
                        s, one, comp = c, e, None
                        break
    if comp is not None:
        key = list(comp["combo"])
        return {"key": key, "equivalent": [], "card": comp["groups"], "rec": 1.0,
                "refined": {"path": key[1:], "composite": True, "evidence": comp.get("evidence"),
                            "gain": comp.get("gain"), "p": comp.get("p")},
                "cands": cands, "tried": tried}
    if s is None:
        return None
    equivalent = [c["path"] for c in pool if c is not s and c["card"] == s["card"]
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
            "once": bool(s["once"]), "cands": cands, "tried": tried}


def rows_has(v) -> bool:
    return v is not None


# ---------------------------------------------------------------------------------------------------------------
# Stage 3: materializations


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


SEP2 = "\x1e"


def composite_key(s) -> bool:
    return bool((s.get("refined") or {}).get("composite"))


def ident(row, s) -> tuple:
    """The row's object under its class's subject ``s``: its core value (the one the classes are joined by) and the
    rest of its key. A key of several fields found together (``keys.py``) is one value, all its fields joined; a key
    refined by a second field (a version within a service) is joined by its first."""
    if composite_key(s):
        vs = [scalar(row.get(p)) for p in s["key"]]
        if any(v is None for v in vs):
            return None, ()
        return SEP2.join(vkey(p, v) for p, v in zip(s["key"], vs)), ()
    return coreval(row, s["key"]), keyval(row, s["key"][1:])


def names_of(row, s):
    """The row's values for its class's key and the key's derived names (X~last, X[0]) equivalent to it."""
    if composite_key(s):
        v = ident(row, s)[0]
        return [v] if v is not None else []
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


def family_keys(rows, cls) -> dict:
    """Each class's key, found across the other kinds of event of its source rather than within one class (the owner's
    feature flags, 2026-12-02: flag.created keyed by one field, flag.done by another, the same ids), where a lifecycle
    longer than the record read leaves each id seen once in each class: ``{class: path}``. For each class of a source
    of two types or more, the field (held by 90% of its rows, id-shaped, not small numbers, mostly distinct within the
    class) of one domain (``domains.py``) with such a field of another type's class: the one sharing most values with
    them. What the fields or the types are called never decides."""
    by = defaultdict(list)
    for c in cls:
        src, typ = FAM_ST.get(LABELS.get(c, (c,))[0], (None, None))
        by[str(src or "")].append(c)
    out = {}
    for src, cs in by.items():
        types = {FAM_ST.get(LABELS.get(c, (c,))[0], (None, None))[1] for c in cs}
        if len(types) < 2:
            continue
        cand = {}
        for c in cs:
            ix = cls[c]
            have = Counter(p for i in ix for p in rows[i])
            for p, k in have.items():
                if k < 0.9 * len(ix) or not p.startswith("data.") or "[" in p or p.endswith("~last"):
                    continue
                vals = {str(scalar(rows[i].get(p))) for i in ix}
                if not vals or not all(keyable(x) for x in spread(sorted(vals), 200)) or len(vals) < max(2, 0.5 * len(ix)):
                    continue
                if all(NUM_RE.match(x) for x in vals) and sorted(len(x) for x in vals)[len(vals) // 2] < 3:
                    continue
                cand[(c, p)] = vals
        score: dict = defaultdict(float)
        for (ca, pa), va in cand.items():
            for (cb, pb), vb in cand.items():
                if cb == ca or FAM_ST.get(LABELS.get(cb, (cb,))[0]) == FAM_ST.get(LABELS.get(ca, (ca,))[0]):
                    continue
                if dom(pa) != dom(pb):
                    continue
                n = len(va & vb)
                if n < max(2, 0.05 * min(len(va), len(vb))):
                    continue                       # (an event's own id is in every kind of event, never shared)
                score[(ca, pa)] += n / min(len(va), len(vb))
        for c in cs:
            mine = [(v, depth_of(p), fingerprint(cand[(c, p)]), p) for (c_, p), v in score.items() if c_ == c]
            if mine:
                out[c] = max(mine, key=lambda x: (x[0], -x[1], x[2]))[3]
    return out


FAMILY_KEYED: dict = {}    # class -> its key found across its source's kinds of event (family_keys), while a search runs
DOMAIN: dict = {}          # a field's path -> its domain (domains.py), while a search runs
DOMAINS: list = []         # the pairs of fields found of one domain, with their evidence


def domain_of(p: str) -> str | None:
    """The field's domain, when it shares one with another field."""
    return DOMAIN.get(p.replace("[0]", "[]"))


def dom(p: str) -> str:
    """The field's domain, or the field itself (one field is one kind of value, whatever kinds of event hold it)."""
    q = p.replace("[0]", "[]")
    return DOMAIN.get(q, q)


def value_shape(v: str) -> str:
    """A value's shape: its letters a, its digits 9, runs collapsed (ff-4012 and ff-17 are both a-9)."""
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[0-9]", "9", re.sub(r"[A-Za-z]", "a", str(v))))


def lifecycle_kin(a: str, b: str, subj: dict, core: dict) -> bool:
    """Two classes of one object's lifecycle, even when the window shares few of their values: one source, other
    types, each keyed by a field of one domain (the same kind of values, found from the values), their values of one
    shape."""
    fa = FAM_ST.get(LABELS.get(a, (a,))[0], (None, None))
    fb = FAM_ST.get(LABELS.get(b, (b,))[0], (None, None))
    if fa[0] != fb[0] or fa == fb:
        return False
    ka, kb = subj[a]["key"][0], subj[b]["key"][0]
    if dom(ka) != dom(kb):
        return False
    if len(core[a] & core[b]) < 2:
        return False                               # (two sequences of one source, issues and pulls: never one)
    if a in FAMILY_KEYED and b in FAMILY_KEYED and ka == FAMILY_KEYED[a] and kb == FAMILY_KEYED[b]:
        return True                                # keyed by their source's key, found across them
    return commonest_shape(core[a]) == commonest_shape(core[b])


def commonest_shape(vals) -> str:
    """The commonest shape of a set of key values (``value_shape``), read over at most 500 of them spread over the set
    in its sorted order (never a set's own order, which differs from run to run), a tie the least shape."""
    c = Counter(value_shape(v.split(SEP, 1)[-1]) for v in spread(sorted(vals), 500))
    return min(c.items(), key=lambda kv: (-kv[1], kv[0]))[0] if c else ""


def join(rows, times, cls, subj, universe):
    """Materializations: the classes as kinds of object by inclusion dependencies between their key domains
    (``joins.object_types``: contained both ways, one lifecycle cut by the record read, siblings; a group contained one
    way a step of the other's objects, or another kind of object it names: a relation)."""
    from . import joins as jn
    # a class's values: those of its key and of the key's own derived names (an item and the id inside it, a list and
    # its first), so that two classes keyed by different names of one id still meet
    core = {c: {v for i in cls[c] for v in names_of(rows[i], subj[c])} for c in subj}
    got = jn.object_types(rows, times, cls, subj, core, universe, dict(UNIT.fields) if UNIT is not None else {})
    return got["groups"], core, got


# ---------------------------------------------------------------------------------------------------------------
# Stage 4: folds


def is_reading(rows, times, idx_by_item) -> bool:
    """A periodic class: many events per object at a steady interval (a metric, not a lifecycle)."""
    gaps, per = [], []
    for ix in idx_by_item.values():
        per.append(len(ix))
        ts = sorted(times[i] for i in ix)
        gaps += [b - a for a, b in zip(ts, ts[1:]) if b > a]
    if not gaps:
        return False
    # per value (the spike's improvement 4): most objects' events recur at a steady interval, each object's own. A
    # series seen three or four times counts when its gaps are all within a tenth of the interval a long steady series
    # of the class keeps (a sample of whole series holds short ones too: a volume that lived a quarter of an hour, read
    # every four minutes like the volumes that lived all day; three steps of one life a few seconds apart are not)
    steady, short, beat = [], [], []
    for ix in idx_by_item.values():
        ts = sorted({times[i] for i in ix})
        if len(ts) >= 5:
            g = sorted(b - a for a, b in zip(ts, ts[1:]))
            med = g[len(g) // 2]
            steady.append(med > 0 and (g[3 * len(g) // 4] - g[len(g) // 4]) / med < 0.5)
            if steady[-1]:
                beat.append(med)
        elif len(ts) >= 3:
            short.append(sorted(b - a for a, b in zip(ts, ts[1:])))
    for g in short:
        if g[0] > 0 and all(any(abs(x - b) <= 0.1 * b for b in beat) for x in g):
            steady.append(True)
    if len(steady) >= 3 and sum(steady) >= 0.6 * len(steady):
        return True
    if sorted(per)[len(per) // 2] < 8:
        return False
    gaps.sort()
    med = gaps[len(gaps) // 2]
    q1, q3 = gaps[len(gaps) // 4], gaps[3 * len(gaps) // 4]
    return med > 0 and (q3 - q1) / med < 0.6


def status_stats(rows, times, idx_by_item, key, most: int = 200) -> dict:
    """How a periodic class's fields behave within its objects (values only, never names), to tell an object reporting
    its status on a beat (an autoscaler: its name, spec and labels fixed, its replicas held for a while, then changed)
    from a metric series (its values new at every reading). Over its objects of five events or more (``most`` of them,
    spread), each field carried by nine in ten of their events and not of the key:
    - ``attrs``: fixed within nine objects in ten, with two values or more across them (an attribute of the object);
    - ``meas``: changing at almost every event (runs under ``RUN`` events on average), or a float, a quantity, a time:
      a measurement;
    - ``state``: a whole number or a word, changing within three objects in ten or more, each value held for ``RUN``
      events or more on average: a status."""
    objs = [ix for ix in idx_by_item.values() if len({times[i] for i in ix}) >= 5]
    objs = spread(sorted(objs, key=lambda ix: (len(ix), min(ix))), most)
    out = {"objects": len(objs), "attrs": 0, "meas": 0, "state": 0, "fields": 0}
    if len(objs) < 2:
        return out
    n = sum(len(ix) for ix in objs)
    have = Counter(p for ix in objs for i in ix for p in rows[i])
    keys = set(key)
    for p, k in have.items():
        if k < 0.9 * n or p in keys or p in ("source", "type", "id", "item", "causedby", "seq"):
            continue
        out["fields"] += 1
        fixed = changed = runs = cnt = 0
        across = set()
        kind_ok = True
        for ix in objs:
            seq = [rows[i].get(p) for i in sorted(ix, key=lambda i: (times[i], i))]
            seq = [str(v) for v in seq if v is not None]
            if not seq:
                continue
            across.update(seq[:1])
            if len(set(seq)) == 1:
                fixed += 1
            else:
                changed += 1
                runs += 1 + sum(1 for a, b in zip(seq, seq[1:]) if a != b)
                cnt += len(seq)
        for ix in spread(objs, 20):
            for i in spread(ix, 10):
                v = rows[i].get(p)
                if v is None:
                    continue
                if isinstance(v, (float, tuple)) or isinstance(v, int) and not isinstance(v, bool) and v > 10 ** 9 or \
                        isinstance(v, str) and (TIME_RE.match(v) or QTY_RE.match(v) or NUM_RE.match(v) and "." in v
                                                or not token_like(v) and not NUM_RE.match(v)):
                    kind_ok = False
        m = fixed + changed
        if not m:
            continue
        if fixed >= 0.9 * m:
            out["attrs"] += len(across) >= 2
        elif kind_ok and changed >= 0.3 * m and cnt >= RUN * runs:
            out["state"] += 1
        else:
            out["meas"] += 1
    return out


def reports_status(st: dict) -> bool:
    """An object reporting its status on a beat, not a metric series: a status field changing, and an attribute of
    the object besides its names (a metric series' labels are its key; its values are measurements)."""
    return st["state"] >= 1 and st["attrs"] >= 1


def fold(rows, times, cls, subj, group_classes, item_rows, labels, span_end, links_from, refs=frozenset()):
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
        COARSE[c] = fam + "".join(f"[{flat.split(p)[-1]}={v}]" for p, v in keep)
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
    if SCORE_STATE and len(options) > 1:
        # the score (score.py): each option's prior and its held-out code of the lifecycle's events, the kind of each
        # given the object's state and the state field's values by their transitions; the fewest bits wins
        from . import score as sc
        keys = {k for c in group_classes for k in (subj.get(c) or {}).get("key") or ()}
        base = [(times[i], it, COARSE.get(cls_of_row[i], cls_of_row[i]),
                 {p: str(v) for p, v in rows[i].items() if not isinstance(v, tuple)})
                for it, ix in item_rows.items() for i in ix if cls_of_row[i] in life_set]
        nf = len({p for x in base[:: max(1, len(base) // 300)] for p in x[3]})
        bits = {}
        for _, _, p, st in scored:
            # (a guard, not a choice: a field most of the lifecycle's events do not carry cannot be its state, as each
            # kind of event says its state by it; carried by nine in ten, as a class's fields are)
            if p is not None and sum(1 for x in base if p in x[3]) < 0.9 * len(base):
                bits[p] = math.inf
                continue
            s_ = [(t, it, k, v.get(p) if p else None, v) for t, it, k, v in base]
            got = sc.code(s_, key_fields=keys, state_field=p)
            # (states read from the kinds of event are the kinds: nothing more to write; a state field's are its values)
            nst = len(st["seen"]) if p else 0
            bits[p] = got["bits"] + sc.prior(1, len(life), len(keys) + (p is not None), nst, len(cls), nf)
            st["bits"] = round(bits[p], 1)
        if any(bits.values()):
            scored.sort(key=lambda x: (bits[x[2]], not x[1]))
    else:
        scored.sort(key=lambda x: (-x[0], not x[1]))
    _, _, state_field, states = scored[0]
    cls_states = next(st for _, _, p, st in scored if p is None)
    alternatives = [{"field": p, "score": sc_, "bits": st.get("bits")} for sc_, _, p, st in scored[1:4]]
    links = links_from
    own, ends = own_kinds(rows, times, item_rows, [c for c in life if c not in refs], subj, state_field)
    end_field = None if ends or not state_field else end_value(rows, times, item_rows, own, state_field)
    watch = watch_of(rows, times, item_rows, own) if WATCH else None
    return {"watch": watch, "items": nitems, "lifecycle_classes": life, "reading_classes": readings, "scope": sorted(scope),
            "attributes": sorted(attrs), "changing": sorted(changing), "state_field": state_field,
            "state_alternatives": alternatives,
            "states": states, "class_states": cls_states, "links": links, "own": own, "ends": ends,
            "end_field": end_field}


# the words a stream of keyed objects says each change by: an object made, changed, ended (a Kubernetes watch's ADDED,
# MODIFIED, DELETED; an audit log's created, updated, deleted; a change feed's insert, update, delete), whatever case
VERBS = {"create": ("added", "add", "created", "create", "inserted", "insert"),
         "update": ("modified", "modify", "updated", "update", "changed", "change", "patched", "patch"),
         "delete": ("deleted", "delete", "removed", "remove")}
WATCH = True               # a watch of objects (watch_of): their lifecycle drafted from its verbs, the end said before
                           # any is seen (off: an end only once the sample holds one, end_value and own_kinds)


def verb_role(v) -> str | None:
    """The change a word says (create, update, delete), or None: the word alone, whatever its case."""
    if not isinstance(v, str):
        return None
    w = v.strip().lower()
    return next((r for r, ws in VERBS.items() if w in ws), None)


def verb_like(create: str, role: str) -> str:
    """The word of ``role`` a stream that says ``create`` would say: its tense and case (ADDED -> DELETED, MODIFIED;
    created -> deleted, updated; insert -> delete, update)."""
    past = create.lower().endswith("ed")
    w = {"delete": "deleted" if past else "delete",
         "update": ("modified" if create.lower() == "added" else "updated") if past else "update"}[role]
    if create.isupper():
        return w.upper()
    return w.capitalize() if create[:1].isupper() else w


def watch_of(rows, times, item_rows, own) -> dict | None:
    """A watch of objects: a word field on every one of the objects' own events whose values are the words of a
    change (``VERBS``), one word for each change, the word of their making among them and, where an object has it, its
    first own event, once (``{path, create, update, delete, seen}``). Its word for their end is known before any
    object has ended: the one the sample holds, else the one a stream saying their making so says (``verb_like``:
    ADDED -> DELETED), so their lifecycle, with its end, is drafted from the first listing rather than from the first
    deletion. What the field or the words' stream is called never decides; the words are the evidence."""
    oset = set(own)
    n_cls, have_cls = Counter(), defaultdict(Counter)
    for ix in item_rows.values():
        for i in ix:
            c = cls_of_row[i]
            if c in oset:
                n_cls[c] += 1
                for p, v in rows[i].items():
                    if p not in ("source", "type") and isinstance(v, str) and verb_role(v):
                        have_cls[p][c] += 1
    best = None
    for p, by in have_cls.items():
        # (the kinds of the watch: the objects' own kinds saying the word on their every event; another stream's
        #  naming them by the same key, their metrics, is no part of it)
        mine = {c for c, k in by.items() if k >= 0.9 * n_cls[c]}
        if not mine:
            continue
        seqs = []
        for ix in item_rows.values():
            seq = [i for i in sorted(ix, key=lambda i: (times[i], i)) if cls_of_row[i] in mine]
            if seq:
                seqs.append(seq)
        if len(seqs) < 3:
            continue
        vals = Counter(rows[i][p] for s in seqs for i in s if rows[i].get(p) is not None)
        roles: dict = {}
        for v in vals:
            roles.setdefault(verb_role(v), []).append(v)
        if None in roles or "create" not in roles or any(len(ws) > 1 for ws in roles.values()):
            continue
        create = roles["create"][0]
        made = [s for s in seqs if any(rows[i].get(p) == create for i in s)]
        if len(made) < 3:
            continue
        once = sum(1 for s in made if sum(1 for i in s if rows[i].get(p) == create) == 1)
        if once < 0.9 * len(made) or rank(rows, made, p, create) > 0.25:
            continue                                     # (an object made again, or late in its life: no making)
        if "delete" in roles:
            ended = [s for s in seqs if any(rows[i].get(p) == roles["delete"][0] for i in s)]
            if rank(rows, ended, p, roles["delete"][0]) < 0.75:
                continue                                 # (objects going on long after their end: no end)
        got = {"path": p, "create": create,
               "update": roles["update"][0] if "update" in roles else verb_like(create, "update"),
               "delete": roles["delete"][0] if "delete" in roles else verb_like(create, "delete"),
               "seen": sorted(vals), "objects": len(made),
               "makes": sorted({cls_of_row[i] for s in made for i in s if rows[i].get(p) == create})}
        if best is None or (len(made), -depth_of(p), p) > (best["objects"], -depth_of(best["path"]), best["path"]):
            best = got
    return best


def rank(rows, seqs, p, v) -> float:
    """Where in its objects' lives a word comes, on average: 0 their first event, 1 their last (an event delivered a
    little out of order, a watch's MODIFIED arriving before its ADDED, moves it a little, never to the other end)."""
    at = []
    for s in seqs:
        ix = [k for k, i in enumerate(s) if rows[i].get(p) == v]
        if ix:
            at.append(ix[0] / (len(s) - 1) if len(s) > 1 else float(verb_role(v) == "delete"))
    return sum(at) / len(at) if at else 0.0


def end_value(rows, times, item_rows, own, field) -> dict | None:
    """Where no kind of event of their own ends the objects' lives (one kind holds the whole watch, its type a field),
    a value of a word field of their own events that does (``{path, value}``: ``data.type`` DELETED, once an object
    and its last own event in nine objects of ten, never its first), whose events still say a state other events say
    (a deleted pod's phase, Running): read as their state, the objects would never end."""
    oset = set(own)
    stats: dict = {}
    n_obj = 0
    for it, ix in item_rows.items():
        seq = [i for i in sorted(ix, key=lambda i: (times[i], i)) if cls_of_row[i] in oset]
        if len(seq) < 2:
            continue
        n_obj += 1
        seen = Counter()
        for i in seq:
            for p, v in rows[i].items():
                if p != field and p not in ("source", "type") and isinstance(v, str) and token_like(v):
                    seen[(p, v)] += 1
        for k, c in seen.items():
            x = stats.setdefault(k, [0, 0, 0, 0])
            x[0] += 1
            x[1] += c == 1
        for p, v in rows[seq[-1]].items():
            if (p, v) in stats:
                stats[(p, v)][2] += 1
        for p, v in rows[seq[0]].items():
            if (p, v) in stats:
                stats[(p, v)][3] += 1
    best = None
    for (p, v), (h, once, last, first) in stats.items():
        if h >= 3 and h >= 0.5 * n_obj and once >= 0.95 * h and last >= 0.9 * h and first <= 0.1 * h:
            if best is None or (last / h, h) > best[0]:
                best = ((last / h, h), p, v)
    if best is None:
        return None
    _, p, v = best
    said = {str(rows[i][field]) for ix in item_rows.values() for i in ix
            if cls_of_row[i] in oset and rows[i].get(p) == v and rows[i].get(field) is not None}
    other = {str(rows[i][field]) for ix in item_rows.values() for i in ix
             if cls_of_row[i] in oset and rows[i].get(p) != v and rows[i].get(field) is not None}
    return {"path": p, "value": v} if said & other else None


def own_kinds(rows, times, item_rows, life, subj, field) -> tuple[list[str], dict]:
    """The kinds of event that are the objects' own (of ``life``, the kinds keyed as the group's, not those naming its
    objects beside their own: those keyed by the path most of their events are keyed by: a pod's watch events by its
    own name, not the kubelet's Events naming it by their involvedObject), and those of them
    that end an object's life (``ends``: a watch's DELETED, once an object and its last own event in nine objects of
    ten, never its first), each with the state field's values its events still carry where other own kinds carry them
    too (a DELETED pod still says Running: read as its state, the pod would stay running for ever). Events of another
    kind naming the object are not its lifecycle: they leave its state as it was (``draft.candidate``)."""
    paths = Counter()
    for it, ix in item_rows.items():
        for i in ix:
            c = cls_of_row[i]
            k = tuple((subj.get(c) or {}).get("key") or ()) if c in life else ()
            if k:
                paths[k] += 1
    if not paths:
        return list(life), {}
    path = paths.most_common(1)[0][0]
    own = [c for c in life if tuple((subj.get(c) or {}).get("key") or ()) == path]
    oset = set(own)
    have, once, last, first, vals = Counter(), Counter(), Counter(), Counter(), defaultdict(set)
    for it, ix in item_rows.items():
        seq = [i for i in sorted(ix, key=lambda i: (times[i], i)) if cls_of_row[i] in oset]
        if len(seq) < 2:
            continue
        n = Counter(cls_of_row[i] for i in seq)
        for c, k in n.items():
            have[c] += 1
            once[c] += k == 1
        last[cls_of_row[seq[-1]]] += 1
        first[cls_of_row[seq[0]]] += 1
        if field:
            for i in seq:
                if rows[i].get(field) is not None:
                    vals[cls_of_row[i]].add(str(rows[i][field]))
    ends = {}
    for c in own:
        h = have[c]
        if h >= 3 and once[c] >= 0.95 * h and last[c] >= 0.9 * h and first[c] <= 0.1 * h and len(own) >= 2:
            ends[c] = sorted(vals[c] & set().union(*(vals[x] for x in own if x != c)))
    return own, ends


cls_of_row: list = []
ABSORBING = True            # a state no object ever left, the last of each object seen in it: an end (insight wave2-1)


def state_stats(rows, times, item_rows, life_set, span_end, field):
    """Start and finished states, the directly-follows counts, and how items end: by the class label, or field.
    Censoring: an object whose first event is within a typical gap (``margin``) of the record read's start may have
    begun before it (left-censored), one whose last is that near its end may go on (right-censored); the start states
    are read from the objects not left-censored, the finished from those not right-censored (all of them when fewer
    than three are), while every object counts as evidence for the order of states."""
    seqs = []
    gaps = []
    for it, ix in item_rows.items():
        ix = [i for i in sorted(ix, key=lambda i: (times[i], i)) if cls_of_row[i] in life_set]
        if field:
            ix = [i for i in ix if rows[i].get(field) is not None]
            seq = [str(rows[i][field]) for i in ix]
        else:
            seq = [COARSE.get(cls_of_row[i], cls_of_row[i]) for i in ix]
        if not seq:
            continue
        gaps += [times[b] - times[a] for a, b in zip(ix, ix[1:])]
        seqs.append((seq, times[ix[0]], times[ix[-1]]))
    mg = margin(gaps)
    lo, hi = WINDOW or ((min(t for _, t, _ in seqs), span_end) if seqs else (0.0, span_end))
    left = [s_ for s_ in seqs if s_[1] - lo < mg]
    right = [s_ for s_ in seqs if hi - s_[2] < mg]
    use_l = len(seqs) - len(left) >= 3
    use_r = len(seqs) - len(right) >= 3
    first, last, occ, dfg = Counter(), Counter(), Counter(), Counter()
    occ_l, occ_r = Counter(), Counter()
    moved = 0
    for seq, t0, t1 in seqs:
        comp = [v for k, v in enumerate(seq) if k == 0 or seq[k - 1] != v]
        moved += len(comp) > 1
        lc, rc = use_l and t0 - lo < mg, use_r and hi - t1 < mg
        if not lc:
            first[comp[0]] += 1
        if not rc:
            last[comp[-1]] += 1
        for v in set(comp):
            occ[v] += 1
            if not lc:
                occ_l[v] += 1
            if not rc:
                occ_r[v] += 1
        for a, b in zip(comp, comp[1:]):
            dfg[(a, b)] += 1
    n = sum(first.values())
    start = [v for v, c in first.items() if c >= 0.1 * n and c >= 0.9 * occ_l[v]]
    finished = []
    for v, c in last.items():
        out = sum(k for (a, b), k in dfg.items() if a == v)
        if c >= 3 and out <= 0.05 * occ[v] and c >= 0.8 * occ_r[v]:
            finished.append(v)
    if ABSORBING:
        # (or absorbing: a state no object ever left, the last of every object seen in it, three or more of them,
        #  censored or not: an end however late in the record it comes; insight wave2-1)
        lastall = Counter(([v for k, v in enumerate(seq) if k == 0 or seq[k - 1] != v] or [None])[-1]
                          for seq, _, _ in seqs)
        for v, c in lastall.items():
            if v is not None and v not in finished and c >= 3 and c == occ[v] and \
                    not any(k for (a, b), k in dfg.items() if a == v) and any(b == v for (_, b) in dfg):
                finished.append(v)
    return {"start": sorted(start), "finished": sorted(finished), "first": dict(first), "last": dict(last),
            "dfg": {f"{a} -> {b}": k for (a, b), k in dfg.most_common(40)}, "n": n, "seen": dict(occ),
            "moved": moved / len(seqs) if seqs else 0.0,
            "censored": {"left": len(left) if use_l else 0, "right": len(right) if use_r else 0, "of": len(seqs)}}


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


def reset() -> None:
    """The module's state of one search (and joins' and draft's) forgotten: each inference starts from nothing, so that
    the same events give the same materializations whatever was inferred before in the process."""
    global WINDOW, UNIT, cls_of_row
    from . import draft, joins
    LABELS.clear()
    FAM_ST.clear()
    EVENT_IDS.clear()
    COARSE.clear()
    FAMILY_KEYED.clear()
    DOMAIN.clear()
    DOMAINS.clear()
    WINDOW, UNIT, cls_of_row = None, None, []
    joins._CLS_SET.clear()
    draft.SKIPPED.clear()
    draft.NUMBERS.clear()


def infer(times: list[float], rows: list[dict], vc=None, profiles=None, window=None, choose=None) -> dict:
    """The materializations the rows hold. ``vc``: how many events of the whole record hold each value (the store's index,
    numbers by field: ``vkey(p, x, {})``); else counted over the rows. ``profiles``: each field's value profile over
    the whole record read (the store's, ``profile.py``); else made from the rows. The fields' domains are found from
    the profiles first (``domains.py``), and numbers are indexed by their domain. ``window``: the record read's first
    and last times (the store's span; else the rows'): an object's life cut by either is censored there.
    ``choose`` (None: every choice this module's own): a search's structure put in place of the choices made here:
    ``{keys: {class: key}, groups: [[class, ...], ...]}``, each class's key (``key_option``) and which keyed classes
    are one kind of object (``chosen_groups``)."""
    import time as _t
    tm = {}
    reset()
    global WINDOW
    WINDOW = tuple(window) if window else ((min(times), max(times)) if times else None)
    t0 = _t.perf_counter()
    cls = classes(rows)
    global cls_of_row
    cls_of_row = [None] * len(rows)
    for c, ix in cls.items():
        for i in ix:
            cls_of_row[i] = c
    from . import keys as ks
    global UNIT
    UNIT = ks.Unit(rows, times, cls, cls_of_row, token_like)
    tm["classes"] = _t.perf_counter() - t0

    t0 = _t.perf_counter()
    from . import domains as dm
    from . import profile as pf
    if profiles is None:
        profiles = pf.build(rows, times)
    found, kept = dm.domains(profiles)
    DOMAIN.clear()
    for p_, r_ in found.items():
        DOMAIN.setdefault(p_.replace("[0]", "[]"), r_.replace("[0]", "[]"))
    DOMAINS[:] = kept
    tm["domains"] = _t.perf_counter() - t0

    t0 = _t.perf_counter()
    vc = value_counts(rows) if vc is None else by_domain(vc)
    tm["value index"] = _t.perf_counter() - t0

    t0 = _t.perf_counter()
    # the envelope: fields in most classes of a source (an event's own id, its time): never a one-event object's id
    by_src = defaultdict(list)
    for c, ix in cls.items():
        by_src[c.split("/")[0]].append(ix)
    envelope = set()                      # (the record's own ids name events: subject() leaves them, by their values)
    EVENT_IDS.clear()
    EVENT_IDS.update(str(r["id"]) for r in rows if "id" in r)
    for src, ixs in by_src.items():
        if len(ixs) < 2:
            continue
        have = Counter(p for ix in ixs for p in set().union(*(rows[i].keys() for i in spread(ix, 50))))
        envelope |= {p for p, k in have.items() if k >= 0.5 * len(ixs)}
    subj = {}
    fam_keys = family_keys(rows, cls)
    FAMILY_KEYED.clear()
    FAMILY_KEYED.update(fam_keys)
    votes = defaultdict(Counter)          # (source, type) -> subject paths chosen, by rows
    for c, ix in sorted(cls.items(), key=lambda kv: -len(kv[1])):
        fam = c.split("[")[0]
        src = "@" + c.split("/")[0]               # and its source's: a small type keyed as its source's others are
        s = subject(rows, times, ix, vc, frozenset(envelope),
                    [p for p, _ in votes[fam].most_common()] + [p for p, _ in votes[src].most_common()],
                    FORCE.get(c) or fam_keys.get(c))
        if s:
            subj[c] = s
            if composite_key(s):
                continue                          # (a key of several fields is no single field's vote)
            votes[fam][s["key"][0]] += len(ix)
            votes[src][s["key"][0]] += len(ix)
    unsplit(rows, times, cls, subj, vc, frozenset(envelope))
    for c, ix in cls.items():
        for i in ix:
            cls_of_row[i] = c
    from . import joins as jn
    universe = jn.universes(rows)         # (how many values of each kind the sample holds: the chance tests' draws)
    UNIT.__init__(rows, times, cls, cls_of_row, token_like)
    subj.update(jn.named_elsewhere(rows, cls, subj, UNIT, universe, EVENT_IDS, fingerprint))   # (keyed by what
    # other kinds of event give their objects: a courier's shifts)
    tm["subjects"] = _t.perf_counter() - t0

    if choose is not None:
        chosen_keys(subj, choose.get("keys") or {})
    t0 = _t.perf_counter()
    groups, core, joined = join(rows, times, cls, subj, universe)
    if choose is not None and choose.get("groups") is not None:
        groups, joined = chosen_groups(subj, groups, joined, choose["groups"])
    tm["join"] = _t.perf_counter() - t0

    t0 = _t.perf_counter()
    from . import joins as jn
    span_end = max(times) if times else 0.0
    # each group's objects: its classes' rows by their key's value; one object under several names (an item, the id
    # inside it): the names a row gives together are one object
    built = {}
    for g, cs in groups.items():
        item_rows = defaultdict(list)
        used = defaultdict(int)
        same = DSU()
        for c in cs:
            for i in cls[c]:
                ns = names_of(rows[i], subj[c])
                for x in ns[1:]:
                    same.union(x, ns[0])
        for c in cs:
            for i in cls[c]:
                v, rest = ident(rows[i], subj[c])
                if v is None:
                    continue
                item_rows[(same.find(v),) + rest].append(i)
                used[c] += 1
        labels = {}
        for c in used:
            per = defaultdict(list)
            for it, ix in item_rows.items():
                for i in ix:
                    if cls_of_row[i] == c:
                        per[it].append(i)
            labels[c] = {"reading": is_reading(rows, times, per), "rows": used[c]}
            if labels[c]["reading"]:
                # (an object reporting its status on a beat is no metric series: its events are about it)
                s_ = status_stats(rows, times, per, list(subj[c]["key"]) + list(subj[c].get("equivalent") or []))
                labels[c]["status"] = s_
                if STATUS_OBJECT and reports_status(s_):
                    labels[c]["reading"] = False
        built[g] = (item_rows, used, labels, same)
    # the fields naming other kinds' objects: the events about several objects (overlap), or links (joins.references)
    # (the kinds of object events can be about: a lifecycle, or several kinds of event of one object, each on a beat (a
    # courier's shift started and ended every day); never one series of readings alone)
    life = {g for g, (_, used, labels, _) in built.items()
            if any(not labels[c]["reading"] for c in used) or len(used) >= 2}
    once = {c for c, s in subj.items() if s.get("once")}
    refs = jn.references(rows, times, cls, subj, groups, {g: b[0] for g, b in built.items()}, life,
                         dict(UNIT.fields) if UNIT is not None else {}, universe, once, EVENT_IDS)
    via = defaultdict(dict)                          # group -> class -> the fields naming the group's objects
    for h, cs in refs["members"].items():
        for c, ps in cs.items():
            if h in groups:
                own = list(subj[c]["key"][:1]) if c in groups[h] else []    # (its own key and the other object's)
                via[h][c] = own + sorted(p for p in ps if p not in own)
    materializations = []
    for g, cs in sorted(groups.items(), key=lambda kv: -sum(len(cls[c]) for c in kv[1])):
        item_rows, used, labels, same = built[g]
        for c, ps in via.get(g, {}).items():
            took = 0
            for i in cls[c]:
                hit = set()
                for p in ps:
                    x = scalar(rows[i].get(p))
                    if x is None or not keyable(x):
                        continue
                    v = same.find(vkey(p, x))
                    if (v,) in item_rows and v not in hit:
                        hit.add(v)
                        if c not in groups[g] or p != ps[0]:
                            item_rows[(v,)].append(i)
                took += bool(hit)
            used[c] = took
            labels.setdefault(c, {"reading": False, "rows": took})
        links = [{"field": x["field"], "to": x["to"], "relation": x["relation"], "class": x["class"],
                  "contained": x["contained"], "why": x["why"]} for x in refs["links"].get(g, [])]
        links += [{"field": None, "to": r["to"], "relation": "child", "contained": r["contained"],
                   "why": "its key's values are the other's, one way, and it lives a life of its own"}
                  for r in joined["relations"] if r["from"] == g]
        used = {c: k for c, k in used.items() if k}
        f = fold(rows, times, cls, subj, list(used), item_rows, labels, span_end, links, frozenset(via.get(g, {})))
        f["validation"] = validate(rows, times, item_rows, f, {c for c in used if not labels[c]["reading"]})
        f["id"] = g
        f["classes"] = {}
        for c in used:
            if c in via.get(g, {}):
                ps = via[g][c]
                f["classes"][c] = {"key": ps, "equivalent": [], "rows": used[c], "of": len(cls[c]),
                                   "reading": labels[c]["reading"], "refined": None, "mention": [],
                                   "via": "reference", "any": len(ps) > 1}
            else:
                f["classes"][c] = {"key": subj[c]["key"], "equivalent": subj[c]["equivalent"], "rows": used[c],
                                   "of": len(cls[c]), "reading": labels[c]["reading"], "refined": subj[c]["refined"],
                                   "status": labels[c].get("status"),
                                   "mention": [], "via": "key"}
        f["events"] = len({i for ix in item_rows.values() for i in ix})
        f["item_keys"] = list(item_rows)[:5]
        f["_item_rows"] = item_rows
        materializations.append(f)
    tm["folds"] = _t.perf_counter() - t0
    unexplained = [c for c in cls if c not in subj]
    return {"classes": {c: len(ix) for c, ix in cls.items()}, "subjects": subj, "materializations": materializations,
            "unkeyed": unexplained, "timing": tm, "joins": joined["tests"], "relations": joined["relations"],
            "references": refs["tests"], "domains": kept, "vc": vc,
            "groups": {g: list(cs) for g, cs in groups.items()}}


def key_option(s: dict, opt: str) -> dict | None:
    """A class's subject with the key ``opt`` (its fields joined by ``+``; ``""``: none) in place of the one chosen:
    one of the fields, or keys of several fields, ``subject`` tried."""
    if opt == "":
        return None
    if opt == "+".join(s["key"]):
        return s
    for c in s.get("tried") or []:
        if c["path"] != opt:
            continue
        fields = list(c.get("fields") or [c["path"]])
        composite = len(fields) > 1
        return {"key": fields, "equivalent": [], "card": c.get("card", 0), "rec": c.get("rec", 1.0),
                "refined": {"path": fields[1:], "composite": True} if composite else None,
                "once": bool(c.get("once")), "cands": s.get("cands") or [], "tried": s.get("tried") or []}
    return s


def chosen_keys(subj: dict, keys: dict) -> None:
    """Each class's key as a search chose it (``{class: key}``, ``key_option``); a class it chose none for unkeyed."""
    for c, opt in keys.items():
        if c not in subj:
            continue
        s = key_option(subj[c], opt)
        if s is None:
            del subj[c]
        else:
            subj[c] = s


def chosen_groups(subj: dict, groups: dict, joined: dict, parts: list) -> tuple[dict, dict]:
    """The keyed classes as kinds of object as a search chose them (``parts``: lists of classes; a keyed class in none
    is a kind of its own), each named by its first class; the relations found between kinds kept between the new ones."""
    of, out = {}, {}
    for cs in parts:
        cs = sorted(c for c in cs if c in subj and c not in of)
        if cs:
            out[cs[0]] = cs
            for c in cs:
                of[c] = cs[0]
    for c in sorted(subj):
        if c not in of:
            out[c] = [c]
            of[c] = c
    rel, seen = [], set()
    for r in joined.get("relations") or []:
        a, b = of.get(r["from"]), of.get(r["to"])
        if a and b and a != b and (a, b) not in seen:
            seen.add((a, b))
            rel.append({**r, "from": a, "to": b})
    return out, {**joined, "relations": rel}
