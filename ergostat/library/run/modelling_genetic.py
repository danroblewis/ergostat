"""The modelling_genetic template's programs (docs/MODELLING_GENETIC.md): modelling2's (SPEC §12e2) projections inferred
from the raw event record by programs alone, with one difference: the candidates are not validated one at a time, but
chosen as a whole structure by a genetic algorithm (numbers/projinfer_genetic/ga.py) whose population's diversity a
second loop holds. Its state is its own (``<state>/modelling_genetic/infer.db``), never modelling2's.

    modelling_genetic fold|profile|keys-due|candidates|write|drift|unexplained|coverage|violations ...
        modelling2's own steps (ergostat/library/run/modelling2.py), on this template's state
    modelling_genetic keys [--fitness F] [--population N] [--seed S] [--settle K] [--generations G] [--seconds T]
        the key finder: modelling2's search, its drafts given more options (numbers/projinfer_genetic/options.py: the
        joined wholes of split groups, each draft under its other passing keys), made candidates, then generations bred
        until the champion settles (or G, or T seconds), written through the judge as accept allows
    modelling_genetic evolve [same]
        the breeder: one or more generations (scored, ranked, the elite kept, children bred and mutated); once the
        champion has held ``settle`` generations, fully evaluated, its choices are the candidates' (validated or
        rejected)
    modelling_genetic tune --setpoint D --deadband B --gain K
        the diversity controller: once a generation, while diversity is outside setpoint +- deadband, ln rate steps by
        gain x the error (integral action, within limits)
    modelling_genetic diversity|mutation|champion
        the sensors of diversity (mean share of genes two members differ on), mutation-size (the rate) and
        champion-bits (the bits the champion saves on the sample's held-out events)

Nothing here spends money or starts an AI."""

from __future__ import annotations

import argparse
import contextlib
import sys
import time
from pathlib import Path

from . import modelling2 as m2
from .common import note, project

NAME = "modelling_genetic"
GA = "ga"                    # the store's meta: the population, the rate, the generation, the champion
TABLE = "ga_table"           # ... and every option evaluated: {candidate|option: its record}
RATE = 0.15                  # the mutation rate a population starts with
SETPOINT, DEADBAND, GAIN = 0.25, 0.08, 2.0
POPULATION, SETTLE, EVALS = 16, 3, 12
HISTORY = 200                # generations remembered (the curve)


def path_of(p) -> Path:
    d = Path(p.dir) / NAME
    d.mkdir(parents=True, exist_ok=True)
    return d / "infer.db"


@contextlib.contextmanager
def own_store():
    """modelling2's steps run on this template's store, not modelling2's (the same parts, another state)."""
    st = m2._store()
    was = st.path_of
    st.path_of = path_of
    try:
        yield st
    finally:
        st.path_of = was


# ---- the space, the state


def space_of(cands: dict) -> dict:
    """The genes: each candidate the search may still choose (folded; validated, not yet proposed; turned away by the
    search itself), its options off and each variant; frozen, the written (and proposed) at the option written."""
    from ...numbers.projinfer_genetic import ga
    genes, options, group, frozen, default = [], {}, {}, {}, {}
    for k in sorted(cands):
        x = cands[k]
        vs = list((x.get("variants") or {}))
        if not vs:
            continue
        s = x["state"]
        if s in ("written", "drifting", "healed") or (s == "validated" and x.get("change")):
            if x.get("variant") in vs:
                frozen[k] = x["variant"]
            else:
                continue
        elif not (s in ("folded", "suspected", "keyed") or (s == "validated" and not x.get("change"))
                  or (s == "rejected" and x.get("ga"))):
            continue
        genes.append(k)
        options[k] = [ga.OFF, *vs]
        group[k] = str(x.get("group"))
        default[k] = vs[0]
    return {"genes": genes, "options": options, "group": group, "frozen": frozen, "default": default}


def load(c, st) -> tuple[dict, dict]:
    g = st.meta(c, GA, None) or {"pop": [], "rate": RATE, "generation": 0, "tuned": 0, "stable": 0,
                                  "champion": None, "best": None, "evaluations": 0, "history": [], "space": [],
                                  "applied": None, "immigrants": 0, "seed": 0}
    return g, st.meta(c, TABLE, {}) or {}


def fresh(table: dict, cands: dict, space: dict) -> dict:
    """The evaluations still true: of an option whose text is unchanged, of a candidate still there."""
    from ...numbers.projinfer_genetic import options as op
    out = {}
    for k, r in table.items():
        g, _, o = k.partition("|")
        x = cands.get(g)
        if x is None or o not in (x.get("variants") or {}):
            continue
        if r.get("text") == op.text_id(x["variants"][o]):
            out[k] = r
    return out


# ---- the generations


def evolve_all(p, fitness: float, path=None, population: int = POPULATION, seed: int = 0, settle: int = SETTLE,
               generations: int = 1, seconds: float = 60.0, evals: int = EVALS, tune_inline: bool = False,
               setpoint: float = SETPOINT, deadband: float = DEADBAND, gain: float = GAIN, curve=None) -> dict:
    """Generations bred (at most ``generations``, within ``seconds``; fewer once the champion is settled), and the
    settled champion's choices applied to the candidates. ``tune_inline``: the diversity controller's step after each
    generation too (a pass that runs several at once; its own block steps it otherwise)."""
    from ...numbers.projinfer_genetic import ga
    from ...numbers.projinfer_genetic import options as op
    st = m2._store()
    t0 = time.perf_counter()
    with st.opened(p, path) as c:
        cands = st.meta(c, "candidates", {})
        evs = st.sample_events(c)
        msgs = st.miner(c).messages()
        g, table = load(c, st)
    from ...numbers.projinfer import templates as tp
    tp.ACTIVE.clear()
    tp.ACTIVE.update(msgs)
    before = m2.snapshot(cands)
    space = space_of(cands)
    table = fresh(table, cands, space)
    out = {"generations": 0, "evaluated": 0, "immigrants": 0, "applied": 0}
    if not ga.mutable(space):                        # (nothing to choose: every candidate written, or none)
        g.update(pop=[], stable=0, space=space["genes"], diversity=None)
        with st.opened(p, path) as c:
            st.set_meta(c, GA, g)
            st.set_meta(c, TABLE, table)
        return out
    if g.get("seed") != seed:
        g.update(pop=[], seed=seed)
    changed = g.get("space") != space["genes"] or any(set(m) != set(space["genes"]) for m in g["pop"])
    if changed or len(g["pop"]) != population:
        g["pop"], n = ga.remap(g["pop"], space, ga.rng_of(seed, -1 - g["generation"]), population, table)
        g["immigrants"] = g.get("immigrants", 0) + n
        out["immigrants"] = n
        g["stable"] = 0
        g["space"] = space["genes"]
    flat_of: dict = {}
    for _ in range(max(1, generations)):
        if out["generations"] and time.perf_counter() - t0 > seconds:
            break
        order = [m for _, _, m in ga.ranked(g["pop"], space, table)]
        todo = ga.demanded(order, space, table, evals)       # the fittest's choices evaluated first, then the rest
        todo += ga.unseen(space, table)[:max(0, evals - len(todo))]
        for gene, opt in todo:
            if out["generations"] and time.perf_counter() - t0 > seconds:
                break
            try:
                table[ga.tkey(gene, opt)] = op.evaluate(p, cands[gene], opt, evs, fitness, flat_of)
            except Exception as e:                   # noqa: BLE001 - an option that cannot be held is no option
                table[ga.tkey(gene, opt)] = {"text": op.text_id(cands[gene]["variants"].get(opt)), "net": -1.0,
                                             "hard": False, "events": [], "keys": [], "why": f"{type(e).__name__}: {e}"[:300]}
            out["evaluated"] += 1
            g["evaluations"] = g.get("evaluations", 0) + 1
        rk = ga.ranked(g["pop"], space, table)
        best, missing, champ = rk[0]
        missing += len(ga.unseen(space, table))          # (settled only once every option has been held to the sample)
        same = g.get("champion") is not None and ga.canon(champ, space) == ga.canon(g["champion"], space)
        g["stable"] = (g.get("stable", 0) + 1) if same and not missing else 0
        g["champion"], g["best"], g["missing"] = dict(champ), round(best, 2), missing
        g["generation"] += 1
        g["pop"] = ga.breed([m for _, _, m in rk], space, g["rate"], ga.rng_of(seed, g["generation"]), population)
        g["diversity"] = ga.diversity(g["pop"], space)
        out["generations"] += 1
        if tune_inline:
            _tune(g, setpoint, deadband, gain)
        g["history"] = (g.get("history") or [])[-(HISTORY - 1):] + [
            {"generation": g["generation"], "best": g["best"], "diversity": g["diversity"], "rate": round(g["rate"], 4),
             "evaluations": g["evaluations"], "seconds": round(time.perf_counter() - t0, 3)}]
        if curve is not None:
            curve(g)
        if g["stable"] >= settle and not ga.demanded([g["champion"]], space, table, 1):
            break
    if g["stable"] >= settle and not missing:
        out["applied"] = apply(p, g["champion"], space, table, cands, fitness)
        g["applied"] = g["generation"]
    m2.saved(p, path, cands, before)
    with st.opened(p, path) as c:
        st.set_meta(c, GA, g)
        st.set_meta(c, TABLE, table)
    out.update(settled=g["stable"] >= settle and not missing, best=g["best"], diversity=g["diversity"], rate=round(g["rate"], 4), stable=g["stable"],
               generation=g["generation"], seconds=round(time.perf_counter() - t0, 2))
    return out


def apply(p, champ: dict, space: dict, table: dict, cands: dict, fitness: float) -> int:
    """The champion's choices made the candidates': each it chooses that passes the hard checks (fitness, no violation,
    no broken constraint) and saves bits, and is no duplicate of one chosen before it, validated at that option; each
    other turned away (by the search: chosen again when a later champion chooses it)."""
    from ...numbers.projinfer_genetic import ga
    n = 0
    kept = []
    order = sorted((g for g in space["genes"] if g not in space["frozen"]),
                   key=lambda g: (-float((table.get(ga.tkey(g, champ.get(g, ga.OFF))) or {}).get("net", 0.0)), g))
    for g in [g for g in space["genes"] if g in space["frozen"]]:
        r = table.get(ga.tkey(g, space["frozen"][g]))
        if r:
            kept.append(r)
    for g in order:
        x = cands[g]
        opt = champ.get(g, ga.OFF)
        r = table.get(ga.tkey(g, opt)) if opt != ga.OFF else None
        why = None
        if opt == ga.OFF:
            best = max((table[ga.tkey(g, o)]["net"] for o in space["options"][g][1:] if ga.tkey(g, o) in table),
                       default=None)
            why = "the genetic search's champion structure leaves it out" + (
                f" (its best option {best:+.1f} bits)" if best is not None else "")
        elif not r["hard"]:
            why = r.get("why") or (f"the champion chose {opt}, but it falls short: fitness {r.get('fitness')}, "
                                   f"{r.get('violations')} violations")
        elif r["net"] <= 0:
            why = f"the champion chose {opt}, but it is worth no bits on held-out events ({r['net']:+.1f})"
        elif any(ga.overlap(r, k) for k in kept):
            why = "the champion chose it beside another taking the same events with the same keys"
        if why is None:
            kept.append(r)
            if x["state"] != "validated" or x.get("variant") != opt:
                x.update(state="validated", variant=opt, yaml=x["variants"][opt], fitness=r["fitness"],
                         violations=r["violations"], score=r.get("score"), confidence=r.get("confidence"),
                         why=None, ga=True, checked=time.time())
                m2.put(p, m2.CANDIDATE, x["item"], "validated",
                       {"fitness": r["fitness"], "violations": r["violations"], "violations_by": r.get("by"),
                        "variant": opt, "objects": r.get("items"), "yaml": x["yaml"], "why": None,
                        "confidence": r.get("confidence"), "bits_saved": r["net"],
                        "bits_per_event": (r.get("score") or {}).get("per_event"),
                        "saved_per_event": (r.get("score") or {}).get("saved"), "by": "breeder"})
                n += 1
        elif x["state"] != "rejected" or x.get("why") != why:
            x.update(state="rejected", why=why, ga=True, checked=time.time())
            m2.put(p, m2.CANDIDATE, x["item"], "rejected", {"why": why, "variant": None if opt == ga.OFF else opt,
                                                            "by": "breeder"})
            n += 1
    return n


def _tune(g: dict, setpoint: float, deadband: float, gain: float) -> float:
    from ...numbers.projinfer_genetic import ga
    if g.get("tuned", 0) >= g.get("generation", 0):
        return 0.0                                   # (once a generation)
    was = g["rate"]
    g["rate"] = ga.tune(was, g.get("diversity"), setpoint, deadband, gain)
    g["tuned"] = g["generation"]
    return g["rate"] - was


# ---- the commands


def _args(name: str, argv: list[str]):
    ap = argparse.ArgumentParser(prog=f"{NAME} {name}")
    ap.add_argument("--fitness", type=float, default=0.95)
    ap.add_argument("--population", type=int, default=POPULATION)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--settle", type=int, default=SETTLE)
    ap.add_argument("--generations", type=int, default=None)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--evals", type=int, default=EVALS)
    ap.add_argument("--setpoint", type=float, default=SETPOINT)
    ap.add_argument("--deadband", type=float, default=DEADBAND)
    ap.add_argument("--gain", type=float, default=GAIN)
    return ap.parse_args(argv)


def search_all(p, path=None, quiet: bool = False) -> dict:
    """modelling2's key search, its drafts given the search's more options, made candidates (``quiet``: the key items
    not recorded, as a measurement outside a project runs it)."""
    from ...numbers.projinfer_genetic import options as op
    st = m2._store()
    got = m2.search(None if quiet else p, path)
    with st.opened(p, path) as c:
        drafts = st.meta(c, "drafts", {})
        more = op.augment(got, drafts)
        st.set_meta(c, "drafts", drafts)
    cand = m2.draft_candidates(p, path)
    return {**{k: got[k] for k in ("classes", "keys", "drafts", "seconds")}, **more, "candidates": cand}


def keys(argv: list[str]) -> int:
    a = _args("keys", argv)
    m2.drain()
    p = project()
    t = time.perf_counter()
    got = search_all(p)
    note(f"keys: {got['classes']} classes, {got['keys']} keys written, {got['drafts']} drafts "
         f"(+{got['joined']} joined, +{got['other_keys']} other keys), candidates {got['candidates']}")
    ev = evolve_all(p, a.fitness, population=a.population, seed=a.seed, settle=a.settle,
                    generations=a.generations or 40, seconds=a.seconds, evals=a.evals, tune_inline=True,
                    setpoint=a.setpoint, deadband=a.deadband, gain=a.gain)
    note(f"evolve: {ev}")
    onward(p)
    note(f"keys: done in {time.perf_counter() - t:.1f}s")
    return 0


def onward(p, path=None) -> dict:
    """What the champion validated proposed, judged and written now (modelling2's onward, the search in place of its
    validator)."""
    said = {"write": m2.write_all(p, path)}
    proposed = said["write"]["proposed"]
    for n in range(3):
        if not proposed:
            break
        from ...numbers import judge as jd
        said[f"judge{n or ''}"] = {k: v for k, v in jd.run(p, "judge").items() if k in ("passed", "failed", "accepted")}
        if path is None:
            p = project()
        said[f"written{n or ''}"] = got = m2.write_all(p, path)
        proposed = got["proposed"]
    note("onward: " + "; ".join(f"{k} {v}" for k, v in said.items()))
    return said


def evolve(argv: list[str]) -> int:
    a = _args("evolve", argv)
    m2.drain()
    p = project()
    ev = evolve_all(p, a.fitness, population=a.population, seed=a.seed, settle=a.settle,
                    generations=a.generations or 1, seconds=a.seconds, evals=a.evals)
    note(f"evolve: {ev}")
    if ev.get("applied"):
        onward(p)
    return 0


def tune(argv: list[str]) -> int:
    a = _args("tune", argv)
    m2.drain()
    st = m2._store()
    p = project()
    with st.opened(p) as c:
        g, _ = load(c, st)
        step = _tune(g, a.setpoint, a.deadband, a.gain)
        st.set_meta(c, GA, g)
    note(f"tune: diversity {g.get('diversity')}, rate {g['rate']:.4f} ({step:+.4f})")
    return 0


def _ga(p) -> dict:
    st = m2._store()
    with st.opened(p) as c:
        return load(c, st)[0]


def diversity(argv: list[str]) -> int:
    a = _args("diversity", argv)
    d = _ga(project()).get("diversity")
    print(round(a.setpoint if d is None else d, 6))          # (nothing to choose: no spread to hold, at its setpoint)
    return 0


def mutation(argv: list[str]) -> int:
    print(round(float(_ga(project()).get("rate") or RATE), 6))
    return 0


def champion(argv: list[str]) -> int:
    print(round(float(_ga(project()).get("best") or 0.0), 2))
    return 0


def main(argv: list[str]) -> int:
    own = {"keys": keys, "evolve": evolve, "tune": tune, "diversity": diversity, "mutation": mutation,
           "champion": champion}
    theirs = {"fold": m2.fold, "profile": m2.profile, "keys-due": m2.keys_due, "candidates": m2.candidates,
              "write": m2.write, "drift": m2.drift, "unexplained": m2.unexplained, "coverage": m2.coverage,
              "violations": m2.violations}
    if not argv or argv[0] not in {**own, **theirs}:
        print(f"usage: {NAME} {{{','.join([*own, *theirs])}}} ...", file=sys.stderr)
        return 2
    with own_store():
        return {**own, **theirs}[argv[0]](argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

