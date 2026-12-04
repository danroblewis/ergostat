#!/usr/bin/env python3
"""The simulated repository behind the integrator's valves: ``repo.py VERB CHANGE [TEXT]``.

The repository is ``sim/state/repo.json``: main's version, and the version at which each file last changed on main. A
change (an ``change/N`` item) touches files and was built on a base version of main. Each verb records what it did as
an event about the change (``ergostat event --add``), so the change's item moves, and prints what happened:

- ``merge CHANGE``: refused (exit 1, saying which file and which merged change) when a file it touches changed on main
  after its base, or when its suite has not passed; else main moves on: ``change.merged``.
- ``send-back CHANGE REASON``: ``change.sent-back`` (to its requester, to rebase or fix).
- ``reject CHANGE REASON``: ``change.rejected`` (a duplicate of another, or not wanted).
- ``message CHANGE TEXT``: ``change.messaged`` to its requester (the change does not move).
- ``spawn-builder CHANGE``: ``change.assigned``: a builder takes a requested change (the stub builder block)."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = HERE / "state" / "repo.json"


def ergostat() -> list[str]:
    try:
        import ergostat as _  # noqa: F401
        return [sys.executable, "-m", "ergostat"]
    except ImportError:
        found = shutil.which("ergostat")
        if not found:
            sys.exit("repo.py: ergostat is not on PATH (run under uv run, or install it)")
        return [found]


def record(type_: str, change: str, data: dict) -> None:
    subprocess.run([*ergostat(), "-C", str(ROOT), "event", "--add", type_, "--item", change, "--data", json.dumps(data)],
                   check=True, stdout=subprocess.DEVNULL)


def item(change: str) -> dict:
    got = subprocess.run([*ergostat(), "-C", str(ROOT), "item", change, "--json"], capture_output=True, text=True)
    try:
        d = json.loads(got.stdout)
    except ValueError:
        sys.exit(f"repo.py: no change {change}")
    return {**(d.get("fields") or {}), "state": d.get("state")}


def load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {"main": 0, "files": {}, "merged": []}


def save(repo: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(repo, indent=1))


def main() -> int:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    verb, change, text = sys.argv[1], sys.argv[2], " ".join(sys.argv[3:]).strip()
    if not change.startswith("change/"):
        change = f"change/{change}"
    repo = load()
    c = item(change)
    if verb == "merge":
        if c.get("state") != "ready" or c.get("suite") != "passed":
            print(f"not merged: {change} is {c.get('state')} (suite {c.get('suite')}); only a ready change whose suite "
                  f"passed merges")
            return 1
        base = int(c.get("base") or 0)
        clash = [(f, w) for f in c.get("files") or [] if (w := repo["files"].get(f)) and w["at"] > base]
        if clash:
            f, w = clash[0]
            print(f"not merged: conflict in {f}, changed on main by {w['by']} (main v{w['at']}) after {change}'s base "
                  f"v{base}: it needs a rebase onto main")
            return 1
        repo["main"] += 1
        for f in c.get("files") or []:
            repo["files"][f] = {"at": repo["main"], "by": change}
        repo["merged"].append(change)
        save(repo)
        record("change.merged", change, {"main": repo["main"]})
        print(f"merged {change} into main: main is v{repo['main']}")
        return 0
    if verb in ("send-back", "reject"):
        if not text:
            sys.exit(f"repo.py {verb}: a reason")
        record(f"change.{'sent-back' if verb == 'send-back' else 'rejected'}", change, {"reason": text})
        print(f"{verb} {change}: {text}")
        return 0
    if verb == "message":
        record("change.messaged", change, {"to": c.get("by"), "text": text})
        print(f"told {c.get('by')} about {change}: {text}")
        return 0
    if verb == "spawn-builder":
        if c.get("state") != "requested":
            print(f"no builder spawned: {change} is {c.get('state')}, not requested")
            return 1
        record("change.assigned", change, {"builder": f"builder-{change.split('/')[-1]}", "base": repo["main"]})
        print(f"a builder took {change} (on main v{repo['main']}); it will push a branch and run the suite")
        return 0
    sys.exit(f"repo.py: no verb {verb}")


if __name__ == "__main__":
    sys.exit(main())
