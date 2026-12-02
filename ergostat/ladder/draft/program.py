"""A program drafted by modelling's AI tier for a decision-like role (docs/proposals/role-decomposition.md §2, the rung
table's **program**: "the AI tier writes a short Python program (standard library, stdin to output lines), the role's
prompt and 20 to 50 kept (input, output) pairs as its brief").

One call (``modeller.call``, no tools, within ``ai-daily``: ``modeller_spend.held``) writes the program; it is replayed
sandboxed on every kept input (``boxed.py``, ``replay.py``); one that agrees on fewer than ``SHARE`` of them is sent
back once more with the runs it got wrong, ``TRIES`` calls at most. What it writes is never run but sandboxed."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import weakref
from pathlib import Path

from . import boxed, replay
from .rule import fields, item_of, lines, outcome

SHARE = 0.9                   # the share of kept runs a program must agree on to be offered
TRIES = 3                     # calls, at most, for one role in one run of the drafter
PAIRS = 40                    # kept runs shown in the brief (20 to 50: the proposal)
BUDGET = 0.25                 # one call's reservation, dollars
TIMEOUT = 10.0                # one replayed run's time, seconds
CODE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.S)


def decision_like(kept: list[dict]) -> str | None:
    """Why a role is not decision-like (None when it is): a run drafted or asked for an action, or its outcomes do not
    repeat (free text, which a program cannot reproduce from its input)."""
    outs = [outcome(k.get("made") or {}, item_of(k.get("input") or {}), fields(k.get("input") or {})) for k in kept]
    if any(o is None for o in outs):
        return "its runs draft changes or ask for actions: not a decision a program can make"
    if len(set(outs)) > max(10, len(outs) // 4):
        return f"its runs made {len(set(outs))} different outcomes in {len(outs)}: free work, not a decision"
    return None


def _prompt_of(spec, b) -> str:
    prompt = str(b.params.get("prompt") or b.params.get("ask") or "")
    path = spec.root / prompt if prompt and "\n" not in prompt else None
    if path is not None and path.is_file():
        prompt = path.read_text(encoding="utf-8")
    return prompt.strip()[:4000]


def _shown(ctx: dict) -> dict:
    return {k: v for k, v in ctx.items() if k not in ("messages", "reviewer", "discovery")}


def brief(spec, b, kept: list[dict], misses: list[dict] | None = None) -> str:
    """What the AI is asked: the role, what it was asked to do, its runs (input, then the lines it printed), and, sent
    back, the runs the last program got wrong."""
    pairs = kept[-PAIRS:]
    shown = []
    for k in pairs:
        ctx = k.get("input") or {}
        fs = fields(ctx)
        o = json.loads(outcome(k.get("made") or {}, item_of(ctx), fs) or "{}")
        shown.append(json.dumps({"input": _shown(ctx), "printed": lines(o, item_of(ctx), fs)}, default=str)[:3000])
    out = [
        f"You are writing a program to replace the AI block `{b.name}` of an ergostat model, for the work it does.",
        "It reads one JSON object on standard input (the input below) and prints JSON lines on standard output, "
        "exactly what the block printed for that input: a decision line {\"decision\": WORD}, an output line "
        "{\"out\": NAME, \"value\": N} or {\"out\": \"flow.NAME\", \"moved\": N}, or an event line {\"event\": TYPE, "
        "\"item\": ID, \"data\": {...}}.",
        "Rules: Python 3, the standard library only; no network, no files, no subprocesses, no randomness, no clock; "
        "deterministic; short and readable (the owner will read it). Answer with the program alone, in one "
        "```python block.",
        "",
        f"What the block was asked to do:\n{_prompt_of(spec, b) or '(no prompt)'}",
        "",
        f"Its outputs: {', '.join(str(r) for r in b.targets()) or 'none'}" +
        (f"; the events it may emit: {', '.join(b.on.emits)}" if b.on is not None and b.on.emits else ""),
        "",
        f"Its last {len(pairs)} runs, each its input and what it printed:",
        *shown,
    ]
    if misses:
        out += ["", "Your last program got these runs wrong (its input, what the block printed, what yours made, and "
                    "how they differ). Write it again:",
                *(json.dumps({"input": _shown(m["input"]), "block made": m["role"], "yours made": m["candidate"],
                              "differs": m["how"]}, default=str)[:3000] for m in misses)]
    return "\n".join(out)


def code_of(text: str) -> str | None:
    m = CODE.search(text or "")
    code = (m.group(1) if m else text or "").strip()
    return code + "\n" if code and ("print" in code) else None


def runner(code: str):
    """``decide(ctx)`` → the program's lines, run sandboxed on ``ctx``."""
    d = Path(tempfile.mkdtemp(prefix="ergostat-draft-"))
    f = d / "program.py"
    f.write_text(code, encoding="utf-8")

    def decide(ctx: dict) -> list[dict]:
        got = boxed.run(f, json.dumps(ctx, default=str), TIMEOUT)
        if got.timed_out:
            raise TimeoutError(f"stopped after {TIMEOUT:g}s")
        if got.exit not in (0, None):
            raise RuntimeError(f"exited {got.exit}: {got.stderr.strip()[-200:]}")
        return replay.parsed(got.stdout)
    weakref.finalize(decide, shutil.rmtree, d, True)     # (its folder goes with it: never left behind)
    return decide


def draft(p, spec, b, kept: list[dict], model: str, daily: float, by: str, on_call=None) -> dict:
    """The program drafted and replayed: ``{"code", "replay", "tries", "cost"}`` (``code`` None when none agreed well
    enough; ``capped``, ``why`` said)."""
    from ...numbers import modeller as md
    from ...numbers import modeller_spend as sp
    out: dict = {"code": None, "replay": None, "tries": 0, "cost": 0.0}
    no = boxed.available()
    if no:
        return {**out, "why": f"a drafted program runs only sandboxed: {no}"}
    misses = None
    for _ in range(TRIES):
        text = brief(spec, b, kept, misses)
        try:
            with sp.held(p, BUDGET, daily, by=by) as box:
                got = md.call(text, model, 300.0, budget=BUDGET, cwd=str(spec.root))   # (tools off)
                box.append(got)
        except sp.Capped as e:
            return {**out, "capped": str(e), "why": str(e)}
        out["tries"] += 1
        out["cost"] += float(got.get("usd") or 0.0)
        if on_call is not None:
            on_call(got)
        if got.get("error"):
            return {**out, "why": f"the call failed: {got['error']}"[:300]}
        code = code_of(got.get("result") or "")
        if code is None:
            misses, out["why"] = None, "it answered with no program"
            continue
        r = replay.replay(b, kept, runner(code))
        out["replay"], out["last"] = r, code
        if r["share"] is not None and r["share"] >= SHARE:
            return {**out, "code": code}
        misses, out["why"] = r["misses"], f"its program {r['said']}, below {SHARE:.0%}"
    return out
