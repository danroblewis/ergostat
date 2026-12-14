#!/usr/bin/env python3
"""A program the owner already had: tell the owner about each item of a materialization that has newly entered a state,
with its fields. ``notify_items.py MATERIALIZATION STATE [FIELD ...]``, run as a program block with the action ``notify``:
it lists the items (``$ERGOSTAT_CMD item --materialization P --state S --json``), and for each not told of since it entered
the state, asks for ``notify`` (``$ERGOSTAT_CMD act notify --arg text=...``), naming the fields given. What it told is
kept in ``sim/state/told-MATERIALIZATION.json``; an item that left the state and came back is told again."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

STATE = Path(__file__).resolve().parent / "state"


def main() -> int:
    if len(sys.argv) < 3:
        print("notify_items.py MATERIALIZATION STATE [FIELD ...]", file=sys.stderr)
        return 2
    proj, state, fields = sys.argv[1], sys.argv[2], sys.argv[3:]
    cmd = shlex.split(os.environ.get("ERGOSTAT_CMD") or "ergostat")
    got = subprocess.run([*cmd, "item", "--materialization", proj, "--state", state, "--json", "-n", "50", "--since", "1d"],
                         capture_output=True, text=True, timeout=60)
    if got.returncode != 0:
        print(got.stderr.strip() or "could not list the items", file=sys.stderr)
        return 1
    try:
        raw = json.loads(got.stdout or "[]")
    except ValueError:
        raw = []
    items = raw.get("items", raw) if isinstance(raw, dict) else raw
    told_f = STATE / f"told-{proj}.json"
    try:
        told = json.loads(told_f.read_text())
    except (OSError, ValueError):
        told = {}
    now_in = {}
    for it in items if isinstance(items, list) else []:
        iid = str(it.get("id") or it.get("item") or "")
        if not iid:
            continue
        f = it.get("fields") if isinstance(it.get("fields"), dict) else it
        since = str(it.get("entered") or it.get("since") or "")
        now_in[iid] = since
        if told.get(iid) == since:
            continue
        said = "; ".join(f"{k}: {json.dumps(f.get(k), default=str)[:300]}" for k in fields if f.get(k) is not None)
        text = f"{iid} is {state}" + (f" ({said})" if said else "")
        r = subprocess.run([*cmd, "act", "notify", "--arg", f"text={text}"], capture_output=True, text=True, timeout=120)
        print(json.dumps({"decision": f"told the owner: {text[:200]}" if r.returncode == 0 else
                          f"could not tell the owner about {iid} (exit {r.returncode})",
                          "why": f"{iid} entered {state}"}))
        if r.returncode == 0:
            told[iid] = since
    told = {k: v for k, v in told.items() if k in now_in}
    STATE.mkdir(parents=True, exist_ok=True)
    told_f.write_text(json.dumps(told))
    return 0


if __name__ == "__main__":
    sys.exit(main())
