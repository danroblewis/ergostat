"""The query drafter (the owner, 2026-11-30: "if I just type a comment in the text box ... !!make, then it figures out
which source to use and makes a query for it, and the agent also tests the queries, and it sets the panel kind as
well"): a `#` comment line in a query box ending with ``!!make``, run, is handed to an AI agent that drafts the query.

It is an agent held to the discipline of any other (invariants 3, 4, 6, 12):

- **asked, never of its own accord**: it runs only when the owner runs a box holding such a line
  (``POST /api/query/draft``, the Query page and the panel editor);
- **its rung**: an AI agent (rung 1), said on the page beside what it drafted;
- **recorded**: its run is a run of its own (``agent.started`` and ``agent.ran`` about ``query-drafter``, so its cost
  is in the costs like any block's), and its conversation a session (``session/query-drafter-TAG``: ``session.started``,
  its transcript in the state directory as Claude Code's lines, each recorded as a ``claude.*`` event, then
  ``session.ran`` or ``session.failed`` with its cost);
- **bounded**: at most ``TURNS`` calls, ``SECONDS`` in all, each call capped at ``PER_CALL`` dollars, and each counted
  against modelling's ``ai-daily`` (``modeller_spend.held``), none starting past it;
- **through no valve**: the model is called with no tools (``modeller.call``); it reads only by asking ergostat to run a
  query, which ergostat asks of its own read-only sources as the Query page does (``engine.answer``), and shows it the
  first ``ROWS`` rows. It never writes the model.

Its draft is tested: each is run, and kept only when it answers without error in a shape its kind draws (``draws``,
the page's ``lib/pivot.ts`` ``cannot`` for the kinds offered); otherwise it is told why and tries again, ``DRAFTS`` times
at most. With AI off (modelling's ``ai: false``, or no modelling) it says so and nothing runs. ``$ERGOSTAT_AI`` names
the command called in place of ``claude -p``, as for every other AI call (the tests' scripted stand-in)."""

from __future__ import annotations

import base64
import json
import re
import time
import uuid
from pathlib import Path

AGENT = "query-drafter"
RUNG = "AI agent (rung 1)"
RUNGS = {"rule": "rule (rung 5)", "program": "program (rung 4)", "narrow-ai": "narrow AI agent (rung 2)",
         "ai": RUNG, "person": "person (rung 0)"}
MAKE = re.compile(r"^[ \t]*#(.*?)!!make[ \t]*$", re.M)
TURNS = 6                    # calls in one draft, at most
DRAFTS = 3                   # drafts that fail their check before it gives up
SECONDS = 240.0              # one draft's time, in all
PER_CALL = 0.25              # dollars one call may spend (its --max-budget-usd, and its reservation of ai-daily)
ROWS = 20                    # rows of an answer shown to it
CELL = 120                   # characters of one value shown to it
SOURCES = ("model", "sql", "promql", "events")
KINDS = {                    # the kinds it may choose, and what each draws (lib/pivot.ts, the Design Bible 2.15)
    "table": "a table: any table, series or graph answer (which ones)",
    "stat": "one number, or a few: any table or series answer (how many now)",
    "bars": "bars: a table (a category and a number), series, or a distribution (which is biggest)",
    "time-chart": "lines over time: a series answer, or a table with a time column and a number (over time)",
    "distribution": "a histogram or box plot: a table with a number column, or `as distribution` (how spread, a histogram)",
    "xy": "a scatter: `as points`, or a table with two numbers",
    "heatmap": "a heatmap: `as points`, or a table with numbers",
    "graph": "nodes and edges: `as graph`",
    "log": "the record's events: an events query, or a model query ending `events | as log`",
    "spans": "lanes of time: a table with a lane (text), a start and an end column",
}
GENERAL = ("table", "stat", "bars", "time-chart", "xy", "distribution", "heatmap")


class Off(Exception):
    """No AI: said to the owner, and nothing runs."""


class Refused(Exception):
    """Not a draft request (no ``!!make`` line), or one that cannot be asked."""


def asked(text: str) -> tuple[str, str] | None:
    """The request a box's text makes (the words of its first ``# ... !!make`` line) and the comment as it stays in the
    box (that line without ``!!make``); None when it has none."""
    m = MAKE.search(text or "")
    if not m:
        return None
    words = m.group(1).strip()
    return words, ("# " + words) if words else "#"


def ai_of(spec, block: str = AGENT) -> tuple[str, float | None]:
    """The model ``block`` (a block of the modelling template: ``query-drafter``, ``page-drafter``, ``page-adapter``) is
    called with, and ``ai-daily``; raises Off with the words to say when the project has no such block (no AI, or for
    the page rungs, ``pages:`` not ``ask``)."""
    blocks = getattr(spec, "blocks", None) or {}
    b = blocks.get(block)
    if b is None:
        if any(x.type == "judge" for x in blocks.values()):
            if AGENT in blocks:
                raise Off("Pages are off in this project: pages: ask turns them on (uses: modelling: with: {pages: ask})")
            raise Off("AI is off in this project: ai: false")
        raise Off("AI is off in this project: it has no modelling with ai: true (uses: modelling: with: {ai: true})")
    m = re.search(r"--daily\s+([0-9.]+)", str(b.params.get("run") or "")) or \
        re.search(r"--daily\s+([0-9.]+)", str((blocks.get("modeller").params.get("run") if blocks.get("modeller") else "") or ""))
    return str(b.params.get("model") or "haiku"), float(m.group(1)) if m else None


TEMPLATE = Path(__file__).resolve().parent.parent / "library" / "templates" / "modelling"


def brief_of(spec, block: str, file: str) -> str:
    """The brief of ``block``: its ``prompt:`` (the modelling template's file), else the template's own ``file``."""
    b = (getattr(spec, "blocks", None) or {}).get(block)
    path = Path(str(b.params.get("prompt"))) if b is not None and b.params.get("prompt") else None
    return (path if path is not None and path.is_file() else TEMPLATE / file).read_text(encoding="utf-8")


# ---- what it is shown: the model's words, and an answer cut short

def model_words(spec) -> str:
    """The model as the drafter needs it: its systems, materializations (their states and fields), goals and parts."""
    out = []
    items = getattr(spec, "items", None) or {}
    for name, k in sorted(items.items()):
        states = [s for s in (getattr(k, "states", None) or [])]
        fields = list(dict.fromkeys([*(getattr(k, "declared", None) or {}), *(getattr(k, "show", None) or [])]))
        out.append(f"- materialization `{name}`" + (f" (system {k.system})" if getattr(k, "system", None) else "")
                   + (f": states {', '.join(map(str, states[:20]))}" if states else "")
                   + (f"; fields {', '.join(fields[:30])}" if fields else ""))
    for name, g in sorted((getattr(spec, "goals", None) or {}).items()):
        of = getattr(g, "of", None)
        out.append(f"- goal `{name}`" + (f" on {of.kind}.{of.name}" if of is not None and getattr(of, "kind", None) else "")
                   + (f" (system {g.system})" if getattr(g, "system", None) else ""))
    for kind in ("stocks", "flows", "auxiliaries"):
        names = sorted((getattr(spec, kind, None) or {}).keys())
        if names:
            out.append(f"- {kind}: {', '.join(names[:60])}")
    systems = sorted({getattr(x, "system", None) or "" for x in (getattr(spec, "blocks", None) or {}).values()} - {""})
    if systems:
        out.append(f"- systems: {', '.join(systems)}")
    return "\n".join(out) or "(the model is empty)"


def _kinds_words() -> str:
    from ..spec.dashboards import DRAW
    out = []
    for k, about in KINDS.items():
        opts = ", ".join(f"{o} ({DRAW[k][o][1][:70]})" for o in list(DRAW.get(k, {}))[:6])
        out.append(f"- `{k}`: {about}." + (f" Options: {opts}." if opts else ""))
    return "\n".join(out)


def brief(spec, request: str, system: str) -> str:
    text = brief_of(spec, AGENT, "query-drafter.md")
    text = text.replace("KINDS", _kinds_words(), 1).replace("MODEL", model_words(spec), 1)
    return (f"{text}\n## What the owner asked\n\n> {request}\n\n"
            + (f"The page's system is `{system}` (`$system` in a model query, `:system` in SQL).\n" if system
               else "The page has no system: start a model query from `all` or a system's name.\n"))


def _cell(v) -> str:
    s = v if isinstance(v, str) else json.dumps(v, default=str)
    return s if len(s) <= CELL else s[:CELL] + "…"


def shown(r: dict) -> str:
    """An answer as the drafter is told it: its error, or its shape, size, columns and first ``ROWS`` rows."""
    if r.get("error"):
        return f"error: {r['error']}"
    shape = r.get("shape") or ("series" if isinstance(r.get("series"), list) else "?")
    if shape == "log":
        evs = r.get("events") or []
        lines = [f"{_cell(e.get('type'))} item={_cell(e.get('item'))} source={_cell(e.get('source'))}" for e in evs[:ROWS]]
        return f"shape log, {len(evs)} events" + ("".join(f"\n  {x}" for x in lines))
    if isinstance(r.get("rows"), list) and isinstance(r.get("columns"), list):
        cols = [f"{c.get('name')} ({c.get('type') or '?'})" for c in r["columns"]]
        rows = [" | ".join(_cell(v) for v in (row if isinstance(row, list) else [row])) for row in r["rows"][:ROWS]]
        return (f"shape {shape}, {len(r['rows'])} rows; columns {', '.join(cols)}"
                + "".join(f"\n  {x}" for x in rows))
    if isinstance(r.get("series"), list):
        names = [_cell(s.get("name") or s.get("key") or "") for s in r["series"][:ROWS]]
        return f"shape {shape}, {len(r['series'])} series: {', '.join(names)}"
    if shape == "graph":
        return f"shape graph, {len(r.get('nodes') or [])} nodes, {len(r.get('edges') or [])} edges"
    return f"shape {shape}"


# ---- the check: a shape the kind draws (lib/pivot.ts cannot, for the kinds offered)

def _cols(r: dict) -> list[tuple[str, str]]:
    cols = r.get("columns") or []
    rows = r.get("rows") or []
    out = []
    for i, c in enumerate(cols):
        t = c.get("type")
        if t not in ("time", "number"):
            t = "text" if t is not None else ("number" if all(isinstance(x, list) and len(x) > i and
                                                              isinstance(x[i], (int, float)) for x in rows) else "text")
        out.append((str(c.get("name")), t))
    return out


def draws(kind: str, r: dict) -> str | None:
    """None when ``kind`` draws answer ``r``; else why not, in a sentence that says what it needs."""
    if r.get("error"):
        return f"it answered an error: {r['error']}"
    shape = r.get("shape")
    table = isinstance(r.get("rows"), list) and isinstance(r.get("columns"), list) and \
        (not isinstance(r.get("series"), list) or ((r.get("x") or {}).get("type") not in (None, "time")))
    series = isinstance(r.get("series"), list) and not (r.get("x") or {}).get("type")
    cols = _cols(r) if table else []
    if kind in GENERAL and table:
        if kind == "time-chart" and not (any(t == "time" or n == "time" for n, t in cols) and any(t == "number" for _, t in cols)):
            return "a time chart needs a time column and a number on each row (select ... as time), or a series"
        if kind in ("xy", "heatmap") and not any(t != "text" for _, t in cols):
            return f"a {kind} needs a number on each row"
        if kind == "distribution" and not any(t == "number" for _, t in cols):
            return "a distribution needs a number on each row: the values whose spread it draws"
        return None
    if kind in ("table", "stat"):
        ok = series or isinstance(r.get("series"), list) or shape in ("graph", "pivot")
    elif kind == "bars":
        ok = series or shape == "distribution"
    elif kind == "time-chart":
        ok = series or (isinstance(r.get("series"), list) and (r.get("x") or {}).get("type") == "time")
    elif kind == "distribution":
        ok = shape == "distribution"
    elif kind in ("xy", "heatmap"):
        ok = shape == "points"
    elif kind == "graph":
        ok = shape == "graph"
    elif kind == "log":
        ok = shape == "log"
    elif kind == "spans":
        names = {n for n, _ in cols}
        ok = table and {"start", "end"} <= names and any(t == "text" for _, t in cols)
    else:
        return f"{kind!r} is not a kind it may choose ({', '.join(KINDS)})"
    return None if ok else f"a {kind} panel cannot draw this answer ({shown(r).splitlines()[0]}); {KINDS[kind]}"


# ---- running a query, as the Query page asks it

def run_query(live, p, source: str, text: str, system: str, window: float, params: dict | None = None) -> dict:
    """``text`` asked of ``source`` as the Query page asks it (``GET /api/query``): ergostat's read-only sources,
    bounded in time and rows by the engine; the one answer, or its error. ``params``: the page's other words (``$item``,
    ``$goal`` ...: query/parse.py PARAMS), bound as the page binds them."""
    from .engine import answer
    from .parse import BadQuery
    if source not in SOURCES:
        return {"error": f"source {source!r} is not one of {', '.join(SOURCES)}"}
    if not isinstance(text, str) or not text.strip():
        return {"error": "the query is empty"}
    words = {k: v for k, v in {**(params or {}), "system": system or (params or {}).get("system")}.items() if v}
    q = {"id": "q", "source": source, "text": text, **({"params": words} if words and source != "promql" else {})}
    raw = base64.urlsafe_b64encode(json.dumps({"since": max(60, int(window)), "queries": [q]}).encode()).decode()
    try:
        return answer(live, p, raw)["results"][0]
    except BadQuery as e:
        return {"error": str(e)}
    except Exception as e:                           # one query's failure is told to it, never the draft's end
        return {"error": f"could not be answered ({type(e).__name__}: {e})"}


# ---- its answer

def said(text: str) -> dict | None:
    """The one JSON line of an answer (``try``, ``draft`` or ``cannot``), the last that reads as one."""
    for raw in reversed((text or "").splitlines()):
        raw = raw.strip().strip("`").strip()
        if not raw.startswith("{"):
            continue
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if isinstance(d, dict) and (isinstance(d.get("try"), dict) or isinstance(d.get("draft"), dict) or d.get("cannot")):
            return d
    return None


# ---- the session: its transcript as Claude Code's lines, each recorded as it is written

class Kept:
    """The drafter's session: an item ``session/query-drafter-TAG`` caused by its run, its transcript a file in the
    state directory (``sessions/``) in Claude Code's own lines, each recorded as the ``claude.*`` event the engine's
    transcript reader would make of it (the same id, so a later read records nothing new)."""

    def __init__(self, p, run: str, model: str, agent: str = AGENT):
        from ..session import display_path
        self.p, self.run, self.model, self.agent = p, run, model, agent
        self.item = f"session/{agent}-{run[:8]}"
        self.file = Path(p.dir) / "sessions" / f"{self.item.split('/', 1)[1]}.jsonl"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text("")
        self.shown = "file:" + display_path(self.file, p)
        self.sid, self.n, self.last, self.seen, self.began = str(uuid.uuid4()), 0, None, set(), time.time()

    def started(self, request: str) -> None:
        self.p.events.add("session.started", item=self.item, source=self.agent, causedby=self.run, data={
            "role": self.agent, "model": self.model, "started": self.began, "session_id": self.sid, "transcript": self.shown,
            "run": self.run, "block": self.agent, "rung": RUNG, "asked": request})

    def line(self, role: str, text: str, usage: dict | None = None) -> None:
        from ..transcripts import line_event
        uid = str(uuid.uuid4())
        msg: dict = {"role": role, "content": [{"type": "text", "text": text}] if role == "assistant" else text}
        if role == "assistant":
            msg.update(id=uid, model=self.model, **({"usage": usage} if usage else {}))
        raw = json.dumps({"type": role, "uuid": uid, "parentUuid": self.last, "sessionId": self.sid,
                          "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "Z", "message": msg})
        with open(self.file, "a", encoding="utf-8") as fh:
            fh.write(raw + "\n")
        self.n += 1
        self.last = uid
        ev = line_event(self.item, raw, self.n, self.shown[5:], self.seen, time.time())
        self.p.events.add(ev["type"], item=self.item, source=self.agent, causedby=ev.get("causedby"), at=ev["at"],
                          id=ev["id"], data=ev["data"])

    def ended(self, ok: bool, usd: float, turns: int, words: str) -> None:
        self.p.events.add("session.ran" if ok else "session.failed", item=self.item, source=self.agent, causedby=self.run, data={
            "model": self.model, "turns": turns, "seconds": round(time.time() - self.began, 1), "cost_usd": round(usd, 6),
            "lines": self.n, "truncated": False, "error": not ok, "said": words[-1500:]})


# ---- the draft

def draft(live, p, ask: dict, by: str = "owner", clock=time.monotonic) -> dict:
    """``ask``: ``{text, source?, kind?, system?, window?}``, the box's text holding a ``# ... !!make`` line. Returns
    ``{ok, source, query, kind, draw, text, why, session, rung, turns, cost_usd}`` (``text``: the box's text after it,
    the comment then the query), or ``{ok: false, error, session, ...}`` when no draft passed. Raises Off (AI off) or
    Refused (no request) before anything runs."""
    from ..numbers import modeller, modeller_spend
    spec = getattr(p.model, "spec", None)
    if spec is None:
        raise Refused("the model is an ergostat.toml: the query drafter reads an ergostat.yaml model")
    got = asked(str(ask.get("text") or ""))
    if got is None:
        raise Refused("no request: write a comment line ending with !!make (# a histogram of ... !!make)")
    request, comment = got
    if not request:
        raise Refused("the !!make line says nothing: write what you want to see before !!make")
    model, daily = ai_of(spec)
    system = str(ask.get("system") or "")
    window = float(ask.get("window") or 21600)
    start = clock()
    run = p.events.add("agent.started", item=AGENT, source="ergostat", data={
        "trigger": "asked", "by": by, "kind": "ai", "rung": RUNG, "model": model, "asked": request})["id"]
    kept = Kept(p, run, model)
    kept.started(request)
    convo = [("ergostat", brief(spec, request, system)
              + (f"\nThe box held a {ask['source']} query" + (f", drawn as {ask['kind']}" if ask.get("kind") else "")
                 + ": you may choose another source and kind.\n" if ask.get("source") in SOURCES else ""))]
    kept.line("user", convo[0][1])
    usd, tokens, turns, failed, out = 0.0, 0, 0, 0, None
    why = "it gave no draft"
    try:
        while turns < TURNS and failed < DRAFTS:
            left = SECONDS - (clock() - start)
            if left < 5:
                why = f"its time ran out ({SECONDS:g} s)"
                break
            prompt = "\n\n".join(f"### {who}\n\n{t}" for who, t in convo) + "\n\n### you\n"
            box: list = []
            try:
                held = modeller_spend.held(p, PER_CALL, daily, by=AGENT, keep=False) if daily is not None else None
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
            d = said(text)
            if d is None:
                reply = "That was not one JSON line of try, draft or cannot. Answer with exactly one."
            elif d.get("cannot"):
                why = f"it says it cannot: {str(d['cannot'])[:300]}"
                break
            elif isinstance(d.get("try"), dict):
                t = d["try"]
                reply = f"ergostat ran it: {shown(run_query(live, p, str(t.get('source')), str(t.get('query') or ''), system, window))}"
            else:
                x = d["draft"]
                src, q, kind = str(x.get("source")), str(x.get("query") or ""), str(x.get("kind") or "")
                res = run_query(live, p, src, q, system, window)
                no = draws(kind, res) if kind in KINDS else f"{kind!r} is not a kind it may choose ({', '.join(KINDS)})"
                if no is None:
                    from ..spec.dashboards import DRAW
                    draw = {k: v for k, v in (x.get("draw") or {}).items() if k in DRAW.get(kind, {})} \
                        if isinstance(x.get("draw"), dict) else {}
                    out = {"source": src, "query": q.strip(), "kind": kind, "draw": draw, "why": str(x.get("why") or "")[:300],
                           "answer": shown(res).splitlines()[0]}
                    kept.line("user", f"ergostat ran it and the {kind} draws it ({out['answer']}): kept.")
                    break
                failed += 1
                why = f"its last draft did not pass: {no}"
                reply = f"ergostat ran your draft: {shown(res)}\nIt does not pass: {no}. Try again."
            kept.line("user", reply)
            convo.append(("ergostat", reply))
        else:
            if out is None and failed >= DRAFTS:
                why = f"{DRAFTS} drafts did not pass; the last: {why.split(': ', 1)[-1]}"
            elif out is None:
                why = f"no draft passed in {TURNS} turns ({why})"
    except Exception as e:                           # recorded as failed, never left open
        why = f"{type(e).__name__}: {e}"
    ok = out is not None
    kept.ended(ok, usd, turns, json.dumps(out) if ok else why)
    p.events.add("agent.ran" if ok else "agent.failed", item=AGENT, source="ergostat", causedby=run, data={
        "exit": 0 if ok else 1, "seconds": round(clock() - start, 3), "note": None if ok else why[:300],
        "ai": {"cost_usd": round(usd, 6), "cost": "reported", "model": model, "turns": turns,
               "tokens": {"total": tokens}, "items": [kept.item]}})
    base = {"session": kept.item, "rung": RUNG, "turns": turns, "cost_usd": round(usd, 6), "model": model}
    if not ok:
        return {"ok": False, "error": f"The query drafter drafted nothing that runs: {why}", **base}
    return {"ok": True, **out, "text": f"{comment}\n{out['query']}", **base}


def post(live, body: bytes, window: float) -> tuple[int, dict]:
    """``POST /api/query/draft`` with ``{text, source?, kind?, system?}``: ``draft``'s answer (200, a draft that
    failed too, with why and its session), 409 with ``off`` when AI is off, 400 when there is no request."""
    from ..webaccess import who
    try:
        ask = json.loads(body or b"null")
    except (ValueError, RecursionError):
        return 400, {"error": "the request is not JSON"}
    if not isinstance(ask, dict) or not isinstance(ask.get("text"), str):
        return 400, {"error": "the request is {text, source, kind, system}"}
    p = live.get()
    try:
        return 200, draft(live, p, {**ask, "window": ask.get("window") or window}, by=who())
    except Off as e:
        return 409, {"error": str(e), "off": True}
    except Refused as e:
        return 400, {"error": str(e)}

