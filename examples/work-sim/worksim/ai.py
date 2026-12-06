"""One Claude Code turn (``claude -p``), the same way for every AI arm of every module (milestone M2): the same model,
the same tool set, ``--restricted`` (no user or project settings: only what the arm's ``--settings`` says, its Stop
hook among them), no MCP servers, a dollar cap per turn. Each turn is appended to LOG as one JSON line: seconds, cost,
turns, the session id (for ``--resume``), whether it ended in error, the permission denials and the tail of its
reply. Nothing here reads a transcript; the cost is the CLI's own ``total_cost_usd``.

The arm's transcripts are Claude Code's own (its usual folder): they hold the world's canary because the canary is in
what the arm was shown; the scorers scan only what leaves the arm (its replies, edits, events)."""
from __future__ import annotations

import json
import os
import subprocess
import time

MODEL = os.environ.get("SIM_MODEL", "sonnet")


def turn(cwd: str, prompt: str, *, log: str, tools: str, allowed: list[str], settings: dict, budget: float,
         resume: str | None = None, env: dict | None = None, why: str = "", timeout: float = 1800) -> dict:
    cmd = ["claude", "-p", prompt, "--model", MODEL, "--output-format", "json", "--restricted", "--tools", tools,
           "--permission-mode", "dontAsk", "--allowedTools", ",".join(allowed), "--strict-mcp-config",
           "--settings", json.dumps(settings), "--max-budget-usd", f"{max(0.05, budget):.2f}"]
    if resume:
        cmd += ["--resume", resume]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env={**os.environ, **(env or {})},
                           timeout=timeout)
        raw, err = r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        raw, err = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout"
    try:
        out = json.loads(raw)
    except ValueError:
        out = {"result": raw[-1500:], "error": err[-1500:], "is_error": True}
    rec = {"t": t0, "secs": round(time.time() - t0, 1), "why": why, "resume": resume, "model": MODEL,
           "session_id": out.get("session_id"), "cost": float(out.get("total_cost_usd") or 0.0),
           "turns": out.get("num_turns"), "is_error": bool(out.get("is_error")),
           "terminal": out.get("terminal_reason") or out.get("subtype"),
           "denials": len(out.get("permission_denials") or []), "result": (out.get("result") or "")[-1200:]}
    os.makedirs(os.path.dirname(os.path.abspath(log)), exist_ok=True)
    with open(log, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return rec


def spent(log: str) -> float:
    if not os.path.exists(log):
        return 0.0
    return round(sum(json.loads(x).get("cost") or 0.0 for x in open(log) if x.strip()), 4)


def deny(paths: list[str]) -> list[str]:
    """Deny rules keeping the reading tools out of the grader's files (``//abs/path/**``)."""
    return [f"{t}(/{p.rstrip('/')}/**)" for t in ("Read", "Grep", "Glob", "Edit", "Write") for p in paths]
