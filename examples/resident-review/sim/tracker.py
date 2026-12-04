#!/usr/bin/env python3
"""The tracker (the plant) behind the lead, the pool and the reviewer: ``tracker.py VERB ID [TEXT ...]``.

Each verb records what it did as an event (``ergostat event --add``: said by the block that asked for the action,
``$ERGOSTAT_ACTION_BY``), so the item moves, and prints what happened. It refuses what the process does not allow
(exit 1, saying why), so each state is measured, not just said:

- ``open-part CHANGE TITLE``: a new part of the change, ``part.opened`` (the pool takes it up); the change's first part
  moves it to ``split`` (fan-out);
- ``finish-part PART RESULT``: ``part.done`` with its ``result``;
- ``gather``: (the fan-in rule, a program block, not an action) for each split change whose every part is done,
  ``change.gathered`` with the parts' results, printed as an event line;
- ``propose CHANGE DRAFT``: the lead's draft, ``change.proposed`` (to review); only from ``gathered`` or ``revise``;
- ``ask-revision CHANGE FINDINGS``: the reviewer's, ``change.returned``; only from ``in-review``;
- ``approve CHANGE VERDICT``: the reviewer's, ``change.approved``; only from ``in-review``;
- ``close CHANGE SUMMARY``: the lead's, ``change.closed``; only from ``approved``.

Its world (each change's parts, the next part's number) is ``sim/state/tracker.json``."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATE = HERE / "state" / "tracker.json"


def ergostat() -> list[str]:
    try:
        import ergostat as _  # noqa: F401
        return [sys.executable, "-m", "ergostat"]
    except ImportError:
        found = shutil.which("ergostat")
        if not found:
            sys.exit("tracker.py: ergostat is not on PATH (run under uv run, or install it)")
        return [found]


def record(type_: str, item: str, data: dict) -> None:
    subprocess.run([*ergostat(), "-C", str(ROOT), "event", "--add", type_, "--item", item, "--data", json.dumps(data)],
                   check=True, stdout=subprocess.DEVNULL)


def item(id_: str) -> dict:
    got = subprocess.run([*ergostat(), "-C", str(ROOT), "item", id_, "--json"], capture_output=True, text=True)
    try:
        d = json.loads(got.stdout)
    except ValueError:
        return {}
    return {**(d.get("fields") or {}), "state": d.get("state")}


def load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {"next": 1, "changes": {}, "gathered": []}


def save(world: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(world, indent=1))


def gather() -> int:
    """The fan-in rule: a split change whose every part is done is gathered, once."""
    world = load()
    for cid, parts in world["changes"].items():
        if cid in world["gathered"] or not parts or item(cid).get("state") != "split":
            continue
        got = {p: item(p) for p in parts}
        if any(g.get("state") != "done" for g in got.values()):
            continue
        world["gathered"].append(cid)
        save(world)
        results = "; ".join(f"{p}: {g.get('result') or ''}" for p, g in got.items())
        print(json.dumps({"event": "change.gathered", "item": cid,
                          "data": {"parts_done": f"{len(parts)} of {len(parts)} done", "results": results}}),
              flush=True)
    return 0


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "gather":
        return gather()
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    verb, id_, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
    text = " ".join(rest).strip()
    world = load()
    if verb == "finish-part":
        if not id_.startswith("part/"):
            print(f"not done: {id_} is not a part (part/N)")
            return 1
        p = item(id_)
        if p.get("state") != "open":
            print(f"not done: {id_} is {p.get('state') or 'not there'}, not open")
            return 1
        if not text:
            sys.exit("tracker.py finish-part: its result")
        record("part.done", id_, {"result": text})
        print(f"{id_} done: {text}")
        return 0
    if not id_.startswith("change/"):
        print(f"not done: {id_} is not a change (change/N)")
        return 1
    state = item(id_).get("state")
    allowed = {"open-part": ("asked", "split"), "propose": ("gathered", "revise"), "ask-revision": ("in-review",),
               "approve": ("in-review",), "close": ("approved",)}
    if verb not in allowed:
        sys.exit(f"tracker.py: no verb {verb}")
    if state not in allowed[verb]:
        print(f"not done: {id_} is {state or 'not there'}; {verb} is only for a change that is "
              + " or ".join(allowed[verb]))
        return 1
    if not text:
        sys.exit(f"tracker.py {verb}: say what")
    if verb == "open-part":
        pid = f"part/{world['next']}"
        world["next"] += 1
        world["changes"].setdefault(id_, []).append(pid)
        save(world)
        record("part.opened", pid, {"title": text, "change": id_})
        if state == "asked":
            record("change.split", id_, {"note": "split into parts"})
        print(f"opened {pid} of {id_}: {text}")
    elif verb == "propose":
        n = int(item(id_).get("revisions") or 0) + (1 if state == "revise" else 0)
        record("change.proposed", id_, {"draft": text, "revisions": n})
        print(f"{id_} proposed for review" + (f" (revision {n})" if n else ""))
    elif verb == "ask-revision":
        record("change.returned", id_, {"findings": text})
        print(f"{id_} sent back for revision: {text}")
    elif verb == "approve":
        record("change.approved", id_, {"verdict": text})
        print(f"{id_} approved: {text}")
    else:
        record("change.closed", id_, {"summary": text, "parts": f"{len(world['changes'].get(id_) or [])} parts"})
        print(f"closed {id_}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
