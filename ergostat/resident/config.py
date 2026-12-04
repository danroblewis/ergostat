"""``resident:`` on an ``ai`` block, compiled (SPEC §9.3, *A resident*): what it is responsible for, when it hands off,
how often it may take a turn; and the daemon that runs it (``resident.NAME``, implied: the wrapper), so each run of
the block is handed to the one session.

```yaml
blocks:
  integrator:
    type: ai
    resident:
      items: {projection: change, states: [requested, ready, failed]}   # unhandled while in these
      handoff: 120000           # context tokens at which it writes its state and a fresh session takes over
      gap: 20s                  # the least time between turns (default 10s)
      turns-an-hour: 40         # the most turns in an hour (default 60): a breaker on a resident that spins
```"""

from __future__ import annotations

import hashlib
import json
import shlex
import sys
from dataclasses import dataclass

from . import daemon_of

KEYS = {"items", "handoff", "gap", "turns-an-hour", "description"}
ITEM_KEYS = {"projection", "states"}
HANDOFF = 150_000           # context tokens, by default
GAP = 10.0                  # seconds between turns, at least
TURNS_AN_HOUR = 60
NOT_WITH = ("run", "takes", "pool", "daemon")


@dataclass(frozen=True)
class Resident:
    projection: str | None = None        # the items it is responsible for ...
    states: tuple = ()                   # ... while they are in these (any, when empty)
    handoff: int = HANDOFF
    gap: float = GAP
    turns_an_hour: int = TURNS_AN_HOUR


def command(name: str, version: str) -> str:
    """Its wrapper's command: the version is its block's definition, so a change to the block restarts the wrapper
    (a daemon whose definition changed is drained and started again: SPEC §9.7), which resumes the session."""
    return f"{shlex.quote(sys.executable)} -m ergostat.resident.wrapper {shlex.quote(name)} --version {version}"


def section(c, spec) -> None:
    """Each ``ai`` block's ``resident:``: checked, kept on the block (``b.resident``), its daemon added."""
    from ..spec.ir import Daemon
    for b in spec.blocks.values():
        raw = b.params.get("resident")
        if raw is None or raw is False:
            continue
        what = f"block {b.name}.resident"
        if b.type != "ai":
            c.err(f"{what}: only an ai block is resident (one Claude Code session that fills the role)", b.where,
                  "bad-resident")
            continue
        if raw is True:
            raw = {}
        if not isinstance(raw, dict):
            c.err(f"{what}: true, or a map: items, handoff, gap, turns-an-hour", b.where, "bad-resident")
            continue
        if hasattr(raw, "at"):
            c.keys(raw, KEYS, what)
        bad = [k for k in NOT_WITH if b.params.get(k) is not None]
        if bad:
            c.err(f"{what}: not with {', '.join(bad)} (its session is its runner, and it works many items in a turn, "
                  f"never one leased item a run)", b.where, "bad-resident")
            continue
        items = raw.get("items") or {}
        if not isinstance(items, dict):
            c.err(f"{what}.items: a map: projection, states", b.where, "bad-resident")
            items = {}
        if hasattr(items, "at"):
            c.keys(items, ITEM_KEYS, f"{what}.items")
        proj = items.get("projection")
        states = items.get("states") or []
        if isinstance(states, str):
            states = [states]
        if proj is not None:
            k = spec.items.get(str(proj))
            if k is None:
                c.err(f"{what}.items.projection: {proj} is no projection of the model", b.where, "unknown-ref")
                proj = None
            elif k.states:
                unknown = [s for s in states if s not in k.states]
                if unknown:
                    c.err(f"{what}.items.states: {', '.join(map(str, unknown))} not among {proj}'s states "
                          f"({', '.join(k.states)})", b.where, "unknown-ref")
        elif states:
            c.err(f"{what}.items: states without a projection", b.where, "bad-resident")
        handoff = raw.get("handoff", HANDOFF)
        if isinstance(handoff, bool) or not isinstance(handoff, int) or handoff < 10_000:
            c.err(f"{what}.handoff: context tokens, a whole number of 10000 or more", b.where, "bad-number")
            handoff = HANDOFF
        most = raw.get("turns-an-hour", TURNS_AN_HOUR)
        if isinstance(most, bool) or not isinstance(most, int) or most < 1:
            c.err(f"{what}.turns-an-hour: a whole number, 1 or more", b.where, "bad-number")
            most = TURNS_AN_HOUR
        gap = c.duration(raw, "gap", what, GAP) if hasattr(raw, "at") else float(raw.get("gap") or GAP)
        b.resident = Resident(str(proj) if proj else None, tuple(str(s) for s in states), handoff, float(gap or 0), most)
        version = hashlib.sha1(json.dumps({k: v for k, v in b.params.items() if k != "daemon"}, sort_keys=True,
                                          default=str).encode()).hexdigest()[:10]
        name = daemon_of(b.name)
        spec.daemons[name] = Daemon(name, command(b.name, version), concurrency=1, where=b.where)
        b.params["daemon"] = name
