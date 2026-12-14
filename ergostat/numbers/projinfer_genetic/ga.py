"""The genetic algorithm over whole structures, and the loop that holds its population's diversity. Pure and seeded: the
same space, table, population and seed give the same next generation.

A **structure** (a genome) is one choice for every candidate materialization the inference drafted (a *gene*): ``off``, or
one of its *options* (a variant of its draft: full, its states its kinds of event, no state, its main kind alone, and
the same under another key that passed the key test). The candidates of one inferred group (one group of event
families, its parts and the whole they were split from) are one *unit* of crossover: a child takes each unit whole
from one parent or the other.

A structure's **score** is the bits it saves on the sample's held-out events (``options.evaluate``: each chosen option's
prior and held-out code against the same events left raw, less its invariant penalties: violations, fitness short of
the setting, broken constraints), summed over its genes; two chosen options taking the same events with the same keys
(half of the fewer's, as modelling2's duplicate) are one materialization twice: only the better counts, the other costs
``DUP`` bits. An option not yet evaluated counts nothing (it is *missing*).

Each **generation**: every member scored from the table (the evaluations are cached; at most ``evals`` new ones a
generation, the options the fittest members choose first), ranked, the ``ELITE`` best kept unchanged, the best half
the parents, children of two parents (crossover by unit) mutated (each gene, with chance ``rate``, set to another of
its choices). **Diversity** is the mean share of genes two members choose differently. The **diversity controller**
steps ``ln rate`` by ``gain`` x (setpoint - diversity) once a generation while diversity is outside setpoint +-
deadband (integral action; the rate a stock), within ``[RATE_MIN, RATE_MAX]``."""

from __future__ import annotations

import math
import random

OFF = "off"
ELITE = 2                    # members kept unchanged each generation
DUP = 16.0                   # bits a duplicate (a materialization chosen twice) costs: a materialization's own prior
RATE_MIN = 0.02              # the mutation rate's floor and ceiling (the controller's limits)
RATE_MAX = 0.6
OVERLAP = 0.5                # the share of the fewer's events, and of its keys, two options share to be one materialization


def rng_of(seed, generation: int) -> random.Random:
    return random.Random(f"genetic:{seed}:{generation}")


def tkey(gene: str, opt: str) -> str:
    return f"{gene}|{opt}"


def mutable(space: dict) -> list[str]:
    return [g for g in space["genes"] if g not in space.get("frozen", {}) and len(space["options"][g]) > 1]


def canon(genome: dict, space: dict) -> str:
    return "|".join(str(genome.get(g, OFF)) for g in space["genes"])


# ---- the score


def overlap(a: dict, b: dict) -> bool:
    ea, eb = a.get("events") or [], b.get("events") or []
    ka, kb = a.get("keys") or [], b.get("keys") or []
    if not ea or not eb or not ka or not kb:
        return False
    if len(set(ea) & set(eb)) < OVERLAP * min(len(ea), len(eb)):
        return False
    return len(set(ka) & set(kb)) >= OVERLAP * min(len(ka), len(kb))


def score(genome: dict, space: dict, table: dict, memo: dict | None = None) -> tuple[float, int]:
    """(bits saved, options chosen not yet evaluated). ``memo`` keeps the overlaps found between options."""
    memo = {} if memo is None else memo
    chosen, missing = [], 0
    for g in space["genes"]:
        opt = space.get("frozen", {}).get(g) or genome.get(g, OFF)
        if opt == OFF:
            continue
        r = table.get(tkey(g, opt))
        if r is None:
            if g in space.get("frozen", {}):
                chosen.append((float("inf"), g, opt, {}))     # (written, not scored here: it keeps what it takes)
            else:
                missing += 1
            continue
        chosen.append((float(r["net"]), g, opt, r))
    total, kept = 0.0, []
    for net, g, opt, r in sorted(chosen, key=lambda x: (-x[0], x[1])):
        dup = False
        for _, g2, o2, r2 in kept:
            k = (tkey(g, opt), tkey(g2, o2))
            if k not in memo:
                memo[k] = overlap(r, r2)
            if memo[k]:
                dup = True
                break
        if dup:
            total -= DUP
            continue
        kept.append((net, g, opt, r))
        if math.isfinite(net):
            total += net
    return total, missing


def ranked(pop: list[dict], space: dict, table: dict) -> list[tuple[float, int, dict]]:
    memo: dict = {}
    got = [(*score(m, space, table, memo), m) for m in pop]
    got.sort(key=lambda x: (-x[0], x[1], canon(x[2], space)))
    return got


def demanded(order: list[dict], space: dict, table: dict, most: int) -> list[tuple[str, str]]:
    """The options the population chooses that are not evaluated yet, the fittest members' first; at most ``most``."""
    out, seen = [], set()
    for m in order:
        for g in space["genes"]:
            opt = space.get("frozen", {}).get(g) or m.get(g, OFF)
            if opt == OFF or tkey(g, opt) in table or (g, opt) in seen or g in space.get("frozen", {}):
                continue
            seen.add((g, opt))
            out.append((g, opt))
            if len(out) >= most:
                return out
    return out


def unseen(space: dict, table: dict) -> list[tuple[str, str]]:
    """The options of the choosable genes not evaluated yet (each gene's in order): the search settles only once every
    option has been held to the sample, so its champion is never worse than the best of each candidate alone."""
    return [(g, o) for g in mutable(space) for o in space["options"][g][1:] if tkey(g, o) not in table]


# ---- the population


def random_genome(space: dict, rng: random.Random) -> dict:
    return {g: rng.choice(space["options"][g]) for g in space["genes"]}


def founders(space: dict, size: int, rng: random.Random) -> list[dict]:
    """The first population: the structure modelling2 tries first (every candidate its first option), the same with
    none (all off), and random structures."""
    pop = [{g: space["default"][g] for g in space["genes"]}]
    if size > 1:
        pop.append({g: OFF for g in space["genes"]})
    while len(pop) < size:
        pop.append(random_genome(space, rng))
    return pop


def remap(pop: list[dict], space: dict, rng: random.Random, size: int, table: dict) -> tuple[list[dict], int]:
    """The population carried into a changed space (new candidates drafted, old ones gone): each member keeps its
    choices of the genes still there (an option gone: its first), takes the first option of each new gene (the fitter
    half) or a random one (the rest); and the worst quarter replaced by immigrants (random structures). Returns the new
    population and the immigrants made."""
    if not pop:
        return founders(space, size, rng), size
    filled = [({g: m.get(g, OFF) for g in space["genes"]}, m) for m in pop]
    sc = {id(f): score(f, space, table)[0] for f, _ in filled}
    order = [m for f, m in sorted(filled, key=lambda x: (-sc[id(x[0])], canon(x[0], space)))]
    new = any(g not in pop[0] for g in space["genes"]) or any(g not in space["options"] for g in pop[0])
    out = []
    for i, m in enumerate(order):
        x = {}
        for g in space["genes"]:
            if g in m and m[g] in space["options"][g]:
                x[g] = m[g]
            elif g in m:
                x[g] = space["default"][g]
            else:
                x[g] = space["default"][g] if i < len(order) // 2 else rng.choice(space["options"][g])
        out.append(x)
    while len(out) < size:
        out.append(random_genome(space, rng))
    out = out[:size]
    immigrants = 0
    if new:
        immigrants = max(1, math.ceil(size / 4))
        for j in range(immigrants):
            out[-1 - j] = random_genome(space, rng)
    return out, immigrants


def mutate(child: dict, space: dict, rate: float, rng: random.Random) -> dict:
    for g in mutable(space):
        if rng.random() < rate:
            child[g] = rng.choice([o for o in space["options"][g] if o != child.get(g)])
    return child


def breed(order: list[dict], space: dict, rate: float, rng: random.Random, size: int) -> list[dict]:
    """The next generation from the ranked one: the elite kept, children of two parents of the fitter half, each unit
    (group of candidates) from one parent, then mutated; a child the same as a member already made mutated again."""
    elite = [dict(m) for m in order[:ELITE]]
    parents = order[:max(2, len(order) // 2)]
    units: dict = {}
    for g in space["genes"]:
        units.setdefault(space["group"].get(g, g), []).append(g)
    out = list(elite)
    seen = {canon(m, space) for m in out}
    muts = mutable(space)
    while len(out) < size:
        a, b = rng.sample(parents, 2) if len(parents) >= 2 else (parents[0], parents[0])
        child = {}
        for u in sorted(units, key=str):
            src = a if rng.random() < 0.5 else b
            for g in units[u]:
                child[g] = src.get(g, OFF)
        child = mutate(child, space, rate, rng)
        for _ in range(3):
            if canon(child, space) not in seen or not muts:
                break
            g = rng.choice(muts)
            child[g] = rng.choice([o for o in space["options"][g] if o != child.get(g)])
        seen.add(canon(child, space))
        out.append(child)
    return out[:size]


# ---- the diversity loop


def diversity(pop: list[dict], space: dict) -> float | None:
    """The mean share of the (choosable) genes two members choose differently; None with fewer than two members or
    nothing to choose."""
    gs = mutable(space)
    if len(pop) < 2 or not gs:
        return None
    tot, n = 0.0, 0
    for i in range(len(pop)):
        for j in range(i + 1, len(pop)):
            tot += sum(pop[i].get(g) != pop[j].get(g) for g in gs) / len(gs)
            n += 1
    return tot / n


def tune(rate: float, d: float | None, setpoint: float, deadband: float, gain: float) -> float:
    """The controller's law: integral action on ln rate while diversity is outside setpoint +- deadband."""
    if d is None or abs(setpoint - d) <= deadband:
        return rate
    return min(RATE_MAX, max(RATE_MIN, math.exp(math.log(rate) + gain * (setpoint - d))))
