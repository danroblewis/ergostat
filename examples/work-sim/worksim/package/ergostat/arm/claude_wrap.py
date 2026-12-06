#!/usr/bin/env python3
"""``ERGOSTAT_CLAUDE`` for the ergostat arm: Claude Code as ergostat starts it, with two things added by the bench, not
by ergostat: the grader's files denied to the session's reading tools (SIM_DENY: folders, as for the M2 arms), and
the session's dollars recorded (SIM_AI_LOG: one line a process, its last result's ``total_cost_usd``, as M2's
``ai.jsonl``). Its standard input and output pass through unchanged (ergostat's live sessions speak stream-json)."""
import json
import os
import subprocess
import sys
import time

args = sys.argv[1:]
deny = [p for p in os.environ.get("SIM_DENY", "").split(":") if p]
if deny and "--settings" in args:
    i = args.index("--settings") + 1
    s = json.loads(args[i])
    rules = [f"{t}(/{p.rstrip('/')}/**)" for t in ("Read", "Grep", "Glob", "Edit", "Write") for p in deny]
    s.setdefault("permissions", {}).setdefault("deny", []).extend(rules)
    args[i] = json.dumps(s)
t0 = time.time()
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
log = os.environ.get("SIM_AI_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps({"t": t0, "secs": round(time.time() - t0, 1), "why": "ergostat drafter",
                            "session_id": (last or {}).get("session_id"),
                            "cost": float((last or {}).get("total_cost_usd") or 0.0), "turns": (last or {}).get("num_turns"),
                            "is_error": bool((last or {}).get("is_error")) or rc != 0,
                            "denials": len((last or {}).get("permission_denials") or []),
                            "denied": [{"tool": d.get("tool_name"), "input": json.dumps(d.get("tool_input"))[:200]}
                                       for d in ((last or {}).get("permission_denials") or [])][:20]}) + "\n")
sys.exit(rc)
