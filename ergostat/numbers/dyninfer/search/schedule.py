"""The schedulers of the joint structure search (docs/proposals/joint-structure-search.md sections 2, 7 and 8): one
current system, changed a move at a time, each move judged by the whole system's held-out bits with it against without
it (``Context.score``: the joint score, re-scored by the change's cone).

- ``Anneal`` (the default; ``temperature`` 0 is plain greedy): each step the proposers' moves on the current system
  are judged, the cheapest first by what they were judged at before (a lazy greedy: a move far from the last change
  keeps its delta), and the one that saves the most beyond what it costs to write is taken (``EPS`` bits a point of
  the change pipeline's cost of its class: a deletion must save five times what an addition must). A move that costs a little (under the
  temperature) and opens a valley (a projection change, a structure move, a loop replaced) may be taken into a
  **shadow branch** instead: never written, its follow-ups tried on it for ``SHADOW`` steps, the branch taken whole
  when it ends better than the current system, dropped otherwise (annealing's tolerance, held in shadow). The
  temperature cools each step (``COOL``). It stops when no move saves bits and no branch is open (converged), or at
  its budget.
- **Challengers** (``challenge``; section 8, owner's decision 5: built on a stall): the system rebuilt from scratch on
  another root (each projection re-keyed by another kind of object its events name), improved by the same scheduler
  a few steps, and compared whole with the current system on the same held-out record; it replaces the current one
  only when it scores better.
- ``Population`` (the genetic / evolution-strategies family): candidates held as change sets against the base, never
  as copies; each generation keeps the best (elitism), crosses two by the union of their changes where they touch
  nothing in common, mutates by a proposed move added or a change taken out, and is judged whole.

Every judged move is recorded (``history``), with its delta, whether it was taken, and the time it took: the cost per
step and the steps to converge are read off it. The prototype proposer learns from each judged key move (LVQ)."""

from __future__ import annotations

import math
import random
import time

from . import moves as mv
from . import proposers as pr

EPS = 4.0               # bits a move must save, a point of what it costs to write (``Change.price``: the change
                        # pipeline's costs, additive 1 to delete 5), to be taken: explore big, write small
T0 = 40.0               # the starting temperature (bits a valley move may cost and still open a shadow branch)
COOL = 0.7              # the temperature, each step
SHADOW = 3              # steps a shadow branch is given to end better than the current system
PER_STEP = 60           # moves judged a step at most (the most promising first)
PER_STEP_BUILT = 12     # ... of them projection changes at most (each builds the layers above again: the dear ones)
CHALLENGE_STEPS = 6     # steps a challenger is improved before it is compared whole


WORK = 5_000            # the search's work a pass (``Budget``): units of ``Context.stats["work"]``, about 25 s of
                        # the bench machine (the farm and the dyn cases converge within a tenth of it; aws-sim's
                        # passes over 3,500 events spent 10,000 of the units at a build a tenth of events in 90 s)
CAP_S = 600.0           # its safety ceiling in seconds of wall time (never meant to bind: the work stops it first)


class Budget:
    """What a search may spend: ``work`` units of the context's work (``system.Context``: a system scored is a unit, a
    projection set's layers built are a unit for each ``system.BUILD_EVENTS`` events of the training record, so the
    budget scales with the record and costs about the same CPU whatever its size), or ``seconds`` of wall time, a
    ceiling only. Counted in work, a pass stops at the same move whatever the machine's load: the same record, code
    and seed make the same search (a replay's model does not depend on how busy the host was)."""

    def __init__(self, seconds: float | None = None, work: float | None = None, ctx=None):
        self.t0 = time.perf_counter()
        self.seconds = seconds
        self.work = work
        self.ctx = ctx

    def spent(self) -> float:
        return float((self.ctx.stats.get("work") or 0.0) if self.ctx is not None else 0.0)

    def left(self) -> float:
        wall = math.inf if self.seconds is None else self.seconds - (time.perf_counter() - self.t0)
        return wall if self.work is None or self.ctx is None else min(wall, self.work - self.spent())

    def out(self) -> bool:
        return self.left() <= 0

    def why(self) -> str | None:
        """What stopped it: ``work``, ``seconds``, or None (still within both)."""
        if self.work is not None and self.ctx is not None and self.spent() >= self.work:
            return "work"
        if self.seconds is not None and time.perf_counter() - self.t0 >= self.seconds:
            return "seconds"
        return None


class Anneal:
    def __init__(self, ctx, temperature: float = T0, seed: int = 0, budget: Budget | None = None, log=None,
                 max_steps: int = 200, per_step: int = PER_STEP, layers=("projections", "dynamics")):
        self.ctx = ctx
        self.T = float(temperature)
        self.rng = random.Random(seed)
        self.budget = budget or Budget(None)
        self.say = log or (lambda *a: None)
        self.max_steps = max_steps
        self.per_step = per_step
        self.layers = layers
        self.history: list[dict] = []
        self.known: dict = {}            # move label -> its last delta (the lazy greedy's order)
        self.steps: list[dict] = []
        self.branches: list[dict] = []

    def judge(self, base: list, s_base: float, c) -> float | None:
        t = time.perf_counter()
        try:
            m = self.ctx.system(base + [c])
        except Exception as e:                      # noqa: BLE001  (a move that breaks the build is refused)
            self.history.append({"move": c.label(), "kind": c.kind, "error": repr(e)[:200]})
            return None
        if m.get("skipped") and c.label() in m["skipped"]:
            return None
        if c.layer == "projections" and self.ctx.projections(base + [c]) == self.ctx.projections(base):
            return None
        d = self.ctx.score(m) - s_base
        self.known[c.label()] = d
        self.history.append({"move": c.label(), "kind": c.kind, "size": c.size, "delta": round(d, 3),
                             "seconds": round(time.perf_counter() - t, 3)})
        if c.keys():
            self.ctx.proto.learn(c.keys(), d + EPS * c.price() <= 0)
        return d

    def candidates(self, base: list) -> list:
        m = self.ctx.system(base)
        projs = self.ctx.projections(base)
        got = []
        if "projections" in self.layers:
            got += pr.keys(m, self.ctx, projs)
        if "dynamics" in self.layers:
            got += pr.loops(m, self.ctx) + pr.parts(m, self.ctx)
        done = {c.label() for c in base}
        got = [c for c in got if c.label() not in done]
        # the most promising first: what each was judged at before; a move never judged by its proposer's order
        return sorted(got, key=lambda c: (self.known.get(c.label(), -1e9 if c.layer == "projections" else -1e6),))

    def step(self, cur: list, s_cur: float, shadow: dict | None) -> tuple[list, float, dict | None, bool]:
        base = shadow["changes"] if shadow else cur
        s_base = shadow["score"] if shadow else s_cur
        t = time.perf_counter()
        cands = self.candidates(base)
        best, valley = None, None
        judged = built = 0
        for c in cands:
            if judged >= self.per_step or self.budget.out():
                break
            if c.layer == "projections":
                if built >= PER_STEP_BUILT:
                    continue
                built += 1
            prev = self.known.get(c.label())
            if best is not None and prev is not None and prev > best[0] + 1e-9 and judged >= 8:
                break                                 # (lazy: what is left was worse before, and still is likely)
            d = self.judge(base, s_base, c)
            judged += 1
            if d is None:
                continue
            net = d + EPS * c.price()
            if best is None or net < best[2]:
                best = (d, c, net)
            if (c.layer == "projections" or c.size in ("structure", "loop")) and 0 <= d < self.T \
                    and (valley is None or d < valley[0]):
                valley = (d, c)
        took = False
        rec = {"step": len(self.steps) + 1, "judged": judged, "seconds": round(time.perf_counter() - t, 3),
               "temperature": round(self.T, 2), "branch": bool(shadow)}
        if best is not None and best[2] <= 0 and best[0] < 0:
            base = base + [best[1]]
            s_base += best[0]
            took = True
            rec.update(took=best[1].label(), delta=round(best[0], 3), kind=best[1].kind, size=best[1].size)
            if shadow:
                shadow = {**shadow, "changes": base, "score": s_base, "age": shadow["age"] + 1}
            else:
                cur, s_cur = base, s_base
        elif shadow is None and valley is not None and self.rng.random() < math.exp(-valley[0] / max(1e-9, self.T)):
            shadow = {"changes": base + [valley[1]], "score": s_base + valley[0], "age": 0, "opened": valley[1].label(),
                      "from": s_cur}
            rec.update(shadow=valley[1].label(), delta=round(valley[0], 3))
            took = True
        elif shadow:
            shadow = {**shadow, "age": shadow["age"] + 1}
        if shadow:
            if shadow["score"] < s_cur - EPS:
                self.branches.append({"opened": shadow["opened"], "taken": True, "saved": round(s_cur - shadow["score"], 3),
                                      "changes": [c.label() for c in shadow["changes"][len(cur):]]})
                cur, s_cur, shadow = shadow["changes"], shadow["score"], None
                rec["branch_taken"] = True
                took = True
            elif shadow["age"] >= SHADOW:
                self.branches.append({"opened": shadow["opened"], "taken": False,
                                      "cost": round(shadow["score"] - s_cur, 3)})
                shadow = None
                rec["branch_dropped"] = True
        self.T *= COOL
        self.steps.append(rec)
        self.say(f"step {rec['step']}: judged {judged} in {rec['seconds']}s, "
                 + (f"took {rec.get('took') or rec.get('shadow')} ({rec.get('delta')})" if took else "nothing"))
        return cur, s_cur, shadow, took

    def run(self, start: list | None = None) -> dict:
        cur = list(start or [])
        s_cur = self.ctx.score(self.ctx.system(cur))
        s0 = s_cur
        shadow = None
        converged = None
        for _ in range(self.max_steps):
            if self.budget.out():
                break
            cur, s_cur, shadow, took = self.step(cur, s_cur, shadow)
            if not took and shadow is None:
                converged = len(self.steps)
                break
        return {"changes": cur, "score": s_cur, "start": s0, "steps": self.steps, "history": self.history,
                "branches": self.branches, "converged": converged}


def challenge(ctx, cur: list, s_cur: float, budget: Budget, seed: int = 0, log=None) -> dict:
    """Challengers (section 8): the system rebuilt on another root (each projection re-keyed by another kind of object
    its events name), improved a few steps, compared whole. Returns the winner's ``{changes, score, challengers}``."""
    say = log or (lambda *a: None)
    m = ctx.system([])
    base = ctx.projections([])
    # (a root that leaves the projections as they are is the current system again, improved the same way: never a
    # challenger; aws-sim's 74 re-keys of a projection keyed already were each judged whole, three quarters of a pass)
    roots = [c for c in pr.keys(m, ctx, base) if isinstance(c, mv.Rekey) and ctx.projections([c]) != base]
    tried = []
    best = (s_cur, cur, None, s_cur + written(cur))
    for c in roots:
        if budget.out():
            break
        sub = Anneal(ctx, temperature=0.0, seed=seed, budget=budget, max_steps=CHALLENGE_STEPS, per_step=30)
        try:
            got = sub.run([c])
        except Exception as e:                      # noqa: BLE001
            tried.append({"root": c.label(), "error": repr(e)[:200]})
            continue
        net = got["score"] + written(got["changes"])
        tried.append({"root": c.label(), "score": round(got["score"], 3), "against": round(s_cur, 3),
                      "won": net < best[3]})
        say(f"challenger {c.label()[:80]}: {got['score']:.1f} against {s_cur:.1f}")
        if net < best[3]:
            best = (got["score"], got["changes"], c.label(), net)
    return {"changes": best[1], "score": best[0], "winner": best[2], "challengers": tried}


def written(changes: list) -> float:
    """What a change set costs to write, in bits (``EPS`` a point of the change pipeline's costs)."""
    return EPS * sum(c.price() for c in changes)


class Population:
    """The genetic family's search over change sets (never full copies): elitism, crossover by the union of two sets'
    changes where they touch nothing in common, mutation by a proposed move added or a change taken out."""

    def __init__(self, ctx, size: int = 8, elite: int = 3, seed: int = 0, budget: Budget | None = None, log=None,
                 generations: int = 12):
        self.ctx, self.size, self.elite = ctx, size, elite
        self.rng = random.Random(seed)
        self.budget = budget or Budget(None)
        self.say = log or (lambda *a: None)
        self.generations = generations
        self.scored: dict = {}
        self.history: list[dict] = []

    def fitness(self, cs: list) -> float:
        k = tuple(c.label() for c in cs)
        if k not in self.scored:
            t = time.perf_counter()
            try:
                self.scored[k] = self.ctx.score(self.ctx.system(cs)) + written(cs)
            except Exception:                       # noqa: BLE001
                self.scored[k] = math.inf
            self.history.append({"set": list(k), "bits": round(self.scored[k], 3),
                                 "seconds": round(time.perf_counter() - t, 3)})
        return self.scored[k]

    @staticmethod
    def ordered(cs: list) -> list:
        return [c for c in cs if c.layer == "projections"] + [c for c in cs if c.layer != "projections"]

    def cross(self, a: list, b: list) -> list:
        out = list(a)
        used = set().union(*(c.touches() for c in a)) if a else set()
        for c in b:
            if not (c.touches() & used) and c.label() not in {x.label() for x in out}:
                out.append(c)
                used |= c.touches()
        return self.ordered(out)

    def mutate(self, cs: list, pool: list) -> list:
        if cs and self.rng.random() < 0.3:
            cs = list(cs)
            cs.pop(self.rng.randrange(len(cs)))
            return cs
        if not pool:
            return cs
        c = self.rng.choice(pool)
        return self.cross(cs, [c])

    def run(self, seeds: list[list]) -> dict:
        pop = [[]] + [s for s in seeds if s]
        s0 = self.fitness([])
        pool: list = []
        for gen in range(self.generations):
            if self.budget.out():
                break
            pop.sort(key=self.fitness)
            best = pop[0]
            if not pool or gen % 3 == 0:          # (the moves proposed on the best set: the mutation's pool)
                m = self.ctx.system(best)
                pool = pr.keys(m, self.ctx, self.ctx.projections(best)) + pr.loops(m, self.ctx) + pr.parts(m, self.ctx)
            nxt = pop[: self.elite]
            while len(nxt) < self.size and not self.budget.out():
                a, b = self.rng.sample(pop[: max(2, len(pop))], 2) if len(pop) >= 2 else (pop[0], pop[0])
                child = self.mutate(self.cross(a, b), pool)
                self.fitness(child)
                nxt.append(child)
            pop = nxt
            self.say(f"generation {gen + 1}: best {self.fitness(pop[0]):.1f} ({len(pop[0])} changes)")
        pop.sort(key=self.fitness)
        return {"changes": pop[0], "score": self.fitness(pop[0]) - written(pop[0]), "start": s0,
                "history": self.history,
                "generations": gen + 1 if self.generations else 0}
