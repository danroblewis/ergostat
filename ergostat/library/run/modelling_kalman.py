"""The modelling_kalman template's programs (docs/MODELLING_KALMAN.md): materializations inferred from the raw event record as
modelling2 infers them (the fold, profiles, keys, drafting, writing and healing are modelling2's, run on this
template's own store), each candidate decided by a Kalman filter over its structural parameters instead of once
(``numbers/projinfer_kalman.py``): its estimate updated on every batch of new sampled events, an outlier batch gated
out, a sustained innovation re-acquired as drift, and it decided only when its uncertainty, trace(P), is under the goal.

    modelling_kalman fold|profile|keys-due|keys|candidates|write|unexplained|coverage|violations ...
        as modelling2's, on <state>/modelling_kalman/infer.db
    modelling_kalman estimate --fitness F --process-noise Q --measurement-noise R --gate G --drift-after N --settle U
        the estimator: each folded candidate's filter updated on its newest batch, decided when settled
    modelling_kalman drift --fitness F ...
        the written candidates' filters updated (a settled estimate that stops passing: drifting), then modelling2's
        healer (its repairs through the judge)
    modelling_kalman uncertainty
        the sensor of uncertainty: the sum of trace(P) over the candidates being estimated
    modelling_kalman innovation
        the sensor of innovation: the mean normalised innovation squared (NIS a degree) of the newest updates
    modelling_kalman flows-due
        the sensor of materializations-unsearched: written materializations with states, new or grown by a quarter since their
        states were searched (0 while the structure finder's extra is not installed)
    modelling_kalman flows [--budget S] [--points N] [--most K]
        stage 2, the flow finder: each due materialization's states counted over time, searched by the structure finder
        (sdlab's kalman_lna, vendored, a program of its own), findings recorded as ergostat.discovery (inferred), and
        each strong, stable flow proposed to the judge (numbers/projflows.py)

Nothing here spends money or starts an AI, and nothing is random."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import modelling2 as m2
from .common import note, project

NAME = "modelling_kalman"
BATCH_LEAST = 20             # new sampled events of its families a batch needs (fewer: it waits for more)
DEFAULTS = {"fitness": 0.95, "q": 0.0001, "r": 1.0, "gate": 0.999, "drift_after": 3, "uncertainty": 0.01}


def db(p) -> Path:
    """This template's store: modelling2's layout, its own file (the two never share state)."""
    d = Path(p.dir) / NAME
    d.mkdir(parents=True, exist_ok=True)
    return d / "infer.db"


def _kf():
    from ...numbers import projinfer_kalman as kf
    return kf


def _args(prog: str, argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog=f"{NAME} {prog}")
    ap.add_argument("--fitness", type=float, default=DEFAULTS["fitness"])
    ap.add_argument("--process-noise", dest="q", type=float, default=DEFAULTS["q"])
    ap.add_argument("--measurement-noise", dest="r", type=float, default=DEFAULTS["r"])
    ap.add_argument("--gate", type=float, default=DEFAULTS["gate"])
    ap.add_argument("--drift-after", type=int, default=DEFAULTS["drift_after"])
    ap.add_argument("--settle", dest="uncertainty", type=float, default=DEFAULTS["uncertainty"])
    ap.add_argument("--most", type=int, default=20)
    return ap.parse_args(argv)


def cfg_of(a) -> dict:
    return {"fitness": a.fitness, "q": a.q, "r": a.r, "gate": a.gate, "drift_after": a.drift_after,
            "uncertainty": a.uncertainty}


# ---- the steps modelling2 has, on this store


def fold(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAME} fold")
    ap.add_argument("--backfill", type=int, default=100_000)
    ap.add_argument("--chunk", type=int, default=25_000)
    a = ap.parse_args(argv)
    p = project()
    got = m2._store().fold(p, chunk=a.chunk, backfill=a.backfill, path=db(p))
    note(f"fold: {got['read']} events read in {got['seconds']:.2f}s; {got['fields_waiting']} fields waiting")
    print(got["fields_waiting"])
    return 0


def profile(argv: list[str]) -> int:
    m2.drain()
    p = project()
    m2.profile_all(p, 2000, db(p))
    return 0


def keys_due(argv: list[str]) -> int:
    st = m2._store()
    p = project()
    with st.opened(p, db(p)) as c:
        print(len(st.families_due(c)))
    return 0


def keys(argv: list[str]) -> int:
    a = _args("keys", argv)
    m2.drain()
    p = project()
    got = m2.search(p, db(p), front="infer")
    note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts in {got['seconds']:.1f}s")
    onward(p, cfg_of(a), db(p))
    return 0


def onward(p, cfg: dict, path) -> dict:
    """What the key search drafted made candidates and estimated at once (modelling2's onward, the estimator in place
    of its validator), then proposed and judged."""
    t = time.perf_counter()
    said = {"candidates": m2.draft_candidates(p, path), "estimated": estimate_all(p, cfg, most=50, path=path)}
    said["write"] = m2.write_all(p, path)
    proposed = said["write"]["proposed"]
    for n in range(3):
        if not proposed:
            break
        from ...numbers import judge as jd
        said[f"judge{n or ''}"] = {k: v for k, v in jd.run(p, "judge").items() if k in ("passed", "failed", "accepted")}
        p = project()
        said[f"written{n or ''}"] = got = m2.write_all(p, path)
        proposed = got["proposed"]
    note("onward: " + "; ".join(f"{k} {v}" for k, v in said.items()) + f" ({time.perf_counter() - t:.1f}s)")
    return said


def candidates(argv: list[str]) -> int:
    m2.drain()
    p = project()
    got = m2.draft_candidates(p, db(p))
    note(f"candidates: {got['new']} new, {got['changed']} changed, {got['rejected']} rejected")
    return 0


def write(argv: list[str]) -> int:
    m2.drain()
    p = project()
    got = m2.write_all(p, db(p))
    note(f"write: {got['proposed']} proposed, {got['written']} written, {got['rejected']} rejected")
    return 0


def violations(argv: list[str]) -> int:
    st = m2._store()
    p = project()
    with st.opened(p, db(p)) as c:
        print(int(st.meta(c, "violations", 0) or 0))
    return 0


# ---- the estimator


def _measure(p, x: dict, batch: list[dict], flat_of: dict) -> dict | None:
    """The candidate's materialization (its chosen variant) folded over the batch: ``draft.validate`` with the batch's
    events it reads as its target, scored on held-out time. None when it does not compile."""
    from ...numbers.projinfer import draft as dr
    from ...spec import trying
    after, _, errors = trying.compiled(p, x["name"], x["yaml"])
    if errors or after is None or x["name"] not in after.items:
        return None
    kind = after.items[x["name"]]
    target = set()
    for e in batch:
        try:
            if kind.reads(e):
                target.add(e["id"])
        except Exception:                                # noqa: BLE001 - an event it cannot read is not its
            continue
    return dr.validate(kind, batch, target, x.get("state_path") if x.get("variant") == "full" else None, held=True,
                       flat_of=flat_of)


def _first(p, x: dict, mine: list[dict], fitness: float) -> str | None:
    """The first look at a candidate: its variant chosen as modelling2's validator chooses it (of those that compile
    and pass, the fewest bits; else the nearest), kept from then on. Returns why it is rejected outright (none of its
    variants compiles), else None."""
    state, got = m2._validate_one(p, x, mine, fitness)
    if not got or got.get("violations") is None or not got.get("variant"):
        return "it does not compile: " + "; ".join(got.get("errors") or []) if got else "it has no variant"
    v = got["variant"]
    x.update(variant=v, yaml=got.get("yaml") or x["variants"].get(v), confidence=got.get("confidence"),
             objectness=got.get("objectness"), posterior=got.get("posterior"), score=got.get("score"))
    return None


def update_one(p, x: dict, f: dict | None, evs: list[dict], cfg: dict, flat_of: dict) -> tuple[dict | None, dict]:
    """One filter step for candidate ``x`` (``f`` its filter, None at first): its newest batch measured and learned
    from. Returns the filter (None: rejected outright) and what happened."""
    kf = _kf()
    mine = [e for e in evs if [e.get("source"), e.get("type")] in x["families"]]
    if not x.get("yaml") or not x.get("variant"):
        f = None                                      # drafted (again): its filter starts afresh with its variant
    if f is None:
        why = _first(p, x, mine, cfg["fitness"])
        if why:
            return None, {"event": "rejected", "why": why}
        f, batch = kf.prior(), mine
    else:
        batch = [e for e in mine if int(e.get("seq") or 0) > int(f.get("seen") or 0)]
        if len(batch) < BATCH_LEAST:
            return f, {"event": "waiting"}
    got = _measure(p, x, batch, flat_of)
    f["seen"] = max([int(e.get("seq") or 0) for e in batch] + [int(f.get("seen") or 0)])
    if got is None:
        return None, {"event": "rejected", "why": "its chosen variant no longer compiles"}
    z, R = kf.observe(got)
    r = kf.step(f, z, R, cfg["q"], cfg["gate"], cfg["drift_after"], cfg["r"])
    return f, {**r, "z": {k: round(v, 4) for k, v in z.items()}, "got": got, "batch": len(batch)}


def estimate_all(p, cfg: dict, most: int = 20, path=None) -> dict:
    """The estimator: each folded candidate (the least recently updated first, ``most`` a step) updated on its newest
    batch, then decided when its uncertainty is at or under the goal: validated when its estimate passes, else
    rejected. Two validated taking the same events with the same keys: modelling2's cross-check turns one away."""
    kf = _kf()
    st = m2._store()
    out = {"validated": 0, "rejected": 0, "updated": 0, "gated": 0, "drifts": 0, "waiting": 0, "evaluations": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        filters = st.meta(c, "kalman", {})
        evs = st.sample_events(c)
        msgs = st.miner(c).messages()
    from ...numbers.projinfer import templates as tp
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    before = m2.snapshot(cands)
    todo = sorted((x for x in cands.values() if x["state"] == "folded"),
                  key=lambda x: int((filters.get(x["id"]) or {}).get("seen") or 0))[:most]
    nis = []
    for x in todo:
        flat_of: dict = {}
        f, r = update_one(p, x, filters.get(x["id"]), evs, cfg, flat_of)
        if r["event"] == "waiting":
            out["waiting"] += 1
            continue
        out["evaluations"] += 1
        if f is None:
            filters.pop(x["id"], None)
            x.update(state="rejected", why=r["why"], checked=time.time())
            m2.put(p, m2.CANDIDATE, x["item"], "rejected", {"why": r["why"], "by": "estimator"})
            out["rejected"] += 1
            continue
        filters[x["id"]] = f
        out["updated"] += r["event"] in ("learned", "drift")
        out["gated"] += r["event"] == "gated"
        out["drifts"] += r["event"] == "drift"
        if f.get("nis") is not None:
            nis.append(f["nis"])
        state, why = kf.decide(f, cfg["fitness"], cfg["uncertainty"])
        s = kf.summary(f)
        got = r.get("got") or {}
        x.update(kalman=s, fitness=s["estimate"]["fit"], violations=got.get("violations"), checked=time.time())
        if state is None:
            said = float(x.get("said_uncertainty") or 1e9)
            if s["uncertainty"] <= 0.5 * said or r["event"] == "drift":       # said when it halved, not every batch
                x["said_uncertainty"] = s["uncertainty"]
                m2.put(p, m2.CANDIDATE, x["item"], "folded", {"kalman": s, "batch": r.get("batch"),
                                                              "innovation": r["event"], "by": "estimator"})
            continue
        x.update(state=state, why=why)
        m2.put(p, m2.CANDIDATE, x["item"], state, {
            "fitness": s["estimate"]["fit"], "violations": got.get("violations"), "variant": x.get("variant"),
            "objects": got.get("items"), "yaml": x.get("yaml"), "why": why, "confidence": x.get("confidence"),
            "kalman": s, "by": "estimator"})
        out[state] += 1
    for x in todo:
        if x["state"] != "validated":
            continue
        same = m2.duplicate(x, cands.values())
        if same is not None:
            x.update(state="rejected", why=f"it is candidate {same['name']} again: {same['_overlap']:.0%} of the fewer's "
                                           f"events taken by both with the same keys, and it predicts them less well")
            m2.put(p, m2.CANDIDATE, x["item"], "rejected", {"why": x["why"]})
            out["validated"] -= 1
            out["rejected"] += 1
    m2.saved(p, path, cands, before)
    with st.opened(p, path) as c:
        cur = st.meta(c, "kalman", {})
        cur.update({x["id"]: filters[x["id"]] for x in todo if x["id"] in filters})
        for x in todo:
            if x["id"] not in filters:
                cur.pop(x["id"], None)
        st.set_meta(c, "kalman", cur)
        if nis:
            st.set_meta(c, "innovation", round(sum(nis) / len(nis), 4))
    return out


def track_written(p, cfg: dict, path=None) -> dict:
    """The written candidates' filters updated on their newest batches (process noise lets them follow slow drift); a
    settled estimate that stops passing is drifting, for modelling2's healer to repair."""
    kf = _kf()
    st = m2._store()
    spec = p.model.spec
    out = {"tracked": 0, "drifting": 0}
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        filters = st.meta(c, "kalman", {})
        evs = st.sample_events(c)
    before = m2.snapshot(cands)
    for x in cands.values():
        if x["state"] != "written" or x["name"] not in (spec.items or {}) or not x.get("yaml"):
            continue
        f, r = update_one(p, x, filters.get(x["id"]) or kf.prior(), evs, cfg, {})
        if f is None or r["event"] == "waiting":
            continue
        filters[x["id"]] = f
        out["tracked"] += 1
        state, why = kf.decide(f, cfg["fitness"], cfg["uncertainty"])
        if state == "rejected":
            x["state"] = "drifting"
            m2.put(p, m2.CANDIDATE, x["item"], "drifting", {"why": f"its settled estimate stopped passing: {why}",
                                                            "kalman": kf.summary(f), "materialization": x["name"]})
            out["drifting"] += 1
    m2.saved(p, path, cands, before)
    with st.opened(p, path) as c:
        cur = st.meta(c, "kalman", {})
        cur.update({k: v for k, v in filters.items() if (cands.get(k) or {}).get("state") in ("written", "drifting")})
        st.set_meta(c, "kalman", cur)
    return out


def estimate(argv: list[str]) -> int:
    a = _args("estimate", argv)
    m2.drain()
    p = project()
    got = estimate_all(p, cfg_of(a), a.most, db(p))
    note(f"estimate: {got['evaluations']} batches, {got['validated']} validated, {got['rejected']} rejected, "
         f"{got['gated']} gated, {got['drifts']} drifts, {got['waiting']} waiting")
    return 0


def drift(argv: list[str]) -> int:
    a = _args("drift", argv)
    m2.drain()
    p = project()
    t = track_written(p, cfg_of(a), db(p))
    got = m2.drift_all(p, a.fitness, db(p))
    note(f"drift: {t['tracked']} tracked, {t['drifting']} drifting by estimate; {got['checked']} checked, "
         f"{got['drifting']} drifting, {got['violations']} violations")
    return 0


def uncertainty(argv: list[str]) -> int:
    """The sum of trace(P) over the candidates being estimated (folded), each new one counted at its prior."""
    kf = _kf()
    st = m2._store()
    p = project()
    with st.opened(p, db(p)) as c:
        cands = st.meta(c, "candidates", {})
        filters = st.meta(c, "kalman", {})
    tot = sum(kf.uncertainty(filters.get(k) or kf.prior()) for k, x in cands.items() if x["state"] == "folded")
    print(round(tot, 6))
    return 0


def innovation(argv: list[str]) -> int:
    st = m2._store()
    p = project()
    with st.opened(p, db(p)) as c:
        print(float(st.meta(c, "innovation", 0.0) or 0.0))
    return 0


# ---- stage 2: stocks and flows from the inferred materializations' states over time (numbers/projflows.py)


FLOWS_GROW = 1.25            # a materialization's sampled events grown by a quarter: its states searched again


def _states_due(p, path) -> list[dict]:
    """The written candidates with states whose families' events are new, or grown by a quarter, since their states
    were last searched (``flows`` in the store's meta: the events counted then)."""
    st = m2._store()
    spec = p.model.spec
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        done = st.meta(c, "flows", {})
        fams = dict(c.execute("select fam, n from fam"))
    out = []
    for x in cands.values():
        if x["state"] != "written" or x["name"] not in (spec.items or {}) or len(spec.items[x["name"]].states) < 2:
            continue
        n = sum(int(fams.get(st.family({"source": s, "type": t}), 0)) for s, t in x["families"])
        if n >= FLOWS_GROW * max(1, int(done.get(x["id"]) or 0)):
            out.append({**x, "_n": n})
    return out


def flows_due(argv: list[str]) -> int:
    """The sensor of materializations-unsearched: none while the structure finder cannot run (its extra not installed)."""
    from ...numbers import discovery as dv
    p = project()
    print(0 if dv.needs_extra() else len(_states_due(p, db(p))))
    return 0


def flows_all(p, budget: float, points: int, most: int = 1, path=None, command: list[str] | None = None) -> dict:
    """Each due materialization's states searched (``most`` a run), what is found recorded as ergostat.discovery items
    (inferred), and each strong, stable flow proposed to the judge."""
    import os

    from ...numbers import discovery as dv
    from ...numbers import improve as im
    from ...numbers import projflows as pf
    from ...spec import workbench as wb
    st = m2._store()
    spec = p.model.spec
    out = {"searched": 0, "found": 0, "proposed": 0, "said": []}
    due = _states_due(p, path)[:most]
    if not due:
        return out
    with st.opened(p, path) as c:
        evs = st.sample_events(c)
        proposed = st.meta(c, "flows_proposed", {})
    run = os.environ.get("ERGOSTAT_RUN") or None
    done = {}
    for x in due:
        done[x["id"]] = x["_n"]
        kind = spec.items[x["name"]]
        mine = [e for e in evs if [e.get("source"), e.get("type")] in x["families"]]
        try:
            items, *_ = wb.fold_all(kind, mine)
        except Exception as e:                       # noqa: BLE001 - a materialization that cannot fold is said
            out["said"].append(f"{x['name']}: it does not fold: {e}")
            continue
        lv = pf.levels(list(items.values()), points)
        made = pf.request(x["name"], lv, points, budget) if lv else None
        if made is None:
            out["said"].append(f"{x['name']}: too little to search (fewer than two states that move, or "
                               f"{pf.LEAST_OBJECTS} objects)")
            continue
        req, info = made
        answer = dv.search(req, command, budget + dv.GRACE)
        out["searched"] += 1
        if answer.get("error"):
            out["said"].append(f"{x['name']}: {answer['error']}")
            continue
        found = dv.findings(answer, info, spec)
        for f in found:
            f["materialization"] = x["name"]
        moved = dv.record(p, found, info, run, source="flow-finder")
        out["found"] += moved["found"] + moved["still"]
        for it in dv.standing(p, p.model.spec):
            f = {**it.fields, "id": it.id}
            mine_ = {f"stock.{s}" for s in info["stocks"]}
            if not set(f.get("about") or ()) <= mine_ or it.id in proposed or not dv.strong(f):
                continue
            raw = pf.proposal(f, info, spec)
            if raw is None:
                continue
            got = im.submit(p, os.environ.get("ERGOSTAT_BLOCK") or "flow-finder", raw, run=run)
            if got.get("status") != "proposed":
                out["said"].append(f"{raw['title']}: not proposed: {got.get('why')}")
                continue
            proposed[it.id] = got.get("id")
            out["proposed"] += 1
    with st.opened(p, path) as c:
        cur = st.meta(c, "flows", {})
        cur.update(done)
        st.set_meta(c, "flows", cur)
        st.set_meta(c, "flows_proposed", proposed)
    return out


def flows(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"{NAME} flows")
    ap.add_argument("--budget", type=float, default=60.0)
    ap.add_argument("--points", type=int, default=120)
    ap.add_argument("--most", type=int, default=1)
    a = ap.parse_args(argv)
    m2.drain()
    p = project()
    got = flows_all(p, a.budget, a.points, a.most, db(p))
    note(f"flows: {got['searched']} searched, {got['found']} found, {got['proposed']} proposed"
         + "".join(f"; {s}" for s in got["said"]))
    return 0


def main(argv: list[str]) -> int:
    cmds = {"fold": fold, "profile": profile, "keys-due": keys_due, "keys": keys, "candidates": candidates,
            "estimate": estimate, "write": write, "drift": drift, "unexplained": m2.unexplained,
            "coverage": m2.coverage, "violations": violations, "uncertainty": uncertainty, "innovation": innovation,
            "flows-due": flows_due, "flows": flows}
    if not argv or argv[0] not in cmds:
        print(f"usage: {NAME} {{{','.join(cmds)}}} ...", file=sys.stderr)
        return 2
    return cmds[argv[0]](argv[1:])
