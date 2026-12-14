"""``ergostat.episode``, the built-in materialization of a continuous block's history (SPEC §9.1, *What a block did, and
why*): one object per thing that happened to a block that runs on and on, ``ergostat.episode/<block>/<event id>``,
folded from the event the engine or the supervisor writes for it already, so nothing more is written:

- a built-in controller's decision turning (``controller.decided`` written by the built-in itself, its ``data.block``
  its source): ``switched on`` or ``switched off``, with its evaluation (spec/traces.py: what it saw, its state before
  and after, its law, its rule's terms);
- an integral's or an anneal's step (``setting.stepped``): ``stepped``, with the same;
- a daemon's start, restart, giving up and stop (``ergostat.daemon.*``, daemons/objects.py): ``started``,
  ``restarted``, ``given up``, ``stopped``, with why, its pid, exit and log.

An episode lasts until its block's next one: its ``end`` is not folded (a move of the last one per new one would
grow the index's moves with the record), it is said by the ``episodes`` step from the next one's start. Its fields
are a run's trace's (``woke``, ``saw``, ``did``, ``produced``, ``effect``: one shape at every rung), so a run's page
reads an episode as it reads a run.

Volume: a relay switching often makes many; the item index keeps each block's newest ``KEPT`` (as runs:
``Index._cap_runs``), an older one's page reads its one event by id while it is kept. A daemon's backfill and an
error it reports and goes on from are not recorded as events of their own today: they are not episodes (its log
says them)."""

from __future__ import annotations

from .ir import ItemKind

EPISODE = "ergostat.episode"
MARK = "~episode"                   # a derived event's mark: only these fold into an episode
DAEMON = "ergostat.daemon"
KINDS = {"controller.decided": None, "setting.stepped": "stepped", f"{DAEMON}.started": "started",
         f"{DAEMON}.restarted": "restarted", f"{DAEMON}.failed": "given up", f"{DAEMON}.stopped": "stopped"}
TYPES = tuple(KINDS)
STATES = ["switched-on", "switched-off", "stepped", "started", "restarted", "given-up", "stopped"]
KEPT = 200
FIELDS = ["block", "kind", "start", "why", "value", "was", "rung", "woke", "saw", "did", "produced", "effect"]


def episode_kind() -> ItemKind:
    on = {t: t for t in STATES}
    return ItemKind(EPISODE, f"{EPISODE}/*", list(STATES), on, list(FIELDS), {}, None,
                    "one episode of a continuous block: a built-in controller's switch or step, a daemon's start, "
                    "restart, giving up or stop; what woke it, what it saw, what it did and produced (built in)",
                    finished=list(STATES), prefix="block")


def id_of(block: str, eid: str) -> str:
    return f"{EPISODE}/{block}/{eid}"


def episode_of(id: str) -> tuple[str, str] | None:
    if not isinstance(id, str) or not id.startswith(EPISODE + "/"):
        return None
    block, _, eid = id[len(EPISODE) + 1:].rpartition("/")
    return (block, eid) if block and eid else None


def _block(e: dict) -> str | None:
    t, d = e.get("type"), e.get("data") if isinstance(e.get("data"), dict) else {}
    if t == "controller.decided":
        b = d.get("block")                          # (a built-in's own: a run's decision line names no block)
        return b if isinstance(b, str) and b and b == e.get("source") else None
    if t == "setting.stepped":
        b = d.get("block") or e.get("source")
        return b if isinstance(b, str) and b else None
    if t in KINDS:
        b = d.get("daemon") or str(e.get("item") or "").removeprefix(DAEMON + "/")
        return str(b).split("#")[0] or None
    return None


def derive(e: dict) -> dict | None:
    """The episode's own reading of one of ``TYPES`` (None for any other): the same event, about the episode, its
    data the episode's fields, marked."""
    t = e.get("type")
    if t not in KINDS or not e.get("id"):
        return None
    b = _block(e)
    if not b or "/" in b:
        return None
    d = e.get("data") if isinstance(e.get("data"), dict) else {}
    if t == "controller.decided":
        on = bool(d.get("value"))
        kind = "switched on" if on else "switched off"
        woke = [{"what": f"goal {e.get('item')} crossed", "value": None, "link": e["causedby"]}] if e.get("causedby") \
            else [{"what": "its inputs changed", "value": d.get("saw"), "link": None}]
        data = {"why": d.get("why"), "value": d.get("value"), "was": (d.get("did") or {}).get("before"),
                "rung": "rule", "woke": woke, "produced": [{"kind": "decision", "what": d.get("decision"), "count": 1,
                                                            "link": None}],
                "effect": {"goal": e.get("item")} if e.get("item") and e.get("item") != b else None}
    elif t == "setting.stepped":
        kind = "stepped"
        data = {"why": d.get("why") or f"error {d.get('error')}", "value": d.get("value"), "was": d.get("was"),
                "rung": "rule", "woke": [{"what": "its trigger", "value": d.get("error"), "link": None}],
                "produced": [{"kind": "setting", "what": d.get("setting"), "count": d.get("step"), "link": None}],
                "effect": {"goal": d.get("goal")} if d.get("goal") else None}
    else:
        kind = KINDS[t]
        why = d.get("why") or ("its first start" if t.endswith("started") and not d.get("restarts") else None)
        data = {"why": why, "rung": "program",
                "woke": [{"what": why or kind, "value": d.get("restarts"), "link": e.get("causedby")}],
                "did": {k: d[k] for k in ("pid", "restarts", "exit", "wait", "log", "resources", "serves", "within")
                        if d.get(k) is not None}}
    data = {"block": b, "kind": kind, "start": e.get("time"),
            **{k: v for k, v in data.items() if v is not None},
            **{k: d[k] for k in ("saw", "did") if isinstance(d.get(k), dict) and k not in data}}
    return {"id": e.get("id"), "seq": e.get("seq"), "time": e.get("time"), "type": kind.replace(" ", "-"),
            "item": id_of(b, e["id"]), "source": e.get("source"), "causedby": e.get("causedby"), "data": data,
            MARK: True}


def derived(evs) -> list[dict]:
    return [x for e in evs if e.get("type") in KINDS and (x := derive(e)) is not None]


def events_of(events, id: str, until: float | None = None) -> list[dict]:
    """One episode's own events: its event, by its id (one lookup)."""
    got = episode_of(id)
    if got is None:
        return []
    e = events.get(got[1])
    if not e or e.get("id") != got[1] or (until is not None and e["time"] > until):
        return []
    return [x for x in derived([e]) if x["item"] == id]


def all_of(events, until: float | None = None) -> list[dict]:
    return derived(events.query(n=None, type=",".join(TYPES), until=until))
