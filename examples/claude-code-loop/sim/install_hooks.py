#!/usr/bin/env python3
"""Installs ergostat's hooks into ONE Claude Code project: ``install_hooks.py PROJECT [--model ergostat.yaml]``.

It writes two files in ``PROJECT/.claude/`` and nothing else:

- ``settings.json``: Claude Code's hooks (``PreToolUse``, ``PostToolUse``, ``Stop``, ``SessionEnd``), each running
  ``python -m ergostat.claude_hook``; the hooks already there are kept, and those it wrote before are replaced. A
  ``settings.json`` that is not JSON is left alone and the install refused.
- ``ergostat-loop.json``: the limits and the re-engagement, from the model's parameters (``calls-per-turn``,
  ``orient-calls``, ``fix-calls``, ``verify-calls``, ``reengage-most``, ``reengage-commit``), and where the hooks
  keep their state and write their events (``ergostat-events.jsonl``, which the model's ``hooks`` block relays).

It refuses a project under ``~/.claude`` (Claude Code's own folder: never touched). To take the hooks out, delete
the entries it wrote (each command names ``ergostat.claude_hook``) and ``ergostat-loop.json``."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "ergostat.claude_hook"


def limits(model: Path) -> dict:
    import yaml
    spec = yaml.safe_load(model.read_text()) or {}
    p = spec.get("parameters") or {}

    def num(name, default):
        v = p.get(name, default)
        v = v.get("value", default) if isinstance(v, dict) else v
        return int(v) if v is not None else None

    phase = {k: num(f"{k}-calls", None) for k in ("orient", "fix", "verify", "spinning")}
    return {"limits": {"calls_turn": num("calls-per-turn", None), "phase": {k: v for k, v in phase.items() if v}},
            "reengage": {"most": num("reengage-most", 2), "commit": bool(num("reengage-commit", 0))},
            "events": "ergostat-events.jsonl", "state": "ergostat-loop"}


def install(project: Path, model: Path) -> Path:
    project = project.resolve()
    home = Path.home().resolve() / ".claude"
    if project == home or home in project.parents:
        raise SystemExit(f"refused: {project} is in Claude Code's own folder (~/.claude)")
    d = project / ".claude"
    d.mkdir(parents=True, exist_ok=True)
    settings = d / "settings.json"
    try:
        cur = json.loads(settings.read_text()) if settings.exists() else {}
    except ValueError:
        raise SystemExit(f"refused: {settings} is not JSON; nothing written")
    root = Path(__import__("ergostat").__file__).resolve().parent.parent
    run = f"PYTHONPATH={shlex.quote(str(root))} {shlex.quote(sys.executable)} -m {MARK}"
    cfg = '"$CLAUDE_PROJECT_DIR/.claude/ergostat-loop.json"'
    hooks = cur.setdefault("hooks", {})
    for event, which in (("PreToolUse", "pre"), ("PostToolUse", "post"), ("Stop", "stop"), ("SessionEnd", "end")):
        kept = [g for g in hooks.get(event) or []
                if not any(MARK in str(h.get("command", "")) for h in g.get("hooks") or [])]
        kept.append({"matcher": "*", "hooks": [{"type": "command", "command": f"{run} {which} --config {cfg}",
                                                "timeout": 10}]} if event in ("PreToolUse", "PostToolUse") else
                    {"hooks": [{"type": "command", "command": f"{run} {which} --config {cfg}", "timeout": 10}]})
        hooks[event] = kept
    settings.write_text(json.dumps(cur, indent=2) + "\n")
    (d / "ergostat-loop.json").write_text(json.dumps(limits(model), indent=2) + "\n")
    return d


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("project", nargs="?", default=str(HERE / "state" / "project"),
                    help="the project folder (default: the example's own, sim/state/project)")
    ap.add_argument("--model", default=str(HERE.parent / "ergostat.yaml"), help="the model whose parameters set the limits")
    a = ap.parse_args()
    d = install(Path(os.path.expanduser(a.project)), Path(a.model))
    print(f"hooks written in {d / 'settings.json'}; limits in {d / 'ergostat-loop.json'}; events to "
          f"{d / 'ergostat-events.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
