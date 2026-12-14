"""An emit block, an *event rule* (SPEC §9.3, *Saying an event*): ``type: emit``, a block that says one event, with no
program: an event (or a taken item, or a goal's miss) in, one event out, worked out by ergostat. Its rung is always a
rule. The old form, ``type: program`` with ``emit:`` and no ``run:``, is still read, with a note (``emit-block-type``),
and ``old_forms`` / ``migrate`` rewrite it (``ergostat check --migrate-queries --write``).

```yaml
blocks:
  re-evaluate:
    type: emit
    takes: {materialization: model, at: changed, to: [evaluating]}
    emit:
      event: model.re-evaluate          # the type it says
      item: key                         # optional: the item it is about (an expression); default below
      when: data.version != null        # optional: says nothing when this is false
      data:
        version: data.version           # each value an expression, or a literal (a number, a list, 'text')
        "[data.weight]": data.delta     # a field named by a value
        weights[data.weight]: data.delta   # a field of a map field, named by a value (fold it with merge())
  escalate:
    type: emit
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
  cause and its trigger's budget are a machine block's, as a program's. A key or value that cannot be worked out fails the run, saying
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
    for k in ("run", "daemon") if m.get("type") == "program" else ():   # (type: emit refuses them by name: compile.py)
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


def event(em: Emitter, ctx: dict, now: float, trace: dict | None = None) -> dict | None:
    """The event an emit block says for a run (``ctx``: its input), as a program's line; None when its ``when:`` is
    false. ValueError for a key or an item that cannot be worked out. ``trace``, given, gets the rule's evaluation (a
    run's ``did``, spec/traces.py): ``conditions`` (its ``when:`` and its value), ``branch`` (said or silent) and
    ``value`` (the event it said)."""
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
    if em.when is not None:
        held = bool(evaluate_strict(em.when, env))
        if trace is not None:
            trace["conditions"] = [{"term": f"when: {em.when.text}", "value": held}]
        if not held:
            if trace is not None:
                trace["branch"] = "silent"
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
    if trace is not None:
        trace.update({"branch": "said", "value": {"event": em.type, "item": item, "data": data}})
    return {"event": em.type, "item": item, "data": data}


def line(em: Emitter, ctx: dict, now: float, trace: dict | None = None) -> list[str]:
    """Its output: the one line a program would have printed (none when ``when:`` is false)."""
    got = event(em, ctx, now, trace)
    return [json.dumps(got, default=str)] if got is not None else []


# ---- the old forms' migration: ``type: program`` with ``emit:`` and no ``run:`` → ``type: emit``; the built-in
# ``type: budget`` → ``type: error-budget`` (docs/proposals/block-type-names.md §7)

OLD_TYPES = {"emit-block-type": ("program", "emit", "an emit block"),
             "budget-block-type": ("budget", "error-budget", "an error budget")}   # check's note → (old, new, what)


def type_word(word: str) -> re.Pattern:
    return re.compile(r"(\btype:\s*)(['\"]?)" + re.escape(word) + r"\2(?=\s*(?:[,}#]|$))")


TYPE_PROGRAM = type_word("program")


@dataclass
class OldForm:
    """A block written in the old form: its name, and the file and line of its ``type:``."""

    block: str
    file: object
    line: int
    written: bool = False
    why_not: str = ""
    old: str = "program"
    new: str = "emit"
    what: str = "an emit block"


def old_forms(problems) -> list[OldForm]:
    """The blocks ``check`` noted as an old form (``emit-block-type``, ``budget-block-type``), where their ``type:`` is
    written."""
    return [OldForm(p.about.removeprefix("block."), p.where.file, p.where.line, False, "", *OLD_TYPES[p.code])
            for p in problems if p.code in OLD_TYPES and p.where is not None]


def migrate(found: list[OldForm], files, write: bool = False) -> list[OldForm]:
    """Each old form's ``type: program`` rewritten as ``type: emit`` (``budget`` as ``error-budget``) on its line, in ``files`` only (the model's own,
    never a template it uses); with ``write``, the files written."""
    from pathlib import Path
    mine = {Path(f).resolve() for f in files}
    texts: dict = {}
    for x in found:
        f = Path(x.file).resolve()
        if f not in mine:
            x.why_not = "in a file the model uses, not its own: rewrite it there"
            continue
        if f not in texts:
            texts[f] = f.read_text(encoding="utf-8").split("\n")
        lines = texts[f]
        i = x.line - 1
        got = type_word(x.old).subn(r"\g<1>\g<2>" + x.new + r"\g<2>", lines[i], count=1) if 0 <= i < len(lines) else (None, 0)
        if not got[1]:
            x.why_not = f"its type: is not written as type: {x.old} on one line: rewrite it by hand"
            continue
        lines[i] = got[0]
        x.written = write
    if write:
        for f, lines in texts.items():
            f.write_text("\n".join(lines), encoding="utf-8")
    return found
