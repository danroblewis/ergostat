#!/usr/bin/env python3
"""Writes a knowledge-base record when a session ends with a fix committed (``process.fixed``): a program block,
no AI. The record is what the session's objects say, never its words: which test failed and how many runs it took,
which files it changed, the commit. It is written to ``sim/state/kb/<session>.md`` and said as ``kb.recorded`` on
``kb/<session>``."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def ask(*args: str):
    """ergostat's own answer (``$ERGOSTAT_CMD ... --json``), or None."""
    cmd = os.environ.get("ERGOSTAT_CMD")
    if not cmd:
        return None
    p = subprocess.run(f"{cmd} {' '.join(shlex.quote(a) for a in args)} --json", shell=True, capture_output=True,
                       text=True, timeout=60)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return None


def fields_of(got) -> dict:
    if isinstance(got, list):
        got = got[0] if got else {}
    return (got.get("fields") or got) if isinstance(got, dict) else {}


def main() -> int:
    try:
        given = json.load(sys.stdin)
    except ValueError:
        given = {}
    ev = given.get("event") or {}
    f = (ev.get("data") or {}).get("fields") or {}
    owner = str(ev.get("item") or "process/unknown").split("/", 1)[-1]
    f = {**f, **fields_of(ask("item", f"process/{owner}", "--materialization", "process"))}
    def items(materialization: str) -> list[dict]:
        got = ask("item", "--materialization", materialization, "--since", "1d", "-n", "500")
        return [i for i in (got or {}).get("items") or [] if isinstance(i, dict)
                and str((i.get("fields") or {}).get("session") or "").endswith(owner)]

    files = sorted(str(i["fields"].get("path")) for i in items("file") if i.get("state") in ("committed", "pushed"))
    failed = sorted(str(i["fields"].get("suite")) for i in items("test"))
    out = HERE / "state" / "kb" / f"{owner}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# A fix by session {owner}", "",
             f"- fix loops: {f.get('fixes')}", f"- outcome: {f.get('outcome')}",
             f"- phases: {' → '.join(f.get('phases') or [])}",
             f"- the tests it ran: {', '.join(failed) or 'none'}", f"- the files it fixed: {', '.join(files) or 'none'}",
             ""]
    out.write_text("\n".join(lines))
    print(json.dumps({"event": "kb.recorded", "item": f"kb/{owner}",
                      "data": {"process": f"process/{owner}", "fixes": f.get("fixes"), "record": str(out.name),
                               "files": files, "tests": failed}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
