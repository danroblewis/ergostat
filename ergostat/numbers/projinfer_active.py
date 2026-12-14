"""modelling_active's strategy: active learning by uncertainty sampling, with learning as folds (docs/MODELLING_ACTIVE.md).

The parts of the inference are modelling2's (``numbers/projinfer``: the store's counters and sample, value profiles,
domains, the key search, joins, drafting, the validator's Bayesian score, the judge path). What differs is how the
expensive work is chosen:

- **Learning as folds.** Each new event of the record updates running sufficient statistics and is never read again:
  per family (source and type) its count, the shapes its events have (which fields they carry) and a decayed Beta
  posterior on the share of its events its current key names; per candidate materialization, the same Beta for its own
  key, a bounded table of its objects' last kinds of event, the transition counts between kinds (start included) and
  the marginal counts of kinds.
- **Prequential (test, then learn).** Each event is first *predicted* by every candidate whose families hold it: the
  object its key names (a known one, or a new one), and the object's next kind of event from its last (smoothed
  toward the marginal); the bits that prediction costs, and whether its best guess was right, are recorded *before*
  the counts take the event in. So every candidate carries a live held-out error (``bits``, ``err``: exponentially
  weighted) and its gain over the family's marginal (``base``), with no window ever re-read.
- **Uncertainty.** A candidate never verified is as uncertain as can be (1). A verified one carries the decision the
  verification made (pass or fail) and the statistics it was made on (``mu0``: the share keyed then, ``L0``: its bits
  an event then); its uncertainty is the posterior probability that the decision no longer holds: the keyed share
  fallen ``DRIFT`` under ``mu0`` (a pass) or risen ``DRIFT`` over it (a fail), by the Beta's normal approximation,
  or its prequential bits risen over ``L0`` (its lifecycle no longer predicts its events). A family is as uncertain as
  can be until its key was searched; then its own Beta, or (none of its candidates passing) its evidence grown by a
  quarter since the search, as modelling2's hysteresis.
- **The oracle is the data.** The expensive checks (the key search over the sample, a candidate's validation held
  out on the sample) are spent on the most uncertain first (ordered by -uncertainty, ties broken by the seeded
  generator), at most ``budget`` a step; with fresh evidence only (``FRESH`` events since the last check, a rejected
  one's grown by a quarter): never the same question twice on the same evidence.
- **Quarantine.** An event whose shape its family has never had, in a family regular enough that an unseen shape is
  improbable (Good-Turing: its singletons' share under ``quarantine``), is an implausible outlier: held back from the
  store (the key search's evidence) so that it cannot skew key discovery, and released into it when its shape comes
  back ``RELEASE`` times (a new kind of event, not noise). The quarantine is bounded (``QMAX``; the oldest leave it
  as residual, never folded).
- **Rest.** No family and no candidate uncertain, the residual within its goal: nothing runs; new events wake it.

Deterministic given the seed and the events. Standard library only."""

from __future__ import annotations

import hashlib
import json
import math
import random
from contextlib import contextmanager

DECAY = 1 - 1 / 500          # the Beta posteriors' forgetting a event (an effective memory of about 500 events)
EWMA = 1 / 200               # the prequential error's weight a event
DRIFT = 0.05                 # the change in keyed share that would overturn a decision
BITS = 0.75                  # bits an event the prequential code may rise over its verified level before it is doubted
FRESH = 20                   # events a verified candidate needs since its last check before it is checked again
GROW = 1.25                  # a rejected candidate's (or an unkeyed family's) evidence grown by a quarter: asked again
OBJS = 1000                  # objects remembered a candidate (their last kind of event), the oldest forgotten first
FAMILY_MIN = 30              # events a family needs before its key is searched (store.FAMILY_MIN)
SHAPES = 64                  # shapes counted a family (more: irregular, never quarantined)
QUARANTINE_MIN = 50          # events a family needs before an unseen shape of it is doubted
RELEASE = 3                  # a quarantined shape seen this many times: a new kind of event, released
QMAX = 2000                  # events held in quarantine at most (the oldest leave it, as residual)
START = "\x00start"


# ---- the state: a table of its own beside the store's


@contextmanager
def opened(p, path=None):
    from .projinfer import store as st
    with st.opened(p, path) as c:
        c.executescript("""
            create table if not exists active(k text primary key, v text);
            create table if not exists quar(seq integer primary key, fam text, shape text, ev text);
            create index if not exists quar_shape on quar(fam, shape);
        """)
        yield c


def load(c) -> dict:
    """Every family's and candidate's statistics: {"fam": {fam: s}, "cand": {ident: s}}."""
    out = {"fam": {}, "cand": {}}
    for k, v in c.execute("select k, v from active"):
        kind, _, name = k.partition(":")
        if kind in out:
            out[kind][name] = json.loads(v)
    return out


def save(c, stats: dict, only: set | None = None) -> None:
    rows = [(f"{kind}:{name}", json.dumps(s, sort_keys=True)) for kind in ("fam", "cand")
            for name, s in stats[kind].items() if only is None or (kind, name) in only]
    c.executemany("insert or replace into active(k, v) values (?, ?)", rows)


def drop(c, idents) -> None:
    c.executemany("delete from active where k = ?", [(f"cand:{i}",) for i in idents])


def meta(c, k: str, default=None):
    from .projinfer import store as st
    return st.meta(c, "active_" + k, default)


def set_meta(c, k: str, v) -> None:
    from .projinfer import store as st
    st.set_meta(c, "active_" + k, v)


# ---- the posteriors


def phi(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2))


def beta(s: dict) -> tuple[float, float]:
    """The keyed share's posterior mean and standard deviation (Beta(a, b), from a uniform prior)."""
    a, b = s.get("a", 1.0), s.get("b", 1.0)
    mu = a / (a + b)
    return mu, math.sqrt(mu * (1 - mu) / (a + b + 1))


def observe(s: dict, ok: bool) -> None:
    s["a"] = DECAY * s.get("a", 1.0) + (1.0 if ok else 0.0)
    s["b"] = DECAY * s.get("b", 1.0) + (0.0 if ok else 1.0)
    if s.get("decision") and s.get("mu0") is None and s["a"] + s["b"] >= 2 + FRESH:
        s["mu0"] = s["a"] / (s["a"] + s["b"])     # (decided on too little: its level calibrated from what came after)


def overturned(s: dict) -> float:
    """The posterior probability that the decision made on ``s`` no longer holds (keyed share moved by DRIFT)."""
    if s.get("mu0") is None:
        return 0.0
    mu, sd = beta(s)
    sd = max(sd, 1e-6)
    if s.get("decision") == "pass":
        return phi(((s.get("mu0", mu) - DRIFT) - mu) / sd)
    return phi((mu - (s.get("mu0", mu) + DRIFT)) / sd)


def uncertainty(s: dict) -> float:
    """A candidate's: 1 never verified; else the chance its decision is overturned (by its keyed share, or by its
    prequential bits risen over their verified level), in [0, 1]."""
    if not s.get("decision"):
        return 1.0
    u = overturned(s)
    if s.get("L0") is not None and s.get("n", 0) - s.get("n_at", 0) >= FRESH:
        u = max(u, min(1.0, max(0.0, s.get("bits", 0.0) - s["L0"] - BITS) / 2))
    return round(u, 6)


def due(s: dict) -> bool:
    """Fresh evidence since its last check: never verified, or FRESH events more (a fail's grown by a quarter)."""
    if not s.get("decision"):
        return True
    n, at = s.get("n", 0), s.get("n_at", 0)
    if n - at < FRESH:
        return False
    return s["decision"] == "pass" or n >= GROW * max(1, at)


def family_uncertainty(f: dict) -> float:
    """A family's: 1 until its key was searched (with FAMILY_MIN events); searched, its key's chance of having drifted
    when a candidate of it passed; else (no candidate of it passing) 1 once its evidence grew by a quarter."""
    n = f.get("n", 0)
    if n < FAMILY_MIN:
        return 0.0
    if f.get("searched") is None:
        return 1.0
    if f.get("decision") == "pass":
        return round(overturned(f), 6)
    return 1.0 if n >= GROW * max(1, f["searched"]) else 0.0


def uncertain_families(stats: dict, threshold: float) -> list[str]:
    return sorted(k for k, f in stats["fam"].items() if family_uncertainty(f) > threshold)


VERIFIABLE = ("folded", "validated")


def verifiable(x: dict) -> bool:
    """A candidate the verifier may check: drafted (folded), validated and not yet proposed, or rejected by a check
    (never one rejected by the candidate finder: a reading, a record, a duplicate; it is drafted again on its own)."""
    if x.get("state") in VERIFIABLE and not x.get("change"):
        return True
    return x.get("state") == "rejected" and x.get("checked") is not None and bool(x.get("variants"))


def ranked(stats: dict, cands: dict, threshold: float, seed: int, step: int) -> list[tuple[float, str]]:
    """The candidates to check, the most uncertain first (ties by the seeded generator): those over ``threshold`` with
    fresh evidence."""
    rng = random.Random(f"{seed}:{step}")
    out = []
    for ident in sorted(cands):
        x = cands[ident]
        if not verifiable(x):
            continue
        s = stats["cand"].get(ident) or {}
        u = uncertainty(s)
        if u > threshold and due(s):
            out.append((-u, rng.random(), ident))
    out.sort()
    return [(-u, ident) for u, _, ident in out]


def checked(s: dict, passed: bool) -> None:
    """A verification's answer (the oracle: the data) taken as the decision, and the evidence it was made on."""
    mu, _ = beta(s)
    s["decision"] = "pass" if passed else "fail"
    s["mu0"] = mu if s.get("a", 1.0) + s.get("b", 1.0) >= 2 + FRESH else None
    s["L0"] = s.get("bits") if s.get("n", 0) >= FRESH else None
    s["n_at"] = s.get("n", 0)
    s["checks"] = s.get("checks", 0) + 1


# ---- the prequential fold


def shape(r: dict) -> str:
    return hashlib.sha256("|".join(sorted(r)).encode()).hexdigest()[:12]


def keyval(r: dict, opts: list) -> str | None:
    """The object an event's row names under a candidate's key options (each {"paths", "any"}): the first option
    whose fields it holds (a composite key: all of them; a reference: any one)."""
    from .projinfer.infer import keyable, scalar
    for o in opts:
        vals = []
        for p_ in o["paths"]:
            x = scalar(r.get(p_))
            if x is None or not keyable(x):
                if o.get("any"):
                    continue
                vals = None
                break
            vals.append(str(x))
            if o.get("any"):
                break
        if vals:
            return "\x1f".join(vals)
    return None


def predict(s: dict, kind: str, v: str) -> tuple[float, float, bool]:
    """The bits the candidate's prediction of this event's kind costs (from its object's last kind, smoothed toward
    the marginal), the marginal's bits, and whether its best guess was right: before the event is learned."""
    m = s.setdefault("M", {})
    n = sum(m.values())
    k = len(m) + 1
    pm = (m.get(kind, 0) + 1) / (n + k)
    prev = s.setdefault("objs", {}).get(v, START)
    row = s.setdefault("T", {}).get(prev) or {}
    tot = sum(row.values())
    p = (row.get(kind, 0) + pm) / (tot + 1)
    guess = max(row, key=lambda x: (row[x], x)) if row else (max(m, key=lambda x: (m[x], x)) if m else None)
    return -math.log2(p), -math.log2(pm), guess == kind


def learn(s: dict, kind: str, v: str) -> None:
    objs = s["objs"]
    prev = objs.pop(v, START)
    row = s["T"].setdefault(prev, {})
    row[kind] = row.get(kind, 0) + 1
    s["M"][kind] = s["M"].get(kind, 0) + 1
    objs[v] = kind
    while len(objs) > OBJS:
        objs.pop(next(iter(objs)))


def step_event(stats: dict, by_fam: dict, fam: str, r: dict, touched: set) -> None:
    """One event folded: its family's statistics, then each candidate holding its family tested, then taught."""
    f = stats["fam"].setdefault(fam, {"n": 0, "shapes": {}})
    f["n"] += 1
    sh = f["shapes"]
    k = shape(r)
    if k in sh or len(sh) < SHAPES:
        sh[k] = sh.get(k, 0) + 1
    if f.get("opts"):
        observe(f, keyval(r, f["opts"]) is not None)
    touched.add(("fam", fam))
    for ident in by_fam.get(fam, ()):
        s = stats["cand"][ident]
        opts = (s.get("fams") or {}).get(fam) or []
        v = keyval(r, opts)
        s["n"] = s.get("n", 0) + 1
        observe(s, v is not None)
        touched.add(("cand", ident))
        if v is None:
            s["miss"] = s.get("miss", 0) + 1
            continue
        sp = s.get("state_path")
        kind = fam + ("|" + str(r.get(sp)) if sp and r.get(sp) is not None else "")
        bits, base, hit = predict(s, kind, v)
        s["seen"] = s.get("seen", 0) + 1
        w = max(EWMA, 1 / s["seen"])               # (a running mean until it has 1/EWMA events)
        s["bits"] = (1 - w) * s.get("bits", 0.0) + w * bits
        s["base"] = (1 - w) * s.get("base", 0.0) + w * base
        s["err"] = (1 - w) * s.get("err", 0.0) + w * (0.0 if hit else 1.0)
        learn(s, kind, v)


def plausible(f: dict, k: str, q: float) -> bool:
    """Whether an event of shape ``k`` is plausible in its family: a shape it has had, or a family young or irregular
    enough that a new shape is expected (the chance of an unseen shape, Good-Turing's singletons a event, over q)."""
    sh = f.get("shapes") or {}
    n = f.get("n", 0)
    if q <= 0 or k in sh or n < QUARANTINE_MIN or len(sh) >= SHAPES:
        return True
    ones = sum(1 for x in sh.values() if x == 1)
    return (ones + 1) / (n + 1) >= q


def fold(p, path=None, chunk: int = 25_000, backfill: int = 100_000, events=None, quarantine: float = 0.01) -> dict:
    """The record's new events (or ``events``) folded: each tested against the candidates, then taught to them; the
    implausible held in quarantine; the rest (and the released) folded into the store, as modelling2 folds them."""
    import fnmatch

    from ..spec.items import TRANSCRIPT_TYPES
    from .projinfer import flat
    from .projinfer import store as st
    from .projinfer import templates as tp
    from .unexplained import own
    with opened(p, path) as c:
        cursor, last = meta(c, "cursor"), None
        if events is None:
            last = p.events.last_seq()
            if cursor is None or last < cursor:
                cursor = max(0, last - backfill)
            evs = p.events.query(n=None, after_seq=cursor, first=chunk, skip=(TRANSCRIPT_TYPES,))
        else:
            evs = [e for e in events if not fnmatch.fnmatchcase(str(e.get("type") or ""), TRANSCRIPT_TYPES)]
        stats = load(c)
        msgs = st.miner(c).messages()
        by_fam: dict = {}
        for ident, s in sorted(stats["cand"].items()):
            for fam in s.get("fams") or {}:
                by_fam.setdefault(fam, []).append(ident)
        kept, held, touched = [], [], set()
        for e in evs:
            if own(e):
                kept.append(e)                         # (the store counts ergostat's own and leaves them out)
                continue
            fam = st.family(e)
            r = tp.derive(flat.flatten(st.raw(e)), msgs)
            f = stats["fam"].get(fam) or {}
            k = shape(r)
            if not plausible(f, k, quarantine):
                held.append((int(e.get("seq") or 0), fam, k, json.dumps(st.raw(e), default=str)))
                continue
            step_event(stats, by_fam, fam, r, touched)
            kept.append(e)
        released = []
        if held:
            c.executemany("insert or replace into quar(seq, fam, shape, ev) values (?, ?, ?, ?)", held)
            for fam, k in sorted({(h[1], h[2]) for h in held}):
                n = c.execute("select count(*) from quar where fam = ? and shape = ?", (fam, k)).fetchone()[0]
                if n >= RELEASE:                       # its shape came back: a new kind of event, not an outlier
                    rows = c.execute("select seq, ev from quar where fam = ? and shape = ? order by seq",
                                     (fam, k)).fetchall()
                    c.execute("delete from quar where fam = ? and shape = ?", (fam, k))
                    for seq, ev in rows:
                        e = {**json.loads(ev), "seq": seq}
                        step_event(stats, by_fam, fam, tp.derive(flat.flatten(st.raw(e)), msgs), touched)
                        released.append(e)
        n_q = c.execute("select count(*) from quar").fetchone()[0]
        expired = 0
        if n_q > QMAX:
            expired = n_q - QMAX
            c.execute("delete from quar where seq in (select seq from quar order by seq limit ?)", (expired,))
        save(c, stats, touched)
        if events is None:
            seqs = [int(e["seq"]) for e in evs if e.get("seq") is not None]
            cursor = max([cursor, *seqs])
            if len(evs) < chunk:
                cursor = max(cursor, last)
            set_meta(c, "cursor", cursor)
        set_meta(c, "quarantined", int(meta(c, "quarantined", 0)) + len(held))
        set_meta(c, "released", int(meta(c, "released", 0)) + len(released))
        set_meta(c, "expired", int(meta(c, "expired", 0)) + expired)
    got = st.fold(p, events=sorted(kept + released, key=lambda e: int(e.get("seq") or 0)), path=path or st.path_of(p))
    return {**got, "read": len(evs), "held": len(held), "released": len(released), "expired": expired}


# ---- what the key search and the verifier tell the statistics


def keys_of(res: dict, drafts: dict) -> dict:
    """Each draft's key options by family, from the search's result: {ident: {"fams": {fam: [opts]}, "state_path"}}."""
    from .projinfer import infer as inf
    out = {}
    projs = res.get("materializations") or []
    for ident, d in drafts.items():
        g = d.get("group")
        if g is None or g >= len(projs):
            continue
        pcls = projs[g].get("classes") or {}
        fams: dict = {}
        for cname in d.get("classes") or []:
            x = pcls.get(cname)
            if not x or not x.get("key"):
                continue
            lab = inf.LABELS.get(cname, (cname,))[0]
            src, typ = inf.FAM_ST.get(lab, (None, lab))
            opt = {"paths": list(x["key"]), "any": bool(x.get("any") or x.get("via") == "reference"),
                   "rows": x.get("rows", 0)}
            fams.setdefault(f"{src or ''}/{typ or ''}", []).append(opt)
        for opts in fams.values():
            opts.sort(key=lambda o: (-o["rows"], o["paths"]))
        out[ident] = {"fams": {f: [{"paths": o["paths"], "any": o["any"]} for o in os_] for f, os_ in fams.items()},
                      "state_path": d.get("state_path")}
    return out


def searched(c, res: dict, drafts: dict, cands_before: dict | None = None) -> None:
    """After a key search: each draft's key options kept on its statistics (new: from nothing; the key changed: its
    tables started again), and each family marked searched, at the evidence it had."""
    stats = load(c)
    touched = set()
    got = keys_of(res, drafts)
    for ident, k in got.items():
        s = stats["cand"].get(ident)
        if s is None or s.get("fams") != k["fams"] or s.get("state_path") != k["state_path"]:
            s = {"fams": k["fams"], "state_path": k["state_path"], "n": 0}
            stats["cand"][ident] = s
        touched.add(("cand", ident))
    for fam, f in stats["fam"].items():
        if f.get("n", 0) >= FAMILY_MIN:
            f["searched"] = f["n"]
            f["opts"] = next((k["fams"][fam] for _, k in sorted(got.items()) if fam in k["fams"]), None)
            f["a"], f["b"] = 1.0, 1.0
            f.pop("decision", None)
            touched.add(("fam", fam))
    save(c, stats, touched)


def decided(c, results: dict, cands: dict) -> None:
    """The verifier's answers taken into the statistics: each candidate's decision, and each family's (passing when a
    candidate holding it passed)."""
    stats = load(c)
    touched = set()
    for ident, passed in results.items():
        s = stats["cand"].setdefault(ident, {"n": 0})
        checked(s, passed)
        touched.add(("cand", ident))
    for fam, f in stats["fam"].items():
        ok = any(cands.get(i, {}).get("state") in ("validated", "written") and fam in (s.get("fams") or {})
                 for i, s in stats["cand"].items())
        want = "pass" if ok else None
        if f.get("searched") is not None and f.get("decision") != want:
            if ok:
                mu, _ = beta(f)
                f["decision"], f["mu0"] = "pass", mu if f.get("a", 1) + f.get("b", 1) >= 2 + FRESH else None
            else:
                f.pop("decision", None)
            touched.add(("fam", fam))
    save(c, stats, touched)


def forget(c, cands: dict) -> None:
    """The statistics of candidates no longer drafted (retired) dropped."""
    stats = load(c)
    drop(c, [i for i in stats["cand"] if (cands.get(i) or {}).get("state") in (None, "retired")])


def summary(stats: dict, cands: dict, threshold: float) -> dict:
    """What the sensors read: the uncertain families and candidates, the mean uncertainty, the prequential error."""
    us = [uncertainty(s) for i, s in stats["cand"].items() if verifiable(cands.get(i) or {})]
    live = [s for i, s in stats["cand"].items() if (cands.get(i) or {}).get("state") in ("validated", "written")
            and s.get("seen")]
    return {"families": len(uncertain_families(stats, threshold)),
            "candidates": sum(1 for i, s in stats["cand"].items() if verifiable(cands.get(i) or {})
                              and uncertainty(s) > threshold and due(s)),
            "mean_uncertainty": round(sum(us) / len(us), 4) if us else 0.0,
            "error": round(sum(s.get("err", 0.0) for s in live) / len(live), 4) if live else 0.0,
            "bits": round(sum(s.get("bits", 0.0) for s in live) / len(live), 4) if live else 0.0}
