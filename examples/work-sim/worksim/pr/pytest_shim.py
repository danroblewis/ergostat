#!/usr/bin/env python3
"""The AI arm's `pytest` (on its PATH): the repository's tests on the session's working tree, run in the dev container
(no network, hard limits), as the owner allowed (2026-12-06); never on the host. `pytest [ARGS]`."""
import os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import world as W  # noqa: E402

root = Path(os.environ["SIM_WORLD"])
args = [a for a in sys.argv[1:]] or ["tests/unit/ssg-module"]
ok, log = W.container_tests(root, "worktree", ["-m", "pytest", "-p", "no:cacheprovider", *args])
print(log.split("\n", 1)[-1])
sys.exit(0 if ok else 1)
