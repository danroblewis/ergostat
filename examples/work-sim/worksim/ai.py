"""One Claude Code turn (``claude -p``), the same way for every AI arm of every module (milestone M2): the same model,
the same tool set, ``--restricted`` (no user or project settings: only what the arm's ``--settings`` says, its Stop
hook among them), no MCP servers, a dollar cap per turn. Each turn is appended to LOG as one JSON line: seconds, cost,
turns, the session id (for ``--resume``), whether it ended in error, the permission denials and the tail of its
reply. Nothing here reads a transcript; the cost is the CLI's own ``total_cost_usd``.

The arm's transcripts are Claude Code's own: they hold the world's canary because the canary is in what the arm was
shown; the scorers scan only what leaves the arm (its replies, edits, events). They are written under a configuration
folder of the run's own (``config_dir``: ``CLAUDE_CONFIG_DIR``, a temporary folder a run), never the owner's
``~/.claude`` (M2's runs wrote there; the owner, 2026-12-06). Nothing is copied into it: no credential. A session that
cannot sign in from it (no ``ANTHROPIC_API_KEY`` in the environment) stops the run (``AuthError``), uncounted."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import time

MODEL = os.environ.get("SIM_MODEL", "sonnet")
# What a person at the keyboard would have told it, said once for every arm alike: nobody approves commands here, so
# Claude Code refuses a shell line it cannot check (a loop, a chain with `;`) where a person would have been asked.
# Without it a session refused once took Bash as off and stopped with its work unsaved (M2's v1 and v2 runs).
HEADLESS = ("Nobody is at the keyboard to approve commands in this session. Bash works: simple commands run (one "
            "program per call, pipes are fine), inside a sandbox. A refused command means that form of command was "
            "refused (a shell loop, a chain with ; or &&, a variable), not that Bash is off: run its parts as separate "
            "simple commands and go on.")


class AuthError(SystemExit):
    """Claude Code could not sign in from the run's own configuration folder: the run stops and is not counted."""


# what Claude Code says when it has no way to sign in (its result text)
NO_AUTH = ("Not logged in", "Please run /login", "Invalid API key", "authentication_error")
# a parent Claude Code session's variables: a run's session is its own, never a child of whoever started the bench
PARENT = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION",
          "CLAUDE_CODE_CHILD_NOTES_DIR", "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN",
          "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_PID", "CLAUDE_CODE_EXECPATH")


def config_dir(run: str) -> str:
    """A run's own Claude Code configuration folder (``CLAUDE_CONFIG_DIR``): a temporary folder named for the run, made
    empty the first time (sessions, transcripts and settings land here, never in ``~/.claude``)."""
    d = os.path.join(tempfile.gettempdir(), "worksim-claude",
                     hashlib.sha256(os.path.abspath(run).encode()).hexdigest()[:16])
    os.makedirs(d, exist_ok=True)
    return d


def session_env(base: dict, cfg: str) -> dict:
    env = {k: v for k, v in base.items() if k not in PARENT}
    env["CLAUDE_CONFIG_DIR"] = cfg
    return env


def turn(cwd: str, prompt: str, *, log: str, tools: str, allowed: list[str], settings: dict, budget: float,
         config: str, resume: str | None = None, env: dict | None = None, why: str = "", timeout: float = 1800) -> dict:
    cmd = ["claude", "-p", prompt, "--model", MODEL, "--output-format", "json", "--restricted", "--tools", tools,
           "--append-system-prompt", HEADLESS,
           "--permission-mode", "dontAsk", "--allowedTools", ",".join(allowed), "--strict-mcp-config",
           "--settings", json.dumps(settings), "--max-budget-usd", f"{max(0.05, budget):.2f}"]
    if resume:
        cmd += ["--resume", resume]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           env=session_env({**os.environ, **(env or {})}, config), timeout=timeout)
        raw, err = r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        raw, err = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout"
    try:
        out = json.loads(raw)
    except ValueError:
        out = {"result": raw[-1500:], "error": err[-1500:], "is_error": True}
    rec = {"t": t0, "secs": round(time.time() - t0, 1), "why": why, "resume": resume, "model": MODEL, "config": config,
           "session_id": out.get("session_id"), "cost": float(out.get("total_cost_usd") or 0.0),
           "turns": out.get("num_turns"), "is_error": bool(out.get("is_error")),
           "terminal": out.get("terminal_reason") or out.get("subtype"),
           "denials": len(out.get("permission_denials") or []), "result": (out.get("result") or "")[-1200:],
           # (what was refused, from the CLI's own output: the tool and its command, cut short; never a transcript)
           "denied": [{"tool": d.get("tool_name"), "input": json.dumps(d.get("tool_input"))[:200]}
                      for d in (out.get("permission_denials") or [])][:20]}
    os.makedirs(os.path.dirname(os.path.abspath(log)), exist_ok=True)
    with open(log, "a") as f:
        f.write(json.dumps(rec) + "\n")
    if rec["is_error"] and any(m in (rec["result"] + str(out.get("error") or "")) for m in NO_AUTH):
        raise AuthError(f"Claude Code could not sign in from the run's own configuration folder ({config}): "
                        f"{rec['result'][:200]}. Set ANTHROPIC_API_KEY for the bench; never copy a credential.")
    return rec


def spent(log: str) -> float:
    if not os.path.exists(log):
        return 0.0
    return round(sum(json.loads(x).get("cost") or 0.0 for x in open(log) if x.strip()), 4)


# Read-only shell commands any developer lets a session run, for every AI arm alike (M2's first PR runs: two of three
# plain sessions and one cascade never pushed after `cat` or `cd ... &&` was refused and the model took Bash as off)
READ_ONLY = ["Bash(ls:*)", "Bash(cat:*)", "Bash(head:*)", "Bash(tail:*)", "Bash(grep:*)", "Bash(find:*)", "Bash(wc:*)",
             "Bash(cd:*)", "Bash(diff:*)", "Bash(sed -n:*)", "Bash(pwd)", "Bash(echo:*)"]


def sandbox(excluded: list[str]) -> dict:
    """Claude Code's own OS sandbox, on, with Bash allowed inside it (no network, writes only under the working
    folder), as the owner's work setup keeps it on; ``excluded``: the world's own commands (git to the team's remote,
    the gh and test shims), which run outside it and only as the allow list says. M2's first PR runs, with the sandbox
    off and Bash narrowed to a list, measured permission refusals, not the PR loop: a session refused once took Bash as
    off and stopped unpushed (two of three plain sessions, one cascade)."""
    return {"enabled": True, "autoAllowBashIfSandboxed": True, "excludedCommands": excluded}


# the repository's tests never run on the host (the owner, 2026-12-06: in the container only): the `pytest` shim
NO_HOST_TESTS = ["Bash(python -m pytest:*)", "Bash(python3 -m pytest:*)", "Bash(py.test:*)"]


def deny(paths: list[str]) -> list[str]:
    """Deny rules keeping the reading tools out of the grader's files (``//abs/path/**``)."""
    return [f"{t}(/{p.rstrip('/')}/**)" for t in ("Read", "Grep", "Glob", "Edit", "Write") for p in paths]
