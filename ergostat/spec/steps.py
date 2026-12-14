"""A materialization's steps (docs/bible/proposals/model-query.md section 12, *Step names in the model*): which of its states
make up each step of its work and who fills it, in order, so the model names the steps a value stream draws and a
table says, never the page.

```yaml
materializations:
  ticket:
    steps:
      Triage: {states: [new], by: triager}
      Build: {queue: [ready], states: [building], by: builder}
      Review: {states: [reviewing], by: owner}

processes:                      # a materialization the model does not define (ergostat's own): its steps declared beside it
  modelling-stream:
    materialization: ergostat.unexplained
    steps:
      Draft: {queue: [unexplained], states: [sent-back], by: drafter}
```

Each step is a map of ``states`` (worked in), ``queue`` (waited in before it) and ``by`` (a block, or ``owner``); a
state belongs to at most one step. Checked once every block is known: an unknown state, a state in two steps, a
``by`` that names no block. The model query's ``states`` and ``items`` carry a ``step`` column from them, and its
process answer carries them for the value stream."""

from __future__ import annotations

from .ir import ProcessStep

STEP_KEYS = {"states", "queue", "by", "description"}
PROCESS_KEYS = {"materialization", "steps", "description", "system"}
OWNER = "owner"


def compile_steps(c, raw, states: list[str], what: str, at) -> list[ProcessStep]:
    """``steps:`` as written: a map of step name to ``{states, queue, by}``, in order; each state one of ``states``."""
    if raw is None:
        return []
    if not isinstance(raw, dict) or not raw:
        c.err(f"{what}: a map of each step's name to its states and who fills it "
              f"({{Draft: {{states: [drafting], by: drafter}}}})", at, "bad-steps")
        return []
    out: list[ProcessStep] = []
    seen: dict[str, str] = {}
    for name, m in raw.items():
        w = raw.at(name) if hasattr(raw, "at") else at
        if not isinstance(name, str) or not name.strip():
            c.err(f"{what}: {name!r} is not a step's name (a word: Draft)", w, "bad-steps")
            continue
        if not isinstance(m, dict):
            c.err(f"{what}.{name}: a map of states:, queue: and by:", w, "bad-steps")
            continue
        c.keys(m, STEP_KEYS, f"{what}.{name}")
        lists = {}
        for key in ("states", "queue"):
            v = m.get(key) or []
            v = [v] if isinstance(v, str) else v
            if not isinstance(v, list) or not all(isinstance(s, str) for s in v):
                c.err(f"{what}.{name}.{key}: a list of its states", w, "bad-steps")
                v = []
            for s in v:
                if s not in states:
                    c.err(f"{what}.{name}.{key}: {s!r} is not one of its states ({', '.join(states)})"
                          + c.suggest(s, states), w, "bad-steps")
                elif s in seen:
                    c.err(f"{what}.{name}.{key}: {s!r} is in step {seen[s]} already: a state is in one step", w,
                          "bad-steps")
                else:
                    seen[s] = name
            lists[key] = [s for s in v if s in states]
        if not lists["states"] and not lists["queue"]:
            c.err(f"{what}.{name}: names none of its states (states: [...])", w, "bad-steps")
            continue
        by = m.get("by")
        if by is not None and (not isinstance(by, str) or not by):
            c.err(f"{what}.{name}.by: the block that fills it, or owner", w, "bad-steps")
            by = None
        out.append(ProcessStep(name.strip(), lists["states"], lists["queue"], by))
    return out


def processes(c, spec) -> None:
    """Each ``processes:`` entry's steps, set on the materialization it names (one the model defines, or ergostat's own:
    ``ergostat.unexplained``). A materialization with steps of its own, or named by two, is an error."""
    owner: dict[str, str] = {k: "its own steps:" for k, x in spec.items.items() if x.steps}
    for name, m in (c.doc.sections.get("processes") or {}).items():
        what = f"process {name}"
        w = c.doc.defined.get(("processes", name))
        if not isinstance(m, dict):
            c.err(f"{what}: a map of materialization: and steps:", w, "bad-steps")
            continue
        c.keys(m, PROCESS_KEYS, what)
        k = m.get("materialization")
        if not isinstance(k, str) or k not in spec.items:
            c.err(f"{what}.materialization: {k!r} is not a materialization" + (c.suggest(k, spec.items) if isinstance(k, str) else ""),
                  m.at("materialization") or w, "unknown-ref")
            continue
        if k in owner:
            c.err(f"{what}: materialization {k} has steps already ({owner[k]})", m.at("materialization") or w, "bad-steps")
            continue
        kind = spec.items[k]
        kind.steps = compile_steps(c, m.get("steps"), list(kind.states), f"{what}.steps", m.at("steps") or w)
        if kind.steps:
            owner[k] = f"process {name}"


def check_steps(c, spec) -> None:
    """Once every block is known: each step's ``by`` names a block of the model, or the owner."""
    for k in spec.items.values():
        for s in k.steps:
            if s.by and s.by != OWNER and s.by not in spec.blocks:
                c.err(f"materialization {k.name}.steps.{s.name}.by: {s.by!r} is neither a block nor owner"
                      + c.suggest(s.by, spec.blocks), k.where, "unknown-ref")


def step_of(kind) -> dict[str, str]:
    """Each state's step's name, as the ``step`` column says it: a step's own states its name, its queue's ``before
    NAME`` (what waits for it)."""
    out: dict[str, str] = {}
    for s in getattr(kind, "steps", None) or ():
        for x in s.queue:
            out[x] = f"before {s.name}"
        for x in s.states:
            out[x] = s.name
    return out


def as_answer(kind) -> list[dict]:
    """A materialization's steps as the process answer carries them, the value stream's (processGrid.ts ``VsStep``)."""
    return [{"name": s.name, "states": list(s.states), "queue": list(s.queue), "who": s.by or "",
             "materialization": kind.name} for s in getattr(kind, "steps", None) or ()]
