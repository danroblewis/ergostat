"""What a resident's turn is given, worked out from the model each time (level-triggered: the state of its work, not
the events that woke it), and what waits for its next turn (the page's queue).

A turn is given, in this order:

1. **the owner's messages** routed to it (first: the owner's words come before the work's), each to be answered;
2. **the Inbox's answers** to the questions it asked since its last turn;
3. **its goals**, as the run's input has them (held, value, state);
4. **the items it is responsible for**: those of its projection in its states, each with what happened to it since
   the last turn, how many turns it has stayed unhandled, and what the resident said of it last (waiting on whom);
5. **what else happened** that woke it (events not about those items).

Nothing is lost when the resident asks a question instead of working: the item is still in its states, so it is in the
next turn's batch again, its turns unhandled one more."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from . import ANSWERED, ASKED, item_of

MOST_ITEMS = 40             # items given in one turn (the rest are counted, and come in later turns)
MOST_NEW = 8                # events since the last turn shown for one item
MOST_FIELD = 300            # characters of one field's value
MOST_OTHER = 20             # other events that woke it, shown
SKIP_FIELDS = {"lease", "history", "transcript", "messages"}


@dataclass
class Batch:
    turn: int
    why: str
    seq: int                                         # the record's last seq when it was worked out
    messages: list = field(default_factory=list)     # the owner's, as the run's input has them
    answers: list = field(default_factory=list)      # the Inbox's answers to its asks since its last turn
    goals: dict = field(default_factory=dict)
    items: list = field(default_factory=list)        # {id, state, fields, new: [events], unhandled, waiting, fresh}
    more: int = 0                                    # items beyond MOST_ITEMS
    other: list = field(default_factory=list)        # events that woke it about none of its items

    @property
    def news(self) -> bool:
        """Something it has not been given: a message, an answer, an item new to it or moved since its last turn."""
        return bool(self.messages or self.answers or any(i["new"] or i["fresh"] for i in self.items))

    def summary(self) -> dict:
        return {"turn": self.turn, "why": self.why, "seq": self.seq, "items": [i["id"] for i in self.items],
                "new": sum(len(i["new"]) for i in self.items) + len(self.other),
                "messages": [m.get("id") for m in self.messages], "answers": [a.get("ask") for a in self.answers],
                **({"more": self.more} if self.more else {})}


def prior(p, name: str) -> dict:
    """Its object's fields as the record has them now: the last turn's seq, its items' turns unhandled and waits."""
    from ..spec import items as its
    spec = p.model.spec
    it = its.one(p.events, spec, item_of(name)) if spec is not None else None
    return dict(it.fields) if it is not None else {}


def _brief(fields: dict) -> dict:
    out = {}
    for k, v in fields.items():
        if k in SKIP_FIELDS or k.startswith("_") or v in (None, "", [], {}):
            continue
        s = v if isinstance(v, (int, float, bool)) else json.dumps(v, default=str) if not isinstance(v, str) else v
        if isinstance(s, str) and len(s) > MOST_FIELD:
            s = s[:MOST_FIELD] + "..."
        out[k] = s
    return out


def _ev(e: dict) -> dict:
    d = e.get("data") or {}
    return {"seq": e.get("seq"), "type": e.get("type"), "item": e.get("item"), "time": e.get("time"),
            "source": e.get("source"), "data": {k: v for k, v in d.items() if k not in SKIP_FIELDS} if isinstance(d, dict) else d}


def answers_since(p, name: str, seq: int) -> list[dict]:
    """The owner's answers to its asks recorded after ``seq``, each with the question it answers."""
    evs = p.events.query(n=50, item=item_of(name), type=f"{ASKED},{ANSWERED}", after_seq=seq)
    asked = {(e.get("data") or {}).get("ask"): e.get("data") or {} for e in
             p.events.query(n=200, item=item_of(name), type=ASKED)}
    out = []
    for e in evs:
        if e["type"] != ANSWERED:
            continue
        d = e.get("data") or {}
        q = asked.get(d.get("ask")) or {}
        out.append({"ask": d.get("ask"), "item": q.get("item"), "question": q.get("question"), "verdict": d.get("verdict"),
                    "note": d.get("note") or "", "by": d.get("by") or e.get("source"), "time": e.get("time")})
    return out


def compose(p, b, ctx: dict, before: dict | None = None, now: float | None = None) -> Batch:
    """The batch for a turn of resident block ``b``, from its run's input ``ctx``. ``before``: its object's fields
    (``prior``)."""
    from ..spec import items as its
    spec, r = p.model.spec, b.resident
    before = prior(p, b.name) if before is None else before
    seq = int(before.get("seq") or 0)
    top = p.events.last_seq()
    unhandled = before.get("unhandled") if isinstance(before.get("unhandled"), dict) else {}
    waiting = before.get("waiting") if isinstance(before.get("waiting"), dict) else {}
    out = Batch(turn=int(before.get("turn") or 0) + 1, why=str(ctx.get("trigger") or ""), seq=top,
                messages=list(ctx.get("messages") or []), answers=answers_since(p, b.name, seq) if seq else [],
                goals=dict(ctx.get("goals") or {}))
    mine: set[str] = set()
    if r.projection:
        _, _, got = its.in_states(p.events, spec, r.projection, list(r.states) or None, items=True)
        got = sorted(got, key=lambda i: (i.entered or 0, i.id))
        out.more = max(0, len(got) - MOST_ITEMS)
        for it in got[:MOST_ITEMS]:
            mine.add(it.id)
            new = [_ev(e) for e in p.events.query(n=MOST_NEW, item=it.id, after_seq=seq)] if seq else []
            out.items.append({"id": it.id, "state": it.state, "fields": _brief(it.fields), "new": new,
                              "unhandled": int(unhandled.get(it.id) or 0), "waiting": waiting.get(it.id),
                              "fresh": it.id not in unhandled})
    woke = ctx.get("events") or ([ctx["event"]] if isinstance(ctx.get("event"), dict) else [])
    out.other = [_ev(e) for e in woke if isinstance(e, dict) and e.get("item") not in mine][-MOST_OTHER:]
    return out


def _when(t) -> str:
    try:
        return time.strftime("%H:%M:%S", time.localtime(float(t)))
    except (TypeError, ValueError):
        return "?"


def text(batch: Batch, name: str) -> str:
    """The batch as the session reads it: one user message."""
    lines = [f"Turn {batch.turn} of {name} (woken by: {batch.why or 'its schedule'})."]
    if batch.messages:
        lines += ["", "## From the owner (first: answer each with an {\"answer\": ...} line)"]
        for m in batch.messages:
            lines.append(f"- {m.get('id')} from {m.get('by') or 'owner'} at {_when(m.get('sent'))}: {m.get('text')}")
    if batch.answers:
        lines += ["", "## Answers to your questions (from the Inbox)"]
        for a in batch.answers:
            lines.append(f"- {a['ask']} about {a.get('item') or '-'} (you asked: {a.get('question')}): "
                         f"{a.get('verdict')} by {a.get('by')}" + (f", saying: {a['note']}" if a.get("note") else ""))
    if batch.goals:
        lines += ["", "## Your goals"]
        for g, x in batch.goals.items():
            lines.append(f"- {g}: keeps {x.get('hold')}; now {x.get('value')} ({x.get('status')})")
    lines += ["", f"## Items you are responsible for: {len(batch.items) + batch.more}"
                  + (f" (the {batch.more} oldest-entered beyond these come later)" if batch.more else "")]
    if not batch.items:
        lines.append("- none now")
    for i in batch.items:
        head = f"- {i['id']} [{i['state']}]"
        if i["fresh"]:
            head += " NEW to you"
        elif i["unhandled"]:
            head += f" unhandled for {i['unhandled']} turn(s)"
        if i.get("waiting"):
            w = i["waiting"]
            head += f"; you said last: {w.get('is')}" + (f" on {w['on']}" if w.get("on") else "") + \
                (f" ({w['says']})" if w.get("says") else "")
        lines.append(head)
        lines.append(f"  fields: {json.dumps(i['fields'], default=str)}")
        for e in i["new"]:
            lines.append(f"  since your last turn: {_when(e['time'])} {e['type']} from {e['source']}"
                         + (f" {json.dumps(e['data'], default=str)[:400]}" if e.get("data") else ""))
    if batch.other:
        lines += ["", "## Also happened"]
        for e in batch.other:
            lines.append(f"- {_when(e['time'])} {e['type']} {e.get('item') or ''} from {e['source']}"
                         + (f" {json.dumps(e['data'], default=str)[:300]}" if e.get("data") else ""))
    lines += ["", "End with one status line for every item above (done, waiting or declined), as your instructions "
                  "say."]
    return "\n".join(lines)


# ---- what waits for its next turn (the page's queue, the model query's ``queue``)

def queue(p, b, now: float | None = None) -> list[dict]:
    """What its next turn would be given that it has not been given yet, oldest first, the owner's messages ahead:
    rows of ``arrived``, ``kind`` (message, answer, event), ``type``, ``item``, ``text``, ``from``, ``id``,
    ``priority`` (``owner`` for the owner's words, else ``work``)."""
    from ..messages import deliver
    before = prior(p, b.name)
    seq = int(before.get("seq") or 0)
    rows: list[dict] = []
    try:
        waiting = deliver.awaiting(p, since=(now or time.time()) - 7 * 86400)
    except Exception:
        waiting = []
    for m in waiting:
        if any(t.get("block") == b.name and not t.get("finished") for t in m.get("routed_to") or []):
            rows.append({"arrived": m.get("sent") or m.get("time"), "kind": "message", "type": "ergostat.message",
                         "item": None, "text": m.get("text"), "from": m.get("by") or "owner", "id": m.get("id"),
                         "priority": "owner"})
    for a in answers_since(p, b.name, seq) if seq else []:
        rows.append({"arrived": a.get("time"), "kind": "answer", "type": ANSWERED, "item": a.get("item"),
                     "text": f"{a.get('verdict')}" + (f": {a['note']}" if a.get("note") else ""),
                     "from": a.get("by"), "id": a.get("ask"), "priority": "owner"})
    r = b.resident
    if r.projection:
        from ..spec import items as its
        _, _, got = its.in_states(p.events, p.model.spec, r.projection, list(r.states) or None, items=True)
        unhandled = before.get("unhandled") if isinstance(before.get("unhandled"), dict) else {}
        for it in got[:MOST_ITEMS]:
            evs = p.events.query(n=MOST_NEW, item=it.id, after_seq=seq) if seq else []
            if not evs and it.id not in unhandled:      # new to it, with nothing since: the item itself waits
                rows.append({"arrived": it.entered, "kind": "item", "type": it.state, "item": it.id, "text": None,
                             "from": None, "id": it.id, "priority": "work"})
            for e in evs:
                rows.append({"arrived": e.get("time"), "kind": "event", "type": e.get("type"), "item": e.get("item"),
                             "text": None, "from": e.get("source"), "id": e.get("id"), "priority": "work"})
    rows.sort(key=lambda x: (x["priority"] != "owner", x.get("arrived") or 0))
    return rows
