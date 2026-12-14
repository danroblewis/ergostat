"""The joint structure search (docs/proposals/joint-structure-search.md, stage 3, section 16): one current system,
changed a move at a time, every move judged by the whole system's joint score (``dyninfer.bits``: held-out code
length plus structure, the materialization layer's bits included) on held-out time inside the record it was given.

It starts from stage 1's layered result (the materializations it is handed, dyninfer's layers on them) and improves it:

- **moves at three sizes** (``moves``): part edits (re-key, split or merge a materialization by key evidence, add a
  materialization, merge two states, remove a stock or add a sum stock, remove a flow, a law's driver, a law's gated form,
  an input's time scale), whole loops (add, remove, flip, re-lag, replace: "B supersedes A"), structure (nest or
  un-nest a cascade, aggregate a per-object materialization into counts, re-root);
- **compound moves for the valleys by construction** (``system``): a system is a change set against the base, and a
  materialization change has the layers above built again on it (its stocks, the flows between them, the loops on them),
  so a split carries the flow between its halves, an added kind of object its stocks and its loop, a re-root
  everything that hangs off the new root;
- **proposers** (``proposers``): the prototype proposer for keys (knn / nearest-centroid prototypes, moved by LVQ),
  the parts and the loops (a least-squares surrogate screens sensors and gates before the score);
- **schedulers** (``schedule``): greedy / annealing with shadow branches (the default), challengers on a stall
  (another root, rebuilt and compared whole), a population of change sets (genetic).

**Never changed**: the owner's declared materializations and their parts, dormant structure and what the held-out record
never moves (``numbers/exercised.py``), a key that is another materialization's.

**The interface** (what modelling3 calls; the proposal's section 16 has it in full):

- ``improve(events, materializations, cut, ...)`` -> a dyninfer model (``dyninfer.infer``'s shape: what ``dyndraft.drafts``
  reads) of the improved system over all the events, learnt up to ``cut``, with ``model["search"]``: the accepted
  changes, the score before and after, every judged move, the cost.
- ``proposals(model)`` -> the accepted changes as proposals the change pipeline can take: the materializations the search
  added or re-keyed as materialization drafts (modelling2's candidate form: a YAML body with a key, ``when:`` conditions
  and states), the dynamics as dyndraft's drafts of the improved model, each marked inferred with the bits it saved.

Standard library only; the cost of a step is bounded (``schedule.PER_STEP`` moves, each re-scored by its cone, a
materialization change built once and cached), the score linear in the events."""

from __future__ import annotations

import time

from .. import bits as bt
from .. import claims
from .. import laws
from . import moves
from . import materializations
from . import proposers
from . import schedule
from . import system
from .changes import proposals

__all__ = ["improve", "proposals", "search", "realise", "final_context", "moves", "materializations", "proposers", "schedule", "system"]


def search(events: list[dict], materializations_: list[dict], cut: float | None = None,
           budget_s: float | None = schedule.CAP_S, mode: str = "anneal", seed: int = 0, declared=(), log=None,
           challengers: bool = True, temperature: float = schedule.T0, work: float | None = schedule.WORK,
           apart=()) -> dict:
    """The search alone, on the events up to ``cut`` (its moves judged on their newest ``system.HOLD_OUT``), within
    ``work`` units of work (``schedule.Budget``; None: no bound but ``budget_s``) and ``budget_s`` seconds of wall time
    (a ceiling): ``{"changes", "score", "start", "steps", "history", "branches", "challengers", "mode", "seconds",
    "work", "stopped", "context"}``."""
    say = log or (lambda *a: None)
    t0 = time.perf_counter()
    budget = schedule.Budget(budget_s, work)
    ctx = system.Context(events, materializations_, cut, declared=declared, apart=apart)
    budget.ctx = ctx
    if mode == "population":
        # (the population's seeds: the moves that pay alone on the start, judged once)
        first = schedule.Anneal(ctx, temperature=0.0, seed=seed, budget=budget, max_steps=1, log=say)
        s0 = ctx.score(ctx.system([]))
        first.step([], s0, None)
        good = sorted((h for h in first.history if (h.get("delta") or 0) <= -schedule.EPS), key=lambda h: h["delta"])
        cands = {c.label(): c for c in first.candidates([])}
        seeds = [[cands[h["move"]]] for h in good[:6] if h["move"] in cands]
        got = schedule.Population(ctx, seed=seed, budget=budget, log=say).run(seeds)
        got.update(steps=first.steps, branches=[])
    else:
        got = schedule.Anneal(ctx, temperature=0.0 if mode == "greedy" else temperature, seed=seed, budget=budget,
                              log=say).run()
    got["challengers"] = []
    if challengers and not budget.out():
        ch = schedule.challenge(ctx, got["changes"], got["score"], budget, seed=seed, log=say)
        got["challengers"] = ch["challengers"]
        if ch["winner"]:
            got.update(changes=ch["changes"], score=ch["score"], winner=ch["winner"])
    got.update(mode=mode, seconds=round(time.perf_counter() - t0, 3), context=ctx, work=round(ctx.stats["work"], 1),
               stopped=budget.why())
    # (the loops the search judged, carried into the model made over the whole record)
    got["pinned"] = moves.PinLoops.of(ctx.system(got["changes"]), ctx.system([]))
    return got


def final_context(events: list[dict], materializations_: list[dict], cut: float | None, declared=(),
                  b_loop: float | None = None) -> system.Context:
    """The context ``realise`` makes its models in: every event observed, everything learnt up to ``cut``. One serves
    every realisation of the same events, materializations and cut (``improve``'s, ``keep_loops``'s base and its tries), so
    a materialization set is built once (``Context.materialise``'s cache) and the gauges' selections are shared
    (``structure.gauged``'s memo): the same models, made once."""
    return system.Context(events, materializations_, None, hold_out=0.0, declared=declared, b_loop=b_loop, learn_to=cut)


def realise(events: list[dict], materializations_: list[dict], cut: float | None, changes: list, declared=(),
            b_loop: float | None = None, ctx: system.Context | None = None) -> dict:
    """A change set made over all the events (observed), learnt up to ``cut``: a dyninfer model as ``dyninfer.infer``
    returns it (stocks, flows, readings, loops, controllers, handed, transient, predict, bits, record), the materialization
    layer's bits in its score. ``ctx``: ``final_context``'s for these events, materializations and cut (made here when
    None)."""
    ctx = final_context(events, materializations_, cut, declared, b_loop) if ctx is None else ctx
    m = ctx.system(changes)
    rec = m["record"]
    m["predict"] = laws.predictor(rec, m)
    # (the dynamics' bits as stage 1 reports them, the materialization layer's apart: ``bits["materialization_layer"]``)
    m["bits"] = bt.score(rec, {**m, "materialization_bits": 0.0}, b_loop=bt.B_LOOP if b_loop is None else b_loop)
    m["bits"]["materialization_layer"] = m.get("materialization_bits")
    m["materializations"] = ctx.materializations(changes)
    return m


def unsaid(c, materializations_: list[dict]) -> bool:
    """A change the model cannot say: two states merged in a materialization given as its members (the model's own, not a
    key on kinds of event): no materialization draft says the merge (``changes.proposals``), so stocks and flows on the
    merged state (``cancelled+submitted``) would name a state the model's materialization does not have."""
    if c.kind != "merge two states":
        return False
    p = next((x for x in materializations_ if x.get("name") == c.kw.get("target")), None)
    return p is not None and not materializations.is_spec(p)


KEEP_TRIES = 6           # changes tried left out to keep a loop stage 1 found (each a realisation: a build)


def _controllers(m: dict) -> set:
    return {lp["decides"] for lp in (m.get("loops") or {}).values() if not lp.get("dormant")}


def keep_loops(events: list[dict], materializations_: list[dict], cut, got: dict, m: dict, declared=(),
               ctx: system.Context | None = None) -> tuple[dict, list]:
    """A loop stage 1 finds on all of the training record (fitted on one half, judged on the other, both ways round)
    that the search's result has not is kept: the search learns on less of the record (its own hold-out) and may
    never see the loop there, and a re-key may take away the family its controller is (aws-sim's ReplicaSet records,
    a kind of the watch stream's events: found by stage 1 on two hours of the replay, lost by three re-keys). The
    changes are left out one at a time, the one that brings back most of the lost controllers' loops first, until
    they are all back or none helps (``KEEP_TRIES`` realisations at most). ``(model, [the changes left out])``.
    ``ctx``: the realisations' context (``final_context``), shared with the caller's."""
    ctx = final_context(events, materializations_, cut, declared) if ctx is None else ctx
    base = realise(events, materializations_, cut, [], declared=declared, ctx=ctx)
    lost = _controllers(base) - _controllers(m)
    if not lost or not got["changes"]:
        return m, []
    changes = list(got["changes"])
    pk = got["pinned"].kw
    pin = moves.PinLoops(loops=[lp for lp in pk.get("loops") or [] if lp["decides"] not in lost],
                         removed=[c for c in pk.get("removed") or [] if c not in lost])   # (the lost ones not pinned
    out: list = []                                                                       # away again)
    tries = 0
    while lost and changes and tries < KEEP_TRIES:
        best = None
        for c in changes:
            if tries >= KEEP_TRIES:
                break
            tries += 1
            rest = [x for x in changes if x is not c]
            mm = realise(events, materializations_, cut, rest + [pin], declared=declared, ctx=ctx)
            back = lost & _controllers(mm)
            if back and (best is None or len(back) > len(best[1])):
                best = (c, back, mm)
        if best is None:
            break
        changes.remove(best[0])
        out.append(best[0].label())
        lost -= best[1]
        m = best[2]
    if lost and changes:
        # (no one change brought them back: the materialization changes together, then every change)
        for keep in ([c for c in changes if c.layer != "materializations"], []):
            if len(keep) == len(changes):
                continue
            mm = realise(events, materializations_, cut, keep + [pin], declared=declared, ctx=ctx)
            back = lost & _controllers(mm)
            if back:
                out += [c.label() for c in changes if c not in keep]
                changes, m = keep, mm
                lost -= back
                break
    if out:
        got["changes"], got["pinned"] = changes, pin
    return m, out


def _structure(m: dict) -> tuple:
    """What the claims' tests may change in a model: its loops and each flow's drivers."""
    return (tuple(sorted(m.get("loops") or {})),
            tuple(sorted((f, tuple(x.get("drivers") or ())) for f, x in m["flows"].items())))


def improve(events: list[dict], materializations_: list[dict], cut: float | None = None,
            budget_s: float | None = schedule.CAP_S, mode: str = "anneal", seed: int = 0, declared=(), log=None,
            challengers: bool = True, sayable: bool = False, work: float | None = schedule.WORK, apart=()) -> dict:
    """The improved system over ``events`` (learnt up to ``cut``) as a dyninfer model, with ``model["search"]``.
    ``sayable``: realised with only the changes the model can say (``unsaid`` left out, and said in
    ``model["search"]["unsaid"]``), as a model drafted from it must be."""
    got = search(events, materializations_, cut, budget_s=budget_s, mode=mode, seed=seed, declared=declared, log=log,
                 challengers=challengers, work=work, apart=apart)
    if sayable and any(unsaid(c, materializations_) for c in got["changes"]):
        ctx_ = got["context"]
        got["unsaid"] = [c.label() for c in got["changes"] if unsaid(c, materializations_)]
        got["changes"] = [c for c in got["changes"] if not unsaid(c, materializations_)]
        got["pinned"] = moves.PinLoops.of(ctx_.system(got["changes"]), ctx_.system([]))
    fin = final_context(events, materializations_, cut, declared)
    m = realise(events, materializations_, cut, got["changes"] + [got["pinned"]], declared=declared, ctx=fin)
    ctx = got.pop("context")
    m, got["kept_loops"] = keep_loops(events, materializations_, cut, got, m, declared, ctx=fin)
    said = _structure(m)
    claims.judge(m)                      # (each loop the search keeps a claim put to its tests before it is said)
    if _structure(m) != said:            # (a loop refused, or a driver linked for one: the law and the bits made
        rec = m["record"]                #  again on the model as it is said, never on the loops it refused)
        pl = m["bits"].get("materialization_layer")
        m["predict"] = laws.predictor(rec, m)
        m["bits"] = bt.score(rec, {**m, "materialization_bits": 0.0}, b_loop=bt.B_LOOP)
        m["bits"]["materialization_layer"] = pl
    m["search"] = {**{k: v for k, v in got.items() if k != "changes"},
                   "changes": [c.to_dict() for c in got["changes"]], "accepted": got["changes"],
                   "saved": round(got["start"] - got["score"], 3), "cost": ctx.stats, "step_s": ctx.step}
    return m
