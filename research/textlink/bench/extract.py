"""A recorded run's sessions as bench sessions: each ``session/...`` item's ``claude.*`` events (as the transcript
answer reads them, each tool call given ``acted`` from the record: modelquery/answer.py), and the items of the run's
materializations as they stand at the end. Run inside the copied example's folder with its ``ERGOSTAT_HOME``:

    ERGOSTAT_HOME=... python3 extract.py OUT.json --source live --name agent1

No labels are written: a live session's labels are written by hand (labels/NAME.json)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--source", default="live")
    ap.add_argument("--name", required=True)
    a = ap.parse_args()
    from ergostat.chatlink import ECHO
    from ergostat.modelquery import answer
    from ergostat.chatlink import CORRECTED
    from ergostat.session import open_project
    from ergostat.spec import items as its
    p = open_project()
    spec = p.model.spec
    every = its.project(p.events, spec)
    items = [{"id": i.id, "kind": i.kind, "state": i.state, "fields": {k: v for k, v in i.fields.items()
                                                                     if k not in ("transcript", "messages")},
              "name": its.display_name(spec.items.get(i.kind) if i.kind else None, i), "first": i.first} for i in every
             if not str(i.id).startswith("session/") and i.kind not in ECHO]
    sessions = sorted({e["item"] for e in p.events.query(n=None, type="claude.message") if e.get("item")})
    out = []
    for s in sessions:
        evs = [e for e in p.events.query(n=None, item=s) if str(e.get("type") or "").startswith(("claude.", "session."))]
        got = answer.transcript(evs, p)
        acted = getattr(answer, "_acted", None)
        evs = acted(p, got["events"]) if acted else got["events"]
        keep = [{k: e.get(k) for k in ("id", "seq", "time", "type", "item", "data", "turn")} for e in evs
                if str(e.get("type") or "").startswith("claude.") and e.get("type") != "claude.other"]
        keep += [{k: e.get(k) for k in ("id", "seq", "time", "type", "item", "data")}           # (d): the owner's word
                 for e in p.events.query(n=None, item=s, type=CORRECTED)]
        cost = round(sum(t.get("cost") or 0 for t in got["turns"]), 4)
        out.append({"name": f"{a.name}:{s}", "source": a.source, "items": items, "events": keep, "labels": {},
                    "cost": cost, "model": got["session"].get("model")})
    raw = json.dumps(out, default=str)
    for path in sorted({str(Path.cwd()), str(Path.cwd().parent), os.environ.get("ERGOSTAT_HOME") or "/nowhere",
                        str(Path.home())}, key=len, reverse=True):
        raw = raw.replace(path, "/RUN")                 # (no folder of the machine it ran on kept)
    raw = re.sub(r"/private/tmp/[^\"]*?(?=/RUN|\")", "/TMP", raw)
    Path(a.out).write_text(raw)
    print(f"cost {sum(x['cost'] for x in out):.4f} USD;", f"{len(out)} sessions, {sum(len(x['events']) for x in out)} events, {len(items)} items")


if __name__ == "__main__":
    main()
