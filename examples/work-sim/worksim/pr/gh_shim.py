#!/usr/bin/env python3
"""The AI arm's `gh` (ai_drive.py puts it on the session's PATH): the simulated GitHub of SIM_WORLD, ticked first to
the session's virtual time (SIM_PACE: the turn's real start, its virtual start and the speed), so CI moves while the
session works. `gh pr view | checks | log NAME | reply THREAD TEXT | rerun NAME | answer QID TEXT`."""
import fcntl, json, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import world as W  # noqa: E402

root = Path(os.environ["SIM_WORLD"])
with open(root / ".gh.lock", "w") as lk:
    fcntl.flock(lk, fcntl.LOCK_EX)              # (a session may run two at once)
    pace = os.environ.get("SIM_PACE")
    if pace and os.path.exists(pace):
        p = json.loads(Path(pace).read_text())
        W.World(root).tick(p["virtual"] + (time.time() - p["real"]) * p["speed"])
    try:
        W.World(root).gh(sys.argv[1:])
    except (KeyError, IndexError) as e:
        sys.exit(f"gh: no such thing: {e}")
