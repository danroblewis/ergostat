"""What an ``ai`` session is told about the model it works in (the owner, 2026-12-05: "improve context by using the
system model: the agents can have the model query language explained to them, they can answer their own questions").

- ``guide``: a short guide to the model query, its examples written with the session's own block, goal, stock and
  materialization, for the read tool every ai session has (``mcp__actions__query``, actions/sees.py ``DEFAULT``);
- ``place``: the session's own place in the system, as model queries answer it when the session starts: what it fills,
  the goal it serves and that goal's loop, and what feeds and drains the stocks it touches. The queries are shown with
  their answers, so the session sees the language used on itself.

``for_block`` is both, given in the session's first context: a run's prompt (spec/engine.py), a resident's system
prompt (resident/wrapper.py). A block that says ``sees:`` without ``query`` is told neither. Only the model's structure
is read (never a reading), so a model version's text is worked out once (``CACHE``)."""

from __future__ import annotations

import json
import threading

TOOL = "mcp__actions__query"
MOST_GOALS = 2             # goals whose loop is shown
MOST_EDGES = 30            # edges shown of one answer
CACHE: dict = {}           # (state dir, block, model stamp) -> text
_LOCK = threading.Lock()

GUIDE = """
## The model you work in, and how to ask it

This control system is described by a model: stocks (what accumulates), flows (what moves a stock), goals (a stock
held at a setpoint), materializations (items folded from events, each in a state), and blocks (agents: a person, an AI,
a program, a rule) filling the roles of sensor (measures), controller (decides) and valve (acts). You can ask the model
yourself with the tool {tool}: read only, it never changes anything, so use it when you need to know how
your work connects to the rest. A model query starts with `all` and narrows it with steps after `|`:

{examples}
Parts are named kind.name (stock.x, flow.x, goal.x, block.x, valve.x, sensor.x, controller.x, materialization.x); kinds
can be tested with `where kind = ...`. `| as table` answers rows, `| as graph` the parts and their edges
(`a -> b (kind)`: flow, signal, information, fills, counts). The tool also takes source "sql" (the materializations'
tables), "promql" (the readings) or "events" (the record), and since (a window like 1h). An error says where the
query went wrong; fix it and ask again.
"""


def _q(name: str) -> str:
    import re
    return name if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.\-/:@]*", name or "") else json.dumps(name)


def examples(spec, block: str, goal: str | None, stock: str | None, materialization: str | None) -> list[tuple[str, str]]:
    """The guide's examples, each a query and what it answers, written with this block's own parts where it has them."""
    from .slices import start_for

    def w(ref: str) -> str:                  # (ergostat's own, modelling's: from ergostat, as all leaves them out)
        return start_for(spec, ref)
    out = [(f"{w('block.' + block)} | block {_q(block)} | as graph", "what you fill, and the parts you touch")]
    if goal:
        out.append((f"{w('goal.' + goal)} | goal {_q(goal)} | as graph", "a goal's control loop: its stock, sensor, controller, valves "
                                                         "and the flows of its stock"))
    if stock:
        out.append((f"{w('stock.' + stock)} | around stock.{_q(stock)} within 1 | as table", "a stock's neighbours: what feeds and drains "
                                                                          "it, who measures and acts on it"))
    out.append(("all | where kind = goal | as table", "every goal"))
    out.append(("all | where kind = block and rung = ai | as table", "every AI block (rung: person, ai, narrow-ai, "
                                                                      "decision, program, rule)"))
    if materialization:
        out.append((f"{w('materialization.' + materialization)} | materialization {_q(materialization)} | states", "a materialization's states: items in each now, stays, "
                                                                   "arrivals"))
        out.append((f"{w('materialization.' + materialization)} | materialization {_q(materialization)} | items | first 10", "its items, each with its state"))
    out.append((f"{w('block.' + block)} | block {_q(block)} | runs", "your recent runs: what woke each and what it did"))
    return out


def guide(spec, block: str, goal: str | None = None, stock: str | None = None, materialization: str | None = None) -> str:
    rows = examples(spec, block, goal, stock, materialization)
    text = "".join(f"  {q}\n      {what}\n" for q, what in rows)
    return GUIDE.format(tool=TOOL, examples=text)


# ---- its place


def goals_of(model, block: str) -> list[str]:
    """The goals a block serves: the goal of each controller it fills, and of each controller that sets a valve it
    fills, then what it says it affects (``affects: goal.X``)."""
    from .graph import graph_of
    g = graph_of(model)
    me = f"block.{block}"
    out: list[str] = []
    filled = [n for n, _ in g.neighbours(me, ("fills",), "out")]
    controllers = [n for n in filled if n.startswith("controller.")]
    for v in (n for n in filled if n.startswith("valve.")):
        controllers += [n for n, _ in g.neighbours(v, ("signal",), "in") if n.startswith("controller.")]
    for c in controllers:
        out += [n.split(".", 1)[1] for n, _ in g.neighbours(c, ("signal",), "in") if n.startswith("goal.")]
    spec = getattr(model, "spec", None)
    b = getattr(spec, "blocks", {}).get(block) if spec is not None else None
    aff = (b.params.get("affects") if b is not None else None) or []
    for a in [aff] if isinstance(aff, str) else aff:
        if isinstance(a, str) and a.startswith("goal."):
            out.append(a.split(".", 1)[1])
    goals = getattr(spec, "goals", {}) or {}
    return [x for x in dict.fromkeys(out) if x in goals]


def materialization_of(spec, b) -> str | None:
    """The materialization a block works on: what it takes, a resident's items, else none."""
    t = getattr(b, "takes", None)
    if t is not None and getattr(t, "kind", None):
        return t.kind
    r = getattr(b, "resident", None)
    return getattr(r, "materialization", None) if r is not None else None


def _edges(got: dict) -> list[tuple[str, str, str]]:
    e = got.get("edges") if isinstance(got.get("edges"), dict) else {}
    return list(zip(e.get("source") or [], e.get("target") or [], e.get("relation") or [], strict=False))


def place(p, b, ask) -> tuple[str, str | None, str | None]:
    """The block's place, as model queries answer it (``ask(text) -> answer``), with the goal and stock its guide's
    examples use."""
    spec = p.model.spec
    goals = goals_of(p.model, b.name)
    lines = ["", "## Your place in the system (model queries, answered when this session started)", ""]
    stocks: dict[str, tuple[list[str], list[str]]] = {}
    filled: list[str] = []
    from .slices import start_for
    asked = [(f"{start_for(spec, 'block.' + b.name)} | block {_q(b.name)} | as graph", None)]
    asked += [(f"{start_for(spec, 'goal.' + g)} | goal {_q(g)} | as graph", g) for g in goals[:MOST_GOALS]]
    if not goals:
        asked.append((f"{start_for(spec, 'block.' + b.name)} | around block.{_q(b.name)} within 1 | as graph", None))
    for text, goal in asked:
        got = ask(text)
        if got.get("error"):
            lines += [f"> {text}", f"  (no answer: {str(got['error'])[:200]})"]
            continue
        es = _edges(got)
        lines.append(f"> {text}")
        lines += [f"  {a} -> {t} ({k})" for a, t, k in es[:MOST_EDGES]]
        if len(es) > MOST_EDGES:
            lines.append(f"  ... and {len(es) - MOST_EDGES} more edges (ask it to see them all)")
        if not es:
            lines.append("  (no edges)")
        for a, t, k in es:
            if k == "fills" and a == f"block.{b.name}":
                filled.append(t)
            if k != "flow":
                continue
            if t.startswith("stock."):
                stocks.setdefault(t.split(".", 1)[1], ([], []))[0].append(a.split(".", 1)[1])
            elif a.startswith("stock."):
                stocks.setdefault(a.split(".", 1)[1], ([], []))[1].append(t.split(".", 1)[1])
    from .graph import graph_of
    g = graph_of(p.model)
    words = []
    if filled:
        words.append("You fill " + ", ".join(dict.fromkeys(filled)) + ".")
    for v in dict.fromkeys(x for x in filled if x.startswith("valve.")):   # each valve's flow, and the stock it moves
        for fl, _ in g.neighbours(v, ("signal",), "out"):
            ins = [n for n, _ in g.neighbours(fl, ("flow",), "out") if n.startswith("stock.")]
            outs = [n for n, _ in g.neighbours(fl, ("flow",), "in") if n.startswith("stock.")]
            moves = [f"into {x}" for x in ins] + [f"out of {x}" for x in outs]
            words.append(f"{v} sets {fl}" + (f" ({', '.join(moves)})" if moves else "") + ".")
            for x in ins:
                stocks.setdefault(x.split(".", 1)[1], ([], []))[0].append(fl.split(".", 1)[1])
            for x in outs:
                stocks.setdefault(x.split(".", 1)[1], ([], []))[1].append(fl.split(".", 1)[1])
    for gl in goals[:MOST_GOALS]:
        gd = spec.goals.get(gl)
        of = getattr(gd, "of", None)                 # its stock, from the model itself: said whether or not the
        if of is not None and getattr(of, "kind", None) == "stock":   # goal's query was answered
            stocks.setdefault(of.name, ([], []))
        words.append(f"goal.{gl} holds {getattr(gd, 'of', '?')} at {getattr(gd, 'hold', '?')}"
                     + (f" ({gd.description})" if getattr(gd, "description", "") else "") + ".")
    if not goals:
        words.append("No goal's loop has you in it.")
    for st in stocks:                                # (every flow of it, not only those the answers above showed)
        feeds = [n.split(".", 1)[1] for n, _ in g.neighbours(f"stock.{st}", ("flow",), "in")]
        drains = [n.split(".", 1)[1] for n, _ in g.neighbours(f"stock.{st}", ("flow",), "out")]
        words.append(f"stock.{st} is fed by {', '.join(dict.fromkeys(feeds)) or 'nothing'} and drained by "
                     f"{', '.join(dict.fromkeys(drains)) or 'nothing'}.")
    if words:
        lines += ["", "In words:"] + [f"- {w}" for w in words]
    goal = goals[0] if goals else (next(iter(spec.goals), None) if getattr(spec, "goals", None) else None)
    stock = next(iter(stocks), None)
    of = getattr(spec.goals.get(goal), "of", None) if goal else None
    if stock is None and of is not None and getattr(of, "kind", None) == "stock":
        stock = of.name
    return "\n".join(lines) + "\n", goal, stock


def asker(p):
    """Model queries asked of ``p`` as the session's own tool asks them (query.drafter.run_query), read only."""
    from ..query.drafter import run_query
    from ..web.server import Live
    live = Live(p)
    return lambda text: run_query(live, p, "model", text, "", 3600)


def serves_query(b) -> bool:
    """Whether a block's sessions are given the model query: by default, or by its ``sees:``."""
    from ..actions import sees
    raw = b.params.get("sees")
    return "query" in (sees.default(raw) or sees.names(raw))


def for_block(p, b) -> str:
    """The guide and the block's place, for a session's first context; empty when its sessions have no model query.
    Never raises: a session starts without it rather than not at all."""
    if getattr(b, "type", None) != "ai" or not serves_query(b):
        return ""
    try:
        from .. import model as mdl
        key = (str(p.dir), b.name, mdl.stamp(p.model))
        with _LOCK:
            got = CACHE.get(key)
        if got is not None:
            return got
        where, goal, stock = place(p, b, asker(p))
        text = guide(p.model.spec, b.name, goal, stock, materialization_of(p.model.spec, b)) + where
        with _LOCK:
            if len(CACHE) > 256:
                CACHE.clear()
            CACHE[key] = text
        return text
    except Exception as e:                       # (said, not raised: the session goes on without it)
        return f"\n## The model you work in\n\n(its summary could not be worked out: {type(e).__name__}: {e})\n"
