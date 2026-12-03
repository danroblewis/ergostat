"""The programs of the prototype templates (modelling_knn, modelling_lvq, modelling_nearest_centroid): modelling2's
steps (``modelling2.py``: the fold, the profiler, the key search, the candidates, the validator, the writer, the
healer and their sensors), run over a state of their own (``<state>/<template>/infer.db``), with two differences:

- the key search's first stage (which kinds of event a family holds) is the prototype learner's
  (``numbers/prototypes.py``: ``classer``) instead of the split by shape entropy;
- after each search the validated candidates teach the learner (``teach``: each sampled event a validated candidate
  takes is labelled with that candidate), and the learner's own blocks learn in small bounded steps.

    TEMPLATE fold|profile|keys-due|candidates|validate|write|drift|unexplained|coverage|violations ...
        modelling2's, over this template's state
    TEMPLATE keys [--fitness F]
        the key search with the learner's kinds, the candidates drafted, validated and written at once (as
        modelling2's), then the validated ones teach the learner
    TEMPLATE learn
        the learner: the newest sampled events (a bounded batch past its cursor) and the newest labels, one step
    TEMPLATE waiting|stored|residual|error|stuck|implausible
        the sensors: events not yet learned; prototypes kept; events set aside; the share of labelled events the
        learner mislabels; (lvq) events wrong on grow-after visits; (nearest centroid) labels implausible
    modelling_knn condense       while the model is over its error: absorbed examples it now gets wrong put back
    modelling_lvq train          a round of visits over the labelled events (pull, push)
    modelling_lvq grow           a prototype grown at each event stuck wrong (or the event set aside as suspect)
    modelling_nearest_centroid quarantine   the most implausible learned event unlearned and quarantined; a group of
                                            events that fit no kind founds one

The settings (k, lr0, suspicion, ...) are read from the model's use of the template (its ``with:``), never from
arguments. Nothing here spends money or starts an AI."""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import modelling2 as m2
from .common import note, project

PROTOTYPE = "ergostat.prototype"
BATCH = 2000                 # sampled events (and labels) a learning step reads at most
METHODS = {"modelling_knn": "knn", "modelling_lvq": "lvq", "modelling_nearest_centroid": "nearest_centroid"}
SETTINGS = {"modelling_knn": ("k", "edit-k", "radius", "most", "error", "seed", "agree"),
            "modelling_lvq": ("lr0", "grow-after", "most", "radius", "error", "seed", "agree"),
            "modelling_nearest_centroid": ("suspicion", "novelty", "radius", "error", "seed", "agree")}
DEFAULT_ERROR = 0.05


def _st():
    from ...numbers.projinfer import store
    return store


def _pr():
    from ...numbers import prototypes
    return prototypes


def settings(p, name: str) -> dict:
    """The template's settings as the model's use of it gives them (its defaults where it gives none)."""
    spec = getattr(getattr(p, "model", None), "spec", None) if p is not None else None
    for u in (getattr(spec, "uses", None) or {}).values():
        if isinstance(u, dict) and u.get("template") == name:
            vals = u.get("values") or {}
            out = {}
            for k in SETTINGS[name]:
                v = vals.get(k)
                if v is None:
                    continue
                try:
                    out[k] = float(v)
                except (TypeError, ValueError):
                    continue
            return out
    return {}


def tables(c) -> None:
    c.execute("create table if not exists proto_teach(eid text primary key, fam text, sig text, label text, "
              "done integer default 0)")


def load(c, name: str, cfg: dict):
    return _pr().learner(METHODS[name], _st().meta(c, "proto"), cfg)


def stats(lr, extra: dict | None = None) -> dict:
    out = {"stored": lr.size(), "residual": lr.residual(), "error": lr.error(), "labelled": len(lr.checks)}
    if lr.method == "lvq":
        out["stuck"] = lr.stuck()
    if lr.method == "nearest_centroid":
        out["implausible"] = len(lr.implausible())
    return {**out, **(extra or {})}


def save(c, lr) -> None:
    st = _st()
    st.set_meta(c, "proto", lr.dump())
    st.set_meta(c, "proto_stats", stats(lr))


def recheck(c, lr, cfg) -> None:
    """The error measured again on the newest labels (after the model changed)."""
    rows = c.execute("select fam, sig, label from proto_teach order by rowid desc limit ?", (_pr().CHECKS,)).fetchall()
    lr.checks = []
    for fam, sig, label in reversed(rows):
        lr.check(fam, json.loads(sig), label)


def record(p, lr) -> int:
    """The prototypes (and the events set aside) as items of ergostat.prototype, each said when its state changes or
    its events grow by a quarter; one no longer kept, retired."""
    if p is None:
        return 0
    n = 0
    seen = set()
    for o in lr.objects():
        seen.add(o["id"])
        old = lr.said.get(o["id"])
        if o["state"] == "absorbed" and old is None:
            continue                                   # (an example absorbed at once is no prototype: never said)
        if old and old[0] == o["state"] and o["n"] < 1.25 * max(1, old[1]):
            continue
        d = o["data"]
        name = f"{d.get('kind')} of {d.get('family')}" if o["state"] in ("stored", "absorbed") else \
            f"event {d.get('event')} of {d.get('family')}"
        p.events.add(f"{PROTOTYPE}.{o['state']}", item=f"{PROTOTYPE}/{o['id']}", source="ergostat",
                     data={**d, "name": name, "method": lr.method, "rung": "program"})
        lr.said[o["id"]] = [o["state"], o["n"]]
        n += 1
    for k in sorted(set(lr.said) - seen):
        if lr.said[k][0] != "retired":
            p.events.add(f"{PROTOTYPE}.retired", item=f"{PROTOTYPE}/{k}", source="ergostat",
                         data={"why": "no longer kept by the learner", "method": lr.method})
        lr.said.pop(k)
        n += 1
    return n


# ---- the key search with the learner's kinds, and the teacher


def search(p, name: str, path=None, cfg: dict | None = None) -> dict:
    """modelling2's key search, its first stage the learner's kinds; what first sight learned of the families new to
    the learner kept over the state as it is now (another step may have learned meanwhile)."""
    from ...numbers.projinfer import infer as inf
    st, pr = _st(), _pr()
    cfg = settings(p, name) if cfg is None else cfg
    with st.opened(p, path) as c:
        lr = load(c, name, cfg)
    said: dict = {}
    old = inf.classes
    inf.classes = pr.classer(lr, float(cfg.get("agree", pr.AGREE)), said)
    try:
        got = m2.search(p, path)
    finally:
        inf.classes = old
    with st.opened(p, path) as c:
        tables(c)
        c.execute("begin immediate")
        cur = load(c, name, cfg)
        for fam, f in lr.fams.items():
            if fam not in cur.fams:
                cur.fams[fam] = f
        cur.next = max(cur.next, lr.next)
        save(c, cur)
    got["kinds"] = said
    return got


def teach(p, path=None) -> dict:
    """Each sampled event a validated (or written) candidate takes, of the candidate's own families, labelled with it
    (``p:ID``): the expensive check's verdict, kept for the learner (the newest TEACH)."""
    st, pr = _st(), _pr()
    from ...numbers.projinfer import templates as tp
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        evs = st.sample_events(c)
        msgs = st.miner(c).messages()
    label: dict = {}
    for x in sorted(cands.values(), key=lambda x: (-(x.get("events") or 0), x.get("id") or "")):
        if x.get("state") not in ("validated", "written"):
            continue
        fams = {(f[0], f[1]) for f in x.get("families") or [] if len(f) == 2}
        for eid in x.get("target") or []:
            label.setdefault(eid, ("p:" + x["id"], fams))
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    out = []
    for e in reversed(evs):
        if len(out) >= pr.TEACH:
            break
        got = label.get(e.get("id"))
        if got is None or (e.get("source"), e.get("type")) not in got[1]:
            continue
        row = pr.rows_of([e], msgs)[0]
        out.append((e["id"], pr.family_of(row), json.dumps(pr.signature(row), sort_keys=True), got[0]))
    with st.opened(p, path) as c:
        tables(c)
        before = c.total_changes
        c.executemany("insert into proto_teach(eid, fam, sig, label, done) values (?, ?, ?, ?, 0) on conflict(eid) do "
                      "update set fam = excluded.fam, sig = excluded.sig, label = excluded.label, done = 0 "
                      "where proto_teach.label != excluded.label", list(reversed(out)))
        changed = c.total_changes - before
        c.execute("delete from proto_teach where rowid <= (select max(rowid) from proto_teach) - ?", (5 * pr.TEACH,))
    return {"labelled": len(out), "new": changed}


def keys(p, name: str, fitness: float, path=None) -> dict:
    got = search(p, name, path)
    note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts in {got['seconds']:.1f}s; "
         f"kinds: {sum(x['kinds'] for x in got['kinds'].values())} in {len(got['kinds'])} families")
    m2.onward(p, fitness, path)
    t = teach(p if path is None else p, path)
    note(f"teach: {t['labelled']} sampled events labelled by validated candidates, {t['new']} new or changed")
    return got


# ---- the learner's steps


def learn(p, name: str, path=None, batch: int = BATCH, cfg: dict | None = None) -> dict:
    """One step: the newest sampled events past the cursor (unsupervised: explained, or a kind founded) and the newest
    labels not yet learned (supervised), each family's in a seeded order."""
    st, pr = _st(), _pr()
    cfg = settings(p, name) if cfg is None else cfg
    out: dict = {}
    with st.opened(p, path) as c:
        tables(c)
        c.execute("begin immediate")
        lr = load(c, name, cfg)
        lr.step += 1
        cursor = st.meta(c, "proto_cursor", 0)
        rows = c.execute("select seq, ev from sample where seq > ? order by seq limit ?", (cursor, batch)).fetchall()
        msgs = st.miner(c).messages()
        teach_rows = c.execute("select rowid, eid, fam, sig, label from proto_teach where done = 0 order by rowid "
                               "limit ?", (batch,)).fetchall()
        by: dict = {}
        evs = [json.loads(ev) for _, ev in rows]
        evs = [e for e in evs if not str(e.get("type") or "").startswith("ergostat.")]
        for row in pr.rows_of(evs, msgs):
            by.setdefault(pr.family_of(row), []).append((row.get("id"), pr.signature(row), None))
        for _, eid, fam, sig, label in teach_rows:
            by.setdefault(fam, []).append((eid, json.loads(sig), label))
        for fam in sorted(by):
            items = by[fam]
            lr.rng(fam).shuffle(items)
            for k, v in lr.learn(fam, items).items():
                out[k] = out.get(k, 0) + v
        if rows:
            st.set_meta(c, "proto_cursor", rows[-1][0])
        c.executemany("update proto_teach set done = 1 where rowid = ?", [(r[0],) for r in teach_rows])
        save(c, lr)
    out["events"], out["labels"] = len(rows), len(teach_rows)
    with st.opened(p, path) as c:
        lr2 = load(c, name, cfg)
        out["said"] = record(p, lr2)
        if out["said"]:
            c.execute("begin immediate")
            cur = load(c, name, cfg)
            cur.said = lr2.said
            save(c, cur)
    return out


def act(p, name: str, what: str, path=None, cfg: dict | None = None) -> dict:
    """A method's own block: condense (knn), train or grow (lvq), quarantine (nearest centroid)."""
    st, pr = _st(), _pr()
    cfg = settings(p, name) if cfg is None else cfg
    out: dict = {}
    with st.opened(p, path) as c:
        tables(c)
        c.execute("begin immediate")
        lr = load(c, name, cfg)
        lr.step += 1
        if what == "condense":
            if lr.error() > float(cfg.get("error", DEFAULT_ERROR)):
                out["promoted"] = lr.promote()
            for fam in sorted(lr.fams):
                for k, v in lr.edit(fam).items():
                    out[k] = out.get(k, 0) + v
        elif what == "train":
            at = st.meta(c, "proto_round", 0)
            rows = c.execute("select rowid, eid, fam, sig, label from proto_teach where rowid > ? order by rowid limit ?",
                             (at, 500)).fetchall()
            if not rows:
                rows = c.execute("select rowid, eid, fam, sig, label from proto_teach order by rowid limit 500").fetchall()
            by: dict = {}
            for _, eid, fam, sig, label in rows:
                by.setdefault(fam, []).append((eid, json.loads(sig), label))
            for fam in sorted(by):
                lr.rng(fam).shuffle(by[fam])
                for k, v in lr.learn(fam, by[fam]).items():
                    out[k] = out.get(k, 0) + v
            st.set_meta(c, "proto_round", rows[-1][0] if rows else 0)
        elif what == "grow":
            out.update(lr.grow())
        elif what == "quarantine":
            out.update(lr.quarantine(most=max(1, len(lr.implausible()) // 10)))
        recheck(c, lr, cfg)
        save(c, lr)
    with st.opened(p, path) as c:
        lr2 = load(c, name, cfg)
        out["said"] = record(p, lr2)
        if out["said"]:
            c.execute("begin immediate")
            cur = load(c, name, cfg)
            cur.said = lr2.said
            save(c, cur)
    return out


def waiting(p, path=None) -> int:
    st = _st()
    with st.opened(p, path) as c:
        tables(c)
        cursor = st.meta(c, "proto_cursor", 0)
        n = c.execute("select count(*) from sample where seq > ? and fam not like 'ergostat/%'", (cursor,)).fetchone()[0]
        return n + c.execute("select count(*) from proto_teach where done = 0").fetchone()[0]


def stat(p, key: str, path=None):
    st = _st()
    with st.opened(p, path) as c:
        return (st.meta(c, "proto_stats") or {}).get(key, 0)


# ---- the entry point


def main_for(name: str):
    """The program of template ``name``: its state its own, modelling2's steps over it, and its learner's."""
    def main(argv: list[str]) -> int:
        import sys
        st = _st()
        own = {"keys", "learn", "waiting", "stored", "residual", "error", "stuck", "implausible", "condense", "train",
               "grow", "quarantine"}
        delegated = {"fold", "profile", "keys-due", "candidates", "validate", "write", "drift", "unexplained",
                     "coverage", "violations"}
        if not argv or argv[0] not in own | delegated:
            print(f"usage: {name} {{{','.join(sorted(own | delegated))}}} ...", file=sys.stderr)
            return 2
        before = st.path_of

        def path_of(p, _name=name):
            d = Path(p.dir) / _name
            d.mkdir(parents=True, exist_ok=True)
            return d / "infer.db"
        st.path_of = path_of                          # (this template's own state, never modelling2's)
        try:
            cmd, rest = argv[0], argv[1:]
            if cmd in delegated:
                return m2.main(argv)
            if cmd == "keys":
                fitness = float(rest[rest.index("--fitness") + 1]) if "--fitness" in rest else 0.95
                m2.drain()
                keys(project(), name, fitness)
                return 0
            if cmd in ("learn", "condense", "train", "grow", "quarantine"):
                m2.drain()
                t = time.perf_counter()
                p = project()
                got = learn(p, name) if cmd == "learn" else act(p, name, cmd)
                note(f"{cmd}: " + ", ".join(f"{k} {v}" for k, v in sorted(got.items())) +
                     f" ({time.perf_counter() - t:.1f}s)")
                return 0
            p = project()
            if cmd == "waiting":
                print(waiting(p))
            else:
                print(stat(p, cmd))
            return 0
        finally:
            st.path_of = before
    return main
