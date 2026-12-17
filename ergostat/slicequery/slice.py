"""The slice (design section 3): ``sigma = (H, W)``, the held members and one window, every held timed member in it.

The order: ``s1 <= s2`` iff ``H1 <= H2`` and ``W1`` inside ``W2``. The **context** ``ctx(H) = up(H) \\ H`` is the
containers above held members that are not held: derived, drawn as frames, never held, never read by a step, never a
seed of ``follow``, counted nowhere (review 1, 2)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

INF = math.inf


@dataclass(frozen=True)
class Slice:
    H: frozenset
    W: tuple = (-INF, INF)

    def __le__(self, o: Slice) -> bool:
        return self.H <= o.H and o.W[0] <= self.W[0] and self.W[1] <= o.W[1]


@dataclass
class Ctx:
    """What a query's steps share: the graph, ``S0`` (the start's members in the window: what ``follow`` may reach),
    and the notes said on the way (a word that is not a step, a name the model lacks, a path that cannot be read)."""
    g: object
    S0: frozenset
    notes: list = field(default_factory=list)


def in_window(g, i: int, W) -> bool:
    t = g.time[i]
    return t is None or W[0] <= t <= W[1]


def context(g, H) -> set[int]:
    """The containers above the held members that are not held themselves."""
    out: set[int] = set()
    par = g.parent
    for x in H:
        p = par[x]
        while p >= 0 and p not in out:
            if p not in H:
                out.add(p)
            p = par[p]
    return out
