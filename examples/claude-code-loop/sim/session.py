#!/usr/bin/env python3
"""A scripted stand-in for Claude Code that runs the project's hooks as Claude Code does: ``session.py [--project
DIR] [--all]``. Never a model: what it does is written below, and where a hook answers, it does what Claude Code does
with the answer (a refused call's result is the refusal; a blocked stop goes on with the reason as its next prompt).

It writes its transcript where Claude Code would (``sim/state/hooked/<session>.jsonl``) and, at each step, runs the
commands the project's ``.claude/settings.json`` names (written by install_hooks.py) with the JSON Claude Code gives
them on standard input (``session_id``, ``transcript_path``, ``cwd``, ``hook_event_name``, ``tool_name``,
``tool_input``, ``tool_response``, ``stop_hook_active``, ``last_assistant_message``), ``CLAUDE_PROJECT_DIR`` set.

- **re-engaged** (``7e0e0005``): asked to fix dates before 1970; reads, edits ``src/dates.py``, and stops, saying it
  is fixed, never having run a test. The Stop hook sends it back ("1 file edited and not verified since
  (src/dates.py): run the tests or checks that cover it"); it runs the test (1 failed), edits, runs it (9 passed),
  and stops again: done.
- **limited** (``11a10006``): asked where the retry delay is set; it reads and searches on and on. Past the model's
  ``orient-calls`` the PreToolUse hook refuses the next call ("stop exploring: say what you found..."); it answers
  with what it found and stops: done.

Each starts once its time has come (20 s and 60 s after the first run; ``--all``: both at once); a session runs whole
in one go, its lines stamped as if over the last minute or two."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from transcript import Script  # noqa: E402

REENGAGED = "7e0e0005-0a0a-4b0b-8c0c-000000000005"
LIMITED = "11a10006-0a0a-4b0b-8c0c-000000000006"


class Claude:
    """One session: its transcript, written line by line, and the project's hooks run at each step."""

    def __init__(self, sid: str, project: Path, out: Path, t0: float):
        self.s = Script(sid, t0, cwd=str(project))
        self.project, self.path, self.done, self.said = project, out / f"{sid}.jsonl", 0, []
        self.hooks = (json.loads((project / ".claude" / "settings.json").read_text()).get("hooks") or {})
        self.stop_active = False

    def flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a") as f:
            for _, line in self.s.lines[self.done:]:
                f.write(json.dumps(line) + "\n")
        self.done = len(self.s.lines)

    def hook(self, event: str, extra: dict) -> dict:
        """Every command the settings name for this event, as Claude Code runs it; the first answer that says
        something."""
        self.flush()
        h = {"session_id": self.s.sid, "transcript_path": str(self.path), "cwd": str(self.project),
             "permission_mode": "default", "hook_event_name": event, **extra}
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.project)}
        for group in self.hooks.get(event) or []:
            for c in group.get("hooks") or []:
                p = subprocess.run(c["command"], shell=True, input=json.dumps(h), capture_output=True, text=True,
                                   env=env, timeout=c.get("timeout", 60))
                if p.returncode == 0 and p.stdout.strip():
                    try:
                        return json.loads(p.stdout)
                    except ValueError:
                        pass
        return {}

    def call(self, name: str, inp: dict, out: str, code: int = 0, more: dict | None = None) -> bool:
        """A tool call: PreToolUse first (a refusal is its result), then its result and PostToolUse. True if it ran."""
        tid = self.s.use(name, inp)
        ans = self.hook("PreToolUse", {"tool_name": name, "tool_input": inp, "tool_use_id": tid})
        hs = ans.get("hookSpecificOutput") or {}
        if hs.get("permissionDecision") == "deny":
            self.s.result(tid, hs.get("permissionDecisionReason") or "refused by a hook", error=True)
            self.refused = hs.get("permissionDecisionReason")
            self.flush()
            return False
        if code:
            self.s.result(tid, f"Exit code {code}\n{out}", error=True)
        else:
            self.s.result(tid, out, more=more)
        self.hook("PostToolUse", {"tool_name": name, "tool_input": inp, "tool_use_id": tid,
                                  "tool_response": more or {"stdout": out}})
        return True

    def read(self, path: str) -> bool:
        return self.call("Read", {"file_path": f"{self.project}/{path}"}, "(the file)")

    def grep(self, pattern: str) -> bool:
        return self.call("Grep", {"pattern": pattern}, "(matches)")

    def edit(self, path: str) -> bool:
        p = f"{self.project}/{path}"
        return self.call("Edit", {"file_path": p, "old_string": "a", "new_string": "b"},
                         f"The file {p} has been updated.", more={"filePath": p})

    def bash(self, cmd: str, out: str, code: int = 0) -> bool:
        return self.call("Bash", {"command": cmd}, out, code)

    def stop(self, text: str) -> str | None:
        """Its turn ends: the Stop hook may send it back (the reason, which Claude Code gives it to go on)."""
        self.s.say(text)
        ans = self.hook("Stop", {"stop_hook_active": self.stop_active, "last_assistant_message": text,
                                 "background_tasks": [], "session_crons": []})
        if ans.get("decision") == "block":
            self.stop_active = True
            self.s.lines.append((self.s.at, {**self.s._base("user"), "isMeta": True, "message": {
                "role": "user", "content": f"Stop hook feedback:\n{ans.get('reason')}"}}))
            self.flush()
            return ans.get("reason")
        self.stop_active = False
        self.flush()
        return None


def reengaged(project: Path, out: Path, t0: float) -> list[str]:
    c = Claude(REENGAGED, project, out, t0)
    c.s.prompt("Dates before 1970 parse as 1970; fix it.")
    c.flush()
    c.read("src/dates.py")
    c.grep("def parse_date")
    c.edit("src/dates.py")
    told = c.stop("Fixed: dates before 1970 now parse to negative timestamps.")
    log = [f"re-engaged: stop 1 -> {'sent back: ' + told if told else 'let stop'}"]
    if told:                                     # what Claude Code does with the reason: it goes on
        c.bash("uv run pytest -q tests/test_dates.py", "F........\n1 failed, 8 passed in 0.30s", code=1)
        c.read("src/dates.py")
        c.edit("src/dates.py")
        c.bash("uv run pytest -q tests/test_dates.py", ".........\n9 passed in 0.29s")
        told = c.stop("Fixed and verified: dates before 1970 parse correctly; the 9 date tests pass.")
        log.append(f"re-engaged: stop 2 -> {'sent back: ' + told if told else 'let stop'}")
    c.hook("SessionEnd", {"reason": "other"})
    return log


def limited(project: Path, out: Path, t0: float) -> list[str]:
    c = Claude(LIMITED, project, out, t0)
    c.s.prompt("Where is the retry delay set? Don't change anything.")
    c.flush()
    ran = 0
    for k in range(40):                          # it would read on and on
        ok = c.read(f"src/net/part{k}.py") if k % 2 else c.grep(f"retry_delay{k}")
        if not ok:
            break
        ran += 1
    told = c.stop("The retry delay is set in src/net/part7.py (`RETRY_DELAY`), read by the client at start.")
    c.hook("SessionEnd", {"reason": "other"})
    return [f"limited: {ran} calls ran, then refused: {getattr(c, 'refused', None)}",
            f"limited: stop -> {'sent back' if told else 'let stop'}"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=str(HERE / "state" / "project"))
    ap.add_argument("--out", default=str(HERE / "state" / "hooked"))
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    project, out = Path(a.project), Path(a.out)
    if not (project / ".claude" / "settings.json").exists():
        sys.path.insert(0, str(HERE))
        from install_hooks import install
        install(project, HERE.parent / "ergostat.yaml")
    note = out / "session.json"
    try:
        st = json.loads(note.read_text())
    except (OSError, ValueError):
        st = {"began": time.time(), "ran": []}
    now = time.time()
    for name, at, run in (("reengaged", 20, reengaged), ("limited", 60, limited)):
        if name in st["ran"] or (not a.all and now - st["began"] < at):
            continue
        for line in run(project, out, now - 120):
            print(line, file=sys.stderr)
        st["ran"].append(name)
    out.mkdir(parents=True, exist_ok=True)
    note.write_text(json.dumps(st))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
