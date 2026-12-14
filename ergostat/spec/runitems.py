"""``ergostat.run``, the built-in materialization of runs (SPEC §9.1, *A run is an object*): one object per run of a machine
block, ``ergostat.run/<block>/<run id>``, folded from the events every run already writes (``agent.started``, and its
``agent.ran`` or ``agent.failed``, caused by it), so nothing more is written per run than the end's ``said``.

Those events are about the block (their item is its name), not about the run, so the run's object is not told by
their item: each is read here as the run's own (``derive``: the same event, its id, type and time, about the run,
its data the run's fields: running, then ran or failed, its ``outcome`` in a word: ran, failed, timed-out, stopped).
The item index folds what it derives as the events arrive (it reads them already, for the status's ``latest``), and
an item's page reads one run's events by its id and
by what they caused (``events_of``: two lookups, never a scan). A run's object lives as long as its ``agent.started``
is kept: they are loose events, never rolled up, pruned with the record (``storage``), and its row in the index goes
with them (``Index._reconcile``). Its log file is pruned sooner (``storage: logs: runs:``): ``log`` names it
while it is kept, ``said`` (the last lines it wrote, on its end event) stays.

Volume: a busy block makes many runs (a factory-size record: half its events are runs'), so the item index keeps
each block's newest ``KEPT`` runs, one row each, and takes the older out as new ones arrive (``Index._cap_runs``,
reading that block's id range alone): what every listing and count of the index costs stays bounded by the blocks,
never by the record's length. An older run is still an object: its page (``items.detail``, ``ergostat item``) reads
its two events from the record by its id while they are kept. A block's runs are an id range (``prefix``:
``block``), so an agent's page lists its runs a page at a time, counted and paged by the index."""

from __future__ import annotations

from .ir import ItemKind, Relation

RUN = "ergostat.run"
STATES = ["running", "ran", "failed"]
FINISHED = ["ran", "failed"]
TYPES = ("agent.started", "agent.ran", "agent.failed")
MARK = "~run"                       # a derived event's mark: only these fold into a run (never one pushed as one)
STOPPED = ("stopped with ergostat", "stopped as the owner asked")   # (runner.STOPPED_WITH_US, engine.STOPPED_BY_OWNER)
TIMEOUT = "stopped after its timeout"
TRACE_START = ("woke", "saw")                  # a run's trace (spec/traces.py): written on its start,
TRACE_END = ("did", "produced", "effect")      # and on its end
KEPT = 200                          # each block's newest runs the item index keeps (the older: read from the record by id;
#                                     the item each took kept past it, itemindex.run_links)


def run_kind(sessions=("session",)) -> ItemKind:
    """``sessions``: the materializations its AI sessions are items of (the built-in ``session``, or the one the model
    declares for ``session/*``). ``item``: the item a run took (its start's ``item``), a relation to an item of any
    materialization (no materialization named: ``kinds`` empty), its inverse ``runs`` the runs that took an item, for every block
    (the owner, 2026-11-30); the index keeps it past the cap on a block's runs (``itemindex.run_links``). ``items``: the
    items a run took when it took several (a resident's round, its turns given several), each kept in ``run_links`` too,
    so each item's ``runs`` counts it."""
    on = dict(zip(TYPES, STATES, strict=True))
    return ItemKind(RUN, f"{RUN}/*", list(STATES), on,
                    ["block", "outcome", "trigger", "seconds", "cost_usd", "moved", "said", "items", *TRACE_START, *TRACE_END], {}, None,
                    "one run of a machine block: what started it, how it ended, what it moved, cost and said, and its "
                    "log while kept; folded from its agent.started and agent.ran or agent.failed (built in)",
                    fold={"sessions": "union", "item": "replace"},
                    relations={**({"sessions": Relation("sessions", list(sessions))} if sessions else {}),
                               "item": Relation("item", [], inverse="runs")},
                    finished=list(FINISHED), lost=["failed"], prefix="block")


def id_of(block: str, run: str) -> str:
    return f"{RUN}/{block}/{run}"


def run_of(id: str) -> tuple[str, str] | None:
    """``(block, run id)`` of a run's object id; None for any other."""
    if not isinstance(id, str) or not id.startswith(RUN + "/"):
        return None
    block, _, run = id[len(RUN) + 1:].rpartition("/")
    return (block, run) if block and run else None


def open_runs(ix, blocks, until: float | None = None) -> dict[str, dict]:
    """Each of ``blocks`` with a run begun and not ended (its object in ``running``, in the item index ``ix``): the
    newest such run, ``{"since": when it began, "run": its object's id}``. An agent's page says "running for 11m"
    from it, never from a state of its own object (a move per run would grow the index with the record). One id range
    of the index a block (each block's newest ``KEPT`` runs), never the record read."""
    out: dict[str, dict] = {}
    if ix is None:
        return out
    with ix.snapshot():
        for b in dict.fromkeys(blocks):
            got = ix.items(RUN, states=["running"], until=until, n=1, moves=False, pre=f"{RUN}/{b}/")
            if got:
                out[b] = {"since": got[0].fields.get("started") or got[0].first, "run": got[0].id}
    return out


def moved_text(d: dict) -> str:
    """What a run did, as ``ergostat block NAME --now`` says it: the flows it moved and the lines it wrote."""
    parts = [f"{v:g} along flow.{k}" for k, v in (d.get("moved") or {}).items() if isinstance(v, (int, float)) and v]
    did = [f"{d[k]} {w}" for k, w in (("openings", "openings"), ("commands", "commands"), ("decisions", "decisions"),
                                      ("events", "events"), ("proposed", "proposed"), ("claims", "claims"),
                                      ("answers", "answers"), ("refused", "refused"))
           if isinstance(d.get(k), int) and d.get(k)]
    if not parts:                                    # (a run that proposed changes did something: never "moved nothing")
        return ", ".join(did) if did else "moved nothing"
    return "moved " + ", ".join(parts) + (f"; {', '.join(did)}" if did else "")


def outcome_of(e: dict) -> str:
    """How a run ended, in a word: ran, failed, timed-out, stopped (by the owner, or with ergostat: not a failure), or
    held (it met the provider's usage limit: neither done nor failed, aihold.py)."""
    d = e.get("data") or {}
    note = str(d.get("note") or "")
    if d.get("held"):
        return "held"
    if e["type"] == "agent.failed":
        return "timed-out" if note.startswith(TIMEOUT) else "failed"
    return "stopped" if note in STOPPED else "ran"


def derive(e: dict) -> dict | None:
    """The run's own reading of one of ``TYPES`` (None for any other, or one that names no run): the same event (its
    id, type, time and seq), about the run, its data the run's fields."""
    t, block = e.get("type"), e.get("item")
    if t not in TYPES or not isinstance(block, str) or not block or "/" in block:
        return None
    d = e.get("data") if isinstance(e.get("data"), dict) else {}
    if t == "agent.started":
        run = e.get("id")
        cmd = d.get("command") if isinstance(d.get("command"), dict) else None
        data = {"block": block, "outcome": "running", "started": e.get("time"), "trigger": d.get("trigger"),
                **{k: d[k] for k in ("rung", "item", "model", "timeout") if d.get(k) is not None},
                **({"command": cmd.get("amount"), "commanded_by": cmd.get("from")} if cmd else {}),
                **({"cause": e["causedby"]} if e.get("causedby") else {}),
                **{k: d[k] for k in TRACE_START if d.get(k) is not None}}      # (its trace: spec/traces.py)
    else:
        run, state = e.get("causedby") or e.get("id"), outcome_of(e)     # (an end with no start: a run of its own)
        ai = d.get("ai") if isinstance(d.get("ai"), dict) else {}
        res = d.get("resources") if isinstance(d.get("resources"), dict) else {}
        cost = ai.get("cost_usd") if ai else d.get("cost_usd")
        toks = (ai.get("tokens") or {}).get("total") if isinstance(ai.get("tokens"), dict) else None
        sessions = [s for s in (ai.get("items") or []) if isinstance(s, str)]
        data = {"block": block, "outcome": state, "ended": e.get("time"), "moved": moved_text(d),
                **{k: d[k] for k in ("seconds", "exit", "note", "said", "item") if d.get(k) is not None},
                **({"log": f"file:{d['log']}"} if isinstance(d.get("log"), str) else {}),   # (shown while kept)
                **({"flows": d["moved"]} if isinstance(d.get("moved"), dict) and d["moved"] else {}),
                **({"cost_usd": cost} if isinstance(cost, (int, float)) else {}),
                **({"cost": ai["cost"]} if ai.get("cost") else {}),
                **({"tokens": toks} if isinstance(toks, (int, float)) else {}),
                **({"ai_model": ai["model"]} if ai.get("model") else {}),
                **({"cpu": res["cpu"]} if isinstance(res.get("cpu"), (int, float)) else {}),
                **({"memory": res["memory_peak"]} if isinstance(res.get("memory_peak"), (int, float)) else {}),
                **({"sessions": sessions} if sessions else {}),
                **({"items": [x for x in d["items"] if isinstance(x, str)]} if isinstance(d.get("items"), list) else {}),
                **({"error": d.get("note") or "failed"} if state in ("failed", "timed-out") else {}),
                **{k: d[k] for k in TRACE_END if d.get(k) is not None}}
    if not isinstance(run, str) or not run:
        return None
    return {"id": e.get("id"), "seq": e.get("seq"), "time": e.get("time"), "type": t,
            "item": id_of(block, run), "source": e.get("source"), "causedby": e.get("causedby"), "data": data,
            MARK: True}


def derived(evs) -> list[dict]:
    return [x for e in evs if (x := derive(e)) is not None]


LEASE_ENDED = "ergostat.lease.ended"     # (leases.ENDED: a run's lease ended, ack or nack, caused by its start)
LEASE = "ergostat.run.lease"             # that end read as the run's own: its fields lease_end and given_back


def lease_end(e: dict, block: str) -> dict | None:
    """A lease's end (``ergostat.lease.ended``, caused by the run that held it) read as that run's own: ``lease_end``
    ack or nack, and ``given_back`` why a nack gave its item back. ``block``: the run's block (its start's item)."""
    if e.get("type") != LEASE_ENDED or not block or "/" in block:
        return None
    d = e.get("data") if isinstance(e.get("data"), dict) else {}
    run = d.get("run") or e.get("causedby")
    if not isinstance(run, str) or not run or d.get("how") not in ("ack", "nack"):
        return None
    return {"id": e.get("id"), "seq": e.get("seq"), "time": e.get("time"), "type": LEASE, "item": id_of(block, run),
            "source": e.get("source"), "causedby": run,
            "data": {"lease_end": d["how"], **({"given_back": str(d.get("why") or "given back")[:500]}
                                               if d["how"] == "nack" else {})}, MARK: True}


def lease_ends(events, evs) -> list[dict]:
    """The lease ends among ``evs`` read as their runs' own: each run's block from its start (one lookup by id a lease's
    end, as it is folded, all of them at once and each a whole id; a lease no run of a block held is passed over). By
    whole ids: ``get`` reads an id it does not find whole as a prefix, every segment's ids for each (0.2 s a lease's
    end on the factory-size record, minutes for a record's leases where a lease's run is no event's id)."""
    ends = [(e, d.get("run") or e.get("causedby")) for e in evs if e.get("type") == LEASE_ENDED
            for d in [e.get("data") if isinstance(e.get("data"), dict) else {}]]
    starts = events.get_many([r for _, r in ends if isinstance(r, str) and r]) if ends else {}
    out = []
    for e, run in ends:
        start = starts.get(run) if isinstance(run, str) and run else None
        if start and start.get("type") == "agent.started" and (x := lease_end(e, str(start.get("item") or ""))):
            out.append(x)
    return out


def events_of(events, id: str, until: float | None = None) -> list[dict]:
    """One run's own events, oldest first: its start by its id, its end by what it caused (two lookups)."""
    got = run_of(id)
    if got is None:
        return []
    block, run = got
    start = events.get(run)
    evs = [start] if start and start.get("id") == run and (start.get("type") == "agent.started" or start.get("type")
                                                          in TYPES and not start.get("causedby")) else []
    evs += [e for e in events.caused_by(run) if e.get("type") in ("agent.ran", "agent.failed")]
    if until is not None:
        evs = [e for e in evs if e["time"] <= until]
    out = [x for x in derived(evs) if x["item"] == id]
    out += [x for e in events.caused_by(run) if (x := lease_end(e, block)) is not None and x["item"] == id
            and (until is None or e["time"] <= until)]           # (its lease's end, when it held one)
    return sorted(out, key=lambda e: (e.get("seq") or 0))


def all_of(events, until: float | None = None) -> list[dict]:
    """Every run's own events (a record kept nowhere on disk: no index to follow them)."""
    return derived(events.query(n=None, type=",".join(TYPES), until=until))


def said_of(text: str, most: int = 5, cap: int = 2000) -> str:
    """What a run said: the last ``most`` plain lines of its log's tail (not JSON: those are what it reported),
    at most ``cap`` characters, the newest kept."""
    lines = [x.rstrip() for x in (text or "").splitlines() if x.strip() and not x.lstrip().startswith(("{", "["))]
    out = "\n".join(x[:500] for x in lines[-most:])
    return out[-cap:]
