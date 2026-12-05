#!/usr/bin/env python3
"""Plays four made-up Claude Code sessions into a project folder, a few lines at a time, as if they were running:
``play.py [--into DIR] [--speed X] [--all]``. Generic words; nothing is copied from a real session.

- **good** (``600d0001``): asked to add a flag; reads, writes two todos, edits the code and its test, runs the test
  (8 passed), closes the todos, commits and pushes, says it is done. About a dozen calls: orient, plan, edit,
  verify, commit, done.
- **fix loop** (``f1c00002``): asked to fix a failing test; runs it (1 failed), edits, runs it (1 failed), edits again,
  runs it (12 passed), commits. orient, verify, fix, verify, fix, verify, commit, done.
- **gives up** (``9a7e0003``): asked to speed up the importer; reads, edits two files, and ends its turn saying it is
  done, never running a test: gave-up, two files edited and not verified. When it goes quiet they are abandoned.
- **spins** (``5b1d0004``): asked to make a flaky test pass; runs it, edits, runs it, the same failure five times
  over, reading between: spinning; it ends its turn with the test still failing.

Its place is kept in ``sim/state/play.json``; ``--all`` writes everything at once (the tests)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from transcript import Script  # noqa: E402

GOOD = "600d0001-0a0a-4b0b-8c0c-000000000001"
FIX = "f1c00002-0a0a-4b0b-8c0c-000000000002"
GIVEUP = "9a7e0003-0a0a-4b0b-8c0c-000000000003"
SPIN = "5b1d0004-0a0a-4b0b-8c0c-000000000004"


def good(t0: float) -> Script:
    s = Script(GOOD, t0).prompt("Add a --json flag to the export command.")
    s.read("src/export.py").grep("def export").read("tests/test_export.py")
    s.todo("Add the --json flag").todo("Test the JSON output")
    s.edit("src/export.py").edit("tests/test_export.py")
    s.bash("uv run pytest -q tests/test_export.py", "........\n8 passed in 0.41s")
    s.todo_done(1).todo_done(2)
    s.bash('git commit -am "export: a --json flag"', "[main 1a2b3c4] export: a --json flag\n 2 files changed")
    s.bash("git push", "To example.org:owner/project.git\n   0f0e0d0..1a2b3c4  main -> main")
    return s.say("Done: `export --json` writes the rows as JSON; its test passes; committed and pushed.")


def fix(t0: float) -> Script:
    s = Script(FIX, t0).prompt("tests/test_parser.py fails since yesterday; fix it.")
    s.bash("uv run pytest -q tests/test_parser.py", "F...........\n1 failed, 11 passed in 0.52s", code=1)
    s.read("src/parser.py").edit("src/parser.py")
    s.bash("uv run pytest -q tests/test_parser.py", "F...........\n1 failed, 11 passed in 0.50s", code=1)
    s.read("src/tokens.py").edit("src/parser.py")
    s.bash("uv run pytest -q tests/test_parser.py", "............\n12 passed in 0.49s")
    s.bash('git commit -am "parser: a quoted comma ends no field"', "[main 3f2a9c1] parser: a quoted comma ends no "
           "field\n 1 file changed")
    return s.say("Fixed: a quoted comma no longer ends a field. The parser's 12 tests pass; committed.")


def giveup(t0: float) -> Script:
    s = Script(GIVEUP, t0).prompt("The importer is slow on big files; speed it up.")
    s.read("src/importer.py").read("src/cache.py").grep("def load")
    s.edit("src/importer.py").edit("src/cache.py")
    return s.say("I've made the importer faster by caching the parsed headers and reading in larger blocks.")


def spin(t0: float) -> Script:
    s = Script(SPIN, t0).prompt("test_upload is flaky; make it pass reliably.")
    out = "F\n1 failed in 3.10s"
    s.bash("uv run pytest -q tests/test_upload.py", out, code=1)
    for k in range(5):
        s.read("src/upload.py").grep("retry")
        s.edit("src/upload.py")
        s.bash("uv run pytest -q tests/test_upload.py", out, code=1)
    return s.say("The upload test still fails; it may depend on the network's timing.")


def timeline() -> list[tuple[float, str, dict]]:
    """Every line, by its second: the four sessions start 0, 20, 45 and 70 seconds in."""
    t = []
    for sid, make, start in ((GOOD, good, 0), (FIX, fix, 20), (GIVEUP, giveup, 45), (SPIN, spin, 70)):
        for sec, line in make(0).lines:
            t.append((start + sec, f"{sid}.jsonl", line))
    t.sort(key=lambda x: x[0])
    return t


def write(root: Path, t0: float, scale: float, upto: float, done: int) -> int:
    """The timeline's lines up to ``upto`` seconds written into ``root``, each stamped ``t0 + sec * scale``; how many
    are written now."""
    from transcript import stamp
    t = timeline()
    for n in range(done, len(t)):
        sec, rel, line = t[n]
        if sec > upto:
            return n
        root.mkdir(parents=True, exist_ok=True)
        with open(root / rel, "a") as f:
            f.write(json.dumps({**line, "timestamp": stamp(t0 + sec * scale)}) + "\n")
    return len(t)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--into", default=str(HERE / "state" / "projects" / "demo"))
    ap.add_argument("--speed", type=float, default=2.0, help="the play's seconds per real second (2: about 2 minutes)")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    root = Path(a.into)
    note = root.parent.parent / "play.json"
    try:
        st = json.loads(note.read_text())
    except (OSError, ValueError):
        st = {"began": time.time(), "done": 0}
    end = max(x[0] for x in timeline())
    upto = 1e9 if a.all else (time.time() - st["began"]) * a.speed
    if a.all:                     # all at once: the sessions ran in the last few minutes
        st["done"] = write(root, time.time() - end, 1.0, upto, st["done"])
    else:                         # live: each line stamped when it is written
        st["done"] = write(root, st["began"], 1 / a.speed, upto, st["done"])
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(json.dumps(st))
    print(f"played {st['done']} of {len(timeline())} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
