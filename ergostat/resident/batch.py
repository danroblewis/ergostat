"""What a resident's turn is given, worked out from the model each time (level-triggered: the state of its work, not
the events that woke it), and what waits for its next turn (the page's queue).

A turn is given, in this order:

1. **the owner's messages** routed to it (first: the owner's words come before the work's), each to be answered;
2. **the Inbox's answers** to the questions it asked since its last turn;
3. **its goals**, as the run's input has them (held, value, state);
4. **the items it is responsible for**: those of its materialization in its states, each with what happened to it since
   the last turn, how many turns it has stayed unhandled, and what the resident said of it last (waiting on whom);
5. **what else happened** that woke it (events not about those items).

Nothing is lost when the resident asks a question instead of working: the item is still in its states, so it is in the
next turn's batch again, its turns unhandled one more."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from . import ANSWERED, ASKED, home, item_of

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
    session: str | None = None                       # a session of many: its item (it is given only what it holds)
    slot: str | None = None                          # ... and its name for its key (login, login-2)
    info: list = field(default_factory=list)         # messages answered by another session already: for its information
    asked: list = field(default_factory=list)        # its questions still waiting for the owner (not to ask again)

    @property
    def news(self) -> bool:
        """Something it has not been given: a message, an answer, an item new to it or moved since its last turn."""
        return bool(self.messages or self.answers or any(i["new"] or i["fresh"] or i.get("members_new")
                                                         for i in self.items))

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
        if isinstance(v, (list, tuple, set)) and v and all(isinstance(x, str) for x in v):
            v = ", ".join(sorted(v)) if len(v) > 1 else next(iter(v))   # (a relation's ids: change/1, never ["change/1"])
        s = v if isinstance(v, (int, float, bool)) else json.dumps(v, default=str) if not isinstance(v, str) else v
        if isinstance(s, str) and len(s) > MOST_FIELD:
            s = s[:MOST_FIELD] + "..."
        out[k] = s
    return out


def _ev(e: dict) -> dict:
    d = e.get("data") or {}
    return {"seq": e.get("seq"), "type": e.get("type"), "item": e.get("item"), "time": e.get("time"),
            "source": e.get("source"), "data": {k: v for k, v in d.items() if k not in SKIP_FIELDS} if isinstance(d, dict) else d}


def answers_since(p, name: str, seq: int, session: str | None = None, block: str | None = None) -> list[dict]:
    """The owner's answers to its asks recorded after ``seq``, each with the question it answers; ``session``: only
    the answers to that session's own asks (a resident of many sessions: asks carry their session); ``block``: only
    those asked for that block (a session its agent shares between blocks: asks carry their block)."""
    evs = p.events.query(n=50, item=item_of(name), type=f"{ASKED},{ANSWERED}", after_seq=seq)
    asked = {(e.get("data") or {}).get("ask"): e.get("data") or {} for e in
             p.events.query(n=200, item=item_of(name), type=ASKED)}
    out = []
    for e in evs:
        if e["type"] != ANSWERED:
            continue
        d = e.get("data") or {}
        q = asked.get(d.get("ask")) or {}
        if session is not None and q.get("session") != session:
            continue
        if block is not None and (q.get("block") or block) != block:
            continue
        out.append({"ask": d.get("ask"), "item": q.get("item"), "question": q.get("question"), "verdict": d.get("verdict"),
                    "note": d.get("note") or "", "by": d.get("by") or e.get("source"), "time": e.get("time")})
    return out


def compose(p, b, ctx: dict, before: dict | None = None, now: float | None = None, holds: list | None = None,
            session: str | None = None) -> Batch:
    """The batch for a turn of resident block ``b``, from its run's input ``ctx``. ``before``: its object's fields
    (``prior``). A session of many (``holds``, ``session``): ``before`` is the session item's own fields, and it is
    given only the items it holds, each with its members (``with:``) and its mark."""
    if holds is not None:
        return compose_session(p, b, ctx, before or {}, holds, session)
    from ..spec import items as its
    spec, r = p.model.spec, b.resident
    before = prior(p, home(b)) if before is None else before
    seq = int(before.get("seq") or 0)
    top = p.events.last_seq()
    unhandled = before.get("unhandled") if isinstance(before.get("unhandled"), dict) else {}
    waiting = before.get("waiting") if isinstance(before.get("waiting"), dict) else {}
    shared = b.name if home(b) != b.name else None
    out = Batch(turn=int(before.get("turn") or 0) + 1, why=str(ctx.get("trigger") or ""), seq=top,
                messages=list(ctx.get("messages") or []),
                answers=answers_since(p, home(b), seq, block=shared) if seq else [],
                goals=dict(ctx.get("goals") or {}))
    mine: set[str] = set()
    if r.materialization:
        _, _, got = its.in_states(p.events, spec, r.materialization, list(r.states) or None, items=True)
        got = sorted(got, key=lambda i: (i.entered or 0, i.id))
        out.more = max(0, len(got) - MOST_ITEMS)
        for it in got[:MOST_ITEMS]:
            mine.add(it.id)
            new = [_ev(e) for e in p.events.query(n=MOST_NEW, item=it.id, after_seq=seq)] if seq else []
            out.items.append({"id": it.id, "state": it.state, "fields": _brief(it.fields), "new": new,
                              "unhandled": int(unhandled.get(it.id) or 0), "waiting": waiting.get(it.id),
                              "fresh": it.id not in unhandled})
    out.asked = asked_waiting(p, b)
    woke = ctx.get("events") or ([ctx["event"]] if isinstance(ctx.get("event"), dict) else [])
    out.other = [_ev(e) for e in woke if isinstance(e, dict) and e.get("item") not in mine][-MOST_OTHER:]
    return out


def others_since(p, block: str, item: str, seq: int, n: int) -> list[dict]:
    """A session's news on ``item`` since its last turn (``seq``): every event of it but those its block's own actions
    recorded (said by the block: actions/gate.py), which it knows already, having asked for them; never a turn taken
    to read its own act."""
    if not seq:
        return []
    return [e for e in p.events.query(n=n + 8, item=item, after_seq=seq) if e.get("source") != block][-n:]


MOST_MEMBERS = 12          # members of one held item given
MOST_MEMBER_NEW = 3        # events since its last turn shown for one member
MARKS = {"new": "NEW to you", "back": "BACK to you", "ended": "FROM an ended session", "failed": "FROM a failed session"}


def members_of(p, spec, b, it, seq: int) -> list[dict]:
    """A held item's members (its ``with:`` relations, either way): each one's id, relation, state, brief fields, and
    what happened to it since ``seq``."""
    from ..spec import items as its
    from .config import relations_of
    r = b.resident
    if not r.with_:
        return []
    k = spec.items.get(r.materialization)
    got = its.related(p.events, spec, it, k) or {}
    known = relations_of(spec, r.materialization)
    out = []
    for name in r.with_:
        way = (known.get(name) or ("out",))[0]
        ids = (got.get(way) or {}).get(name) or []
        for mid in ids[:MOST_MEMBERS]:
            m = its.one(p.events, spec, mid)
            if m is None:
                continue
            new = [_ev(e) for e in others_since(p, b.name, mid, seq, MOST_MEMBER_NEW)]
            out.append({"id": mid, "relation": name, "state": m.state, "fields": _brief(m.fields), "new": new})
    return out


def compose_session(p, b, ctx: dict, before: dict, holds: list, session: str | None) -> Batch:
    """A session's batch: its own items (``holds``), since its own last turn (its ``seq``), with their members, its
    own turns unhandled and waits, what it said of each last, and each item's mark (new to it, back, from an ended or
    failed session); the owner's messages for it (``ctx["messages"]``, already shared out) and the answers to its own
    asks."""
    from ..spec import items as its
    spec = p.model.spec
    seq = int(before.get("seq") or 0)
    top = p.events.last_seq()
    unhandled = before.get("unhandled") if isinstance(before.get("unhandled"), dict) else {}
    waiting = before.get("waiting") if isinstance(before.get("waiting"), dict) else {}
    said = before.get("said_of") if isinstance(before.get("said_of"), dict) else {}
    marks = before.get("marks") if isinstance(before.get("marks"), dict) else {}
    out = Batch(turn=int(before.get("turns") or 0) + 1, why=str(ctx.get("trigger") or ""), seq=top,
                messages=list(ctx.get("messages") or []), info=list(ctx.get("info") or []),
                answers=answers_since(p, b.name, seq, session) if seq and session else [],
                goals=dict(ctx.get("goals") or {}), session=session, slot=before.get("slot"))
    for iid in list(holds)[:MOST_ITEMS]:
        it = its.one(p.events, spec, iid)
        if it is None:
            continue
        new = [_ev(e) for e in others_since(p, b.name, iid, seq, MOST_NEW)]
        members = members_of(p, spec, b, it, seq)
        mark = marks.get(iid) if isinstance(marks.get(iid), dict) else None
        out.items.append({"id": iid, "state": it.state, "fields": _brief(it.fields), "new": new,
                          "unhandled": int(unhandled.get(iid) or 0), "waiting": waiting.get(iid),
                          "fresh": mark is not None, "mark": mark, "said": said.get(iid),
                          "members": members, "members_new": sum(len(m["new"]) for m in members)})
    out.more = max(0, len(holds) - MOST_ITEMS)
    out.asked = asked_waiting(p, b, session, set(holds))
    return out


def asked_waiting(p, b, session: str | None = None, holds: set | None = None) -> list[dict]:
    """Its questions still waiting for the owner, for its turn's brief: a session's own, and any about an item it
    holds (asked by a session that held it before)."""
    from . import inbox
    try:
        got = inbox.waiting(p, p.model.spec, b)
    except Exception:                                # (never a reason for a turn not to be given)
        return []
    if session is None:
        return got
    return [w for w in got if w.get("session") == session or (w.get("item") and w["item"] in (holds or set()))]


def _mark_words(p, i: dict) -> str:
    """An item's mark as the session reads it, with what was known of it before."""
    m = i.get("mark") or {}
    words = MARKS.get(m.get("mark") or "", "")
    if not words:
        return ""
    if m.get("mark") == "back" and i.get("said"):
        words += f" (you worked this before; you last said: {_said(i['said'])})"
    elif m.get("mark") in ("ended", "failed") and m.get("from") and p is not None:
        from ..spec import items as its
        old = its.one(p.events, p.model.spec, m["from"])
        f = old.fields if old is not None else {}
        last = (f.get("said_of") or {}).get(i["id"]) if isinstance(f.get("said_of"), dict) else None
        words += f" ({m['from']}" + (f" last said: {_said(last)}" if last else "") + \
            (f"; its last note: {str(f['note'])[:600]}" if f.get("note") else "") + ")"
    return words


def _said(rec) -> str:
    if not isinstance(rec, dict):
        return str(rec)[:300]
    return f"{rec.get('is')}" + (f" on {rec['on']}" if rec.get("on") else "") + \
        (f", {rec['state']}" if rec.get("state") else "") + (f" ({rec['says']})" if rec.get("says") else "")


def _when(t) -> str:
    try:
        return time.strftime("%H:%M:%S", time.localtime(float(t)))
    except (TypeError, ValueError):
        return "?"


def text(batch: Batch, name: str, p=None) -> str:
    """The batch as the session reads it: one user message."""
    who = f"{name}, the {batch.slot} session" if batch.slot else name
    lines = [f"Turn {batch.turn} of {who} (woken by: {batch.why or 'its schedule'})."]
    if batch.messages:
        lines += ["", "## From the owner (first: answer each with an {\"answer\": ...} line)"]
        for m in batch.messages:
            lines.append(f"- {m.get('id')} from {m.get('by') or 'owner'} at {_when(m.get('sent'))}: {m.get('text')}")
    if batch.info:
        lines += ["", "## From the owner, already answered by another session (for your information: do not answer it)"]
        for m in batch.info:
            lines.append(f"* {m.get('id')} from {m.get('by') or 'owner'}, answered by {m.get('answered_by') or 'another session'}: "
                         f"{m.get('text')}")
    if batch.answers:
        lines += ["", "## Answers to your questions (from the Inbox)"]
        for a in batch.answers:
            lines.append(f"- {a['ask']} about {a.get('item') or '-'} (you asked: {a.get('question')}): "
                         f"{a.get('verdict')} by {a.get('by')}" + (f", saying: {a['note']}" if a.get("note") else ""))
    if batch.asked:
        lines += ["", "## Your questions still waiting for the owner (in the Inbox: do not ask them again; the answer "
                      "comes in a later turn)"]
        for a in batch.asked:
            lines.append(f"- {a.get('ask')} about {a.get('item') or '-'}, asked at {_when(a.get('time'))}: "
                         f"{a.get('question')}")
    if batch.goals:
        lines += ["", "## Your goals"]
        for g, x in batch.goals.items():
            now = "no reading yet" if x.get("value") is None else f"now {x.get('value')}"
            lines.append(f"- {g}: keeps {x.get('hold')}; {now} ({x.get('status')})")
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
        if i.get("mark") is not None:
            head = head.replace(" NEW to you", "") + " " + _mark_words(p, i)
        lines.append(head)
        lines.append(f"  fields: {json.dumps(i['fields'], default=str)}")
        for e in i["new"]:
            lines.append(f"  since your last turn: {_when(e['time'])} {e['type']} from {e['source']}"
                         + (f" {json.dumps(e['data'], default=str)[:400]}" if e.get("data") else ""))
        for m in i.get("members") or []:
            lines.append(f"  with ({m['relation']}): {m['id']} [{m['state']}] {json.dumps(m['fields'], default=str)[:400]}")
            for e in m["new"]:
                lines.append(f"    since your last turn: {_when(e['time'])} {e['type']} from {e['source']}"
                             + (f" {json.dumps(e['data'], default=str)[:300]}" if e.get("data") else ""))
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
    if b.resident.many:
        return queue_many(p, b, now)
    before = prior(p, home(b))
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
    for a in answers_since(p, home(b), seq, block=b.name if home(b) != b.name else None) if seq else []:
        rows.append({"arrived": a.get("time"), "kind": "answer", "type": ANSWERED, "item": a.get("item"),
                     "text": f"{a.get('verdict')}" + (f": {a['note']}" if a.get("note") else ""),
                     "from": a.get("by"), "id": a.get("ask"), "priority": "owner"})
    r = b.resident
    if r.materialization:
        from ..spec import items as its
        _, _, got = its.in_states(p.events, p.model.spec, r.materialization, list(r.states) or None, items=True)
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


def queue_many(p, b, now: float | None = None) -> list[dict]:
    """A resident of many sessions: what waits for its next round, each row with the ``session`` (its key's name) it
    waits for: the owner's messages, the answers to each session's asks, each held item's news since its session's
    last turn, the items waiting for a session (kind ``seat``) and the turns put off last round (kind ``put off``)."""
    from ..messages import deliver
    from ..spec import items as its
    from ..spec.ir import SESSION
    spec = p.model.spec
    obj = prior(p, b.name)
    rows: list[dict] = []
    _, _, got = its.in_states(p.events, spec, SESSION, ["running"], where={"role": b.name}, items=True)
    sessions = [s for s in got if s.fields.get("slot")]
    slot_of = {s.id: s.fields.get("slot") for s in sessions}
    try:
        waiting = deliver.awaiting(p, since=(now or time.time()) - 7 * 86400)
    except Exception:
        waiting = []
    for m in waiting:
        to = [t for t in m.get("routed_to") or [] if t.get("block") == b.name and not t.get("finished")]
        if to:
            rows.append({"arrived": m.get("sent") or m.get("time"), "kind": "message", "type": "ergostat.message",
                         "item": None, "text": m.get("text"), "from": m.get("by") or "owner", "id": m.get("id"),
                         "priority": "owner", "session": slot_of.get(to[0].get("session")) or "every session"})
    for s in sessions:
        f = s.fields
        seq = int(f.get("seq") or 0)
        for a in answers_since(p, b.name, seq, s.id) if seq else []:
            rows.append({"arrived": a.get("time"), "kind": "answer", "type": ANSWERED, "item": a.get("item"),
                         "text": f"{a.get('verdict')}" + (f": {a['note']}" if a.get("note") else ""),
                         "from": a.get("by"), "id": a.get("ask"), "priority": "owner", "session": f.get("slot")})
        marks = f.get("marks") if isinstance(f.get("marks"), dict) else {}
        for iid in list(f.get("holds") or [])[:MOST_ITEMS]:
            evs = others_since(p, b.name, iid, seq, MOST_NEW)
            if not evs and iid in marks:
                it = its.one(p.events, spec, iid)
                rows.append({"arrived": it.entered if it else None, "kind": "item", "type": it.state if it else None,
                             "item": iid, "text": None, "from": None, "id": iid, "priority": "work",
                             "session": f.get("slot")})
            for e in evs:
                rows.append({"arrived": e.get("time"), "kind": "event", "type": e.get("type"), "item": e.get("item"),
                             "text": None, "from": e.get("source"), "id": e.get("id"), "priority": "work",
                             "session": f.get("slot")})
    for w in obj.get("seats_waiting") or []:
        if isinstance(w, dict) and w.get("item"):
            it = its.one(p.events, spec, w["item"])
            rows.append({"arrived": it.entered if it else None, "kind": "seat", "type": it.state if it else None,
                         "item": w["item"], "text": f"{w['item']} (waiting for a session: {w.get('why')})",
                         "from": None, "id": w["item"], "priority": "work",
                         "session": None})
    for x in obj.get("put_off") or []:
        if isinstance(x, dict):
            rows.append({"arrived": None, "kind": "put off", "type": None, "item": x.get("session"),
                         "text": f"the {x.get('slot')} session's turn, put off: {x.get('why')}", "from": None,
                         "id": x.get("session"), "priority": "work", "session": x.get("slot")})
    rows.sort(key=lambda x: (x["priority"] != "owner", x.get("arrived") or 0))
    return rows
