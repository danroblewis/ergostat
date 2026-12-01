"""``moving:`` on a block (docs/bible/proposals/ladder-moves.md §1): parsed with the block, checked once every block
is known (the candidate exists, on a lower rung; the phase fits the incumbent)."""

from __future__ import annotations

import re
from dataclasses import dataclass

RUNGS = ("person", "ai", "narrow-ai", "decision", "program", "rule", "retired")   # the ladder, top to bottom
PHASES = ("assist", "shadow", "approval", "check")
RETIRED = "retired"
KEYS = {"to", "phase", "sample", "within"}
WITHIN = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(%?)\s*$")


@dataclass(frozen=True)
class Moving:
    to: str                    # the candidate block, or ``retired``
    phase: str                 # assist | shadow | approval | check (only with to: retired)
    sample: float = 1.0        # the share decided (shadow) or checked (approval), chosen at random
    within: float = 0.0        # how far two amounts may differ and still agree
    share: bool = False        # within is a share of the larger amount (``10%``)

    def plain(self) -> dict:
        return {"to": self.to, "phase": self.phase, "sample": self.sample,
                **({"within": f"{self.within * 100:g}%" if self.share else self.within} if self.within else {})}


def rung_index(r: str | None) -> int | None:
    return RUNGS.index(r) if r in RUNGS else None


def parse(c, m, what: str) -> Moving | None:
    """The ``moving:`` map of a block (``c``: the compiler, for its errors), or None (absent, or wrong: said)."""
    raw = m.get("moving")
    if raw is None:
        return None
    w = m.at("moving")
    if not isinstance(raw, dict):
        c.err(f"{what}.moving: a map: {{to: CANDIDATE, phase: assist|shadow|approval, sample: 1}}", w, "bad-moving")
        return None
    bad = sorted(set(raw) - KEYS)
    if bad:
        c.err(f"{what}.moving: {', '.join(bad)} is not a key of a move (to, phase, sample, within)", w, "bad-moving")
        return None
    to = raw.get("to")
    if not isinstance(to, str) or not to:
        c.err(f"{what}.moving.to: the candidate, a block of a lower rung, or retired", w, "bad-moving")
        return None
    phase = raw.get("phase", "check" if to == RETIRED else None)
    if phase not in PHASES:
        c.err(f"{what}.moving.phase: one of assist, shadow, approval (check, with to: retired); it says {phase!r}", w,
              "bad-moving")
        return None
    sample = raw.get("sample", 1)
    if isinstance(sample, bool) or not isinstance(sample, int | float) or not 0 < float(sample) <= 1:
        c.err(f"{what}.moving.sample: a share above 0 and at most 1 (1: every one; 0.2: one in five, chosen at random)",
              w, "bad-moving")
        return None
    within, share = 0.0, False
    if raw.get("within") is not None:
        got = WITHIN.match(str(raw["within"]))
        if not got:
            c.err(f"{what}.moving.within: a number 0 or more, or a share (10%)", w, "bad-moving")
            return None
        within, share = float(got[1]) / (100.0 if got[2] else 1.0), bool(got[2])
    return Moving(to, phase, float(sample), within, share)


def candidates(spec) -> dict[str, str]:
    """Each candidate block, to the role it is a candidate for."""
    return {b.moving.to: n for n, b in spec.blocks.items() if b.moving and b.moving.to != RETIRED}


def paired(spec, a: str, b: str) -> bool:
    """Whether ``a`` and ``b`` are a role and its candidate (they share the role's outputs while it moves)."""
    ma = spec.blocks[a].moving if a in spec.blocks else None
    mb = spec.blocks[b].moving if b in spec.blocks else None
    return bool((ma and ma.to == b) or (mb and mb.to == a))


def check(c, spec) -> None:
    """Every move names a candidate that exists, is no role's incumbent itself, stands on a lower rung (or is
    ``retired``), and takes a phase its incumbent can have: assist only for a person, shadow never for one, check only
    toward retired; and a candidate commands nothing the role does not."""
    from ..claims.record import rung_of
    seen: dict[str, str] = {}
    for name, b in spec.blocks.items():
        mv = b.moving
        if mv is None:
            continue
        what, w = f"block {name}.moving", b.where
        mine = rung_of(spec, name)
        if rung_index(mine) is None:
            c.err(f"{what}: {name} is {mine or 'not on the ladder'}: only a block on the ladder moves down it", w,
                  "bad-moving")
            continue
        if mv.to == RETIRED:
            if mv.phase != "check":
                c.err(f"{what}.phase: a move to retired has the phase check (nothing runs; was anything worse?)", w,
                      "bad-moving")
            continue
        if mv.phase == "check":
            c.err(f"{what}.phase: check is the retired check: only with to: retired", w, "bad-moving")
            continue
        cand = spec.blocks.get(mv.to)
        if cand is None:
            c.err(f"{what}.to: {mv.to!r} is not a block" + c.suggest(mv.to, spec.blocks), w, "unknown-ref",
                  f"block.{mv.to}")
            continue
        if mv.to == name:
            c.err(f"{what}.to: a block is not its own candidate", w, "bad-moving")
            continue
        theirs = rung_of(spec, mv.to)
        if rung_index(theirs) is None or rung_index(theirs) <= rung_index(mine):
            c.err(f"{what}.to: {mv.to} is a {theirs}, not on a rung below {name}'s ({mine}): a move goes down the "
                  f"ladder", w, "bad-moving")
            continue
        if mv.to in seen:
            c.err(f"{what}.to: {mv.to} is already the candidate for {seen[mv.to]}: one role a candidate", w,
                  "bad-moving")
        seen[mv.to] = name
        if cand.moving is not None:
            c.err(f"{what}.to: {mv.to} is moving itself: it becomes the incumbent first, then moves", w, "bad-moving")
        if mv.phase == "assist" and mine != "person":
            c.err(f"{what}.phase: assist is for a person (its help shown); a {mine} is shadowed (phase: shadow)", w,
                  "bad-moving")
        if mv.phase == "shadow" and mine == "person":
            c.err(f"{what}.phase: a person is assisted (phase: assist), not shadowed", w, "bad-moving")
        if cand.takes is not None and b.takes is not None and cand.takes.kind != b.takes.kind:
            c.err(f"{what}.to: {mv.to} takes {cand.takes.kind}, {name} takes {b.takes.kind}: a candidate decides on "
                  f"the role's own inputs", w, "bad-moving")
        outs = {str(r) for r in b.targets()}
        extra = sorted(str(r) for r in cand.targets() if str(r) not in outs)
        if extra:
            c.err(f"{what}.to: {mv.to} would command {', '.join(extra)}, which {name} does not: a candidate acts only "
                  f"through the role's outputs", w, "bad-moving")
