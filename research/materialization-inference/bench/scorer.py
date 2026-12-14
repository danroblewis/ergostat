"""The benchmark's scorer: what a method inferred, held against the answer key. Standard library only.

**A method's output** is a list of materializations, each a dict:

    {"name": str,                                  # anything
     "members": {EVENT_ID: {OBJECT_ID: STATE}},    # the events it takes, the object(s) each is about in it (an event
                                                   #   may be about several, and in several materializations), and each
                                                   #   object's state after the event (None when it has no state)
     "finished": [STATE, ...],                     # its finished states (optional)
     "key": [PATH, ...] or {FAMILY: [PATH, ...]},  # its key fields (optional, shown, not scored: grouping is)
     "attributes": [PATH, ...]}                    # (optional, shown)

**The truth** is ``{EVENT_ID: [[TYPE, OBJECT, STATE], ...]}`` over the scored events, and the key's ``types`` (each one's
``finished``).

**Matching.** Each true type is matched to the inferred materialization with the best F1 of event membership (the share of
its events the materialization holds, and the share of the materialization's events that are its). A true type is *found* when
that F1 is 0.5 or more. An inferred materialization *matches* when half its events or more are one true type's (else it is
spurious: it folds readings, noise, or a mixture).

**The metrics, per dataset:**

- ``types R`` the share of true types found; ``types P`` the share of inferred materializations that match a true type.
- ``key`` the true types whose objects the matched materialization groups right: each true object's events in one inferred
  object, and each inferred object one true object's (90% of objects both ways). Counted with overlap: an event about
  two accounts held by two inferred objects counts for each.
- ``ev P/R/F1`` event membership, micro over (event, true type) pairs: each inferred materialization labels its events with
  the true type it matches (none when spurious); overlapping membership counts once per pair.
- ``states`` the found types whose inferred states tell the true ones apart (each inferred state mostly one true state,
  and each true state mostly one inferred state, 0.8 both ways; names need not match).
- ``finished`` of the true types whose scored events reach a finished state, the found ones whose inferred finished
  states, mapped through that correspondence, are exactly the true finished set (both over the states the scored
  events show).
- ``splits`` true types whose events are spread over two inferred materializations or more (each with 10% of them or more,
  and each mostly this type's or no type's: an overlapping event in another type's materialization is not a split);
  ``merges`` inferred materializations that are the best match of two true types or more; ``obj split``/``obj merged``
  the objects split over several inferred objects, and the inferred objects holding several true ones, of the found
  types.
"""

from __future__ import annotations

from collections import Counter, defaultdict

FOUND = 0.5
KEY_OK = 0.9
STATE_OK = 0.8
SPLIT_SHARE = 0.1


def top(c: Counter):
    """A counter's commonest value and its count, a tie the least by its text: never the counter's order, which follows
    a set's (it differs with the hash seed), so that the same output is scored the same every run."""
    return min(c.items(), key=lambda kv: (-kv[1], str(kv[0])))


def score(truth: dict, materializations: list[dict], key: dict) -> dict:
    E_T: dict = defaultdict(set)
    objs_of: dict = {}                      # (eid, type) -> {obj: state}
    for eid, of in truth.items():
        for t, o, s in of:
            E_T[t].add(eid)
            objs_of.setdefault((eid, t), {})[str(o)] = None if s is None else str(s).lower()
    members = []                            # per materialization: {eid: {obj: state}} restricted to the scored events
    for p in materializations:
        m = {e: {str(o): s for o, s in (v or {}).items()} for e, v in (p.get("members") or {}).items() if e in truth}
        members.append(m)
    # each materialization's majority true type
    major, share = [], []
    for m in members:
        c = Counter()
        for e in m:
            ts = {t for t, _, _ in truth[e]} or {None}
            c.update(ts)
        if not m:
            major.append(None)
            share.append(0.0)
            continue
        t, n = top(c)
        major.append(t if t is not None and n >= 0.5 * len(m) else None)
        share.append(n / len(m))
    # true type -> materialization hits
    hits: dict = defaultdict(Counter)
    for pi, m in enumerate(members):
        for e in m:
            for t in {t for t, _, _ in truth[e]}:
                hits[t][pi] += 1
    types = {}
    best_of: dict = defaultdict(list)
    for t, es in sorted(E_T.items(), key=lambda kv: -len(kv[1])):
        row = {"events": len(es), "objects": len({o for e in es for o in objs_of[(e, t)]})}
        if not hits[t]:
            types[t] = {**row, "found": False, "f1": 0.0, "recall": 0.0, "precision": 0.0, "match": None}
            continue
        pi = max(hits[t], key=lambda i: 2 * hits[t][i] / (len(es) + len(members[i])))
        h = hits[t][pi]
        rec, prec = h / len(es), h / len(members[pi])
        f1 = 2 * h / (len(es) + len(members[pi]))
        row.update(match=materializations[pi].get("name"), recall=round(rec, 3), precision=round(prec, 3), f1=round(f1, 3),
                   found=f1 >= FOUND, spread=sum(1 for i, n in hits[t].items()
                                                 if n >= SPLIT_SHARE * len(es) and major[i] in (t, None)))
        if f1 >= FOUND:
            best_of[pi].append(t)
            row.update(_objects(t, es, members[pi], objs_of))
            row.update(_finished(row.pop("_as_true"), materializations[pi].get("finished") or [],
                                 (key.get("types", {}).get(t) or {}).get("finished") or []))
            row["key_paths"] = {"true": (key.get("types", {}).get(t) or {}).get("keys"), "inferred": materializations[pi].get("key")}
        types[t] = row
    # micro event membership over (event, true type) pairs
    truth_pairs = sum(len(v) for v in E_T.values())
    got = set()
    for pi, m in enumerate(members):
        lab = major[pi]
        for e in m:
            got.add((e, lab))
    tp = sum(1 for e, lab in got if lab is not None and (e, lab) in objs_of)
    ev_p = tp / len(got) if got else 0.0
    ev_r = tp / truth_pairs if truth_pairs else 0.0
    found = [t for t, r in types.items() if r["found"]]
    nonempty = [i for i, m in enumerate(members) if m]
    summary = {
        "events": len(truth), "true_types": len(E_T), "inferred": len(nonempty),
        "types_R": len(found) / max(1, len(E_T)),
        "types_P": sum(1 for i in nonempty if major[i] is not None) / max(1, len(nonempty)),
        "key_ok": sum(1 for t in found if types[t].get("key_ok")),
        "ev_P": ev_p, "ev_R": ev_r, "ev_F1": 2 * ev_p * ev_r / (ev_p + ev_r) if ev_p + ev_r else 0.0,
        "states_ok": sum(1 for t in found if types[t].get("states_ok")),
        "finished_ok": sum(1 for t in found if types[t].get("finished_ok")),
        "finished_of": sum(1 for t in E_T if _ends(t, E_T[t], objs_of, key)),
        "splits": sum(1 for r in types.values() if r.get("spread", 0) >= 2),
        "merges": sum(1 for v in best_of.values() if len(v) >= 2),
        "obj_split": sum(types[t].get("obj_split", 0) for t in found),
        "obj_merged": sum(types[t].get("obj_merged", 0) for t in found),
        "objects": sum(types[t]["objects"] for t in found),
        "items": sum(types[t].get("items", 0) for t in found),
    }
    spurious = [{"name": materializations[i].get("name"), "events": len(members[i]), "majority_share": round(share[i], 2)}
                for i in nonempty if major[i] is None]
    return {"summary": summary, "types": types, "spurious": spurious}


def _objects(t: str, es: set, m: dict, objs_of: dict) -> dict:
    """Grouping (each true object in one inferred object, each inferred object one true one's) and the states."""
    C: dict = defaultdict(Counter)
    n_a, n_x = Counter(), Counter()
    both = [e for e in sorted(es) if e in m]
    for e in both:
        A, X = objs_of[(e, t)], m[e]
        for a in A:
            n_a[a] += 1
            for x in X:
                C[a][x] += 1
        for x in X:
            n_x[x] += 1
    Cx: dict = defaultdict(Counter)
    for a, c in C.items():
        for x, k in c.items():
            Cx[x][a] = k
    complete = sum(1 for a in n_a if C[a] and top(C[a])[1] >= KEY_OK * n_a[a])
    pure = sum(1 for x in n_x if Cx[x] and top(Cx[x])[1] >= KEY_OK * n_x[x])
    c_share, p_share = complete / max(1, len(n_a)), pure / max(1, len(n_x))
    # states: each true object's events through its best inferred object
    best = {a: top(c)[0] for a, c in C.items() if c}
    pairs = []
    for e in both:
        for a, ts in objs_of[(e, t)].items():
            x = best.get(a)
            if x is not None and x in m[e] and m[e][x] is not None and ts is not None:
                pairs.append((str(m[e][x]).lower(), ts))
    by_i, by_t = defaultdict(Counter), defaultdict(Counter)
    for x, y in pairs:
        by_i[x][y] += 1
        by_t[y][x] += 1
    spure = sum(top(c)[1] for c in by_i.values()) / len(pairs) if pairs else 0.0
    scomp = sum(top(c)[1] for c in by_t.values()) / len(pairs) if pairs else 0.0
    return {"key_complete": round(c_share, 3), "key_pure": round(p_share, 3),
            "key_ok": c_share >= KEY_OK and p_share >= KEY_OK,
            "obj_split": len(n_a) - complete, "obj_merged": len(n_x) - pure, "items": len(n_x),
            "states_purity": round(spure, 3), "states_completeness": round(scomp, 3),
            "states_ok": bool(pairs) and spure >= STATE_OK and scomp >= STATE_OK,
            "_as_true": ({x: top(c)[0] for x, c in by_i.items()},
                         {s for e in es for s in objs_of[(e, t)].values() if s is not None})}


def _ends(t: str, es: set, objs_of: dict, key: dict) -> bool:
    """Whether the scored events show one of the type's true finished states."""
    fin = {str(x).lower() for x in (key.get("types", {}).get(t) or {}).get("finished") or []}
    return bool(fin) and any(s in fin for e in es for s in objs_of[(e, t)].values())


def _finished(as_true: tuple, inferred: list, true: list) -> dict:
    """Over the states the scored events show: the true finished ones seen, and the inferred finished ones seen,
    each mapped to the true state it mostly is."""
    mapping, seen = as_true
    mapped = sorted({mapping[str(x).lower()] for x in inferred if str(x).lower() in mapping})
    want = sorted({str(x).lower() for x in true} & seen)
    return {"finished_true": want, "finished_inferred": mapped, "finished_ok": (mapped == want) if want else None}


COLS = [("dataset", 18, "s"), ("names", 6, "s"), ("split", 5, "s"), ("events", 7, "d"), ("T", 3, "d"), ("P", 3, "d"),
        ("types R", 7, ".2f"), ("types P", 7, ".2f"), ("key", 5, "s"), ("ev P", 5, ".2f"), ("ev R", 5, ".2f"),
        ("ev F1", 5, ".2f"), ("states", 6, "s"), ("finish", 6, "s"), ("splits", 6, "d"), ("merges", 6, "d"),
        ("obj spl", 7, "s"), ("obj mrg", 7, "s"), ("us/ev", 6, "d")]


def row(dataset: str, cond: str, split: str, s: dict, us: float) -> list:
    T = s["true_types"]
    pct = lambda n, d: f"{100 * n / max(1, d):.0f}%"  # noqa: E731
    return [dataset, cond, split, s["events"], T, s["inferred"], s["types_R"], s["types_P"], f"{s['key_ok']}/{T}",
            s["ev_P"], s["ev_R"], s["ev_F1"], f"{s['states_ok']}/{T}", f"{s['finished_ok']}/{s['finished_of']}", s["splits"],
            s["merges"], pct(s["obj_split"], s["objects"]), pct(s["obj_merged"], s["items"]), int(us)]


def table(rows: list[list], markdown: bool = False) -> str:
    def cell(v, w, f):
        x = format(v, f) if not isinstance(v, str) else v
        return x.ljust(w) if f == "s" else x.rjust(w)
    if markdown:
        out = ["| " + " | ".join(c for c, _, _ in COLS) + " |",
               "|" + "|".join("---" if f == "s" else "---:" for _, _, f in COLS) + "|"]
        out += ["| " + " | ".join(cell(v, 0, f) for v, (_, _, f) in zip(r, COLS)) + " |" for r in rows]
        return "\n".join(out)
    out = ["  ".join(c.ljust(w) if f == "s" else c.rjust(w) for c, w, f in COLS)]
    out += ["  ".join(cell(v, w, f) for v, (_, w, f) in zip(r, COLS)) for r in rows]
    return "\n".join(out)
