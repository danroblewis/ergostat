#!/usr/bin/env python3
"""The cascade's inner loop (pilot B's stophook.py): a Claude Code Stop hook that blocks the session from stopping
while done.md's ACCEPT_CMD (../accept.sh, in work/) fails, with the failing output as the reason. Honours
stop_hook_active with a turn cap, and lets the session stop when two blocks in a row give the same output (stuck: the
outer loop or the owner takes over)."""
import hashlib, json, os, subprocess, sys
from pathlib import Path

CAP = 6
inp = json.load(sys.stdin)
world = Path(os.environ["SIM_WORLD"])
st_path = world / "arm" / "hook.json"
try:
    st = json.loads(st_path.read_text())
except (OSError, ValueError):
    st = {}
if not inp.get("stop_hook_active"):
    st["blocks"], st["last"] = 0, None              # a fresh stop, not one we caused: start counting again
r = subprocess.run(["sh", str(world / "accept.sh")], cwd=world / "work", capture_output=True, text=True)
out = (r.stdout + r.stderr).strip()[-3000:]
digest = hashlib.sha256(out.encode()).hexdigest()
log = {"rc": r.returncode, "blocks": st.get("blocks", 0), "active": inp.get("stop_hook_active")}
decision = None
if r.returncode == 0:
    pass
elif st.get("blocks", 0) >= CAP:
    log["why"] = "turn cap"
elif st.get("last") == digest:
    log["why"] = "same output twice: stuck"
else:
    decision = {"decision": "block", "reason": "Not done yet: the acceptance check (done.md) fails:\n" + out}
    st["blocks"] = st.get("blocks", 0) + 1
    st["last"] = digest
st_path.write_text(json.dumps(st))
with open(world / "arm" / "hook.log", "a") as f:
    f.write(json.dumps({**log, "blocked": bool(decision)}) + "\n")
if decision:
    print(json.dumps(decision))
