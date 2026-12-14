"""A gated block's pacing (SPEC §9.3, *Pacing*): ``pacing: clock`` or ``auto`` on a ``program`` or ``ai`` block.

- **clock** (the default, for now): as always. A block a goal gates runs while the goal is missed, at most every
  ``every:``, once per fresh reading.
- **auto**: the same, and more: while a goal it is gated by is measured by a count from events (a materialization sensor,
  ``sensor: {materialization: K, ...}``, read again as the record is written), a move of that count since its last run began
  lets it run after ``spacing`` (a quarter of its ``every:``, never under ``SPACING``, never over its ``every:``) in
  place of its ``every:``. Its ``every:`` is its heartbeat: nothing changing, it runs exactly as under ``clock``.
- Never faster after a failure: while its runs end in an error in a row (runguard.py), it is paced by its ``every:``
  again, the run guard's back-off on top (5 s doubled each error, at most 15 min).
- Never on a polled level: a count read by a command, a query or a person paces nothing but its own sensor's clock.
- Never for an untrusted library's block: its floor (library/bounds.py) holds whatever the pacing says.

``effective`` says what holds for a block and why, for ``explain``, the Blocks view and the engine alike."""

from __future__ import annotations

PACINGS = ("auto", "clock")
DEFAULT = "clock"           # stage (a): auto is written per block until it is measured against clock (NOTES.md)
SPACING = 30.0              # seconds: an auto-paced block's least time between runs, whatever its every:


def spacing(every: float) -> float:
    """An auto-paced block's least time between runs on a moved count: a quarter of its every:, at least SPACING, at most
    its every: (so it is never slower than its clock)."""
    return min(every, max(SPACING, every / 4.0))


def counts(spec, b) -> list:
    """The parts its gates' goals hold that are counted from events (each a Ref), in its gates' order."""
    from .gates import gates_of
    from .triggers import counted
    out = []
    for g in gates_of(b):
        goal = spec.goals.get(g.get("name") or "")
        if goal is not None and counted(spec, goal.of) and goal.of not in out:
            out.append(goal.of)
    return out


def effective(spec, b) -> dict:
    """``{"pacing": auto|clock, "written": bool, "why": str, "every": s, "spacing": s, "counts": [Ref]}``: what paces it
    now, and why when auto is asked for (or is the default) and does not hold."""
    written = getattr(b, "pacing", None) is not None
    asked = b.pacing or DEFAULT
    out = {"pacing": "clock", "written": written, "asked": asked, "every": b.every, "why": ""}
    if not b.machine or b.type not in ("program", "ai", "emit"):
        out["why"] = "only a program, an ai or an emit block is paced by its count"
    elif asked == "clock":
        out["why"] = "written so" if written else "the default"
    elif b.on is not None:
        out["why"] = "it is started by its events or its level (on:), not by a gate"
    elif not b.goal:
        out["why"] = "no goal gates it"
    elif not b.every:
        out["why"] = "it has no every: to be its heartbeat (it runs on each fresh reading already)"
    elif b.untrusted:
        out["why"] = "an untrusted library's block keeps its floor"
    elif not (got := counts(spec, b)):
        out["why"] = "the goals that gate it are not counted from events (a polled level paces only its sensor)"
    else:
        out.update(pacing="auto", spacing=spacing(b.every), counts=got)
    return out


def words(spec, b) -> str:
    """The effective pacing in a sentence (explain, the Blocks view): always said, the default or written."""
    from .explain import span
    e = effective(spec, b)
    if e["pacing"] == "auto":
        what = " and ".join(f"{r.kind} {r.name}" for r in e["counts"])
        return (f"paced auto{'' if e['written'] else ' (the default)'}: as {what} moves (counted from events) at most "
                f"every {span(e['spacing'])}, and at least every {span(e['every'])} while its gate is open (its "
                f"heartbeat)")
    if not b.machine or b.on is not None:
        return ""
    why = e["why"] if e["asked"] == "auto" else ("written" if e["written"] else "the default")
    if spec.commanders_of(b.name):
        clock = (f"at most every {span(b.every)}" if b.every else "on each fresh reading") + " while commanded"
    else:
        clock = f"on cron {b.cron}" if b.cron else f"every {span(b.every)}" if b.every else \
            "on each fresh reading of what it reads" if b.takes is None else "as it takes its items"
    return f"paced by the clock ({why}): {clock}"


def check(c, spec) -> None:
    """``pacing: auto`` written where it can do nothing is noted (``pacing-no-effect``); nothing else is said of it."""
    from .load import Problem
    for b in spec.blocks.values():
        if b.pacing != "auto":
            continue
        e = effective(spec, b)
        if e["pacing"] != "auto":
            c.problems.append(Problem("finding", f"block {b.name}.pacing: auto does nothing here: {e['why']}", b.where,
                                      "pacing-no-effect", f"block.{b.name}"))
