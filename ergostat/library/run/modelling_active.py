"""The modelling_active template's programs (docs/MODELLING_ACTIVE.md): projections inferred from the raw event record
by programs only, as modelling2 infers them (its parts: ``numbers/projinfer``), with another strategy for spending the
expensive work: active learning by uncertainty sampling over statistics kept as folds (``numbers/projinfer_active``).
Its state is its own (``<state>/modelling_active/infer.db``), never modelling2's.

    modelling_active fold [--backfill N] [--chunk N] [--quarantine Q]
        the sensor of fields-waiting: the record's new events, each predicted by the candidates holding its family
        (test), then taught to them (learn); the implausible held in quarantine; the rest folded into the store
    modelling_active profile
        the profiler (modelling2's): each field with new evidence classified
    modelling_active families [--uncertainty U]
        the sensor of families-uncertain: the families whose key is unsearched or doubted
    modelling_active uncertain [--uncertainty U]
        the sensor of candidates-uncertain: the candidates whose posterior is over U, with fresh evidence
    modelling_active keys --fitness F --budget N --uncertainty U --seed S
        the key finder: the key search over the sample (the most expensive check), only while a family is uncertain;
        its drafts made candidates, then checked as the verifier checks them
    modelling_active verify --fitness F --budget N --uncertainty U --seed S
        the verifier: the N most uncertain candidates validated on the sample (modelling2's validator), the answers
        taken as their decisions
    modelling_active candidates --fitness F --budget N --uncertainty U --seed S
        the candidate finder, while too much is unexplained: the drafts made candidates, then checked
    modelling_active write | drift --fitness F | unexplained [--backfill N] | coverage | violations
        modelling2's writer, drift checker (the healer) and sensors, on this state
    modelling_active quarantined | error
        the sensors of quarantined (events held as outliers) and prequential-error (the candidates' held-out error)

Each prints its reading (a sensor's) or nothing on standard output, and a line for the log on standard error. Nothing
here spends money or starts an AI."""

from __future__ import annotations

import argparse
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import modelling2 as m2
from .common import note, project

DIR = "modelling_active"


def path_of(p) -> Path:
    d = Path(p.dir) / DIR
    d.mkdir(parents=True, exist_ok=True)
    return d / "infer.db"


@contextmanager
def own_state():
    """modelling2's steps run on this template's state: the store's path, for the length of one command."""
    from ...numbers.projinfer import store as st
    was = st.path_of
    st.path_of = path_of
    try:
        yield
    finally:
        st.path_of = was


def _act():
    from ...numbers import projinfer_active as act
    return act


def _opts(name: str, argv: list[str], *more: str):
    ap = argparse.ArgumentParser(prog=f"modelling_active {name}")
    if "fitness" in more:
        ap.add_argument("--fitness", type=float, default=0.95)
    if "budget" in more:
        ap.add_argument("--budget", type=int, default=4)
    if "uncertainty" in more:
        ap.add_argument("--uncertainty", type=float, default=0.2)
    if "seed" in more:
        ap.add_argument("--seed", type=int, default=0)
    if "backfill" in more:
        ap.add_argument("--backfill", type=int, default=100_000)
    if "chunk" in more:
        ap.add_argument("--chunk", type=int, default=25_000)
    if "quarantine" in more:
        ap.add_argument("--quarantine", type=float, default=0.01)
    return ap.parse_args(argv)


# ---- the fold and the sensors


def fold(argv: list[str]) -> int:
    a = _opts("fold", argv, "backfill", "chunk", "quarantine")
    p = project()
    got = _act().fold(p, chunk=a.chunk, backfill=a.backfill, quarantine=a.quarantine)
    note(f"fold: {got['read']} events read ({got['own']} ergostat's own), {got['held']} quarantined, "
         f"{got['released']} released, {got['expired']} expired in {got['seconds']:.2f}s; "
         f"{got['fields_waiting']} fields waiting")
    print(got["fields_waiting"])
    return 0


def readings(p, threshold: float, path=None) -> dict:
    from ...numbers.projinfer import store as st
    act = _act()
    with act.opened(p, path) as c:
        stats = act.load(c)
        cands = st.meta(c, "candidates", {})
        q = c.execute("select count(*) from quar").fetchone()[0]
    return {**act.summary(stats, cands, threshold), "quarantined": q}


def families(argv: list[str]) -> int:
    a = _opts("families", argv, "uncertainty")
    print(readings(project(), a.uncertainty)["families"])
    return 0


def uncertain(argv: list[str]) -> int:
    a = _opts("uncertain", argv, "uncertainty")
    print(readings(project(), a.uncertainty)["candidates"])
    return 0


def quarantined(argv: list[str]) -> int:
    print(readings(project(), 1.0)["quarantined"])
    return 0


def error(argv: list[str]) -> int:
    print(readings(project(), 1.0)["error"])
    return 0


# ---- the expensive checks, spent where the posterior is least sure


def search(p, threshold: float, path=None) -> dict | None:
    """The key search (modelling2's), only while a family is uncertain; its key options taken into the statistics."""
    from ...numbers.projinfer import store as st
    act = _act()
    with act.opened(p, path) as c:
        fams = act.uncertain_families(act.load(c), threshold)
    if not fams:
        return None
    got = m2.search(p, path)
    with act.opened(p, path) as c:
        act.searched(c, got["result"], st.meta(c, "drafts", {}))
        act.set_meta(c, "searches", int(act.meta(c, "searches", 0)) + 1)
    return {**got, "families": fams}


def verify(p, fitness: float, budget: int, threshold: float, seed: int, path=None) -> dict:
    """The ``budget`` most uncertain candidates validated on the sample (modelling2's validator: the oracle is the
    data); each answer recorded on the candidate (its state when it changed) and taken as its decision."""
    from ...numbers.projinfer import store as st
    from ...numbers.projinfer import templates as tp
    act = _act()
    out = {"validated": 0, "rejected": 0, "checked": 0, "asked": []}
    with act.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        act.forget(c, cands)
        stats = act.load(c)
        step = int(act.meta(c, "step", 0)) + 1
        act.set_meta(c, "step", step)
        evs = st.sample_events(c)
        msgs = st.miner(c).messages()
    order = act.ranked(stats, cands, threshold, seed, step)[:max(0, budget)]
    if not order:
        return out
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    answers, todo = {}, []
    for u, ident in order:
        x = cands[ident]
        s = stats["cand"].get(ident) or {}
        before = x["state"]
        state, got = m2._validate_one(p, x, evs, fitness)
        sc = got.get("score") or {}
        why = None if state == "validated" else got.get("why") or (
            f"fitness {got.get('fitness')} under {fitness}" if (got.get("violations") or 0) == 0 else
            f"{got.get('violations')} violations" if got.get("violations") is not None else
            "it does not compile: " + "; ".join(got.get("errors") or []))
        x.update(state=state, fitness=got.get("fitness"), violations=got.get("violations"), yaml=got.get("yaml"),
                 checked=time.time(), confidence=got.get("confidence"), score=sc or None, variant=got.get("variant"),
                 posterior=got.get("posterior"), objectness=got.get("objectness"), why=why, uncertainty=u)
        if state != before or before == "folded":
            m2.put(p, m2.CANDIDATE, x["item"], state, {
                "fitness": got.get("fitness"), "violations": got.get("violations"), "violations_by": got.get("by"),
                "variant": got.get("variant"), "objects": got.get("items"), "yaml": got.get("yaml"), "why": why,
                "confidence": got.get("confidence"), "objectness": got.get("objectness"),
                "bits_per_event": sc.get("per_event"), "saved_per_event": sc.get("saved"),
                "uncertainty": u, "checked_by": "verifier", "checks": s.get("checks", 0) + 1,
                "prequential_bits": round(s["bits"], 4) if s.get("bits") is not None else None,
                "prequential_error": round(s["err"], 4) if s.get("err") is not None else None,
                "keyed_share": round(act.beta(s)[0], 4) if s else None,
                "held_out": {k: sc.get(k) for k in ("events", "objects", "constraints")} if sc else None})
        answers[ident] = state == "validated"
        out[state] += 1
        out["checked"] += 1
        out["asked"].append([ident, round(u, 4), state])
        todo.append(x)
    for x in todo:                       # (two validated taking the same events with the same keys: one, as modelling2)
        if x["state"] != "validated":
            continue
        same = m2.duplicate(x, cands.values())
        if same is not None:
            x.update(state="rejected", why=f"it is candidate {same['name']} again: {same['_overlap']:.0%} of the "
                                           f"fewer's events taken by both with the same keys, and it predicts them less well")
            m2.put(p, m2.CANDIDATE, x["item"], "rejected", {"why": x["why"]})
            answers[x["id"]] = False
            out["validated"] -= 1
            out["rejected"] += 1
    with act.opened(p, path) as c:
        cur = st.meta(c, "candidates", {})
        for x in todo:
            cur[x["id"]] = x
        st.set_meta(c, "candidates", cur)
        act.decided(c, answers, cur)
        act.set_meta(c, "evaluations", int(act.meta(c, "evaluations", 0)) + len(todo))
    return out


def onward(p, fitness: float, budget: int, threshold: float, seed: int, path=None) -> dict:
    """What the search drafted made candidates and checked by uncertainty now, then proposed, judged and written (as
    modelling2's pass does), not each a sensor's reading and a block's start later."""
    t = time.perf_counter()
    said = {"candidates": m2.draft_candidates(p, path)}
    said["verified"] = {k: v for k, v in verify(p, fitness, budget, threshold, seed, path).items() if k != "asked"}
    said["write"] = m2.write_all(p, path)
    proposed = said["write"]["proposed"]
    for n in range(3):
        if not proposed or p is None:
            break
        from ...numbers import judge as jd
        said[f"judge{n or ''}"] = {k: v for k, v in jd.run(p, "judge").items() if k in ("passed", "failed", "accepted")}
        if path is None:
            p = project()
        said[f"written{n or ''}"] = got = m2.write_all(p, path)
        proposed = got["proposed"]
    note("onward: " + "; ".join(f"{k} {v}" for k, v in said.items()) + f" ({time.perf_counter() - t:.1f}s)")
    return said


def keys(argv: list[str]) -> int:
    a = _opts("keys", argv, "fitness", "budget", "uncertainty", "seed")
    m2.drain()
    p = project()
    got = search(p, a.uncertainty)
    if got is None:
        note("keys: no family uncertain, nothing searched")
        return 0
    note(f"keys: {len(got['families'])} families uncertain; {got['classes']} classes, {got['keys']} keys written, "
         f"{got['drafts']} drafts in {got['seconds']:.1f}s")
    onward(p, a.fitness, a.budget, a.uncertainty, a.seed)
    return 0


def verify_cmd(argv: list[str]) -> int:
    a = _opts("verify", argv, "fitness", "budget", "uncertainty", "seed")
    m2.drain()
    p = project()
    got = verify(p, a.fitness, a.budget, a.uncertainty, a.seed)
    note(f"verify: {got['checked']} checked (most uncertain first: {got['asked']}), {got['validated']} validated, "
         f"{got['rejected']} rejected")
    if got["validated"]:
        onward(p, a.fitness, 0, a.uncertainty, a.seed)
    return 0


def candidates(argv: list[str]) -> int:
    a = _opts("candidates", argv, "fitness", "budget", "uncertainty", "seed")
    m2.drain()
    onward(project(), a.fitness, a.budget, a.uncertainty, a.seed)
    return 0


def main(argv: list[str]) -> int:
    cmds = {"fold": fold, "profile": m2.profile, "families": families, "uncertain": uncertain, "keys": keys,
            "verify": verify_cmd, "candidates": candidates, "write": m2.write, "drift": m2.drift,
            "unexplained": m2.unexplained, "coverage": m2.coverage, "violations": m2.violations,
            "quarantined": quarantined, "error": error}
    if not argv or argv[0] not in cmds:
        print(f"usage: modelling_active {{{','.join(cmds)}}} ...", file=sys.stderr)
        return 2
    with own_state():
        return cmds[argv[0]](argv[1:])
