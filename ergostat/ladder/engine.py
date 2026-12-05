"""The ladder in the running engine (docs/bible/proposals/ladder-moves.md §2–5).

- A role's **candidate** never runs on its own: the engine starts it only for its move (``candidate``).
- **Shadow**: after each run of the role, the candidate decides on the same input (``shadow``), sampled at random,
  and only while the day's budget has more than ``RESERVE`` of it left (a shadow yields to the agents that act; the
  owner, 2026-11-30): its lines are read as a decision, never taken.
- **Approval** and the **retired check** (``instead``): the role's run is the candidate's, its action checked (a
  sample) by the incumbent, held for a person in the Inbox; or, in the check, nothing runs.

Deciding without acting (``decide``): a built-in is stepped once on the engine's readings; an event rule (``type:
emit``) says its event in this process, read as a decision; a program or an AI block
is run as a process on the role's input, with no socket (it can ask for no action), its output lines read as a
decision and nothing of them recorded but that; its run is recorded (``agent.started``, ``agent.ran`` with ``ladder``)
so its cost counts in the day's budget like any other."""

from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid

RESERVE = 0.2                 # the share of the day's AI budget a shadow leaves for the agents that act
SOURCE = "ergostat"


class Skip(Exception):
    """The candidate cannot decide now: why (the budget's reserve, the AI hold)."""


def candidate(spec, name: str) -> bool:
    """Whether ``name`` is a role's candidate (its runs are its move's alone)."""
    kept = spec.lookups().kept
    got = kept.get("ladder.candidates")
    if got is None:
        from .spec import candidates
        got = kept["ladder.candidates"] = set(candidates(spec))
    return name in got


def _ai(spec, b) -> bool:
    from ..claims.record import rung_of
    return b.type == "ai" or rung_of(spec, b.name) in ("ai", "narrow-ai")


def room(eng, spec, b) -> str | None:
    """Why a shadow of ``b`` may not spend now (None: it may): the provider's hold, or the day's budget with no more
    than ``RESERVE`` of it left once this run's reserve is taken."""
    if not _ai(spec, b):
        return None
    from .. import aihold
    if aihold.rung_held(spec, b) and (h := aihold.held(eng.p.dir)):
        return aihold.words(h)
    if spec.budget is None:
        return None
    from ..costs import budget
    try:
        left = budget.left(eng.p, spec)
    except Exception as e:                                    # unread: never spent on a guess
        return f"the budget could not be read: {e}"
    need = budget.reserve_of(spec, b, eng.p)
    keep = RESERVE * float(spec.budget.daily)
    if left - need < keep:
        return f"{left:.2f} left of {spec.budget.daily:g} today; a shadow keeps {keep:.2f} for the agents that act"
    return None


def decide(eng, spec, b, ctx: dict, role: str) -> tuple[dict, float | None, str | None]:
    """``b`` decides on ``ctx`` without acting: (its decision, its cost, its run's id)."""
    from . import core
    if b.builtin:
        from ..spec.blocks import make_builtin
        v = make_builtin(b, spec).step(eng.get, time.time())
        return core.decision({str(t): v for t in b.targets()} if v is not None else {}), 0.0, None
    if b.event_rule and b.emitter is not None:            # an event rule: worked out here, nothing run (SPEC §9.3)
        import json

        from ..spec import emitblock
        from . import effects
        try:
            lines = [json.loads(x) for x in emitblock.line(b.emitter, ctx, time.time())]
        except ValueError as e:
            raise Skip(f"the candidate's run: {e}") from None
        return effects.of_lines(b, lines, ctx.get("item") if isinstance(ctx.get("item"), str) else None), 0.0, None
    from ..costs import ai as costs_ai
    from ..costs import budget
    run = uuid.uuid4().hex
    cmd, stdin = eng.program(b, {**ctx, "block": b.name, "ladder": {"role": role, "deciding": True}}, spec)
    data = {"trigger": "ladder", "ladder": {"role": role}, "model": eng.version}

    def write(more=None):
        return eng.p.events.add("agent.started", item=b.name, source=SOURCE, id=run, data={**data, **(more or {})})
    if spec.budget is not None:
        begun, no = budget.permit(eng.p, spec, b, write, run)
        if begun is None:
            raise Skip(f"budget: {no}")
    else:
        begun = write()
    env = {k: v for k, v in os.environ.items() if not k.startswith("ERGOSTAT_") or k in ("ERGOSTAT_HOME", "ERGOSTAT_AI",
                                                                                           "ERGOSTAT_FAKE_AI")}
    import tempfile

    from . import effects
    fd, would = tempfile.mkstemp(prefix="ergostat-would-", suffix=".jsonl")   # its asked actions, recorded, never taken
    os.close(fd)
    env.update({"ERGOSTAT_BLOCK": b.name, "ERGOSTAT_RUN": run, "ERGOSTAT_LADDER": role, effects.WOULD: would,
                "ERGOSTAT_PYTHON": sys.executable})
    usage = costs_ai.Usage(b.params.get("model") or (spec.agents[b.agent].model if b.agent in spec.agents else None))
    started, code, note, lines = time.time(), None, "", []
    try:
        got = subprocess.run(cmd, shell=True, input=stdin, capture_output=True, text=True, timeout=b.timeout,
                             cwd=spec.root, env=env, start_new_session=True)
        code = got.returncode
        lines = costs_ai.expand(usage, got.stdout.splitlines())
        note = "" if code == 0 else f"exited {code}"
    except subprocess.TimeoutExpired:
        note = f"stopped after its timeout of {b.timeout:g}s"
    except OSError as e:
        note = f"could not start: {e}"
    ai = usage.record()
    eng.p.events.add("agent.failed" if note else "agent.ran", item=b.name, source=SOURCE, causedby=begun["id"],
                     data={"exit": code, "seconds": round(time.time() - started, 3), "why": "ladder",
                           "ladder": {"role": role}, **({"note": note} if note else {}), **({"ai": ai} if ai else {})})
    budget.OPEN.discard(run)
    try:
        asked = effects.would(would)
    finally:
        try:
            os.unlink(would)
        except OSError:
            pass
    if note:
        raise Skip(f"the candidate's run: {note}")
    item = ctx.get("item") if isinstance(ctx.get("item"), str) else None
    return effects.of_lines(b, lines, item, asked), (ai or {}).get("cost_usd") if ai else 0.0, run


def about_of(ctx: dict, run: str, made: dict | None = None) -> str:
    """What a run was about: the item it was given, else its event's, else the one item what it made touched (a run
    started by an event about no item that routes a ticket: ``ticket/812``), else the run itself."""
    ev = ctx.get("event")
    got = ctx.get("item") or (ev.get("item") if isinstance(ev, dict) else None)
    if not got and made:
        its = {e.get("item") for e in made.get("events") or [] if isinstance(e, dict) and isinstance(e.get("item"), str)}
        got = its.pop() if len(its) == 1 else None
    return str(got or f"run/{run[:12]}")


def shadow(eng, b, spec, begun: dict, said, ctx: dict, data: dict | None = None) -> None:
    """After the role's own run: its candidate decides on the same input, compared, never acting."""
    from . import core
    mv = b.moving
    cand = spec.blocks.get(mv.to)
    if cand is None:
        return
    from . import effects
    mine = effects.of_said(eng.p, said, begun)               # what its run made: its decision, events, drafts, actions
    about = about_of(ctx, begun["id"], mine)
    why = room(eng, spec, cand)
    ai = (data or {}).get("ai")

    def go():
        return decide(eng, spec, cand, ctx, b.name)       # (its decision, its cost, its own run: linked from the compared)

    def compare(theirs: dict, ours: dict):                    # by what each made, on the items as they were before
        return effects.in_store(eng.p, spec, ours, theirs, begun.get("seq"), float(begun["time"]), mv.within, mv.share)
    try:
        core.shadow(eng.p, b.name, mv, about, mine, b.name, go, budget_why=why, run=begun["id"],
                    incumbent_cost=(ai or {}).get("cost_usd"), compare=compare)
    except Exception as e:                                    # a shadow never stops the role's own work
        eng.say(f"{b.name}: its shadow: {type(e).__name__}: {e}")


def kept(eng, b, spec, begun: dict, said, ctx: dict) -> None:
    """A role's run that ended well, its input and what it made kept for drafting its replacement (``inputs.py``),
    while modelling drafts them and the role is one a candidate may be drafted for."""
    from . import inputs
    try:
        if inputs.wanted(spec, b):
            from . import effects
            inputs.keep(eng.p, b.name, begun["id"], ctx, effects.of_said(eng.p, said, begun))
    except Exception as e:                                    # keeping never stops the role's own work
        eng.say(f"{b.name}: its input kept: {type(e).__name__}: {e}")


def instead(eng, b, why: str, spec, version, item: str | None = None) -> list[str]:
    """The role's run in approval (the candidate's, checked) or in the retired check (nothing). Returns the flows
    moved."""
    from ..claims.record import rung_of
    from ..spec.engine import Said
    from . import core
    from . import moves as mv_
    mv = b.moving
    ctx = {**eng.context(b, why), **({"item": item} if item else {})}
    run = uuid.uuid4().hex
    about = about_of(ctx, run)
    if mv.phase == "check":
        core.retired_check(eng.p, b.name, about)
        return []
    cand = spec.blocks.get(mv.to)
    if cand is None:
        return []
    said = Said(eng, b, run, spec, version)

    def act(dec: dict) -> None:
        if dec.get("verdict"):
            said.take({"decision": dec["verdict"]})
        for k, v in (dec.get("outs") or {}).items():
            said.take({"out": k, "value": v} if not k.startswith("flow.") else {"out": k, "moved": v})
        said.flush()

    def go():
        dec, cost, _ = decide(eng, spec, cand, ctx, b.name)
        return dec, cost

    def mine():
        dec, cost, _ = decide(eng, spec, b, ctx, b.name)
        return dec, cost
    try:
        asked = mv_.assess(eng.p, spec, b.name)
        core.approval(eng.p, b.name, mv, about, go, act, person=rung_of(spec, b.name) == "person",
                      incumbent_by=b.name, decide_incumbent=mine, run=run,
                      all_checked=bool(asked and asked["kind"] == "return"))
    except Skip as e:
        core.skipped(eng.p, b.name, about, mv.phase, str(e))
        eng.say(f"{b.name}: {mv.to} did not decide: {e}")
    return [f.split(".", 1)[1] for f, v in said.outs.items() if f.startswith("flow.") and v]
