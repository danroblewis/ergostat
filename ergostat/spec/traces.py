"""A block's trace (SPEC §9.1, *What a block did, and why*): one shape at every rung, for a run of an episodic block
(``ergostat.run``) and an episode of a continuous one (``ergostat.episode``, episodeitems.py):

- ``woke``: what woke it, a list of ``{what, value, link}`` (the event, the command and who gave it, the item it took,
  its schedule, a goal crossing, a restart's reason);
- ``saw``: its inputs as it read them, a map (its inputs' values, the goals it serves with their value and error, the
  item it took, the event's data), bounded (``clip``);
- ``did``: by rung, the only part that differs: a program's output (``output``: its head, tail, bytes and lines), a
  rule's evaluation (``conditions``: each term with its value, ``branch``, ``value``), narrow AI's ``prediction``,
  ``confidence`` and ``features``, an AI run's ``session``, a resident's ``turn``, a controller's ``before``, ``after``,
  ``law`` and ``state``, a daemon's ``log``;
- ``produced``: a list of ``{kind, what, count, link, verdict}``: the events it caused by type, the flows it moved,
  the commands it gave, its claims (their verdict filled as they are read: ``with_verdicts``), its proposals;
- ``effect``: the goal it serves, its value as the run began and as it ended (``before``, ``after``) and its status.

Everything is written on the events every run and episode writes already (a run's ``agent.started`` and ``agent.ran``,
an episode's own event), so a trace costs no event of its own, and is bounded per run: ``clip`` holds a value to
``MOST_BYTES`` of JSON, an output's head and tail to ``OUTPUT_LINES`` lines and ``OUTPUT_BYTES`` each. Reading one is
the run's two events by id (runitems.events_of), never the record."""

from __future__ import annotations

import json

SCHEMA = 1
MOST_BYTES = 2048            # a woke, saw, did or produced value's JSON, at most (clip)
MOST_ITEMS = 12              # a list's or a map's entries kept by clip
MOST_TEXT = 300              # a string's characters kept by clip
OUTPUT_LINES = 20            # a program's output: its first and last lines kept
OUTPUT_BYTES = 2000          # each of head and tail, at most
PRODUCED_TYPES = 12          # event types listed in produced, the most first
PRODUCED_ITEMS = 5           # items named per type


def clip(v, depth: int = 0, most: int = MOST_BYTES):
    """``v`` held to a bounded size: strings to ``MOST_TEXT``, lists and maps to ``MOST_ITEMS`` entries (the rest
    counted: ``"…": n more``), three levels deep; the whole to ``most`` bytes of JSON, cut further when over."""
    def go(x, d):
        if isinstance(x, str):
            return x if len(x) <= MOST_TEXT else x[:MOST_TEXT - 1] + "…"
        if isinstance(x, (int, float, bool)) or x is None:
            return x
        if d >= 3:
            return "…"
        if isinstance(x, dict):
            keys = list(x)[:MOST_ITEMS]
            out = {str(k): go(x[k], d + 1) for k in keys}
            if len(x) > len(keys):
                out["…"] = f"{len(x) - len(keys)} more"
            return out
        if isinstance(x, (list, tuple, set)):
            xs = list(x)
            out = [go(y, d + 1) for y in xs[:MOST_ITEMS]]
            if len(xs) > MOST_ITEMS:
                out.append(f"… {len(xs) - MOST_ITEMS} more")
            return out
        return go(str(x), d)
    out = go(v, depth)
    size = len(json.dumps(out, default=str))
    if size > most and isinstance(out, dict):           # (still too big: its largest entries said by size alone)
        for k in sorted(out, key=lambda k: -len(json.dumps(out[k], default=str))):
            out[k] = f"({len(json.dumps(out[k], default=str))} bytes, cut)"
            if len(json.dumps(out, default=str)) <= most:
                break
    elif size > most:
        out = f"({size} bytes, cut)"
    return out


# ---- woke and saw (a run's, written on its agent.started)

def woke_of(why: str, ctx: dict, cause: str | None, b=None) -> list[dict]:
    """What woke a run: a row each of its event, its command (and the run or decision that gave it), its item, its
    schedule or message; never empty (its trigger's word at least)."""
    out: list[dict] = []
    ev = ctx.get("event") if isinstance(ctx.get("event"), dict) else None
    if ev:
        out.append({"what": f"event {ev.get('type')}", "value": ev.get("item"), "link": ev.get("id")})
    cmd = ctx.get("command") if isinstance(ctx.get("command"), dict) else None
    if cmd and why in ("command", "step-test"):                  # (a command it had, but was not woken by: in saw)
        frm = cmd.get("from")
        out.append({"what": f"{frm} commanded it" if frm else "commanded", "value": cmd.get("amount"),
                    "link": cause if cause and not ev else None})
    it = ctx.get("item") if isinstance(ctx.get("item"), dict) else None
    if it and it.get("id"):
        out.append({"what": "took an item", "value": it.get("state"), "link": it.get("id")})
    if why in ("schedule", "cron", "every") and b is not None:
        out.append({"what": "its schedule", "value": b.cron or (f"every {b.every:g}s" if b.every else None),
                    "link": None})
    if not out:
        out.append({"what": why or "started", "value": None, "link": cause})
    return [clip(x) for x in out]


def saw_of(ctx: dict) -> dict:
    """What a run was given, bounded: its inputs' values, the goals it serves (value, error, status), the command, the
    item it took (its state and fields), the event's data, how many messages."""
    out: dict = {}
    if ctx.get("inputs"):
        out["inputs"] = ctx["inputs"]
    if ctx.get("goals"):
        out["goals"] = {g: {k: x.get(k) for k in ("value", "error", "status", "hold") if x.get(k) is not None}
                        for g, x in ctx["goals"].items() if isinstance(x, dict)}
    if isinstance(ctx.get("command"), dict):
        out["command"] = ctx["command"]
    it = ctx.get("item") if isinstance(ctx.get("item"), dict) else None
    if it:
        out["item"] = {k: it[k] for k in ("id", "state", "fields") if k in it}
    ev = ctx.get("event") if isinstance(ctx.get("event"), dict) else None
    if ev and ev.get("data"):
        out["event"] = ev["data"]
    if ctx.get("stale"):
        out["stale"] = ctx["stale"]
    if ctx.get("messages"):
        out["messages"] = len(ctx["messages"])
    return clip(out)


# ---- did (a run's, written on its end)

def output_of(head: str, tail: str, size: int, lines: int) -> dict | None:
    """A program's output as kept with its run: its first and last ``OUTPUT_LINES`` lines (each part at most
    ``OUTPUT_BYTES``), how many bytes and lines it wrote. None when it wrote nothing."""
    if not size:
        return None
    h = "\n".join(head.splitlines()[:OUTPUT_LINES])[:OUTPUT_BYTES]
    t = "\n".join(tail.splitlines()[-OUTPUT_LINES:])[-OUTPUT_BYTES:]
    whole = lines <= OUTPUT_LINES and size <= OUTPUT_BYTES
    return {"head": h, **({} if whole else {"tail": t}), "bytes": size, "lines": lines, "whole": whole}


def prediction_of(obj: dict) -> dict | None:
    """Narrow AI's report of a prediction, a line it prints: ``{"prediction": X, "confidence": 0.82, "features":
    {"petal width": 0.41, ...}}`` (features a map, or a list of ``[name, weight]`` or ``{feature, weight}``); its
    features the ``MOST_ITEMS`` heaviest, as ``{feature, weight}``. None for a line that is not one."""
    if not isinstance(obj, dict) or "prediction" not in obj:
        return None
    out = {"prediction": clip(obj["prediction"])}
    c = obj.get("confidence")
    if isinstance(c, (int, float)) and not isinstance(c, bool):
        out["confidence"] = float(c)
    fs = obj.get("features")
    rows = []
    if isinstance(fs, dict):
        rows = [(str(k), v) for k, v in fs.items()]
    elif isinstance(fs, list):
        for x in fs:
            if isinstance(x, dict) and "feature" in x:
                rows.append((str(x["feature"]), x.get("weight")))
            elif isinstance(x, (list, tuple)) and len(x) == 2:
                rows.append((str(x[0]), x[1]))
    rows = [(k, float(w)) for k, w in rows if isinstance(w, (int, float)) and not isinstance(w, bool)]
    if rows:
        rows.sort(key=lambda r: -abs(r[1]))
        out["features"] = [{"feature": k[:MOST_TEXT], "weight": w} for k, w in rows[:MOST_ITEMS]]
    return out


def produced_of(said) -> list[dict]:
    """What a run produced, from what it said (engine.Said): its events by type (the most first, a few items named),
    the flows it moved, the commands it gave, its claims (``verdict`` unchecked: filled as read), its proposals."""
    out: list[dict] = []
    by: dict[str, list] = {}
    for m in getattr(said, "made", []) or []:
        by.setdefault(str(m.get("type")), []).append(m.get("item"))
    n_events = (getattr(said, "counts", {}) or {}).get("events", 0)
    listed = sum(len(v) for v in by.values())
    for t, items in sorted(by.items(), key=lambda kv: -len(kv[1]))[:PRODUCED_TYPES]:
        named = [i for i in dict.fromkeys(items) if isinstance(i, str)]
        out.append({"kind": "event", "what": t, "count": len(items),
                    "link": named[0] if len(named) == 1 else None,
                    **({"items": named[:PRODUCED_ITEMS]} if named else {})})
    if n_events > listed:
        out.append({"kind": "event", "what": "(more events)", "count": n_events - listed, "link": None})
    for f, v in (getattr(said, "moved", {}) or {}).items():
        if v:
            out.append({"kind": "flow", "what": f"flow.{f}", "count": v, "link": None})
    for port, v in (getattr(said, "outs", {}) or {}).items():
        if not port.startswith("flow."):
            out.append({"kind": "command", "what": port, "count": v, "link": None})
    for c in getattr(said, "claims", []) or []:
        if isinstance(c, dict):
            out.append({"kind": "claim", "what": clip(c.get("says") or c.get("text") or ""), "count": 1,
                        "link": c.get("id"), "verdict": "unchecked"})
    for p in getattr(said, "proposals", []) or []:
        if isinstance(p, dict):
            out.append({"kind": "proposal", "what": clip(p.get("title") or p.get("why") or ""), "count": 1,
                        "link": p.get("id"), "verdict": p.get("status")})
    return out[:MOST_ITEMS * 3]


def effect_of(goals: dict, served: list[str], after: dict) -> dict | None:
    """The goal a run serves (the first), its value and status as it began (``goals``: its context's) and as it
    ended (``after``: goal -> {value, error, status})."""
    for g in served:
        b = goals.get(g) if isinstance(goals.get(g), dict) else {}
        a = after.get(g) or {}
        if b or a:
            return {"goal": g, "before": b.get("value"), "after": a.get("value"),
                    "error before": b.get("error"), "error after": a.get("error"),
                    "status before": b.get("status"), "status": a.get("status")}
    return None


def with_verdicts(events, produced) -> list:
    """``produced`` with each claim's verdict as its object says it now (one lookup of its newest event by item each)."""
    if not isinstance(produced, list):
        return produced
    out = []
    for x in produced:
        if isinstance(x, dict) and x.get("kind") == "claim" and isinstance(x.get("link"), str):
            try:
                got = events.query(n=1, item=x["link"])
            except Exception:                                # (unread: as written)
                got = []
            t = str(got[-1]["type"]) if got else ""
            state = t.rsplit(".", 1)[-1] if t.startswith("ergostat.claim.") else None
            x = {**x, "verdict": state if state and state != "made" else x.get("verdict")}
        out.append(x)
    return out


# ---- a built-in's evaluation (on a change of its decision only)

def evaluation(blk, seen: dict, before, v) -> dict:
    """What a built-in block did on a step that changed its decision: its inputs as it read them (``seen``), its state
    before and after, its law, and its rule's terms (``conditions``, an expression's each with its value) and the
    branch it took. Read from what it holds after the step and what it was given, never stepped again (a stateful
    block's step is not repeatable): worked out only on a change, so its cost is a change's, not a pass's."""
    did: dict = {"before": before, "after": v, "law": law_of(blk.b), "state": state_of(blk)}
    conds = conditions_of(blk, seen, v)
    if conds:
        did["conditions"] = conds
        branch = next((c.get("branch") for c in conds if c.get("branch")), None)
        if branch:
            did["branch"] = branch
    did["value"] = v
    return {"saw": clip(seen), "did": clip(did)}


def law_of(b) -> str:
    p = b.params or {}
    t = b.type
    if t == "onoff":
        return (f"on while {b.goal} is off" + (f", off at {p['until']}" if p.get("until") is not None else "")
                + (f"; min-on {p['min-on']:g}s" if isinstance(p.get("min-on"), (int, float)) and p["min-on"] else "")
                + (f"; min-off {p['min-off']:g}s" if isinstance(p.get("min-off"), (int, float)) and p["min-off"] else ""))
    if t == "compare":
        if p.get("above") is not None:
            return f"on above {p['above']}, off at {p.get('back-below', p['above'])} or below"
        return f"on below {p.get('below')}, off at {p.get('back-above', p.get('below'))} or above"
    if t == "proportional":
        return f"gain {p.get('gain')} × |error|" + (f", at most {p['max']}" if p.get("max") is not None else "")
    if t in ("integral", "anneal"):
        return (f"setting += {p.get('gain')} × error per step" if t == "integral"
                else f"× {p.get('cool')} per step, + {p.get('reheat')} per reheat")
    if t == "expr":
        return str(p.get("expr"))
    if t == "alarm":
        side = f"above {p['above']}" if p.get("above") is not None else f"below {p.get('below')}"
        return f"raised {side}" + (f" for {p['for']}s" if p.get("for") else "")
    if t == "timer":
        return f"1 after its input held {p.get('after')}s"
    if t == "select":
        return f"the {p.get('pick')} of its inputs"
    return t


def state_of(blk) -> dict:
    """What a built-in holds between steps: its output and since when; an integral's unrounded setting, the error it
    last stepped on and the count it last saw; a timer's start; a counter's count; a delay's queue length."""
    out: dict = {"output": blk.out, "since": blk.changed_at}
    for k in ("raw", "last_error", "seen", "since", "n", "held"):
        x = getattr(blk, k, None)
        if isinstance(x, (int, float)) and not isinstance(x, bool):
            out[{"raw": "setting", "last_error": "error", "seen": "count seen", "since": "on since",
                 "n": "count", "held": "held"}[k]] = x
    if hasattr(blk, "line"):
        out["queued"] = len(blk.line)
    return out


def conditions_of(blk, seen: dict, v) -> list[dict]:
    """A rule's terms, each with its value and the branch taken: an ``expr`` block's expression walked with the
    inputs it read (each comparison, boolean, call and conditional a row); a compare's, an onoff's and an alarm's
    test with its numbers."""
    b, p = blk.b, blk.b.params or {}
    if b.type == "expr" and getattr(blk, "tree", None) is not None:
        env = getattr(blk, "env", None)
        if not env or any(x is None for x in env.values()):
            return []
        return _expr_terms(blk.tree, env)
    if b.type == "compare":
        x = next(iter(seen.values()), None) if seen else None
        if p.get("above") is not None:
            return [{"term": f"x > {p['above']}", "value": x, "held": bool(x is not None and x > float(p["above"])),
                     "branch": "on" if v else "off"}]
        return [{"term": f"x < {p.get('below')}", "value": x,
                 "held": bool(x is not None and x < float(p.get("below"))), "branch": "on" if v else "off"}]
    if b.type == "onoff":
        rows = [{"term": f"goal {b.goal} off", "value": seen.get(f"goal.{b.goal}.off")}]
        y = next((x for k, x in seen.items() if not k.startswith("goal.")), None)
        if y is not None:
            rows.append({"term": "its measure", "value": y})
        rows[-1]["branch"] = "on" if v else "off"
        return rows
    if b.type == "alarm":
        return [{"term": law_of(b), "value": getattr(blk, "x", None), "branch": "raised" if v else "cleared"}]
    return []


def _expr_terms(tree, env: dict) -> list[dict]:
    """Each compound term of an expression, innermost first, with its value (blocks.eval_expr on that term alone)."""
    import ast

    from .blocks import eval_expr
    rows = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.Compare, ast.BoolOp, ast.Call, ast.IfExp, ast.BinOp)):
            try:
                val = eval_expr(ast.Expression(body=n), env)
            except Exception:                                  # (a term that fails alone: said so)
                val = None
            row = {"term": ast.unparse(n)[:MOST_TEXT], "value": val}
            if isinstance(n, ast.IfExp):
                try:
                    row["branch"] = "then" if eval_expr(ast.Expression(body=n.test), env) else "else"
                except Exception:
                    pass
            rows.append(row)
        if len(rows) >= MOST_ITEMS:
            break
    rows.reverse()                                             # (innermost first: the whole last)
    whole = ast.unparse(tree.body)[:MOST_TEXT]
    if rows and rows[-1]["term"] != whole:
        rows.append({"term": whole, "value": eval_expr(tree, env)})
    if rows:
        rows[-1]["branch"] = rows[-1].get("branch") or f"= {rows[-1]['value']:g}" if isinstance(rows[-1]["value"], (int, float)) else rows[-1].get("branch")
    return rows


# ---- a trace's parts in a line (a table's cells: runs and episodes)

def _json(v):
    if isinstance(v, str) and v[:1] in "[{":
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _num(v) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)


def woke_words(v) -> str | None:
    """What woke it, in a line: its first cause, its value beside it."""
    v = _json(v)
    if not isinstance(v, list) or not v or not isinstance(v[0], dict):
        return None
    x = v[0]
    val = x.get("value")
    more = f" (+{len(v) - 1})" if len(v) > 1 else ""
    return f"{x.get('what')}" + (f" {_num(val)}" if val is not None and not isinstance(val, (dict, list)) else "") + more


SAYS = ("says", "said", "summary", "answer", "decision", "why", "text")


def _says(v) -> str | None:
    """The words in a JSON line an agent printed (``{"status": {"says": ...}}``): its first ``says``-like string, else
    its scalar fields as ``key value``."""
    if isinstance(v, dict):
        for k in SAYS:
            if isinstance(v.get(k), str) and v[k].strip():
                return v[k]
        for x in v.values():
            if (got := _says(x)) is not None:
                return got
        flat = [f"{k} {x}" for k, x in v.items() if isinstance(x, str | int | float) and not isinstance(x, bool)]
        return ", ".join(flat) or None
    if isinstance(v, list):
        return next((g for x in v if (g := _says(x)) is not None), None)
    return None


def last_line(text, most: int = 200) -> str | None:
    """An agent's last line, readable in a row: a JSON line read for its words (never shown cut mid-JSON), and a long
    line cut at a word with an ellipsis."""
    lines = [x.strip() for x in str(text or "").splitlines() if x.strip()]
    if not lines:
        return None
    line = lines[-1]
    if line[:1] in "[{":
        try:
            line = _says(json.loads(line)) or line
        except ValueError:                           # (JSON cut before it reached us: its words, if any can be found)
            import re
            m = re.search(r'"(?:' + "|".join(SAYS) + r')"\s*:\s*"((?:[^"\\]|\\.)*)', line)
            pairs = re.findall(r'"(\w+)"\s*:\s*"([^"]*)"', line)  # (else its whole fields, never the cut one)
            if m:
                line = m.group(1).replace('\\"', '"')
            elif pairs:
                line = ", ".join(f"{k} {x}" for k, x in pairs)
    line = " ".join(line.split())
    if len(line) <= most:
        return line
    cut = line[:most - 1]
    return (cut[:cut.rfind(" ")] if " " in cut[most // 2:] else cut).rstrip(" ,;:") + "…"


def did_words(v, said=None) -> str | None:
    """What it did, in a line, by rung: a prediction, a rule's whole term and its value, a controller's move, a
    session, its output's last line (else what it said)."""
    v = _json(v)
    if isinstance(v, dict):
        if "prediction" in v:
            c = v.get("confidence")
            return f"predicted {_num(v['prediction'])}" + (f" ({c:.2f})" if isinstance(c, (int, float)) else "")
        last = v["conditions"][-1] if isinstance(v.get("conditions"), list) and v["conditions"] else None
        term = f"{last.get('term')} = {_num(last.get('value'))}" if isinstance(last, dict) else None
        if "after" in v and "before" in v:
            moved = f"{'–' if v.get('before') is None else _num(v['before'])} → {_num(v.get('after'))}"
            return f"{moved}: {term}" if term else moved
        if term:
            return term
        if v.get("decision"):
            return f"decided {v['decision']}"
        if v.get("turn") is not None:
            return f"turn {_num(v['turn'])}"
        if v.get("session"):
            return f"session {v['session']}"
        out = v.get("output") if isinstance(v.get("output"), dict) else None
        if out:
            if (got := last_line(out.get("tail") or out.get("head"))) is not None:
                return got
        if v.get("exit") is not None:
            return f"exited {_num(v['exit'])}"
    return last_line(said)


def produced_words(v) -> str | None:
    """What it produced, in a line: each kind's count, the most first."""
    v = _json(v)
    if not isinstance(v, list):
        return None
    parts = []
    for x in v[:6]:
        if isinstance(x, dict):
            n = x.get("count")
            parts.append(f"{_num(n)} {x.get('what')}" if isinstance(n, (int, float)) else str(x.get("what")))
    return ", ".join(parts) + (" …" if len(v) > 6 else "") if parts else None


# ---- read back: one run's or episode's trace, and a block's now and history

PARTS = ("woke", "saw", "did", "produced", "effect")
HISTORY_MOST = 50


def read(events, spec, id: str) -> dict | None:
    """One run's or episode's trace (``/api/trace?id=``): its five parts, its block, rung, outcome or kind, when, and
    its claims' verdicts as their objects say them now. From its own events by id (items.detail: a run's two, an
    episode's one), never the record. None for an id that is neither, or none kept."""
    from . import items as its
    from .episodeitems import EPISODE
    from .runitems import RUN
    if not isinstance(id, str) or not id.startswith((RUN + "/", EPISODE + "/")):
        return None
    d = its.detail(events, spec, id)
    if not d:
        return None
    f = d.get("fields") or {}
    run = id.startswith(RUN + "/")
    out = {"schema": SCHEMA, "id": id, "as": "run" if run else "episode", "block": f.get("block"),
           "rung": f.get("rung"), "state": d.get("state"),
           "outcome": f.get("outcome") if run else f.get("kind"),
           "started": f.get("started") if run else f.get("start"), "ended": f.get("ended"),
           "seconds": f.get("seconds"), "why": f.get("why") or f.get("note"),
           **{k: f.get(k) for k in PARTS}}
    out["produced"] = with_verdicts(events, out["produced"])
    if run:
        out["links"] = {k: f.get(k) for k in ("sessions", "item", "log", "cause") if f.get(k)}
        if not (out["did"] or {}).get("output") and f.get("said"):
            out["did"] = {**(out["did"] or {}), "said": f["said"]}
    return out


def of_block(events, spec, block: str, n: int = 20) -> dict:
    """A block's history, newest first (``/api/trace?block=``): its runs, or its episodes (a continuous block's: a
    built-in, a daemon), each a row of its trace's parts in a line, at most ``HISTORY_MOST``; ``now``: the newest (a
    run under way, or the episode it is in). From the item index's id range of the block: never the record."""
    from .episodeitems import EPISODE
    from .item_sets import ItemSet, select
    from .runitems import RUN
    b = (getattr(spec, "blocks", None) or {}).get(block)
    continuous = b is None or not b.machine or bool((b.params or {}).get("daemon")) and not (b.every or b.cron or b.on
                                                                                             or b.takes)
    n = max(1, min(int(n), HISTORY_MOST))
    rows: list[dict] = []
    for k in ((EPISODE,) if continuous else (RUN,)) + ((RUN,) if continuous and b is not None and b.machine else ()):
        got = select(events, spec, ItemSet(k, where={"block": [block]}), n=n)
        for r in got.get("items") or []:
            f = r.get("fields") or {}
            rows.append({"id": r["id"], "as": "run" if k == RUN else "episode", "state": r.get("state"),
                         "started": r.get("first"),
                         "ended": None if r.get("state") == "running" or k != RUN else r.get("last"),
                         "kind": f.get("kind") or f.get("outcome"), "why": f.get("why") or f.get("error"),
                         "woke": woke_words(f.get("woke")), "did": did_words(f.get("did"), f.get("said")),
                         "produced": produced_words(f.get("produced")) or f.get("moved")})
    rows.sort(key=lambda r: -(r["started"] or 0))
    for older, newer in zip(rows[1:], rows, strict=False):      # (an episode lasts till the next)
        if older["as"] == "episode" and older["ended"] is None:
            older["ended"] = newer["started"]
    return {"block": block, "history": "episodes" if continuous else "runs", "now": rows[0] if rows else None,
            "items": rows[:n]}
