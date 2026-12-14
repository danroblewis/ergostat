"""``resident:`` on an ``ai`` block, compiled (SPEC §9.3, *A resident*): what it is responsible for, when it hands off,
how often it may take a turn; and the daemon that runs it (``resident.NAME``, implied: the wrapper), so each run of
the block is handed to the one session.

```yaml
blocks:
  integrator:
    type: ai
    resident:
      items: {materialization: change, states: [requested, ready, failed]}   # unhandled while in these
      handoff: 120000           # context tokens at which it writes its state and a fresh session takes over
      gap: 20s                  # the least time between turns (default 10s)
      turns-an-hour: 40         # the most turns in an hour (default 60): a breaker on a resident that spins
```

``sessions:`` shares its items out between sessions (docs/proposals/re-entrant-residents.md, SPEC §9.3): ``by: one``
(none: the one session, as built), ``item`` (a session each) or a field its materialization declares (a session per value:
affinity), at most ``most`` sessions holding items, ``items-each`` items in each, an idle process kept ``warm``, a
session holding nothing ``idle`` long ended, and taken up again for its items within ``keep``; ``at-once`` sessions
take their turns together, each in its own process (none: 1, one after another; at most ``most``). ``with:`` under
``items:`` names relations of the materialization whose items each held item is given with (its members).

``resident:`` on an **agent** (owner, 2026-12-05: resident agents as daemons, filling several blocks): one session
fills every ``ai`` block naming that agent. Each block still says what it is responsible for (its ``resident:
{items: ...}``, implied ``{}`` when left out) and keeps its own triggers, valves, runs and goals; the agent says the
session's bounds (``handoff``, ``gap``, ``turns-an-hour``). Its daemon is ``resident.AGENT``, which takes each of its
blocks' runs, and its object ``ergostat.resident/AGENT`` (``home``)::

    agents:
      fixer-ai:
        kind: ai
        model: haiku
        resident: {handoff: 60000, gap: 5s}"""

from __future__ import annotations

import hashlib
import json
import shlex
import sys
from dataclasses import dataclass

from . import daemon_of

KEYS = {"items", "handoff", "gap", "turns-an-hour", "description", "sessions"}
AGENT_KEYS = {"handoff", "gap", "turns-an-hour", "description"}
BOUNDS = ("handoff", "gap", "turns-an-hour")      # a shared session's: said on its agent, never on one of its blocks
ITEM_KEYS = {"materialization", "states", "with"}
SESSION_KEYS = {"by", "most", "items-each", "warm", "idle", "keep", "at-once"}
WARM = 240.0                # seconds an idle process is kept open (the prompt cache lives about 5 minutes)
IDLE = 1800.0               # seconds a session holding nothing lives on
KEEP = 7 * 86400.0          # seconds an ended session may be taken up again for its items
ONE_EACH = 40               # by: one: what one session holds (the batch's own limit)
DEFAULTS = {"one": (1, ONE_EACH), "item": (4, 1)}   # by → (most, items-each); a field: (4, 5)
HANDOFF = 150_000           # context tokens, by default
GAP = 10.0                  # seconds between turns, at least
TURNS_AN_HOUR = 60
NOT_WITH = ("run", "takes", "pool", "daemon")


@dataclass(frozen=True)
class Resident:
    materialization: str | None = None        # the items it is responsible for ...
    states: tuple = ()                   # ... while they are in these (any, when empty)
    handoff: int = HANDOFF
    gap: float = GAP
    turns_an_hour: int = TURNS_AN_HOUR
    by: str = "one"                      # one | item | a field of the materialization
    most: int = 1                        # sessions holding items at once
    items_each: int = ONE_EACH           # items one session holds at once
    warm: float = WARM
    idle: float | None = None            # by: one never ends for being idle
    keep: float = KEEP
    with_: tuple = ()                    # relations whose items come with each held item
    at_once: int = 1                     # sessions taking their turns together (each its own process), at most most
    shared: str | None = None            # the agent whose one session fills this block and its others (resident: on
                                         # the agent); None: a session of its own

    @property
    def many(self) -> bool:
        """Shared out between sessions (``sessions:`` with ``by`` other than ``one``)."""
        return self.by != "one"

    def caption(self) -> str:
        """Its sessions in words (the Blocks view's caption, the agent page's head): a session per topic, at most 3."""
        if not self.many:
            return ""
        what = "item" if self.by == "item" else self.by
        return f"a session per {what}, at most {self.most}"

def agent_section(c, m, kind, what: str) -> dict:
    """An agent's ``resident:`` (true, or a map: handoff, gap, turns-an-hour), checked: its session's bounds."""
    raw = m.get("resident")
    w = f"{what}.resident"
    if kind not in (None, "ai"):
        c.err(f"{w}: only an ai agent is resident (one Claude Code session that fills its blocks)", m.at("resident"),
              "bad-resident")
    if raw is True:
        raw = {}
    if not isinstance(raw, dict):
        c.err(f"{w}: true, or a map: handoff, gap, turns-an-hour", m.at("resident"), "bad-resident")
        raw = {}
    if hasattr(raw, "at"):
        c.keys(raw, AGENT_KEYS, w)
    handoff = raw.get("handoff", HANDOFF)
    if isinstance(handoff, bool) or not isinstance(handoff, int) or handoff < 10_000:
        c.err(f"{w}.handoff: context tokens, a whole number of 10000 or more", m.at("resident"), "bad-number")
        handoff = HANDOFF
    most = raw.get("turns-an-hour", TURNS_AN_HOUR)
    if isinstance(most, bool) or not isinstance(most, int) or most < 1:
        c.err(f"{w}.turns-an-hour: a whole number, 1 or more", m.at("resident"), "bad-number")
        most = TURNS_AN_HOUR
    gap = c.duration(raw, "gap", w, GAP) if hasattr(raw, "at") else float(raw.get("gap") or GAP)
    return {"handoff": handoff, "gap": float(gap or 0), "turns_an_hour": most}


def shared_agent(spec, b):
    """The resident agent filling ``b`` (one whose ``resident:`` is set), else None."""
    a = spec.agents.get(b.agent) if getattr(b, "agent", None) else None
    return a if a is not None and getattr(a, "resident", None) is not None else None


def command(name: str, version: str) -> str:
    """Its wrapper's command: the version is its block's definition, so a change to the block restarts the wrapper
    (a daemon whose definition changed is drained and started again: SPEC §9.7), which resumes the session."""
    return f"{shlex.quote(sys.executable)} -m ergostat.resident.wrapper {shlex.quote(name)} --version {version}"


def section(c, spec) -> None:
    """Each ``ai`` block's ``resident:``: checked, kept on the block (``b.resident``), its daemon added."""
    from ..spec.ir import Daemon
    groups: dict[str, list] = {}                 # a resident agent → the blocks its one session fills
    for b in spec.blocks.values():
        raw = b.params.get("resident")
        agent = shared_agent(spec, b) if b.type == "ai" else None
        if agent is not None and raw is None:
            raw = {}                             # (a block its resident agent fills: resident, holding no items)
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
            c.err(f"{what}.items: a map: materialization, states", b.where, "bad-resident")
            items = {}
        if hasattr(items, "at"):
            c.keys(items, ITEM_KEYS, f"{what}.items")
        proj = items.get("materialization")
        states = items.get("states") or []
        if isinstance(states, str):
            states = [states]
        if proj is not None:
            k = spec.items.get(str(proj))
            if k is None:
                c.err(f"{what}.items.materialization: {proj} is no materialization of the model", b.where, "unknown-ref")
                proj = None
            elif k.states:
                unknown = [s for s in states if s not in k.states]
                if unknown:
                    c.err(f"{what}.items.states: {', '.join(map(str, unknown))} not among {proj}'s states "
                          f"({', '.join(k.states)})", b.where, "unknown-ref")
        elif states:
            c.err(f"{what}.items: states without a materialization", b.where, "bad-resident")
        handoff = raw.get("handoff", HANDOFF)
        if isinstance(handoff, bool) or not isinstance(handoff, int) or handoff < 10_000:
            c.err(f"{what}.handoff: context tokens, a whole number of 10000 or more", b.where, "bad-number")
            handoff = HANDOFF
        most = raw.get("turns-an-hour", TURNS_AN_HOUR)
        if isinstance(most, bool) or not isinstance(most, int) or most < 1:
            c.err(f"{what}.turns-an-hour: a whole number, 1 or more", b.where, "bad-number")
            most = TURNS_AN_HOUR
        gap = c.duration(raw, "gap", what, GAP) if hasattr(raw, "at") else float(raw.get("gap") or GAP)
        with_ = _with(c, b, spec, items, proj, what)
        if agent is not None:
            said = [k for k in (*BOUNDS, "sessions") if raw.get(k) is not None]
            if said:
                c.err(f"{what}: {', '.join(said)} not here: one session of {agent.name} fills this block and its "
                      f"others, so its bounds are said once, on agents.{agent.name}.resident (and a shared session "
                      f"is one: no sessions:)", b.where, "bad-resident")
            if agent.name in spec.blocks:
                c.err(f"agent {agent.name}.resident: a block is named {agent.name} too; the session's object and daemon "
                      f"are named for the agent, so rename one", b.where, "bad-resident")
            ar = agent.resident
            b.resident = Resident(str(proj) if proj else None, tuple(str(s) for s in states), ar["handoff"], ar["gap"],
                                  ar["turns_an_hour"], with_=with_, shared=agent.name)
            groups.setdefault(agent.name, []).append(b)
            continue
        shared = _sessions(c, b, spec, raw, proj, what)
        b.resident = Resident(str(proj) if proj else None, tuple(str(s) for s in states), handoff, float(gap or 0), most,
                              **shared, with_=with_)
        version = hashlib.sha1(json.dumps({k: v for k, v in b.params.items() if k != "daemon"}, sort_keys=True,
                                          default=str).encode()).hexdigest()[:10]
        name = daemon_of(b.name)
        spec.daemons[name] = Daemon(name, command(b.name, version), concurrency=1, where=b.where)
        b.params["daemon"] = name
    for agent, bs in groups.items():             # one daemon for the agent's session, taking each block's runs
        version = hashlib.sha1(json.dumps([spec.agents[agent].resident] + [
            {k: v for k, v in x.params.items() if k != "daemon"} for x in bs], sort_keys=True,
            default=str).encode()).hexdigest()[:10]
        name = daemon_of(agent)
        if len(bs) > 10:
            c.err(f"agent {agent}.resident: fills {len(bs)} blocks; at most 10 (a run of each may wait on its one "
                  f"session)", bs[10].where, "bad-resident")
        spec.daemons[name] = Daemon(name, command(agent, version), concurrency=min(len(bs), 10), where=bs[0].where)
        for x in bs:
            x.params["daemon"] = name
    holding(spec)


def holding(spec) -> None:
    """The session materialization's relations, for a model with a resident of many sessions (docs/proposals/
    re-entrant-residents.md 5.1): ``holds`` (the items a session holds now, folded whole by replace; its kinds the
    residents' materializations, its inverse ``held_by`` on each), ``held`` (every item it ever held, its inverse
    ``sessions``: an item's page counts and shows the sessions that worked it, 6.3); ``parent`` (a session's parent session, its inverse
    ``subagents``: built into the session kind, written by ergostat/claude_watch.py). A model with no resident of many compiles
    the session kind as before."""
    from ..spec.ir import SESSION, Relation
    kinds = sorted({b.resident.materialization for b in spec.blocks.values()
                    if getattr(b, "resident", None) is not None and b.resident.many and b.resident.materialization})
    k = spec.items.get(SESSION)
    if not kinds or k is None:
        return
    k.relations = {**k.relations, "holds": Relation("holds", kinds, inverse="held_by"),
                   "held": Relation("held", kinds, inverse="sessions"),
                   "parent": Relation("parent", [SESSION], inverse="subagents")}
    for f in ("holds", "held"):
        k.fold.pop(f, None)                      # (replace: each hold event carries the whole list)
    for f in ("key", "holds"):
        if f not in k.show:
            k.show.append(f)


def _with(c, b, spec, items: dict, proj, what: str) -> tuple:
    """``items.with``: relations of the materialization, either way (a field it declares as a relation, or the inverse of
    another materialization's relation to it)."""
    raw = items.get("with")
    if raw is None:
        return ()
    names = [raw] if isinstance(raw, str) else raw
    if not isinstance(names, list) or not all(isinstance(x, str) for x in names):
        c.err(f"{what}.items.with: a list of relations of its materialization", b.where, "bad-resident")
        return ()
    if not proj:
        c.err(f"{what}.items.with: needs items.materialization", b.where, "bad-resident")
        return ()
    known = relations_of(spec, str(proj))
    bad = [x for x in names if x not in known]
    if bad:
        c.err(f"{what}.items.with: {', '.join(bad)} is no relation of {proj} either way"
              + (f" (it has: {', '.join(sorted(known))})" if known else " (it has none)"), b.where, "bad-resident")
    return tuple(x for x in names if x in known)


def relations_of(spec, proj: str) -> dict[str, tuple[str, str, str]]:
    """A materialization's relations both ways: name → (out | in, the materialization declaring it, its field)."""
    out: dict[str, tuple[str, str, str]] = {}
    k = spec.items.get(proj)
    for r in (k.relations if k else {}):
        out[r] = ("out", proj, r)
    for other in spec.items.values():
        for r, rel in (other.relations or {}).items():
            if rel.inverse and proj in rel.kinds and rel.inverse not in out:
                out[rel.inverse] = ("in", other.name, r)
    return out


def _sessions(c, b, spec, raw: dict, proj, what: str) -> dict:
    """``sessions:``, checked: the Resident's ``by``, ``most``, ``items_each``, ``warm``, ``idle`` and ``keep``."""
    s = raw.get("sessions")
    if s is None:
        return {}
    w = f"{what}.sessions"
    if not isinstance(s, dict):
        c.err(f"{w}: a map: by, most, items-each, warm, idle, keep, at-once", b.where, "bad-resident")
        return {}
    if hasattr(s, "at"):
        for k in s:
            if k not in SESSION_KEYS:
                c.err(f"{w}: unknown key {k!r} (known: {', '.join(sorted(SESSION_KEYS))})", s.at(k), "bad-resident")
    if not proj:
        c.err(f"{w}: needs items: (nothing to share out)", b.where, "bad-resident")
        return {}
    by = str(s.get("by") or "one")
    if by not in ("one", "item"):
        k = spec.items.get(str(proj))
        declared = set(getattr(k, "declared", {}) or {}) if k else set()
        if by not in declared:
            c.err(f"{w}.by: {by} is not a field {proj} declares in fields: (one, item, or a declared field; a field "
                  f"reached only through '...': data is not declared)", b.where, "bad-resident")
            return {}
    most_d, each_d = DEFAULTS.get(by, (4, 5))
    out = {"by": by}
    for key, field, default in (("most", "most", most_d), ("items-each", "items_each", each_d)):
        v = s.get(key, default)
        if isinstance(v, bool) or not isinstance(v, int) or v < 1:
            c.err(f"{w}.{key}: a whole number, 1 or more", b.where, "bad-number")
            v = default
        out[field] = v
    if by == "item" and out["items_each"] != 1:
        c.err(f"{w}.items-each: with by: item a session holds its one item (1)", b.where, "bad-resident")
        out["items_each"] = 1
    if by == "one":
        out["most"] = 1
    v = s.get("at-once", 1)
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        c.err(f"{w}.at-once: a whole number, 1 or more (sessions taking their turns together)", b.where, "bad-number")
        v = 1
    elif v > out["most"]:
        c.err(f"{w}.at-once: {v} is more than most ({out['most']}): no more sessions than hold items can take turns "
              "together", b.where, "bad-resident")
        v = out["most"]
    out["at_once"] = v
    for key, default in (("warm", WARM), ("idle", None if by == "one" else IDLE), ("keep", KEEP)):
        v = c.duration(s, key, w, default) if hasattr(s, "at") else (s.get(key) if s.get(key) is not None else default)
        out[key] = float(v) if v is not None else None
    return out
