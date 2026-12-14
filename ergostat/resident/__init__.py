"""Resident AI agents (SPEC §9.3, *A resident*; docs/proposals/resident-agents.md): an ``ai`` block with ``resident:``
is filled by one long-lived Claude Code session instead of a fresh one per run. Each wake of the block is a run (its
``agent.started`` and ``agent.ran``, its cost, its claims checked), handed to the resident's wrapper, a daemon the
engine supervises (``wrapper.py``), which gives the session the state of its work as one message: a **turn**.

- ``config.py``: the ``resident:`` key, compiled; the wrapper's daemon, implied.
- ``batch.py``: what a turn is given, worked out from the model (level-triggered: the items still unhandled, what is
  new since the last turn, the goal, the owner's messages, the Inbox's answers), and what waits for the next one.
- ``wrapper.py``: the daemon: the session (started, resumed, handed off), each turn, its status lines read into
  claims, decisions and asks.
- ``inbox.py``: a resident's questions, as Inbox entries.
- ``api.py``: the page's reads (``GET /api/resident/NAME``).

The resident's own object is ``ergostat.resident/NAME`` (the built-in materialization ``ergostat.resident``): its sessions,
turns, handoffs (with the state it wrote for its successor), asks and answers, folded. Its live state between events
(busy or ready, the run it is on) is ``<state>/residents/NAME.json``, written by the wrapper."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

RESIDENT = "ergostat.resident"
STATES = ["ready", "busy", "stopped"]
STARTED = f"{RESIDENT}.started"          # a session started: fresh, resumed, or after a handoff
TURN = f"{RESIDENT}.turn"                # a turn began: its run, why, what it was given
TURNED = f"{RESIDENT}.turned"            # a turn ended: its cost, tokens, context, what it said of each item
HANDOFF = f"{RESIDENT}.handoff"          # the session wrote its state and a fresh one takes over
ASKED = f"{RESIDENT}.asked"              # a question for the owner (an Inbox entry)
ANSWERED = f"{RESIDENT}.answered"        # the owner's answer
STOPPED = f"{RESIDENT}.stopped"          # its wrapper stopped (ergostat stopping, the block gone)
ON = {STARTED: "ready", TURN: "busy", TURNED: "ready", HANDOFF: "ready", STOPPED: "stopped"}
DAEMON_PREFIX = "resident."              # its wrapper's daemon: resident.NAME


def kind():
    from ..spec.ir import ItemKind
    return ItemKind(RESIDENT, f"{RESIDENT}/*", list(STATES), dict(ON),
                    ["session", "turns", "cost_usd", "handoffs", "context"], {}, None,
                    "one resident AI agent: the session it runs in, its turns, their cost, the state it wrote at each "
                    "handoff, its questions to the owner and their answers (built in)", sealed=True,
                    fold={"turns": "sum", "cost_usd": "sum", "handoffs": "sum"})


def home(b) -> str:
    """The name its session's object and live state go under: the agent's, for a block its resident agent fills
    (one session for its blocks: ``resident:`` on the agent), else the block's own."""
    r = getattr(b, "resident", None)
    return getattr(r, "shared", None) or b.name


def group(spec, agent: str) -> list:
    """The blocks a resident agent's one session fills, in the model's order."""
    return [b for b in spec.blocks.values() if getattr(getattr(b, "resident", None), "shared", None) == agent]


def item_of(name: str) -> str:
    return f"{RESIDENT}/{name}"


def daemon_of(name: str) -> str:
    return f"{DAEMON_PREFIX}{name}"


def live_file(state_dir, name: str) -> Path:
    return Path(state_dir) / "residents" / f"{name}.json"


def write_live(state_dir, name: str, data: dict) -> None:
    f = live_file(state_dir, name)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({**data, "written": time.time()}, default=str))
    os.replace(tmp, f)


def read_live(state_dir, name: str) -> dict:
    """What its wrapper last wrote (``{}``: none yet). A wrapper not running says ``stopped`` when its file says it
    was busy or ready but its process is gone."""
    try:
        d = json.loads(live_file(state_dir, name).read_text())
    except (OSError, ValueError):
        return {}
    pid = d.get("pid")
    if isinstance(pid, int) and d.get("state") in ("busy", "ready", "starting"):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            d = {**d, "state": "stopped", "why": "its wrapper is not running"}
        except PermissionError:
            pass
    return d


def residents(spec) -> list:
    return [b for b in spec.blocks.values() if getattr(b, "resident", None) is not None]


def started(p, b, ctx: dict) -> dict:
    """What a resident's run's ``agent.started`` carries (the trace every run shares): ``session`` (the session item it
    runs in, None until one starts), ``turn`` (its number) and ``saw`` (what the turn is given, bounded: its items and
    what is new for them; the owner's messages are given after, in its context)."""
    from . import batch as bt
    if b.resident.many:
        return started_many(p, b)
    try:
        before = bt.prior(p, home(b))
        got = bt.compose(p, b, ctx, before)
    except Exception as e:                       # (never a reason for a run not to start)
        return {"saw": {"error": f"{type(e).__name__}: {e}"[:300]}}
    s = got.summary()
    return {"session": before.get("session") or None, "turn": got.turn,
            **({"agent": home(b)} if home(b) != b.name else {}),
            "saw": {"items": s["items"][:20], "new": s["new"], "answers": s["answers"],
                    **({"more": len(s["items"]) - 20 + got.more} if len(s["items"]) > 20 or got.more else {})}}


def started_many(p, b) -> dict:
    """A round's ``agent.started`` (a resident of many sessions): ``sessions``, the live sessions holding items as the
    round begins (``session`` the first of them, for what reads one), and ``saw``: the items in its states."""
    from ..spec import items as its
    from ..spec.ir import SESSION
    try:
        _, _, got = its.in_states(p.events, p.model.spec, SESSION, ["running"], where={"role": b.name}, items=True)
        live = sorted(i.id for i in got if i.fields.get("slot") and i.fields.get("holds"))
        r = b.resident
        _, _, items = its.in_states(p.events, p.model.spec, r.materialization, list(r.states) or None, items=True)
        ids = sorted(i.id for i in items)
    except Exception as e:                       # (never a reason for a run not to start)
        return {"saw": {"error": f"{type(e).__name__}: {e}"[:300]}}
    return {"session": live[0] if live else None, "sessions": live,
            "saw": {"items": ids[:20], **({"more": len(ids) - 20} if len(ids) > 20 else {})}}
