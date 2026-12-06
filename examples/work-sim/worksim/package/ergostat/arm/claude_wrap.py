#!/usr/bin/env python3
"""``ERGOSTAT_CLAUDE`` for the ergostat arm: Claude Code as ergostat starts it, with two things added by the bench, not
by ergostat: the grader's files denied to the session's reading tools (SIM_DENY: folders, as for the M2 arms), and
the session's dollars recorded (SIM_AI_LOG: one line a process, its last result's ``total_cost_usd``, as M2's
``ai.jsonl``), and its Claude Code configuration folder the run's own (``--config-dir``: ``CLAUDE_CONFIG_DIR``, never
the owner's ``~/.claude``; a session that cannot sign in from it is logged ``auth_error`` and the arm stops). Its standard input and output pass through unchanged (ergostat's live sessions speak stream-json)."""
import json
import os
import subprocess
import sys
import time

# (the bench's settings come as its own options before `--`: ergostat passes a run only part of its environment)
args, opts = sys.argv[1:], {}
if "--" in args:
    k = args.index("--")
    own, args = args[:k], args[k + 1:]
    opts = dict(zip(own[0::2], own[1::2]))
for name, env in (("--log", "SIM_AI_LOG"), ("--running", "SIM_RUNNING"), ("--deny", "SIM_DENY"),
                  ("--config-dir", "CLAUDE_CONFIG_DIR")):
    if name in opts:
        os.environ[env] = opts[name]
if "--path" in opts:
    os.environ["PATH"] = opts["--path"] + ":" + os.environ.get("PATH", "/usr/bin:/bin")
deny = [p for p in os.environ.get("SIM_DENY", "").split(":") if p]
if deny and "--settings" in args:
    i = args.index("--settings") + 1
    s = json.loads(args[i])
    rules = [f"{t}(/{p.rstrip('/')}/**)" for t in ("Read", "Grep", "Glob", "Edit", "Write") for p in deny]
    s.setdefault("permissions", {}).setdefault("deny", []).extend(rules)
    args[i] = json.dumps(s)
t0 = time.time()
running = os.environ.get("SIM_RUNNING")
if running:
    open(running, "w").write(str(os.getpid()))
p = subprocess.Popen(["claude", *args], stdout=subprocess.PIPE, text=True)
last = None
for line in p.stdout:
    sys.stdout.write(line)
    sys.stdout.flush()
    try:
        x = json.loads(line)
    except ValueError:
        continue
    if isinstance(x, dict) and (x.get("type") == "result" or "total_cost_usd" in x):
        last = x
rc = p.wait()
if running and os.path.exists(running):
    os.unlink(running)
log = os.environ.get("SIM_AI_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps({"t": t0, "secs": round(time.time() - t0, 1), "why": "ergostat drafter",
                            "session_id": (last or {}).get("session_id"),
                            "cost": float((last or {}).get("total_cost_usd") or 0.0), "turns": (last or {}).get("num_turns"),
                            "is_error": bool((last or {}).get("is_error")) or rc != 0,
                            "auth_error": any(m in str((last or {}).get("result") or "")
                                              for m in ("Not logged in", "Please run /login", "Invalid API key")),
                            "denials": len((last or {}).get("permission_denials") or []),
                            "denied": [{"tool": d.get("tool_name"), "input": json.dumps(d.get("tool_input"))[:200]}
                                       for d in ((last or {}).get("permission_denials") or [])][:20]}) + "\n")
sys.exit(rc)
