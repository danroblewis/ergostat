#!/usr/bin/env python3
"""The valves behind triage and the fixer (the plant): ``tracker.py VERB ISSUE [TEXT ...]``. Each verb records what it
did as an event (``ergostat event --add``), so the issue moves, and prints what happened:

- ``triage ISSUE SEVERITY``: ``issue.triaged`` with its ``severity`` (low or high);
- ``decline ISSUE WHY``: ``issue.declined`` with its ``result`` (why);
- ``fix ISSUE RESULT``: ``issue.fixed`` with its ``result``; only a triaged issue can be fixed (else exit 1)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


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


def state(id_: str) -> str | None:
    got = subprocess.run([*ergostat(), "-C", str(ROOT), "item", id_, "--json"], capture_output=True, text=True)
    try:
        return json.loads(got.stdout).get("state")
    except ValueError:
        return None


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[0] not in ("triage", "decline", "fix") or not argv[1].startswith("issue/"):
        print("usage: tracker.py triage|decline|fix issue/N TEXT", file=sys.stderr)
        return 2
    verb, issue, text = argv[0], argv[1], " ".join(argv[2:])
    if verb == "triage":
        sev = text.strip().lower()
        if sev not in ("low", "high"):
            print(f"severity is low or high, not {text!r}", file=sys.stderr)
            return 1
        record("issue.triaged", issue, {"severity": sev})
        print(f"{issue} triaged, {sev}")
    elif verb == "decline":
        record("issue.declined", issue, {"result": text})
        print(f"{issue} declined: {text}")
    else:
        if state(issue) != "triaged":
            print(f"{issue} is not triaged: only a triaged bug is fixed", file=sys.stderr)
            return 1
        record("issue.fixed", issue, {"result": text})
        print(f"{issue} fixed: {text}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
