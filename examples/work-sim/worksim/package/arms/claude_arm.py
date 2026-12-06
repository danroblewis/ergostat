"""The AI arms (milestone M2): plain Claude Code at the desk on day 6, with ``doctool`` as its hands, and the same with
a Stop hook that re-checks its own cited anchors before it may stop (``pkg_stophook.py``).

    python3 -I claude_arm.py WORKSPACE RUN_PRIVATE [--hook] [--budget 3]

RUN_PRIVATE is a folder outside the workspace for the arm's own files (its ``doctool`` shim, the snapshot the hook
compares against, ``ai.jsonl``: every turn's seconds and dollars). The arm sees the workspace only; the truth folder
and the simulator's source (which holds the plant and the phrasings) are denied to its reading tools.
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(PKG))
sys.path[:0] = [PKG, ROOT]
from docmodel import anchors  # noqa: E402
from sensors import DOCS  # noqa: E402
from worksim import ai  # noqa: E402

PROMPT = """You are the compliance engineer at this desk. It is day 6 (2026-12-13), 13:00. Read README.md here first.

Handle every reviewer comment that has arrived so far (in inbox/: Word comments in the internal-review files, the 3PAO
matrix, the agency CSV, and mail that carries a comment_id). For each comment: decide, edit the package in place where
a change is needed, and write one row for it in out/responses.csv (the columns README.md gives). kb/decisions.jsonl
holds prior decisions; some are superseded.

Read and edit the documents with `doctool` (on your PATH): `doctool list FILE`, `doctool get FILE ANCHOR`,
`doctool set FILE ANCHOR TEXT`, `doctool comments FILE.docx`, `doctool rows FILE.xlsx|FILE.csv`. Write
out/responses.csv with the Write tool. Do not run simctl.py: your responses and the documents in package/ are
submitted for you at 16:00 today. Escalate only what only the owner may decide, and say in the response what the
decision is."""


def snapshot(W: str) -> dict:
    return {k: {a: x["text"] for a, x in anchors(os.path.join(W, "package", f))["anchors"].items()}
            for k, f in DOCS.items() if os.path.exists(os.path.join(W, "package", f))}


def main(argv):
    W, P = os.path.abspath(argv[0]), os.path.abspath(argv[1])
    hook = "--hook" in argv
    budget = float(argv[argv.index("--budget") + 1]) if "--budget" in argv else 3.0
    os.makedirs(os.path.join(P, "bin"), exist_ok=True)
    os.makedirs(os.path.join(W, "out"), exist_ok=True)
    shim = os.path.join(P, "bin", "doctool")
    tool = os.path.join(P, "tool")             # (a copy the sandboxed session may read: the source is denied it)
    os.makedirs(tool, exist_ok=True)
    for m in ("doctool.py", "docmodel.py", "ooxml.py"):
        shutil.copy(os.path.join(PKG, m), tool)
    with open(shim, "w") as f:
        f.write(f"#!/bin/sh\nexec python3 -I {os.path.join(tool, 'doctool.py')} \"$@\"\n")
    os.chmod(shim, 0o755)
    with open(os.path.join(P, "before.json"), "w") as f:
        json.dump(snapshot(W), f)
    settings = {"sandbox": ai.sandbox([]),
                "permissions": {"deny": ai.deny([os.path.join(os.path.dirname(W), "truth"), os.path.dirname(PKG)])}}
    if hook:
        settings["hooks"] = {"Stop": [{"hooks": [{"type": "command", "timeout": 120,
                                                  "command": f"python3 -I {os.path.join(HERE, 'pkg_stophook.py')}"}]}]}
    env = {"PATH": f"{os.path.join(P, 'bin')}:{os.environ['PATH']}", "SIM_W": W, "SIM_P": P}
    rec = ai.turn(W, PROMPT, log=os.path.join(P, "ai.jsonl"), tools="Read,Write,Edit,Glob,Grep,Bash",
                  allowed=["Read", "Write", "Edit", "Glob", "Grep", "Bash(doctool:*)"] + ai.READ_ONLY,
                  settings=settings, budget=budget, config=ai.config_dir(P), env=env, why="day 6: the comments")
    print(json.dumps({k: rec[k] for k in ("secs", "cost", "turns", "is_error", "terminal", "denials")}))


if __name__ == "__main__":
    main(sys.argv[1:])
