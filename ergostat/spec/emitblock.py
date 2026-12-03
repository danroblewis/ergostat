"""A block that says one event, with no program (SPEC §9.3, *Saying an event*): ``emit:`` on a ``program`` block, in
place of ``run:``.

```yaml
blocks:
  re-evaluate:
    type: program
    takes: {projection: model, at: changed, to: [evaluating]}
    emit:
      event: model.re-evaluate          # the type it says
      item: key                         # optional: the item it is about (an expression); default below
      when: data.version != null        # optional: says nothing when this is false
      data:
        version: data.version           # each value an expression, or a literal (a number, a list, 'text')
        "[data.weight]": data.delta     # a field named by a value
        weights[data.weight]: data.delta   # a field of a map field, named by a value (fold it with merge())
  escalate:
    type: program
    on: {missed: accuracy-good}         # started by the goal's miss (its loop.off)
    emit: {event: model.escalate, item: "'model/current'", data: {error: data.error}}
```

- **What it reads.** ``data`` (a taken item's fields; the event's data, for an event or a goal's miss), ``key`` (the
  item, or the event's item: the goal, for a miss), ``state`` (a taken item's), ``type``, ``time`` and ``source`` (the
  event's), ``goals`` and ``inputs`` (as a program's input has them). ``param.NAME`` and ``goal.NAME.setpoint`` are
  the model's numbers, as anywhere.
- **Its item**: ``item:``, else the item it took, else the item of the event that started it. A goal's miss names no
  item: ``item:`` is needed then (``check``: ``bad-emit``).
- **One run, one event.** Worked out in ergostat's own process (no process starts), and recorded as if a program had
  printed ``{"event": TYPE, "item": ..., "data": {...}}``: its run (``agent.started`` / ``agent.ran``), its lease, its
  cause and its trigger's budget are a program block's. A key or value that cannot be worked out fails the run, saying
  which (a taken item is given back, counted, as for any failed run).
- **Its rung is a rule**: written in the model, run by ergostat."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

KEYS = {"event", "item", "data", "when"}
NAMES = ("data", "key", "state", "type", "time", "source", "goals", "inputs")
SEGMENT = re.compile(r"[A-Za-z0-9_-]+")


@dataclass
class Emitter:
    """An ``emit:`` compiled: the type, its item and condition (handlers.Value or None) and each data field's path
    (a text, or a Value for ``[expr]``) and value."""

    type: str
    item: object = None
    when: object = None
    data: list = field(default_factory=list)


def parse_key(key: str) -> list | None:
    """``a.b[expr].c`` as its parts: each a name, or ``("expr", text)``. None when it is not one."""
    out: list = []
    i, n = 0, len(key)
    while i < n:
        if key[i] == "[":
            depth, j = 1, i + 1
            while j < n and depth:
                depth += {"[": 1, "]": -1}.get(key[j], 0)
                j += 1
            if depth or j - 1 <= i + 1:
                return None
            out.append(("expr", key[i + 1:j - 1]))
            i = j
            if i < n and key[i] == ".":
                i += 1
                if i >= n:
                    return None
            continue
        m = SEGMENT.match(key, i)
        if m is None:
            return None
        out.append(m.group(0))
        i = m.end()
        if i < n and key[i] == ".":
            i += 1
            if i >= n or key[i] == "[":
                return None
        elif i < n and key[i] != "[":
            return None
    return out or None


def compile_block(c, m, what: str) -> Emitter | None:
    """``emit:`` checked and compiled (errors ``bad-emit``)."""
    from .handlers import BadExpr, compile_value
    from .triggers import OWN, TYPE, overlap
    raw = m.get("emit")
    at = m.at("emit") or m.where
    if not isinstance(raw, dict):
        c.err(f"{what}.emit: a map: event: (the type it says), data: (its fields), item: and when: (optional)", at,
              "bad-emit")
        return None
    c.keys(raw, KEYS, f"{what}.emit")
    for k in ("run", "daemon"):
        if m.get(k) is not None:
            c.err(f"{what}: emit: says its event itself; it has no {k}:", m.at(k), "bad-emit")
    t = raw.get("event")
    if not isinstance(t, str) or not TYPE.match(t) or t.endswith(".*"):
        c.err(f"{what}.emit.event: an event type (lowercase words joined by dots: model.re-evaluate)", at, "bad-emit")
        return None
    if any(overlap(t, x + "*") for x in OWN):
        c.err(f"{what}.emit.event: {t} is ergostat's own record ({', '.join(x + '*' for x in OWN)}): no block says it",
              at, "bad-emit")
        return None
    out = Emitter(t)

    def value(v, where: str):
        try:
            got = compile_value(v, {}, NAMES)
        except BadExpr as e:
            c.err(f"{what}.emit.{where}: {e}", at, "bad-emit")
            return None
        if got.call is not None and got.call != "set":
            c.err(f"{what}.emit.{where}: {got.call}() folds a field: an emit block says a value (set('text') or "
                  f"'text' for a text)", at, "bad-emit")
            return None
        return got
    for k in ("item", "when"):
        if raw.get(k) is not None:
            setattr(out, k, value(raw[k], k))
    on = m.get("on")
    if raw.get("item") is None and isinstance(on, dict) and on.get("missed") is not None:
        c.err(f"{what}.emit.item: a goal's miss names no item: say which item its event is about (item: "
              f"\"'model/current'\")", at, "bad-emit")
    data = raw.get("data") if raw.get("data") is not None else {}
    if not isinstance(data, dict):
        c.err(f"{what}.emit.data: a map of field: value (\"[data.name]\": a field named by a value)", at, "bad-emit")
        return out
    for k, v in data.items():
        parts = parse_key(str(k))
        if parts is None:
            c.err(f"{what}.emit.data: {k!r} is not a field: a name, a dotted path (a.b), or [expr] for a field named "
                  f"by a value (\"[data.weight]\", weights[data.weight])", at, "bad-emit")
            continue
        path = []
        for p in parts:
            if isinstance(p, tuple):
                p = value(p[1], f"data.{k}")
                if p is None:
                    break
            path.append(p)
        else:
            got = value(v, f"data.{k}")
            if got is not None:
                out.data.append((path, got))
    return out


def event(em: Emitter, ctx: dict, now: float) -> dict | None:
    """The event an emit block says for a run (``ctx``: its input), as a program's line; None when its ``when:`` is
    false. ValueError for a key or an item that cannot be worked out."""
    from .handlers import evaluate_strict
    it = ctx.get("item") if isinstance(ctx.get("item"), dict) else None
    ev = ctx.get("event") if isinstance(ctx.get("event"), dict) else None
    if it is not None:
        env = {"data": dict(it.get("fields") or {}), "key": it.get("id"), "state": it.get("state"), "time": now}
    elif ev is not None:
        env = {"data": dict(ev.get("data") or {}), "key": ev.get("item"), "type": ev.get("type"),
               "time": ev.get("time"), "source": ev.get("source")}
    else:
        env = {"data": {}, "time": now}
    env.update({"goals": ctx.get("goals") or {}, "inputs": ctx.get("inputs") or {}})
    if em.when is not None and not evaluate_strict(em.when, env):
        return None
    item = evaluate_strict(em.item, env) if em.item is not None else env.get("key")
    if not isinstance(item, str) or not item:
        raise ValueError(f"its item: {item!r} is not an item's id (say item:)")
    data: dict = {}
    for path, v in em.data:
        names = []
        for p in path:
            if not isinstance(p, str):
                p = evaluate_strict(p, env)
                if isinstance(p, bool) or not isinstance(p, (str, int, float)) or p == "":
                    raise ValueError(f"a field named by a value: {p!r} is no field's name")
                p = f"{p:g}" if isinstance(p, float) else str(p)
            names.append(p)
        at = data
        for p in names[:-1]:
            nxt = at.get(p)
            if not isinstance(nxt, dict):
                nxt = at[p] = {}
            at = nxt
        at[names[-1]] = evaluate_strict(v, env)
    return {"event": em.type, "item": item, "data": data}


def line(em: Emitter, ctx: dict, now: float) -> list[str]:
    """Its output: the one line a program would have printed (none when ``when:`` is false)."""
    got = event(em, ctx, now)
    return [json.dumps(got, default=str)] if got is not None else []
