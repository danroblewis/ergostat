"""``ergostat.goal`` and ``ergostat.agent``, the built-in projections of the model's goals and agents (SPEC §8, *A goal
is an object*; §9.1, *An agent is an object*): one object per goal, ``ergostat.goal/<name>``, and per agent,
``ergostat.agent/<name>``, folded from the events the engine writes already, so nothing more is written for them:

- a goal's from its crossings (``loop.off``, ``loop.holding``: their item is the goal's name) and from the model's own
  changes (``model.changed``, its ``added`` and ``removed`` ``controller:NAME``): unmeasured when it enters the model
  (no crossing yet), met or correcting at each crossing (back within its setpoint; missed, its loop's turn), stuck when
  a block serving it (its `goal:`) fails while it is correcting and correcting again once one runs (its runs' ends, read
  as the goal's too, moving it only from those states: ``quiet_from``), removed when it leaves the model;
- an agent's from its runs' ends (``agent.ran``, ``agent.failed``: their item is its name) and from ``model.changed``
  (``agent:NAME`` added or removed, its rung from ``rungs``): idle when it enters the model and after a run that ran,
  failing after a run that failed, retired when it leaves the model (the work designed out, rung 6: a success,
  invariant 4). A run under way is its run's object's (``ergostat.run``, running) and the agents panel's, not a state
  of the agent's: two moves of every agent per run would grow the index's moves with the record (never capped, as the
  runs are), where a move on a change of outcome alone does not.

As ``ergostat.run`` reads its runs (runitems.py), these events are about the goal's or block's name, not about the
object, so each is read here as the object's own (``derive``: the same event, its id, type, time and seq, about the
object, its data the object's fields, marked ``MARK``); a reading of ``model.changed`` takes the type of what it says
(``ergostat.goal.added``, ``.removed``, ``ergostat.agent.added``, ``.retired``), its id the change's own. The item index
folds these readings as the events arrive (it reads them already, beside the items' own: projections.LOOSE), a
separate reading of each event from the run's (never the same reading folded twice). What the model says of the goal
or agent at the time of the reading (what it holds, its system, its loop's blocks; an agent's type, schedule, what it
serves) is on each reading; how it holds now (the stuck line, open-loop, stale) is the snapshot's, shown on its page.

Volume: a goal's readings are its crossings (on change only). An agent's are one per run, its end (a move only when
its outcome changes); its page folds its newest ``RECENT`` runs' ends (its fields are the last run's, never a sum over the record), its runs listed by
``ergostat.run``."""

from __future__ import annotations

from . import runitems
from .ir import ItemKind

GOAL, AGENT = "ergostat.goal", "ergostat.agent"
MARK = "~own"                       # a reading's mark: only these fold into a goal's or agent's object
CROSSINGS = ("loop.off", "loop.holding")
CHANGED = "model.changed"
TYPES = (*CROSSINGS, "agent.ran", "agent.failed", CHANGED)
GOAL_STATES = ["unmeasured", "met", "correcting", "stuck", "removed"]   # its words (SPEC §8)
AGENT_STATES = ["idle", "failing", "retired"]
ENDS = ("agent.ran", "agent.failed")
G_ADDED, G_REMOVED = f"{GOAL}.added", f"{GOAL}.removed"
G_STUCK, G_ACTING = f"{GOAL}.stuck", f"{GOAL}.acting"   # a block serving it failed; ran again
A_ADDED, A_RETIRED = f"{AGENT}.added", f"{AGENT}.retired"
RECENT = 200                        # an agent's newest run events its own page folds


def goal_kind() -> ItemKind:
    on = {"loop.holding": "met", "loop.off": "correcting", G_ADDED: "unmeasured", G_REMOVED: "removed",
          G_STUCK: "stuck", G_ACTING: "correcting"}
    return ItemKind(GOAL, f"{GOAL}/*", list(GOAL_STATES), on, ["of", "value", "setpoint", "off_by", "system"], {}, None,
                    "each goal of the model: unmeasured until its first crossing, met back within its setpoint, "
                    "correcting once it misses it (its loop's turn to act), stuck when a block serving it fails while "
                    "it is correcting (correcting again once one runs), removed when it leaves the model; what it "
                    "keeps, its value and how far off at its last crossing, its system and its loop's blocks (built "
                    "in, SPEC §8; its page says the live word, stuck.py's steps)",
                    finished=["removed"], moves_from={G_ADDED: ("removed",), G_STUCK: ("correcting",), G_ACTING: ("stuck",)},
                    quiet_from=(G_STUCK, G_ACTING))


def agent_kind() -> ItemKind:
    on = {"agent.ran": "idle", "agent.failed": "failing", A_ADDED: "idle",
          A_RETIRED: "retired"}
    return ItemKind(AGENT, f"{AGENT}/*", list(AGENT_STATES), on, ["rung", "type", "schedule", "last_run", "outcome"], {},
                    None, "each agent of the model, always with its rung: idle, failing after a run that failed, "
                    " or retired, the work designed out (a success); its schedule, what it serves, its last "
                    "run (built in, SPEC §9.1)",
                    finished=["retired"], moves_from={A_ADDED: ("retired",)})


def kinds(spec) -> dict:
    """These projections of ``spec`` (when they are in its projections)."""
    items = getattr(spec, "items", None) or {}
    return {n: items[n] for n in (GOAL, AGENT) if n in items}


def ours(id) -> str | None:
    """The projection a reading's id is of (None: neither)."""
    s = str(id or "")
    return GOAL if s.startswith(GOAL + "/") else AGENT if s.startswith(AGENT + "/") else None


# ---- what the model says of a goal or agent, on each reading

_FACTS: dict = {}                   # (what, id of the spec, name) → its facts: worked out once per model, not per reading


def _kept(what: str, spec, name: str, work) -> dict:
    key = (what, id(spec), name)
    got = _FACTS.get(key)
    if got is None or got[0] is not spec:
        if len(_FACTS) > 20_000:
            _FACTS.clear()
        got = _FACTS[key] = (spec, work(spec, name))
    return got[1]


def goal_facts(spec, name: str) -> dict:
    return _kept("goal", spec, name, _goal_facts) if spec is not None else {}


def agent_facts(spec, name: str) -> dict:
    return _kept("agent", spec, name, _agent_facts) if spec is not None else {}


def _goal_facts(spec, name: str) -> dict:
    g =(getattr(spec, "goals", None) or {}).get(name) if spec is not None else None
    if g is None:
        return {}
    out = {"of": str(g.of), "holds": f"{g.hold.op} {g.hold.value:g}" if isinstance(g.hold.value, (int, float)) else str(g.hold.op)}
    if g.system:
        out["system"] = g.system
    try:
        lp = spec.loop(name)
        out["controllers"] = [getattr(x, "name", x) for x in lp.controllers]
        out["valves"] = [str(getattr(x, "name", x)) for x in lp.valves]
    except Exception:                                   # (a goal the loop cannot be read for: its facts without it)
        pass
    return out


def _agent_facts(spec, name: str) -> dict:
    b = (getattr(spec, "blocks", None) or {}).get(name) if spec is not None else None
    if b is None:
        return {}
    from ..durations import human
    when = ([f"every {human(b.every)}"] if b.every else []) + ([f"cron {b.cron}"] if b.cron else []) + \
           ([f"on {', '.join(b.on.events)}"] if b.on else []) + ([f"takes {b.takes.kind}"] if b.takes and getattr(b.takes, "kind", None) else [])
    serves = sorted({str(r) for rs in b.outputs.values() for r in rs})
    reads = sorted({str(r) for r in b.inputs.values() if str(r).startswith("goal.")})
    out = {"type": b.type, "schedule": " · ".join(when) or ("its daemon" if b.params.get("daemon") else "on demand")}
    if serves:
        out["serves"] = serves
    if reads:
        out["goals"] = [r.removeprefix("goal.") for r in reads]
    if b.system:
        out["system"] = b.system
    if b.params.get("daemon"):
        out["daemon"] = str(b.params["daemon"]) if isinstance(b.params["daemon"], str) else name
    return out


# ---- the readings

def _reading(e: dict, item: str, data: dict, type: str | None = None) -> dict:
    return {"id": e.get("id"), "seq": e.get("seq"), "time": e.get("time"), "type": type or e.get("type"), "item": item,
            "source": e.get("source"), "causedby": e.get("causedby"), "data": data, MARK: True}


def derive(e: dict, spec=None, want=(GOAL, AGENT)) -> list[dict]:
    """The goals' and agents' own readings of one event (none for any other): ``want``, the projections asked for."""
    t, name = e.get("type"), e.get("item")
    d = e.get("data") if isinstance(e.get("data"), dict) else {}
    if t == CHANGED:
        out = []
        for key, added in [(k, True) for k in d.get("added") or ()] + [(k, False) for k in d.get("removed") or ()]:
            kind, _, n = str(key).partition(":")
            if kind == "controller" and GOAL in want and n:
                out.append(_reading(e, f"{GOAL}/{n}", {**goal_facts(spec, n), "in_model": added, "change": e.get("id")},
                                    G_ADDED if added else G_REMOVED))
            elif kind == "agent" and AGENT in want and n:
                rung = (d.get("rungs") or {}).get(n)
                out.append(_reading(e, f"{AGENT}/{n}", {**agent_facts(spec, n), **({"rung": rung} if rung else {}),
                                                       "in_model": added, "change": e.get("id")},
                                    A_ADDED if added else A_RETIRED))
        return out
    if not isinstance(name, str) or not name or "/" in name:
        return []
    if t in CROSSINGS and GOAL in want:
        err = d.get("error")
        data = {**goal_facts(spec, name), "value": d.get("value"), "setpoint": d.get("setpoint"), "error": err,
                "off_by": abs(err) if isinstance(err, (int, float)) and t == "loop.off" else 0,
                **({"breaking": d["breaking_n"]} if d.get("breaking_n") is not None else {}),
                **({"still": True} if d.get("still") else {})}
        return [_reading(e, f"{GOAL}/{name}", data)]
    out = []
    if t in ENDS and GOAL in want:                     # a block serving a goal: stuck when it fails, acting when it runs
        b = (getattr(spec, "blocks", None) or {}).get(name) if spec is not None else None
        if b is not None and b.goal and not getattr(b, "implied", False):
            dd = {"by": name, **({"why": str(d.get("note") or "")[:200]} if t == "agent.failed" and d.get("note") else {})}
            r = _reading(e, f"{GOAL}/{b.goal}", dd, G_STUCK if t == "agent.failed" else G_ACTING)
            r["id"] = f"{e.get('id')}~goal"           # (the run's end is the agent's reading too: its own id)
            out.append(r)
    if t in ENDS and AGENT in want:
        run = runitems.derive(e)
        if run is None:
            return []
        r = run["data"]
        data = {**agent_facts(spec, name), "last_run": run["item"], "outcome": r.get("outcome"),
                **{k: r[k] for k in ("rung", "trigger", "seconds", "cost_usd", "error", "model", "ai_model") if r.get(k) is not None}}
        data["ended"] = e.get("time")
        data.setdefault("error", None)
        return out + [_reading(e, f"{AGENT}/{name}", data)]
    return out


def derived(spec, evs, want=(GOAL, AGENT)) -> list[dict]:
    return [x for e in evs for x in derive(e, spec, want)]


def events_of(events, spec, id: str, until: float | None = None) -> list[dict]:
    """One goal's or agent's own readings, oldest first: its events by its name (an agent's newest ``RECENT``) and the
    model's changes that name it."""
    k = ours(id)
    if k is None:
        return []
    name = id[len(k) + 1:]
    types = ",".join(CROSSINGS) if k == GOAL else ",".join(ENDS)
    evs = events.query(n=None if k == GOAL else RECENT, item=name, type=types, until=until)
    if k == GOAL:                                     # the runs' ends of the blocks serving it
        for b in (getattr(spec, "blocks", None) or {}).values() if spec is not None else ():
            if b.goal == name and not getattr(b, "implied", False):
                evs += events.query(n=RECENT, item=b.name, type=",".join(ENDS), until=until)
    evs += events.query(n=None, type=CHANGED, until=until)
    out = [x for x in derived(spec, evs, (k,)) if x["item"] == id]
    return sorted(out, key=lambda e: (e.get("seq") or 0))


def all_of(events, spec, until: float | None = None, want=(GOAL, AGENT)) -> list[dict]:
    """Every goal's and agent's readings (a record kept nowhere on disk: no index to follow them)."""
    types = (*(CROSSINGS if GOAL in want else ()), *(ENDS if AGENT in want or GOAL in want else ()), CHANGED)
    return derived(spec, events.query(n=None, type=",".join(types), until=until), want)
