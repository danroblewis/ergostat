"""The generative templates' learning loop, over modelling2's incremental state (``projinfer.store``: its bounded
sample of whole objects, its drafts and candidates), never over the record.

**The dataset** is the sample's events (``gen`` table, one row an event: its signature, its label, its weight in the
model, its state). **The labels** come from ergostat's own expensive checks, the teacher: an event the key search
drafted into a kind of object (a draft's target) is that kind's, unless the validator rejected the candidate (then
``none``); an event of a kind's family naming one of its objects by value is that kind's; an event arriving after
the search, of a family the search put nineteen in twenty of its events in one kind, is that kind's (``majors``); an
event of a family the search read and drafted into no kind is ``none`` (a reading, a record, noise); anything else is
unknown, never learned. The arrival error is over the newest ``RECENT`` verdicts.
The bench's answer keys are never read.

**Prequential**: each new event is scored by the model as it is before the event (or any of its batch) is learned:
its guess at arrival, compared with its label when the teacher gives one (``arrival-error``).

**States**: ``waiting`` (scored at arrival, not yet learned: no label yet, or labelled and next), ``learned`` (in the
model, guessed right now), ``misfit`` (in the model, guessed wrong now), ``quarantined`` (labelled, but implausible
under its kind: kept out of the model; naive Bayes only), ``unknown`` (the teacher cannot say). A label that changes
(a new search) takes the event back out of the model (a negative fold) and it is learned again under the new one.

**Spending the expensive check**: a family due a key search (modelling2's rule: new, or grown by a quarter) is searched
only when the model is unsure of it (``gate``): too few of its events scored, or more than ``doubt`` of them guessed
with a posterior under ``confidence``, guessed against their label, or quarantined; or the model itself misses its
error goal. Otherwise the search is spared: the cheap model already explains the family's new events."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass

from . import features as ft

LEAST = 8                   # events of a family scored before the model may spare its search
GROW = 1.25                 # evidence grown by a quarter: a decision made again
MAJOR = 0.95                # the share of a family's events the search put in one kind: its later events that kind's
RECENT = 1000               # the newest verdicts the arrival error is the share of


@dataclass
class Settings:
    method: str = "nb"                 # nb | lda
    seed: int = 1
    confidence: float = 0.9            # the posterior a guess needs to be sure
    doubt: float = 0.1                 # the share of a family's events unsure past which its search is spent
    error: float = 5.0                 # the error goal (%): train-error <= error
    limit: float = 40.0                # nb: d2 past which an event is implausible under its kind
    eta: float = 1.0                   # nb: the reweighting gain
    floor: float = 0.05                # nb: the variance floor
    residual: float = 5.0              # nb: the quarantined share (%) the review holds under
    ridge: float = 0.01                # lda: added to every covariance's diagonal
    top: int = 5                       # lda: the top rung (5: QDA)
    batch: int = 2000                  # new events a step scores at most
    rescore: int = 1000                # verdicts refreshed a step at most (the stalest first)
    evaluate: int = 600                # lda: learned events an evaluation judges at most (seeded)


def tables(c) -> None:
    c.executescript("""
        create table if not exists gen(id text primary key, seq integer, fam text, toks text, x text, label text,
            w real default 0, state text, guess text, p real, conf real, d2 real, ver integer default 0,
            arrival text, aright integer, r integer);
        create index if not exists gen_state on gen(state, ver);
        create index if not exists gen_fam on gen(fam);
        create index if not exists gen_seq on gen(seq);
    """)


def _meta(c, k, default=None):
    r = c.execute("select v from meta where k = ?", (k,)).fetchone()
    return json.loads(r[0]) if r else default


def _set(c, k, v) -> None:
    c.execute("insert or replace into meta(k, v) values (?, ?)", (k, json.dumps(v)))


def _h(*parts) -> int:
    return int.from_bytes(hashlib.sha256("\x1f".join(map(str, parts)).encode()).digest()[:7], "big")


# ---- the model


class Model:
    """The classifier (naive Bayes or discriminant analysis) and its bookkeeping, kept in the store's meta (``gen``)."""

    def __init__(self, c, s: Settings):
        self.s = s
        self.st = _meta(c, "gen", {}) or {}
        from .da import DA
        from .nb import NB
        m = self.st.get("model")
        self.m = NB(ft.DIM, s.floor, m) if s.method == "nb" else DA(s.seed, s.ridge, m)
        self.version = int(self.st.get("version") or 0)

    def fold(self, toks, x, kind, w) -> None:
        self.m.fold(toks, x, kind, w)
        self.version += 1

    def posterior(self, toks, x) -> dict:
        return self.m.posterior(toks, x)

    def plausible(self, toks, x, kind) -> tuple[bool, float]:
        if self.s.method != "nb":
            return True, 0.0
        return self.m.plausible(toks, x, kind, self.s.limit)

    def save(self, c) -> None:
        self.st["model"] = self.m.state()
        self.st["version"] = self.version
        _set(c, "gen", self.st)


def guess(post: dict) -> tuple[str | None, float]:
    if not post:
        return None, 0.0
    k = max(post, key=lambda k: (post[k], k))
    return k, post[k]


# ---- the teacher


def teacher(c) -> dict:
    """The labels ergostat's own checks give: ``label_of`` (event id -> kind), ``kind_fams`` (family -> kinds),
    ``names`` (value -> kinds whose objects it names), ``searched`` (families the key search read), ``sig`` (changes
    when any of them does)."""
    raw = c.execute("select v from meta where k = 'drafts'").fetchone()
    cands = _meta(c, "candidates", {}) or {}
    searched = sorted(r[0] for r in c.execute("select fam from fam where searched > 0"))
    sig = hashlib.sha256(((raw[0] if raw else "") + json.dumps(sorted((k, x.get("state")) for k, x in cands.items()))
                          + json.dumps(searched)).encode()).hexdigest()[:16]
    drafts = json.loads(raw[0]) if raw else {}
    label_of, kind_fams, names = {}, {}, {}
    for ident, d in sorted(drafts.items()):
        x = cands.get(ident) or {}
        good = not d.get("why") and x.get("state") not in ("rejected", "retired")
        for i in d.get("target") or []:
            if good:
                label_of.setdefault(i, ident)
            else:
                label_of.setdefault(i, "none")
        if not good:
            continue
        for s_, t in d.get("families") or []:
            kind_fams.setdefault(f"{s_ or ''}/{t or ''}", []).append(ident)
        for k in d.get("keys") or []:
            names.setdefault(str(k), []).append(ident)
    return {"sig": sig, "label_of": label_of, "kind_fams": kind_fams, "names": names, "searched": set(searched)}


def label(T: dict, eid: str, fam: str, toks: list[str]) -> str | None:
    if eid in T["label_of"]:
        return T["label_of"][eid]
    ks = T["kind_fams"].get(fam)
    if ks:
        named = [k for k in ks if "o=" + k in toks]
        if len(named) == 1:
            return named[0]
    if fam in (T.get("major") or {}):
        return T["major"][fam]
    if ks:
        return None
    if fam in T["searched"]:
        return "none"
    return None


def majors(T: dict, rows: list) -> dict:
    """Family -> the kind the key search put ``MAJOR`` of its events in, of those it read (the events of the family
    sampled up to the newest it labelled): an event of the family arriving after the search is that kind's, by the
    search's own verdict on its family, until the next search says otherwise."""
    horizon = max((r[7] for r in rows if r[0] in T["label_of"]), default=None)
    if horizon is None:
        return {}
    n: dict = {}
    by: dict = {}
    for eid, fam, *_, seq in rows:
        if seq > horizon:
            continue
        n[fam] = n.get(fam, 0) + 1
        lab = T["label_of"].get(eid)
        if lab is not None:
            by.setdefault(fam, {}).setdefault(lab, 0)
            by[fam][lab] += 1
    out = {}
    for fam, ks in by.items():
        k, m = max(ks.items(), key=lambda kv: (kv[1], kv[0]))
        if m >= MAJOR * n[fam]:
            out[fam] = k
    return out


def aliases(raw: dict, old: dict) -> dict:
    """The kinds the new search drafted, each under the label its events had (a kind's id is its main kind of event
    and its key's path, which move as evidence grows: the same objects under a new id): a new kind takes the old
    label most of its events had, half of them at least, the largest overlap first, each old label once."""
    over: dict = {}
    size: dict = {}
    for eid, r in raw.items():
        if r in (None, "none"):
            continue
        size[r] = size.get(r, 0) + 1
        o = old.get(eid)
        if o not in (None, "none"):
            over[(r, o)] = over.get((r, o), 0) + 1
    out, used = {}, set()
    for (r, o), n in sorted(over.items(), key=lambda kv: (-kv[1], kv[0])):
        if r in out or o in used or n < 0.5 * size[r]:
            continue
        out[r] = o
        used.add(o)
    raws = set(size)
    return {r: o for r, o in out.items() if r != o and o not in raws or r == o}


# ---- the loop


def _time(e: dict) -> float:
    try:
        return float(e.get("time") or 0.0)
    except (TypeError, ValueError):
        from datetime import datetime
        try:
            return datetime.fromisoformat(str(e["time"]).replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError):
            return 0.0


def step(c, s: Settings, msgs: dict | None = None) -> dict:
    """The learner: relabel when the teacher changed, forget what left the sample, score the new events (prequential),
    learn the labelled (or quarantine the implausible), refresh the stalest verdicts. Bounded by ``batch`` and
    ``rescore``."""
    from ..projinfer import flat
    from ..projinfer import templates as tp
    tables(c)
    M = Model(c, s)
    T = teacher(c)
    out = {"relabelled": 0, "forgotten": 0, "scored": 0, "learned": 0, "quarantined": 0, "readmitted": 0,
           "unlearned": 0, "rescored": 0}
    # 1. the teacher changed: every row's label again; a learned row whose label moved taken out and learned again
    T["major"] = M.st.get("major") or {}
    T["alias"] = M.st.get("alias") or {}
    if M.st.get("sig") != T["sig"]:
        rows = c.execute("select id, fam, toks, x, label, w, state, seq from gen").fetchall()
        T["major"] = M.st["major"] = majors(T, rows)
        raw = {r[0]: label(T, r[0], r[1], json.loads(r[2])) for r in rows}
        T["alias"] = M.st["alias"] = aliases(raw, {r[0]: r[4] for r in rows})
        upd = []
        for eid, fam, toks, x, old, w, state, _ in rows:
            new = T["alias"].get(raw[eid], raw[eid])
            if new == old:
                continue
            if w:
                M.fold(json.loads(toks), json.loads(x), old, -w)
                out["unlearned"] += 1
            upd.append((new, "waiting" if new is not None else "unknown", eid))
        c.executemany("update gen set label = ?, w = 0, state = ? where id = ?", upd)
        out["relabelled"] = len(upd)
        M.st["sig"] = T["sig"]
    # 2. what left the sample (its objects dropped wholesale): taken out of the model and forgotten
    gone = c.execute("select id, toks, x, label, w from gen where seq not in (select seq from sample)").fetchall()
    for eid, toks, x, lab, w in gone:
        if w:
            M.fold(json.loads(toks), json.loads(x), lab, -w)
    c.executemany("delete from gen where id = ?", [(g[0],) for g in gone])
    out["forgotten"] = len(gone)
    # 3. the new events, scored before any of them is learned
    cursor = int(M.st.get("cursor") or 0)
    new = c.execute("select seq, fam, ev, h from sample where seq > ? order by seq limit ?", (cursor, s.batch)).fetchall()
    last_h, last_f = M.st.get("last_h") or {}, M.st.get("last_f") or {}
    ins = []
    for seq, fam, ev, h in new:
        e = json.loads(ev)
        t = _time(e)
        row = tp.derive(flat.flatten(e), msgs) if msgs else flat.flatten(e)
        go = t - last_h[str(h)] if h is not None and str(h) in last_h else None
        gf = t - last_f[fam] if fam in last_f else None
        if h is not None:
            last_h[str(h)] = t
        last_f[fam] = t
        toks, x = ft.signature(row, fam, go, gf, T["names"])
        g, p = guess(M.posterior(toks, x))
        lab = label(T, str(e.get("id")), fam, toks)
        lab = T["alias"].get(lab, lab)
        ins.append((str(e.get("id")), seq, fam, json.dumps(toks), json.dumps(x), lab,
                    "waiting" if lab is not None else "unknown", g, p, M.version, g,
                    None if lab is None else int(g == lab), _h(s.seed, e.get("id"))))
        cursor = max(cursor, int(seq))
    c.executemany("insert or replace into gen(id, seq, fam, toks, x, label, state, guess, conf, ver, arrival, aright, r) "
                  "values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", ins)
    out["scored"] = len(ins)
    if len(last_h) > 20_000:                         # (the newest objects' last times kept)
        last_h = dict(sorted(last_h.items(), key=lambda kv: kv[1])[-15_000:])
    M.st.update(cursor=cursor, last_h=last_h, last_f=last_f)
    # 4. the labelled and not yet learned: their arrival verdicts, then learned (or quarantined: implausible)
    todo = c.execute("select id, toks, x, label, arrival, aright from gen where state = 'waiting' and label is not null "
                     "order by seq limit ?", (s.batch * 2,)).fetchall()
    upd = []
    for eid, toks, x, lab, arr, ar in todo:
        tk, xv = json.loads(toks), json.loads(x)
        ok, d2 = M.plausible(tk, xv, lab)
        if ok:
            M.fold(tk, xv, lab, 1.0)
            upd.append((1.0, "learned", d2, int(arr == lab) if ar is None else ar, eid))
            out["learned"] += 1
        else:
            upd.append((0.0, "quarantined", d2, int(arr == lab) if ar is None else ar, eid))
            out["quarantined"] += 1
    c.executemany("update gen set w = ?, state = ?, d2 = ?, aright = ? where id = ?", upd)
    # 5. the stalest verdicts refreshed: right or wrong now, still plausible, or plausible again (readmitted)
    stale = c.execute("select id, toks, x, label, w, state from gen where state in ('learned', 'misfit', 'quarantined') "
                      "and ver < ? order by ver limit ?", (M.version, s.rescore)).fetchall()
    upd = []
    for eid, toks, x, lab, w, state in stale:
        tk, xv = json.loads(toks), json.loads(x)
        post = M.posterior(tk, xv)
        g, p = guess(post)
        ok, d2 = M.plausible(tk, xv, lab)
        if state == "quarantined" and ok:
            M.fold(tk, xv, lab, 1.0)
            w, state = 1.0, "learned"
            out["readmitted"] += 1
        elif state != "quarantined" and not ok:
            M.fold(tk, xv, lab, -w)
            w, state = 0.0, "quarantined"
            out["unlearned"] += 1
        if state != "quarantined":
            state = "learned" if g == lab else "misfit"
        upd.append((w, state, g, p, post.get(lab, 0.0), d2, M.version, eid))
    c.executemany("update gen set w = ?, state = ?, guess = ?, conf = ?, p = ?, d2 = ?, ver = ? where id = ?", upd)
    out["rescored"] = len(upd)
    M.save(c)
    out["version"] = M.version
    return out


def reweight(c, s: Settings, most: int = 500) -> dict:
    """Naive Bayes, while the error goal is missed: each misfit learned again, harder, by eta·(1 − p_true) (the
    discriminative frequency estimate, Su et al. 2008)."""
    tables(c)
    M = Model(c, s)
    rows = c.execute("select id, toks, x, label, w, p from gen where state = 'misfit' order by ver limit ?",
                     (most,)).fetchall()
    upd = []
    for eid, toks, x, lab, w, p in rows:
        dw = s.eta * (1.0 - float(p or 0.0))
        if dw <= 1e-6:
            continue
        M.fold(json.loads(toks), json.loads(x), lab, dw)
        upd.append((w + dw, eid))
    c.executemany("update gen set w = ?, ver = -1 where id = ?", upd)    # (rescored first next step)
    M.save(c)
    return {"reweighted": len(upd)}


def evaluate(c, s: Settings) -> dict | None:
    """Discriminant analysis: the model judged at its rung on a seeded share of the learned events (at most
    ``evaluate``); missing the error goal, the rung goes up one (more parameters), to ``top``, where it is stuck.
    Judged again only when the learned events grew by a quarter or the rung changed."""
    tables(c)
    M = Model(c, s)
    ev = M.st.get("eval") or {}
    n = c.execute("select count(*) from gen where state in ('learned', 'misfit')").fetchone()[0]
    rung = M.m.rung
    if ev.get("rung") == rung and n < GROW * max(1, ev.get("n") or 0):
        return None
    rows = c.execute("select toks, x, label from gen where state in ('learned', 'misfit') order by r limit ?",
                     (s.evaluate,)).fetchall()
    wrong = sum(1 for toks, x, lab in rows if guess(M.posterior(json.loads(toks), json.loads(x)))[0] != lab)
    err = 100.0 * wrong / max(1, len(rows))
    passed = err <= s.error
    got = {"rung": rung, "n": n, "judged": len(rows), "error": round(err, 3), "passed": passed}
    hist = (M.st.get("evals") or [])[-49:]
    if passed:
        got["result"] = "passed"
    elif rung >= min(s.top, 5):
        got["result"] = "stuck"
    else:
        got["result"] = "failed"
        M.m.rung = rung + 1
        M.m._fit = None
    M.st["eval"] = got
    M.st["evals"] = hist + [got]
    M.save(c)
    return got


def due_rows(c, s: Settings, fam: str) -> tuple[int, int]:
    """A family's scored events, and how many of them the model is unsure of."""
    r = c.execute("select count(*), sum(case when conf is null or conf < ? or (label is not null and guess is not label) "
                  "or state = 'quarantined' then 1 else 0 end) from gen where fam = ?", (s.confidence, fam)).fetchone()
    return int(r[0] or 0), int(r[1] or 0)


def gate(c, s: Settings, due: list[str]) -> tuple[list[str], list[str]]:
    """The due families split: those the key search is spent on (the model unsure of them, or forced by the review),
    and those it is spared for."""
    tables(c)
    st = _meta(c, "gen", {}) or {}
    forced = set(st.get("forced") or [])
    bad = reading(c, s, "train-error") > s.error if s.method == "nb" else (st.get("eval") or {}).get("passed") is False
    spend, spare = [], []
    for f in due:
        n, unsure = due_rows(c, s, f)
        if f in forced or bad or n < LEAST or unsure > s.doubt * n:
            spend.append(f)
        else:
            spare.append(f)
    return spend, spare


def searched(c, fams: list[str], spared: bool) -> None:
    """The families' search done (or spared): their evidence now the mark for the next; the review's force cleared."""
    for f in fams:
        c.execute("update fam set searched = n where fam = ?", (f,))
    st = _meta(c, "gen", {}) or {}
    st["forced"] = sorted(set(st.get("forced") or []) - set(fams))
    key = "spared" if spared else "searches"
    st[key] = int(st.get(key) or 0) + (len(fams) if spared else 1)
    _set(c, "gen", st)


def review(c, s: Settings) -> dict:
    """Naive Bayes: the kinds whose quarantined share is over ``residual`` (and grew by a quarter since they were last
    sent back): their families sent to the key search again (forced), the expensive check spent where the model and
    the teacher disagree. ``none``'s quarantined (events of no kind unlike the rest) send their own families."""
    tables(c)
    st = _meta(c, "gen", {}) or {}
    flagged = st.get("flagged") or {}
    T = teacher(c)
    fams_of: dict = {}
    alias = st.get("alias") or {}
    for f, ks in T["kind_fams"].items():
        for k in ks:
            fams_of.setdefault(alias.get(k, k), set()).add(f)
    rows = c.execute("select label, fam, sum(state = 'quarantined'), sum(state in ('learned', 'misfit')) from gen "
                     "where label is not null group by label, fam").fetchall()
    by: dict = {}
    for lab, fam, q, n in rows:
        x = by.setdefault(lab, {"q": 0, "n": 0, "fams": set()})
        x["q"] += q
        x["n"] += n
        if q:
            x["fams"].add(fam)
    sent = []
    forced = set(st.get("forced") or [])
    for lab, x in sorted(by.items()):
        share = 100.0 * x["q"] / max(1, x["q"] + x["n"])
        if share <= s.residual or x["q"] < 3 or x["q"] < GROW * max(1, flagged.get(lab) or 0):
            continue
        fams = (fams_of.get(lab) or set()) | x["fams"] if lab != "none" else x["fams"]
        for f in fams:
            c.execute("update fam set searched = 1 where fam = ? and searched > 0", (f,))
        forced |= fams
        flagged[lab] = x["q"]
        sent.append(lab)
    st["flagged"], st["forced"] = flagged, sorted(forced)
    _set(c, "gen", st)
    return {"sent": sent, "forced": len(forced)}


# ---- the readings


def reading(c, s: Settings, what: str) -> float:
    tables(c)
    if what == "waiting":
        st = _meta(c, "gen", {}) or {}
        new = c.execute("select count(*) from sample where seq > ?", (int(st.get("cursor") or 0),)).fetchone()[0]
        lab = c.execute("select count(*) from gen where state = 'waiting' and label is not null").fetchone()[0]
        return float(new + lab)
    if what in ("learned", "misfit", "quarantined"):
        return float(c.execute("select count(*) from gen where state = ?", (what,)).fetchone()[0])
    if what == "arrival-error":
        r = c.execute("select count(*), sum(aright) from (select aright from gen where aright is not null "
                      "order by seq desc limit ?)", (RECENT,)).fetchone()
        return round(100.0 * (r[0] - (r[1] or 0)) / r[0], 3) if r[0] else 0.0
    if what == "train-error":
        if s.method == "lda":
            ev = (_meta(c, "gen", {}) or {}).get("eval") or {}
            return float(ev.get("error") or 0.0)
        r = c.execute("select sum(state = 'misfit'), count(*) from gen where state in ('learned', 'misfit')").fetchone()
        return round(100.0 * (r[0] or 0) / r[1], 3) if r[1] else 0.0
    if what == "residual":
        r = c.execute("select sum(state = 'quarantined'), count(*) from gen "
                      "where state in ('learned', 'misfit', 'quarantined')").fetchone()
        return round(100.0 * (r[0] or 0) / r[1], 3) if r[1] else 0.0
    if what == "rung":
        m = (_meta(c, "gen", {}) or {}).get("model") or {}
        return float(m.get("rung") or 0)
    if what == "spared":
        return float((_meta(c, "gen", {}) or {}).get("spared") or 0)
    raise ValueError(what)


def posterior_of(c, s: Settings, toks: list[str], x: list[float]) -> dict:
    return Model(c, s).posterior(toks, x)


def entropy(post: dict) -> float:
    return -sum(p * math.log(p) for p in post.values() if p > 0)
