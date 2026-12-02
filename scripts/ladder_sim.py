#!/usr/bin/env python3
"""A role walking down the ladder (docs/bible/proposals/ladder-moves.md), simulated: ``python scripts/ladder_sim.py
[--ticks N] [--seed S] [DIR]`` prints the role's path. The unit test (tests/test_ladder_sim.py) runs a short walk.

A synthetic system (generic names): items arrive in ``inbox``; the role ``triage`` reads each item's score and says
``urgent`` or ``routine``, moving it along ``flow.handled``. A hidden **true policy** (urgent above a threshold) is
what a person does. Candidates of known accuracy and cost stand on each rung: an AI (scripted, right 98% of the time,
$0.01 a decision), a narrow AI (96%, $0.002), a program (exact but on the rare scores above 0.97), a rule (the
threshold it was written with). No AI is spent: each candidate is a function. A fake clock: each tick is ten minutes,
every event written at its tick's time; nothing sleeps.

The walk: the owner puts each next candidate in ``moving:`` (the owner writes it); ergostat proposes each phase in
the Inbox with its evidence, and the simulated owner accepts. Midway the true policy drifts (the threshold falls) while
the narrow AI acts under approval: agreement drops and the role returns to shadow, until the owner retrains the narrow
AI. At the end the work disappears, the rule's role passes the retired check, and is retired."""

from __future__ import annotations

import json
import os
import random
import sys
import textwrap
import time
from pathlib import Path

TICK = 600.0
MODEL = """\
name: ladder-sim
stocks:
  inbox:
    sensor: {manual: true}
flows:
  arriving:
    to: inbox
  handled:
    from: inbox
goals:
  inbox-short:
    stock: inbox
    hold: "<= 10"
agents:
  helper-ai: {kind: ai, model: fake}
  helper-narrow: {kind: narrow-ai, model: fake}
  helper-program: {kind: program}
  helper-rule: {kind: rule}
blocks:
  triage:
    type: person
    ask: say urgent or routine
    out: flow.handled
    every: 10m
    moving: {to: triage-ai, phase: assist}
  triage-ai:
    type: ai
    agent: helper-ai
    prompt: say urgent or routine
    out: flow.handled
"""
CANDIDATES = {
    "triage-narrow": "type: ai\nagent: helper-narrow\nprompt: urgent above the threshold\nout: flow.handled\n",
    "triage-program": "type: program\nagent: helper-program\nrun: python3 triage.py\nout: flow.handled\n",
    "triage-rule": "type: program\nagent: helper-rule\nrun: python3 rule.py\nout: flow.handled\n",
}


class World:
    """The hidden policy, the candidates' behaviour, and the clock."""

    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.threshold = 0.7           # the true policy: urgent above it
        self.narrow_threshold = 0.7    # what the narrow AI learned
        self.rule_threshold = 0.7      # what the rule was written with
        self.t = time.time() - 120 * 86400.0
        self.arrivals = True

    def truth(self, x: float) -> str:
        return "urgent" if x > self.threshold else "routine"

    def flip(self, v: str) -> str:
        return "routine" if v == "urgent" else "urgent"

    def decide(self, who: str, x: float) -> tuple[str, float]:
        """(verdict, cost) of each agent on a score."""
        if who == "person":
            return self.truth(x), 0.0
        if who == "ai":
            v = self.truth(x)
            return (v if self.rng.random() < 0.98 else self.flip(v)), 0.01
        if who == "narrow-ai":
            v = "urgent" if x > self.narrow_threshold else "routine"
            return (v if self.rng.random() < 0.96 else self.flip(v)), 0.002
        if who == "program":
            return ("routine" if x > 0.97 else "urgent" if x > self.narrow_threshold else "routine"), 0.0
        if who == "rule":
            return ("urgent" if x > self.rule_threshold else "routine"), 0.0
        raise KeyError(who)


def decision_of(verdict: str):
    from ergostat.ladder import core
    return core.decision({"flow.handled": 1}, verdict)


def write_candidate(p, name: str, to: str, phase: str, sample: float = 1.0) -> None:
    """The owner writes the next candidate and its move into the model (by hand, as they would)."""
    from ergostat import model as mdl
    path = p.model.path.parent / "ergostat.yaml"
    text = path.read_text()
    if f"\n  {name}:\n" not in text and name in CANDIDATES:
        text = text.rstrip("\n") + "\n" + textwrap.indent(f"{name}:\n" + textwrap.indent(CANDIDATES[name], "  "), "  ")
    lines = text.splitlines()
    i = lines.index("  triage:")
    j = i + 1
    while j < len(lines) and lines[j].startswith("    "):
        j += 1
    body = [x for x in lines[i + 1:j] if not x.strip().startswith("moving:")]
    body.append(f"    moving: {{to: {to}, phase: {phase}, sample: {sample:g}}}")
    path.write_text("\n".join(lines[:i + 1] + body + lines[j:]) + "\n")
    p.model = mdl.load(path.parent)


def walk(directory: Path, ticks: int = 3000, seed: int = 7, say=print, drift_at: str = "narrow-ai") -> dict:
    """Runs the walk; returns ``{"path": [...], "events": counts, "inbox": [...], "returned": bool, ...}``."""
    from ergostat import model as mdl
    from ergostat.claims.record import rung_of
    from ergostat.inbox import entries as inbox
    from ergostat.ladder import core, moves
    from ergostat.ladder import inbox as ladder_inbox
    from ergostat.ladder import readings as rd
    from ergostat.store import Project

    directory.mkdir(parents=True, exist_ok=True)
    (directory / "ergostat.yaml").write_text(MODEL)
    p = Project(mdl.load(directory))
    w = World(seed)
    core.seed(seed)
    rng = random.Random(seed + 1)
    path: list[str] = []
    out = {"path": path, "returned": False, "held_answered": 0, "sampled_out": 0, "inbox_seen": set(),
           "retired": False, "drifted": False}
    rung = {"triage": "person"}             # the rung of the agent filling the role now (what decides as incumbent)
    queue = 0
    goal_state = None
    drifted = retrained = False
    last_phase = None

    def where_now() -> str:
        b = p.model.spec.blocks.get("triage")
        if b is None:
            return "retired"
        mv = b.moving
        r = rung_of(p.model.spec, "triage")
        if mv is None:
            return f"{r} alone"
        if mv.to == "retired":
            return f"{r} + retired check"
        cr = rung_of(p.model.spec, mv.to)
        extra = f" (1 in {round(1 / mv.sample):g})" if mv.phase == "approval" and mv.sample < 1 else ""
        return f"{r} + {cr} {mv.phase}{extra}"

    def note(t):
        s = where_now()
        if not path or path[-1] != s:
            path.append(s)
            say(f"  {s}")

    def act(dec):
        ladder_inbox.act_outside(p, p.model.spec, "triage", dec)

    def owner_answers(now):
        """The simulated owner reads the Inbox and answers each ladder entry."""
        for e in inbox._ladder(p, p.model.spec, now):
            out["inbox_seen"].add(e["id"].split("~")[0])
            if "~" in e["id"]:
                continue                     # an action held: its incumbent answers it, below
            asked = e["asked"]
            moves.accept(p, "triage", asked, by="owner", now=now)
            if asked["kind"] == "return":
                out["returned"] = True
                say(f"    returned: {asked['evidence']}")
            else:
                say(f"    moved: {asked['evidence']}")
            return True
        return False

    tick = 0
    note(w.t)
    while tick < ticks and p.model.spec.blocks.get("triage") is not None:
        tick += 1
        w.t += TICK
        now = w.t
        spec = p.model.spec
        b = spec.blocks["triage"]
        mv = b.moving
        # the drift: the true policy changes while the narrow AI acts under approval
        if not drifted and mv and mv.phase == "approval" and rung_of(spec, mv.to) == drift_at and mv.sample <= 0.5:
            w.threshold, drifted = 0.4, True
            out["drifted"] = True
            say("    (the true policy drifts: urgent above 0.4 now)")
        if drifted and not retrained and out["returned"]:
            w.narrow_threshold = w.rule_threshold = 0.4      # the owner retrains the narrow AI, rewrites the rule
            retrained = True
            say("    (the owner retrains the narrow AI on the new policy)")
        arriving = w.arrivals
        x = rng.random()
        about = f"case/{tick}"
        inc = rung_of(spec, "triage")
        if arriving:
            queue += 1
            p.events.add("valve.opened", item="arriving", source="world", at=now,
                         data={"amount": 1.0, "flow": "arriving"})
        cand = rung_of(spec, mv.to) if mv and mv.to != "retired" else None

        def decider(who, xx=x):
            def decide():
                v, cost = w.decide(who, xx)
                return decision_of(v), (None if who == "person" else cost)   # (a person's time: not priced here)
            return decide
        decide_c = decider(cand) if cand else None
        decide_i = decider(inc)
        if mv is None:
            if arriving:
                act(decision_of(w.decide(inc, x)[0]))
                queue -= 1
        elif mv.phase == "check":
            core.retired_check(p, "triage", about, at=now)
        elif mv.phase in ("assist", "shadow"):
            if arriving:
                dec, cost = decide_i()
                act(dec)
                queue -= 1
                got = core.shadow(p, "triage", mv, about, dec, "triage", decide_c, incumbent_cost=cost, at=now)
                out["sampled_out"] += got.get("skipped") == "sample"
        elif mv.phase == "approval" and arriving:
            asked = moves.assess(p, spec, "triage", now)
            got = core.approval(p, "triage", mv, about, decide_c, act, person=inc == "person",
                                incumbent_by="triage", decide_incumbent=decide_i,
                                all_checked=bool(asked and asked["kind"] == "return"), at=now)
            if got.get("acted"):
                queue -= 1
            if got.get("held"):              # its incumbent answers in the Inbox
                es = [e for e in inbox._ladder(p, spec, now) if "~" in e["id"]]
                for e in es:
                    held = rd.fold(p, "triage")["held"][e["id"].split("~", 1)[1]]
                    truth = w.truth(float(x))
                    if inc == "person":
                        right = held["decision"]["verdict"] == truth
                        if right:
                            ladder_inbox.answer(p, spec, e, "approve", by="triage")
                        else:
                            ladder_inbox.answer(p, spec, e, "done", n=1, note=truth, by="triage")
                    else:
                        ladder_inbox.answer(p, spec, e, "deny", by="owner")    # the owner trusts the incumbent
                    out["held_answered"] += 1
                    queue -= 1
        # the goal's crossings (the edge detector's events)
        state = "loop.holding" if queue <= 10 else "loop.off"
        if state != goal_state:
            p.events.add(state, item="inbox-short", source="ergostat", at=now, data={"value": queue})
            goal_state = state
        if tick % 6 == 0:
            if owner_answers(now):
                spec = p.model.spec
                b = spec.blocks.get("triage")
                if b is not None and b.moving is None:       # it stands alone: the candidate is the incumbent now
                    rung["triage"] = rung_of(spec, "triage")
                    nxt = {"ai": ("triage-narrow", "shadow", 0.5), "narrow-ai": ("triage-program", "shadow", 1.0),
                           "program": ("triage-rule", "shadow", 0.25)}.get(rung["triage"])   # (shadows sampled)
                    note(now)
                    if nxt:
                        write_candidate(p, nxt[0], nxt[0], nxt[1], nxt[2])
                    else:                                    # the rule alone: the work disappears
                        w.arrivals = False
                        say("    (the work disappears: nothing arrives any more)")
                        write_candidate(p, "", "retired", "check")
                elif b is None:
                    out["retired"] = True
                    note(now)
                    break
        note(now)
        if last_phase != where_now():
            last_phase = where_now()
    out["ticks"] = tick
    out["inbox_seen"] = sorted(out["inbox_seen"])
    counts: dict[str, int] = {}
    others = []
    for e in p.events.query(n=None):
        counts[e["type"]] = counts.get(e["type"], 0) + 1
        if e["type"] == "valve.opened" and e["source"] not in ("triage", "world"):
            others.append(e)
        if e["type"] == "valve.opened" and e["source"] == "triage" and e["data"].get("flow") != "handled":
            others.append(e)
    out["events"] = counts
    out["outside"] = others
    out["final"] = rd.readings(p, p.model.spec, "triage", w.t) if "triage" in p.model.spec.blocks else None
    return out


def main(argv: list[str]) -> int:
    import argparse
    import tempfile
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dir", nargs="?")
    ap.add_argument("--ticks", type=int, default=6000)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    if a.dir:
        d = Path(a.dir)
    else:                                   # a throwaway: its record in a home beside it, never the owner's ~/.ergostat
        base = Path(tempfile.mkdtemp(prefix="ladder-sim-"))
        d = base / "model"
        d.mkdir()
        os.environ["ERGOSTAT_HOME"] = str(base / "home")
    print(f"the role triage, walking down the ladder ({d}):")
    got = walk(d, a.ticks, a.seed)
    print(json.dumps({k: v for k, v in got.items() if k in ("path", "returned", "retired", "ticks", "held_answered",
                                                             "sampled_out", "events")}, indent=1, default=str))
    return 0 if got["retired"] and got["returned"] and not got["outside"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
