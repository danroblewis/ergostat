"""Random queries from the grammar (docs/proposals/model-algebra.md 20.1), on a generated model's names. Seeded.

A query is a start, narrowing steps and a probe. Each narrowing step carries its family (the name the laws report
by) and whether it is ``FIXED`` (an intersection with a fixed set: L3, L7, L9 hold) or ``WALKING`` (L1 and L2 only),
as 20.2 lists them. ``legacy`` marks today's ``loops`` before a drawing, a widening the new language replaces with
``loops through`` (6.2): it is generated so the laws show today's failure, and kept in the new language for one
release as an alias."""

from __future__ import annotations

import random
from dataclasses import dataclass

from .gen_model import Drawn


@dataclass(frozen=True)
class Step:
    text: str
    family: str
    fixed: bool = True
    walking: bool = False
    legacy: bool = False


# the probes the laws compare on (8.2): a rendering of the slice, or a converting step then its rendering
PROBES = ("as table", "as control", "as dynamics", "items | as table", "runs | as table", "events | as log",
          "as series")
SET_PROBES = ("as table",)          # the probe the set laws (L5, L6, L7, L9) compare parts on


def starts(d: Drawn) -> list[str]:
    return ["all", "$system", *d.systems, d.internal]


def steps(d: Drawn, r: random.Random) -> list[Step]:
    """Every narrowing step family, one instance each with names drawn from the model."""
    st = r.choice(d.stocks)
    st2 = r.choice(d.stocks)
    fl = r.choice(d.flows)
    sy = r.choice(d.systems)
    out = [
        Step("goals", "noun"),
        Step(r.choice(["stocks", "flows", "blocks", "sensors", "valves", "stocks, flows"]), "noun"),
        Step(r.choice(["blocks ai", "blocks program", "blocks not ai"]), "quality"),
        Step(r.choice(["goals unmeasured", "goals met", "goals stuck, correcting"]), "quality"),
        Step("drop internal", "drop-quality"),
        Step(r.choice(["drop flows", "drop goals", "drop blocks"]), "drop-noun"),
        Step(f"keep stock.{st}", "keep"),
        Step(f"keep stock.{st}, flow.{fl}", "keep"),
        Step(f"where name ~ '{st[0]}*'", "where"),
        Step(f"where system = {sy}", "where"),
        Step(f"system {sy}", "system"),
        Step(f"around stock.{st} within 1", "around", fixed=False, walking=True),
        Step(f"connecting stock.{st}, stock.{st2}", "connecting", fixed=False, walking=True),
        Step("first 3", "first", fixed=False, walking=True),
        Step("sort name", "sort", fixed=False, walking=True),
        Step("loops", "loops (today's widening)", fixed=False, legacy=True),
        Step(f"in (all | system {sy})", "in (…)"),
        Step(f"drop (all | system {sy})", "drop (…)"),
        Step(f"loops through stock.{st}", "loops through"),
    ]
    if d.goals:
        out.append(Step(f"goal {r.choice(d.goals)}", "goal"))
        out.append(Step(f"goal in (all | goals {r.choice(['unmeasured', 'met', 'stuck'])})", "goal in (…)"))
    valves = [b for b in d.blocks if b not in d.feeds]
    if valves:
        out.append(Step(f"block {r.choice(valves)}", "block"))
    if d.materializations:
        out.append(Step(f"materialization {r.choice(sorted(d.materializations))}", "materialization"))
    return out


def lenses(d: Drawn, r: random.Random) -> list[str]:
    sy = r.choice(d.systems)
    return [f"fold {sy}", f"open {sy}", "drop edges information", f"fold {d.internal}"]


def query(start: str, chain: list[Step], probe: str) -> str:
    return " | ".join([start, *(s.text for s in chain), probe])


def slice_text(start: str, chain: list[Step]) -> str:
    return " | ".join([start, *(s.text for s in chain)])
