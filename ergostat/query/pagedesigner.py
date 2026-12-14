"""The page designer unasked (the owner, 2026-12-01: "We have `accept: all` and `pages: ask`. Why is it ask? Can I do
`pages: all`?"). With the modelling template's ``pages: auto`` (``all`` means the same), the block ``page-designer``
(a program, every 10 minutes) drafts pages nobody asked for, each down the ladder as an asked one is
(``pagedrafter.answer``: rule, program, narrow AI, AI), and recorded as a question asked by the page designer
(``asked_by: page-designer``), never by the owner, so nothing that reads the owner's questions mistakes it for theirs:

1. **A page where there is none** (``nowhere``): a materialization the model declares with no list or item page saved, an
   Inbox entry's kind with no page for every entry of it, a goal with no page of its own: drafted once each.
2. **Investigations** (``investigations``): each new Inbox entry, and each goal stuck (at most once a day), investigated
   at once, so the panels are there when the owner opens it (``ready``: the page asks with ``ready: true``).
3. **Questions asked again** (``again``): the owner's questions asked alike (``pagedrafter.ALIKE``) at one place at
   least ``pagedrafter.AGAIN`` times with no page kept there, and a query an agent ran in two recorded sessions or more
   (its ``tool_calls``, as the item views fold them): a new page drafted to answer it there, once each.
4. The promoter's moves are proposals already (``pagedrafter.promote``).

**Saving** (``save``): under ``accept: all`` a drafted page (of 1 and 3) is written at the level that fits (a
materialization's list or item page for every item of it, the page of every entry of a kind, a new page for a question),
recorded by policy (``applied.policy``, and the question kept by it); the page's Revert takes it back. Otherwise it
waits as a proposal in the Inbox (a display change made by the page designer). A page already saved there (the
owner's) is never replaced unasked: it is proposed, or under ``all`` the draft is saved beside it as a new page, its
description naming the page it stands beside. An investigation is shown on its page when opened, never saved by
itself: it is about one entry.

**Bounds**: at most ``--most`` (``pages-daily``) drafts a day, counted from the question items (never the record); and
only while more than ``RESERVE`` of ``ai-daily`` is left once one call's reservation is taken (as the ladder's shadows
yield): when it is tight, what is left is skipped and counted (``ergostat.page-designer.skipped``), never queued."""

from __future__ import annotations

import json
import re
import time

from . import drafter as qd
from . import pagedrafter as pd

DESIGNER = "page-designer"     # the block, and who asked: never the owner
RESERVE = 0.2                  # the share of ai-daily an unasked draft leaves (as ladder/engine.py's shadows)
DAY = 86400.0
WINDOW = 21600.0
SKIPPED = "ergostat.page-designer.skipped"
RECENT = 200                   # questions, or sessions, read at most in one pass (the newest first)


def on(spec) -> bool:
    """``pages: auto``: the template declares the designer's block."""
    return DESIGNER in (getattr(spec, "blocks", None) or {})


def _lit(v) -> str:
    """A value as an SQL literal (a number as it is, a text quoted): the query's words are a fixed few (query/parse.py
    PARAMS), so the designer's own values are written into its text."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return "'" + str(v).replace("'", "''") + "'"
    return repr(float(v))


def _sql(live, p, text: str, params: dict | None = None) -> list:
    """Rows of an SQL query over the item views (read only, bounded, as the Query page asks one), ``:NAME`` its
    ``params``; none when it fails."""
    for k, v in sorted((params or {}).items(), key=lambda x: -len(x[0])):
        text = re.sub(rf":{re.escape(k)}\b", lambda _m, v=v: _lit(v), text)
    r = qd.run_query(live, p, "sql", text, "", 86400 * 30, {})
    return [x if isinstance(x, list) else [x] for x in r.get("rows") or []]


def drafted_today(live, p, now: float) -> int:
    """The questions the designer asked in the last day (the item views, never the record)."""
    rows = _sql(live, p, "select count(*) as n from item_fields f join item_list l on l.id = f.id and l.materialization = "
                "f.materialization where f.materialization = 'ergostat.question' and f.field = 'asked_by' and f.value = :by "
                "and l.first > cast(:after as real)", {"by": DESIGNER, "after": now - DAY})
    return int((rows[0] if rows else [0])[-1] or 0)


def _asked_with(live, p, field: str, value: str, since: float = 0.0) -> bool:
    """Whether the designer asked a question with ``field`` = ``value`` (since ``since``): once each."""
    return bool(_sql(live, p, "select f.id from item_fields f join item_fields g on g.id = f.id and g.materialization = "
                     "f.materialization join item_list l on l.id = f.id and l.materialization = f.materialization where f.materialization = "
                     "'ergostat.question' and f.field = 'asked_by' and f.value = :by and g.field = :field and g.value = "
                     ":v and l.first >= cast(:after as real) limit 1", {"by": DESIGNER, "field": field, "v": value, "after": since}))


def room(p, spec) -> str | None:
    """Why an unasked draft may not spend now (None: it may): ai-daily with no more than ``RESERVE`` of it left once one
    call's reservation is taken. With no AI rung, nothing is spent and nothing is held back."""
    blocks = getattr(spec, "blocks", None) or {}
    if "page-drafter" not in blocks and "page-adapter" not in blocks:
        return None
    _, daily = qd.ai_of(spec, "page-drafter" if "page-drafter" in blocks else "page-adapter")
    if daily is None:
        return None
    from ..numbers import modeller_spend as ms
    try:
        left, _ = ms.left(p, daily, DESIGNER)
    except Exception as e:                                    # unread: never spent on a guess
        return f"ai-daily could not be read: {e}"
    keep = RESERVE * daily
    if left - pd.PER_CALL < keep:
        return f"${left:.2f} left of ai-daily's ${daily:g} today; the page designer keeps ${keep:.2f} for what you ask"
    return None


# ---- what is due: each a {trigger, ask, save?, key} (``save``: where it is written, and its words)

def _latest(live, p, materialization: str) -> str | None:
    rows = _sql(live, p, "select id from item_list where materialization = :p order by last desc limit 1", {"p": materialization})
    return str(rows[0][0]) if rows else None


def nowhere(live, p, spec) -> list[dict]:
    """A materialization with no list or item page saved, an Inbox entry's kind with no page for every entry of it, a goal
    with no page of its own: one draft each, once."""
    out = []
    owned = {(d.materialization, d.role) for d in (getattr(spec, "dashboards", None) or {}).values() if d.materialization}
    for name, k in sorted((getattr(spec, "items", None) or {}).items()):
        if name.startswith("ergostat.") or getattr(k, "where", None) is None:
            continue
        item = _latest(live, p, name)
        for role, place, question in (
                ("list", f"materialization:{name}", f"Which {name} items are there, how many in each state, and which need me?"),
                ("show", f"item:{name}", f"What is this {name} item doing, where is it stuck, and what happened to it?")):
            if (name, role) in owned or _asked_with(live, p, "place", place):
                continue
            bind = {"materialization": name, **({"item": item} if role == "show" and item else {})}
            out.append({"trigger": "no page", "ask": {"question": question, "place": place, "bind": bind},
                        "save": ({"materialization": name, "role": role}, f"the {role} page of every {name} item", "one")})
    from ..inbox import entries as en
    kinds = (getattr(spec, "kind_pages", None) or {}).get("ergostat.inbox", {})
    seen = set()
    for e in en.entries(p, spec):
        kind = e["id"].split("/", 1)[0]
        if kind in seen or kind in kinds or _mine(p, e):
            continue
        seen.add(kind)
        place = f"ergostat.inbox:{kind}"
        if _asked_with(live, p, "place", place):
            continue
        out.append({"trigger": "no page", "ask": {"question": f"What does a {kind} entry ask of me, and what do I need "
                                                  "to know to answer it?", "place": place,
                                                  "bind": {"item": f"ergostat.inbox/{e['id']}"}},
                    "save": ({"level": "kind", "materialization": "ergostat.inbox", "kind": kind}, f"every {kind} entry", "kind")})
    goals = (getattr(spec, "item_pages", None) or {}).get("ergostat.goal", {})
    every = any(getattr(d, "page", None) == "goal" for d in (getattr(spec, "dashboards", None) or {}).values())
    if "ergostat.goal" in (getattr(spec, "items", None) or {}) and not every:
        for g in sorted(getattr(spec, "goals", None) or {}):
            place = f"goal:{g}"
            if g in goals or _asked_with(live, p, "place", place):
                continue
            out.append({"trigger": "no page", "ask": {"question": f"Is the goal {g} met, what keeps it, and what would "
                                                      "move it?", "place": place,
                                                      "bind": {"goal": g, "item": f"ergostat.goal/{g}"}},
                        "save": ({"level": "item", "materialization": "ergostat.goal", "item": g}, f"the goal {g}", "item")})
    return out


def _mine(p, e: dict) -> bool:
    """An entry the designer (or the promoter) raised itself: never investigated by it, or it would chase its tail."""
    if e.get("kind") != "change":
        return False
    from ..numbers import proposals as pr
    x = pr.stored(p).get(e["id"].split("/", 1)[1]) or {}
    return x.get("made_by") in (DESIGNER, "page-promoter")


def investigations(live, p, spec, now: float) -> list[dict]:
    """Each Inbox entry not yet investigated by the designer, and each goal stuck not investigated in the last day."""
    from ..inbox import entries as en
    out = []
    for e in en.entries(p, spec):
        item = f"ergostat.inbox/{e['id']}"
        if _mine(p, e) or _asked_with(live, p, "investigated", item):
            continue
        out.append({"trigger": "investigation", "ask": {"investigate": item}})
    r = qd.run_query(live, p, "model", "all | where kind = goal | show name, state | as table", "", WINDOW, {})
    names = [c.get("name") for c in r.get("columns") or []]
    for row in r.get("rows") or []:
        g = dict(zip(names, row if isinstance(row, list) else [row]))
        if g.get("state") != "stuck":
            continue
        item = f"ergostat.goal/{g.get('name')}"
        if not _asked_with(live, p, "investigated", item, now - DAY):
            out.append({"trigger": "investigation", "ask": {"investigate": item}})
    return out


def _slug(text: str) -> str:
    return (re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48].strip("-") or "page")


AGENT_CALL = re.compile(r"(?:^|[\s;&|])(ergostat\s+(?!serve|run|init|start|stop)[a-z][^\n;&|]*)")


def agent_queries(live, p, since: float) -> dict[str, dict]:
    """The queries an agent ran in the recorded sessions active since ``since`` (their ``tool_calls`` as the item views
    hold them): signature → ``{text, source, sessions}``. A call's ``query`` (or ``sql``, ``promql``) input, or an
    ``ergostat ...`` command it ran; the signature its words lowered, the spaces made one."""
    rows = _sql(live, p, "select f.id, f.value from item_fields f join item_list l on l.id = f.id and l.materialization = "
                f"f.materialization where f.field = 'tool_calls' and l.last > cast(:after as real) order by l.last desc limit {RECENT}",
                {"after": since})
    out: dict[str, dict] = {}
    for sid, value in rows:
        try:
            calls = json.loads(value) if isinstance(value, str) else value
        except ValueError:
            continue
        for c in calls if isinstance(calls, list) else []:
            inp = c.get("input") if isinstance(c, dict) else None
            if not isinstance(inp, dict):
                continue
            got = []
            for src in ("query", "sql", "promql"):
                if isinstance(inp.get(src), str) and inp[src].strip():
                    got.append(("events" if src == "query" else src, inp[src].strip()))
            if isinstance(inp.get("command"), str):
                got += [("", m.strip()) for m in AGENT_CALL.findall(inp["command"])]
            for src, text in got:
                sig = re.sub(r"\s+", " ", text.lower()).strip()[:300]
                x = out.setdefault(sig, {"text": text[:500], "source": src, "sessions": set()})
                x["sessions"].add(str(sid))
    return out


def again(live, p, spec, now: float) -> list[dict]:
    """The owner's questions asked alike at one place ``AGAIN`` times or more with no page kept there, and a query an
    agent ran in two sessions or more: a new page drafted for each, once."""
    rows = _sql(live, p, "select l.id, l.state, max(case when f.field = 'question' then f.value end), "
                "max(case when f.field = 'place' then f.value end), max(case when f.field = 'asked_by' then f.value end) "
                "from item_list l join item_fields f on f.id = l.id and f.materialization = l.materialization where l.materialization = "
                f"'ergostat.question' and l.first > cast(:after as real) group by l.id order by l.last desc limit {RECENT}",
                {"after": now - 30 * DAY})
    mine = [(str(q or ""), str(pl or "")) for _, _, q, pl, by in rows if by == DESIGNER]
    owners = [(i, st, str(q or ""), str(pl or "")) for i, st, q, pl, by in rows if by != DESIGNER and q]
    out, done = [], []
    for i, st, q, pl in owners:
        if any(pl == d[1] and pd.alike(q, d[0]) >= pd.ALIKE for d in done):
            continue
        group = [x for x in owners if x[3] == pl and pd.alike(q, x[2]) >= pd.ALIKE]
        done.append((q, pl))
        if len(group) < pd.AGAIN or any(x[1] == "kept" for x in group):
            continue
        if any(m[1] == pl and pd.alike(q, m[0]) >= pd.ALIKE for m in mine):
            continue
        n = len(group)
        out.append({"trigger": "asked again", "ask": {"question": q, "place": pl or "new",
                                                      "where": f"asked again {n} times at {pl or 'no place'}"},
                    "save": ({"name": f"asked-{_slug(q)}", "title": q[:120], "new": True}, f"a new page for “{q[:80]}”",
                             "new")})
    for sig, x in agent_queries(live, p, now - 7 * DAY).items():
        if len(x["sessions"]) < pd.AGAIN:
            continue
        where = f"asked again by an agent in {len(x['sessions'])} sessions: {sig[:200]}"
        key = "agent " + sig[:120]
        if _asked_with(live, p, "suggested", key[:80]):
            continue
        ask = {"question": f"What an agent looked up for me in {len(x['sessions'])} sessions: {x['text'][:300]}",
               "place": "new", "where": where, "suggested": key[:80]}
        if x["source"]:
            ask["hint"] = {"source": x["source"], "query": x["text"]}
        out.append({"trigger": "asked again", "ask": ask,
                    "save": ({"name": f"agent-{_slug(x['text'])}", "title": f"Looked up again: {x['text'][:80]}",
                              "new": True}, "a new page for a query an agent ran again", "new")})
    return out


# ---- saving a drafted page: by policy under accept: all, else proposed

def _there(spec, to: dict) -> bool:
    """Whether a page is saved where ``to`` writes already (the owner's, by hand or accepted)."""
    if to.get("level") == "kind":
        return to["kind"] in (getattr(spec, "kind_pages", None) or {}).get(to["materialization"], {})
    if to.get("level") == "item":
        return to["item"] in (getattr(spec, "item_pages", None) or {}).get(to["materialization"], {})
    if "role" in to:
        return any(d.materialization == to["materialization"] and d.role == to["role"] for d in spec.dashboards.values())
    return str(to.get("name") or "") in spec.dashboards


def save(p, got: dict, to: dict, words: str, level: str) -> dict:
    """A drafted page (``got``: ``pagedrafter.answer``'s) written by policy under ``accept: all`` at ``to`` (beside the
    page saved there, as a new page, when there is one), or proposed at ``to`` for the owner. ``{saved | proposed,
    id, at}``."""
    from ..inbox import history, policy
    from ..numbers import display
    from ..numbers import proposals as pr
    spec = p.model.spec
    under_all = policy.on(spec)
    beside = None
    if under_all and _there(spec, to):                 # the owner's page stays; the draft goes beside it
        beside, words = words, f"a new page beside {words}"
        name = f"designed-{_slug(got.get('title') or got.get('question') or 'page')}"
        while name in spec.dashboards:
            name = f"{name[:58]}-{int(time.time()) % 10000}"
        to = {"name": name, "title": (got.get("title") or got.get("question") or "")[:120], "new": True,
              "description": f"Drafted by the page designer for “{got.get('question', '')[:200]}”, beside the page "
                             f"saved for {beside} (left as it is)."}
        level = "new"
    draft = {**to, "panels": got["panels"]}
    if "title" not in draft and not draft.get("level") and "role" not in draft:
        draft["title"] = (got.get("title") or got.get("question") or "")[:120]
    target, edit = display._made(p, spec, draft)
    x = display._change(p, spec, target, edit, f"A page drafted for {words}: “{got.get('question', '')[:80]}”",
                        DESIGNER, "design", f"the page designer, unasked (pages: auto): {words}")
    at = display._full(target)
    if not under_all:
        return {"proposed": True, "id": x["id"], "at": at}
    snap = {"at": time.time(), "window": 3600.0, "starts": p.events.first_time()}
    pr.accept(p, x["id"], snap, by=DESIGNER, why=f"{policy.POLICY}: a page the page designer drafted",
              policy=f"{policy.POLICY}, written by {DESIGNER}")
    history.answered(p, spec, f"change/{x['id']}", "approve", DESIGNER, policy.POLICY)
    pd.kept(p, {"of": got["of"], "level": level, "panels": got["panels"], "rung": got.get("rung"),
                "where": f"/{at}"}, by=policy.POLICY)
    return {"saved": True, "id": x["id"], "at": at, **({"beside": beside} if beside else {})}


# ---- one pass

def design(live, p, most: int, now: float | None = None) -> dict:
    """One pass of the designer: what is due, drafted (and saved or proposed) until ``most`` a day; the rest skipped
    and counted when ai-daily is tight. ``{drafted: [...], skipped, said: [...]}``."""
    spec = p.model.spec
    now = time.time() if now is None else now
    out: dict = {"drafted": [], "skipped": 0, "said": []}
    if not on(spec):
        return out
    left = most - drafted_today(live, p, now)
    due = investigations(live, p, spec, now) + nowhere(live, p, spec) + again(live, p, spec, now)
    why = None
    for d in due:
        if left <= 0:
            out["said"].append(f"pages-daily reached: {len(due) - len(out['drafted']) - out['skipped']} left for "
                               "tomorrow")
            break
        why = room(p, spec)
        if why is not None:
            out["skipped"] += 1
            continue
        try:
            got = pd.answer(live, p, {**d["ask"], "window": WINDOW}, by=DESIGNER)
        except (qd.Off, qd.Refused) as e:
            out["said"].append(f"{d['trigger']}: {e}")
            continue
        left -= 1
        rec = {"trigger": d["trigger"], "of": got["of"], "ok": got.get("ok"), "rung": got.get("rung")}
        if got.get("ok") and got.get("panels") and d.get("save"):
            to, words, level = d["save"]
            try:
                rec.update(save(p, got, to, words, level))
            except Exception as e:                          # noqa: BLE001  (a draft that cannot be saved stays drafted)
                rec["not_saved"] = str(e)[:300]
        out["drafted"].append(rec)
    if out["skipped"]:
        p.events.add(SKIPPED, item=DESIGNER, source="ergostat", data={"skipped": out["skipped"], "why": why})
        out["said"].append(f"skipped {out['skipped']}: {why}")
    return out


def ready(live, p, item: str) -> dict:
    """The designer's investigation of ``item``, drafted already (the page asks it when the entry or goal is opened): its
    answer as ``pagedrafter.answer`` gives one, or ``{ok: false, none: true}``."""
    rows = _sql(live, p, "select f.id from item_fields f join item_fields g on g.id = f.id and g.materialization = "
                "f.materialization join item_list l on l.id = f.id and l.materialization = f.materialization where f.materialization = "
                "'ergostat.question' and f.field = 'asked_by' and f.value = :by and g.field = 'investigated' and "
                "g.value = :item and l.state = 'drafted' order by l.last desc limit 1", {"by": DESIGNER, "item": item})
    if not rows:
        return {"ok": False, "none": True}
    of = str(rows[0][0])
    evs = p.events.query(n=None, item=of, type=f"{pd.MATERIALIZATION}.drafted")
    d = next((e["data"] for e in reversed(evs) if isinstance((e.get("data") or {}).get("page"), list)
              and e["data"]["page"]), None)
    if d is None:
        return {"ok": False, "none": True}
    rung = str(d.get("rung") or "ai")
    return {"ok": True, "of": of, "question": d.get("question") or "", "place": pd.place_of(item, ""), "rung": rung,
            "rung_words": qd.RUNGS.get(rung, rung), "block": d.get("block") or "", "higher": rung != "ai",
            "title": d.get("title") or "", "panels": d["page"], "dropped": [], "plan": d.get("plan"),
            "cost_usd": d.get("cost_usd") or 0.0, "session": d.get("session"), "from_page": 0, "ready": True,
            "said": "Drafted by the page designer when this was raised, before you opened it."}
