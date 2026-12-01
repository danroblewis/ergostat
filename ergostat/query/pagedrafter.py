"""Answering a question with a page (the owner, 2026-11-30: "I wonder if we could just have AI make a dashboard to help
answer questions ... Just click 'regenerate' a bunch of times until I find one that is good"; and then: "I want
something that eventually converges on the dashboards that solve the problem without needing AI. Like our ladder").

It is a loop of the modelling template (``pages: ask``), not a feature beside it:

- **The work is questions**: each one asked (a "Draft with AI" question in the dashboard editor, an "Investigate with
  AI" on an Inbox entry or a goal) starts an item of the built-in projection ``ergostat.question``
  (``ergostat.question.asked``: its words, where it was asked and its place). It is drafted (each answer and each
  regeneration, ``ergostat.question.drafted``: the rung that answered, its panels, its cost), then kept (the owner's
  Save, ``ergostat.question.kept``: at which level, with its panels) or dropped (left unsaved). The template's stocks
  (questions-open, pages-proposed) and flows (questions-asked, pages-drafted, pages-kept, pages-dropped) count them.
- **One role, "answer a question with a page"**: the valve ``pages-drafted``, which proposes a page and never writes the
  model (only the owner's Save does). Its blocks fill it down the ladder, the lowest rung that can answer first
  (``LADDER``); a block the model does not declare is passed over. Each answer is a recorded run of its block (with its
  session and cost on the AI rungs), and says its rung (invariant 4).
- **Held like any agent** (invariants 3, 6, 12): asked only, never on its own; the AI rungs bounded (``TURNS`` calls,
  ``SECONDS``, ``PER_CALL`` dollars a call, each counted against modelling's ``ai-daily``); no tools and no valve but
  its own: it reads only through queries ergostat runs on its read-only sources.

Each panel an AI rung drafts is tested as the query drafter tests one: run, and kept only when it answers in a shape
its kind draws. When some fail, it is told which and why and gives the dashboard again; one that still fails after
``ROUNDS`` is dropped."""

from __future__ import annotations

import json
import re
import time
import uuid

from . import drafter as qd

PROJECTION = "ergostat.question"
LADDER = (("ai", "page-drafter"),)   # (rung, block), lowest rung first
RUNG = qd.RUNG
TURNS = 8                    # calls in one draft, at most
ROUNDS = 3                   # dashboards it may give: the first, then again with the failing panels fixed or left out
SECONDS = 300.0              # one draft's time, in all
PER_CALL = 0.40              # dollars one call may spend (its --max-budget-usd, and its reservation of ai-daily)
MOST, LEAST = 8, 2           # panels in a draft
SIZES = ("s", "m", "l", "full")
LEVELS = ("item", "one", "every", "new")
WORDS = ("system", "item", "goal", "agent", "projection", "session")   # the page's words a draft may take as $WORD


class Refused(qd.Refused):
    pass


def question_of(text: str) -> str:
    """The question as asked: a pasted ``# ... !!make`` line's words, else the text without a leading ``#``."""
    got = qd.asked(text or "")
    if got is not None:
        return got[0]
    return re.sub(r"^\s*#+\s*", "", (text or "").strip()).strip()


def place_of(investigated: str, place: str) -> str:
    """Where a question was asked, as the ladder matches it: an Inbox entry's kind (``ergostat.inbox:change``), a goal
    (``ergostat.goal``), else the page's own words (``item:task``, ``dashboard:NAME``, ``new``)."""
    if investigated.startswith("ergostat.inbox/"):
        return "ergostat.inbox:" + investigated.split("/")[1]
    if investigated.startswith("ergostat.goal/"):
        return "ergostat.goal"
    return re.sub(r"[^\w.:/ -]", "", place or "")[:120]


def _brief(spec, question: str, system: str, bind: dict, about: str, block: str = "page-drafter",
           file: str = "page-drafter.md") -> str:
    text = qd.brief_of(spec, block, file)
    src = qd.brief_of(spec, qd.AGENT, "query-drafter.md")
    sources = src[src.index("## The four sources"):src.index("## The kinds of panel")].strip()
    text = text.replace("SOURCES", sources, 1).replace("KINDS", qd._kinds_words(), 1).replace("MODEL", qd.model_words(spec), 1)
    words = {k: v for k, v in bind.items() if k != "system"}
    return (f"{text}\n## What the owner asked\n\n> {question}\n\n"
            + (f"The page's system is `{system}` (`$system` in a model query, `:system` in SQL).\n" if system
               else "The page has no system: start a model query from `all` or a system's name.\n")
            + "".join(f"The page's `${k}` is `{v}` (`:{k}` in SQL): write `${k}`, never its value.\n" for k, v in words.items())
            + (f"\n## What it is about\n\n{about}\n" if about else ""))


def _rows(r: dict, most: int = 3) -> str:
    """An answer's first rows as `column: value` lines, for the brief."""
    if r.get("error") or not isinstance(r.get("rows"), list):
        return ""
    names = [str(c.get("name")) for c in r.get("columns") or []]
    out = []
    for row in r["rows"][:most]:
        vals = row if isinstance(row, list) else [row]
        out.append("; ".join(f"{n}: {qd._cell(v)}" for n, v in zip(names, vals) if v not in (None, "", [], {})))
    return "\n".join(f"- {x}" for x in out if x)


def investigation(live, p, item: str, bind: dict, system: str, window: float) -> tuple[str, str]:
    """The question an Inbox entry (``ergostat.inbox/...``) or a goal (``ergostat.goal/NAME``) asks, and what the drafter
    is told about it: its card, why it was raised, its root, and the parts and items it names."""
    params = {**bind, "item": item}
    ask = lambda q: qd.run_query(live, p, "model", q, system, window, params)       # noqa: E731
    if item.startswith("ergostat.goal/"):
        goal = item.split("/", 1)[1]
        params["goal"] = goal
        about = [("The goal", _rows(ask("all | goal $goal | where kind = goal | show name, state, keeps, value, how far, "
                                          "stuck at, why, root, who acts, how | as table")))]
        question = f"Why is the goal {goal} not met, and what would get its loop moving?"
    else:
        card = ask("all | item $item | items | show title, state, asked, subject | as table")
        entry = ask("all | inbox | where id = $item | as table")
        title = next((str(v) for n, v in zip([c.get("name") for c in card.get("columns") or []],
                                             (card.get("rows") or [[None]])[0]) if n == "title" and v), "") \
            if isinstance(card.get("rows"), list) and card.get("rows") else ""
        about = [("The entry", _rows(card)), ("Its card in the Inbox", _rows(entry, 1)),
                 ("The goal it is about", _rows(ask("all | about $item | where kind = goal | show name, state, keeps, value, "
                                                    "stuck at, why, root, who acts, how | as table"))),
                 ("The parts it names", _rows(ask("all | about $item | show kind, name | as table"), 12))]
        question = (f"Why was I asked “{title}”, and what should I do?" if title
                    else f"Why was I asked about {item}, and what should I do?")
    words = "\n\n".join(f"{h}:\n{t}" for h, t in about if t)
    return question, (f"It is `{item}` (the page's `$item`).\n\n{words}" if words else f"It is `{item}` (the page's `$item`).")


def check_panel(live, p, x, system: str, window: float, bind: dict) -> tuple[dict | None, str]:
    """One drafted panel run and checked: the panel as it is saved (``{panel, title, query, draw, size ...}``) and its
    answer in a line, or None and why it does not pass."""
    from ..spec.dashboards import DRAW, templates_problem
    if not isinstance(x, dict):
        return None, "a panel is an object: title, source, query, kind, draw, size"
    src, q, kind = str(x.get("source") or ""), str(x.get("query") or "").strip(), str(x.get("kind") or "")
    title = str(x.get("title") or "").strip()[:120]
    if not title:
        return None, "it has no title: say what it answers"
    if kind not in qd.KINDS:
        return None, f"{kind!r} is not a kind it may choose ({', '.join(qd.KINDS)})"
    res = qd.run_query(live, p, src, q, system, window, bind)
    no = qd.draws(kind, res)
    if no is not None:
        return None, no
    draw = {k: v for k, v in (x.get("draw") or {}).items() if k in DRAW.get(kind, {})} if isinstance(x.get("draw"), dict) else {}
    query = {"source": "events", "text": q} if src == "events" and kind != "log" else {src: q}
    if src == "events" and kind == "log" and system:
        query["system"] = "$system"
    panel = {"panel": kind, "title": title, "size": x.get("size") if x.get("size") in SIZES else "m", "query": query}
    if draw:
        panel["draw"] = draw
    if isinstance(x.get("note"), str) and x["note"].strip():
        panel["note"] = x["note"].strip()[:200]
    says = x.get("says")
    if isinstance(says, str):
        says = [says]
    if isinstance(says, list) and says and all(isinstance(t, str) for t in says) and templates_problem(says) is None:
        panel["says"] = says
    return panel, qd.shown(res).splitlines()[0]


def as_asked(panel: dict) -> dict | None:
    """A saved panel as a drafter writes one (``{title, source, query, kind, draw, size, note, says}``), so a kept page
    is checked, and shown to the adapter, the same way; None for one of several queries or a preset."""
    q = panel.get("query")
    if not isinstance(q, dict):
        return None
    if q.get("source") == "events":
        src, text = "events", q.get("text")
    else:
        got = [(s, q[s]) for s in qd.SOURCES if isinstance(q.get(s), str)]
        if len(got) != 1:
            return None
        src, text = got[0]
    return {k: v for k, v in {"title": panel.get("title"), "source": src, "query": text, "kind": panel.get("panel"),
                              "draw": panel.get("draw"), "size": panel.get("size"), "note": panel.get("note"),
                              "says": panel.get("says")}.items() if v not in (None, "", {}, [])}


def _said(text: str) -> dict | None:
    """The one JSON line of an answer (``try``, ``dashboard`` or ``cannot``), the last that reads as one."""
    for raw in reversed((text or "").splitlines()):
        raw = raw.strip().strip("`").strip()
        if not raw.startswith("{"):
            continue
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if isinstance(d, dict) and (isinstance(d.get("try"), dict) or isinstance(d.get("dashboard"), dict) or d.get("cannot")):
            return d
    return None


# ---- the record: each run of a block, and the question's events

def _started(p, block: str, rung: str, model: str | None, question: str, by: str) -> str:
    return p.events.add("agent.started", item=block, source="ergostat", data={
        "trigger": "asked", "by": by, "kind": "ai" if rung in ("ai", "narrow-ai") else "program", "rung": qd.RUNGS[rung],
        **({"model": model} if model else {}), "asked": question})["id"]


def _ended(p, block: str, run: str, ok: bool, began: float, why: str | None, ai: dict | None = None) -> None:
    p.events.add("agent.ran" if ok else "agent.failed", item=block, source="ergostat", causedby=run, data={
        "exit": 0 if ok else 1, "seconds": round(time.monotonic() - began, 3), "note": None if ok else (why or "")[:300],
        **({"ai": ai} if ai else {})})


def asked(p, question: str, where: str, place: str, investigated: str, by: str) -> str:
    """A question asked: a new ``ergostat.question`` item; its id."""
    qid = f"{PROJECTION}/{uuid.uuid4().hex[:12]}"
    p.events.add(f"{PROJECTION}.asked", item=qid, source="ergostat", data={
        "question": question, "where": where[:300] or None, "place": place or None, "investigated": investigated or None,
        "by": by})
    return qid


# ---- the AI rungs: a conversation that ends in a dashboard, its panels each tested

def converse(live, p, spec, block: str, brief: str, question: str, system: str, bind: dict, window: float, by: str,
             model: str, daily: float | None, rung: str = "ai", turns_most: int = TURNS, rounds_most: int = ROUNDS,
             clock=time.monotonic) -> dict:
    """One AI block's answer: its run and session recorded, each call within ai-daily. ``{ok, title, panels, dropped,
    why, session, turns, cost_usd}``."""
    from ..numbers import modeller, modeller_spend
    start = clock()
    run = _started(p, block, rung, model, question, by)
    kept = qd.Kept(p, run, model, block)
    kept.started(question)
    convo = [("ergostat", brief)]
    kept.line("user", brief)
    usd, tokens, turns, rounds = 0.0, 0, 0, 0
    title, panels, dropped, why = "", [], [], "it gave no dashboard"
    try:
        while turns < turns_most:
            left = SECONDS - (clock() - start)
            if left < 5:
                why = f"its time ran out ({SECONDS:g} s)"
                break
            prompt = "\n\n".join(f"### {who}\n\n{t}" for who, t in convo) + "\n\n### you\n"
            box: list = []
            try:
                held = modeller_spend.held(p, PER_CALL, daily, by=block, keep=False) if daily is not None else None
                if held is not None:
                    with held as box:
                        r = modeller.call(prompt, model, timeout=left, budget=PER_CALL)
                        box.append({"usd": r.get("usd")})
                else:
                    r = modeller.call(prompt, model, timeout=left, budget=PER_CALL)
            except modeller_spend.Capped as e:
                why = f"no AI call: {e}"
                break
            turns += 1
            usd += float(r.get("usd") or 0.0)
            tokens += int(r.get("tokens_in") or 0) + int(r.get("tokens_out") or 0)
            if r.get("error"):
                kept.line("user", f"(the call failed: {r['error']})")
                why = f"the AI call failed: {r['error']}"
                break
            text = str(r.get("result") or "")
            kept.line("assistant", text or "(nothing)", {"input_tokens": int(r.get("tokens_in") or 0),
                                                          "output_tokens": int(r.get("tokens_out") or 0)})
            convo.append(("you", text))
            d = _said(text)
            if d is None:
                reply = "That was not one JSON line of try, dashboard or cannot. Answer with exactly one."
            elif d.get("cannot"):
                why = f"it says it cannot: {str(d['cannot'])[:300]}"
                break
            elif isinstance(d.get("try"), dict):
                t = d["try"]
                reply = "ergostat ran it: " + qd.shown(qd.run_query(live, p, str(t.get("source")), str(t.get("query") or ""),
                                                                    system, window, bind))
            else:
                rounds += 1
                x = d["dashboard"]
                given = list(x.get("panels") or [])[:MOST] if isinstance(x.get("panels"), list) else []
                title = str(x.get("title") or "").strip()[:120]
                passed, failed, said = [], [], []
                for n, y in enumerate(given, 1):
                    got, line = check_panel(live, p, y, system, window, bind)
                    name = (y.get("title") if isinstance(y, dict) else None) or f"panel {n}"
                    if got is None:
                        failed.append({"title": str(name)[:120], "why": line})
                        said.append(f"{n}. {name}: does not pass: {line}")
                    else:
                        passed.append(got)
                        said.append(f"{n}. {name}: passes ({line})")
                panels, dropped = passed, failed
                if not given:
                    why = "its dashboard had no panels"
                    reply = "That dashboard has no panels. Give two to eight."
                elif not failed or rounds >= rounds_most:
                    if passed:
                        kept.line("user", "ergostat ran every panel:\n" + "\n".join(said)
                                  + (f"\nKept {len(passed)}; {len(failed)} dropped." if failed else "\nAll kept."))
                        break
                    why = f"no panel of its {rounds} dashboards passed; the last: {failed[-1]['why']}"
                    kept.line("user", "ergostat ran every panel:\n" + "\n".join(said))
                    break
                else:
                    reply = ("ergostat ran every panel:\n" + "\n".join(said)
                             + "\nGive the whole dashboard again, those that do not pass fixed or left out.")
            kept.line("user", reply)
            convo.append(("ergostat", reply))
        else:
            if not panels:
                why = f"no dashboard passed in {turns_most} turns ({why})"
    except Exception as e:                           # recorded as failed, never left open
        why = f"{type(e).__name__}: {e}"
        panels = []
    ok = bool(panels)
    kept.ended(ok, usd, turns, json.dumps({"title": title, "panels": [x["title"] for x in panels]}) if ok else why)
    _ended(p, block, run, ok, start, why, {"cost_usd": round(usd, 6), "cost": "reported", "model": model, "turns": turns,
                                           "tokens": {"total": tokens}, "items": [kept.item]})
    return {"ok": ok, "title": title, "panels": panels, "dropped": dropped, "why": None if ok else why,
            "session": kept.item, "turns": turns, "cost_usd": round(usd, 6), "model": model}


def _ai(live, p, spec, a: dict) -> dict | None:
    """The AI rung: the page drafter drafts a whole dashboard."""
    model, daily = qd.ai_of(spec, "page-drafter")
    brief = _brief(spec, a["question"], a["system"], a["bind"], a["about"])
    return converse(live, p, spec, "page-drafter", brief, a["question"], a["system"], a["bind"], a["window"], a["by"],
                    model, daily)


RUNS = {"ai": _ai}


# ---- answering: the ladder

def answer(live, p, ask: dict, by: str = "owner") -> dict:
    """``ask``: ``{question | investigate, of?, after?, fresh?, system?, bind?, where?, place?, window?}``: a new
    question (or, with ``of``, a regeneration of that question, from the rung above ``after``; ``fresh``: the AI rung
    only, "Draft new"). The lowest rung whose block the model declares and that can answer does. Returns ``{ok, of,
    question, rung, rung_words, block, title, panels, dropped, ...}``, or ``{ok: false, error, of, ...}``. Raises
    qd.Off (no rung: pages off, or AI off and no lower rung) or Refused (nothing asked) before anything is recorded."""
    spec = getattr(p.model, "spec", None)
    if spec is None:
        raise Refused("the model is an ergostat.toml: answering with a page reads an ergostat.yaml model")
    blocks = getattr(spec, "blocks", None) or {}
    ladder = [(r, b) for r, b in LADDER if b in blocks]
    if not ladder:
        qd.ai_of(spec, "page-drafter")               # (raises Off with the words to say)
        raise qd.Off("Pages are off in this project: pages: ask turns them on (uses: modelling: with: {pages: ask})")
    system = str(ask.get("system") or "")
    bind = {k: str(v) for k, v in (ask.get("bind") or {}).items() if k in WORDS and isinstance(v, (str, int)) and str(v)} \
        if isinstance(ask.get("bind"), dict) else {}
    window = float(ask.get("window") or 21600)
    item = str(ask.get("investigate") or "")
    if item and not (item.startswith("ergostat.inbox/") or item.startswith("ergostat.goal/")):
        raise Refused("only an Inbox entry (ergostat.inbox/...) or a goal (ergostat.goal/NAME) is investigated")
    about = ""
    if item:
        bind["item"] = item
        if item.startswith("ergostat.goal/"):
            bind["goal"] = item.split("/", 1)[1]
        question, about = investigation(live, p, item, bind, system, window)
    else:
        question = question_of(str(ask.get("question") or ""))
    if not question:
        raise Refused("no question: write what you want the page to answer")
    question = question[:500]
    place = place_of(item, str(ask.get("place") or ""))
    of = str(ask.get("of") or "")
    if of and not re.fullmatch(rf"{re.escape(PROJECTION)}/[0-9a-f]{{12}}", of):
        raise Refused(f"of: a question's id ({PROJECTION}/...)")
    regenerated = bool(of)
    order = [r for r, _ in LADDER]
    after = str(ask.get("after") or "")
    if ask.get("rung"):
        tried = [x for x in ladder if x[0] == ask["rung"]]
        if not tried:
            raise qd.Off(f"no block of this project answers at the rung {ask['rung']}")
    elif ask.get("fresh"):
        tried = [x for x in ladder if x[0] == "ai"] or ladder[-1:]
    elif regenerated and after in order:
        tried = [x for x in ladder if order.index(x[0]) > order.index(after)] or [x for x in ladder if x[0] == "ai"] or ladder[-1:]
    else:
        tried = ladder
    if not of:
        of = asked(p, question, str(ask.get("where") or ""), place, item, by)
    a = {"question": question, "system": system, "bind": bind, "window": window, "about": about, "by": by,
         "place": place, "of": of}
    got, rung, block, passed = None, None, None, []
    for r, b in tried:
        try:
            got = RUNS[r](live, p, spec, a)
        except qd.Off:
            got = None
        passed.append(r)
        if got is not None and got.get("ok"):
            rung, block = r, b
            break
    rung = rung or (passed[-1] if passed else tried[-1][0])
    block = block or dict(LADDER)[rung]
    got = got or {"ok": False, "why": "no rung could answer it", "panels": [], "dropped": []}
    ok = bool(got.get("ok"))
    panels = got.get("panels") or []
    p.events.add(f"{PROJECTION}.drafted", item=of, source="ergostat", data={
        "question": question, "rung": rung, "block": block, "title": got.get("title") or None,
        "panels": [x["title"] for x in panels], "dropped": [x["title"] for x in got.get("dropped") or []],
        "cost_usd": got.get("cost_usd") or 0.0, "drafts": 1, "regenerations": 1 if regenerated else 0,
        "regenerated": regenerated, "session": got.get("session"), "similar": (got.get("similar") or {}).get("of"),
        "failed": None if ok else str(got.get("why") or "")[:300]})
    base = {"of": of, "question": question, "place": place, "rung": rung, "rung_words": qd.RUNGS[rung], "block": block,
            "higher": any(order.index(r) > order.index(rung) for r, _ in ladder), "session": got.get("session"),
            "turns": got.get("turns") or 0, "cost_usd": got.get("cost_usd") or 0.0}
    if not ok:
        return {"ok": False, "error": f"Nothing answered it with a page: {got.get('why')}", **base}
    note = got.get("note") or (f"only {len(panels)} panel passed" if len(panels) < LEAST else None)
    return {"ok": True, "title": got.get("title") or "", "panels": panels, "dropped": got.get("dropped") or [],
            "note": note, "similar": got.get("similar"), "said": got.get("said"), **base}


def kept(p, ask: dict, by: str = "owner") -> dict:
    """The owner saved the page for a question (``{of, level, panels, rung?}``): ``ergostat.question.kept``, at that level
    (``item``: for this item only; ``one``: where this page's Save writes; ``every``: every such page in the project;
    ``new``: a new dashboard), with the panels kept (each as saved) and the rung that drafted them, ``person`` when the
    owner changed them by hand."""
    of, level = str(ask.get("of") or ""), str(ask.get("level") or "")
    if not re.fullmatch(rf"{re.escape(PROJECTION)}/[0-9a-f]{{12}}", of) or level not in LEVELS:
        raise Refused(f"kept: of (a question's id) and a level, one of {', '.join(LEVELS)}")
    panels = [x for x in (ask.get("panels") or []) if isinstance(x, dict)][:24] if isinstance(ask.get("panels"), list) else []
    rung = str(ask.get("rung") or "")
    ev = p.events.add(f"{PROJECTION}.kept", item=of, source="ergostat", data={
        "level": level, "kept": panels, "rung": rung if rung in qd.RUNGS else "person",
        "where": str(ask.get("where") or "")[:300] or None, "by": by})
    return {"ok": True, "of": of, "id": ev["id"]}


def dropped(p, ask: dict, by: str = "owner") -> dict:
    """The owner left the page for a question unsaved (``{of}``): ``ergostat.question.dropped``."""
    of = str(ask.get("of") or "")
    if not re.fullmatch(rf"{re.escape(PROJECTION)}/[0-9a-f]{{12}}", of):
        raise Refused("dropped: of, a question's id")
    ev = p.events.add(f"{PROJECTION}.dropped", item=of, source="ergostat", data={"by": by})
    return {"ok": True, "of": of, "id": ev["id"]}


def post(live, path: str, body: bytes, window: float) -> tuple[int, dict]:
    """``POST /api/page/draft`` (``answer``: 200, one that failed too; 409 with ``off`` when nothing can answer; 400 when
    nothing is asked), ``/api/page/kept`` (``kept``) and ``/api/page/dropped`` (``dropped``)."""
    from ..webaccess import who
    try:
        ask = json.loads(body or b"null")
    except (ValueError, RecursionError):
        return 400, {"error": "the request is not JSON"}
    if not isinstance(ask, dict):
        return 400, {"error": "the request is {question | investigate, of, after, fresh, system, bind, where, place}"}
    p = live.get()
    try:
        if path == "page/kept":
            return 200, kept(p, ask, by=who())
        if path == "page/dropped":
            return 200, dropped(p, ask, by=who())
        return 200, answer(live, p, {**ask, "window": ask.get("window") or window}, by=who())
    except qd.Off as e:
        return 409, {"error": str(e), "off": True}
    except qd.Refused as e:
        return 400, {"error": str(e)}
