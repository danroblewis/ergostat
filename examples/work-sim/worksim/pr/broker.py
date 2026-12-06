"""The world's side of the AI arm's `gh` and `pytest` (ai_drive.py runs it during a turn). The session runs inside
Claude Code's OS sandbox, which may write only its working folder and the broker's: its `gh` and `pytest` are small
clients (CLIENT, written beside the queue) that drop a request in WORLD/.broker and wait for the answer, so they work
in any shell line the session writes (a pipe, a loop, `cd work && gh pr view`), and the world itself (its clock, its
GitHub, the container that runs the tests) stays outside the sandbox.

`gh pr view | checks | log NAME | reply THREAD TEXT | rerun NAME | answer QID TEXT`: the simulated GitHub, ticked first
to the session's virtual time. `accept`: the owner's acceptance test (done.md's, M2b) on the session's working tree, in
the dev container (the copy in oracle/, never the session's). `pytest [ARGS]`: the repository's tests on the session's working tree, in the dev
container, never on the host (the owner, 2026-12-06)."""
import contextlib
import io
import json
import os
import threading
import time
from pathlib import Path

import world as W

CLIENT = r'''#!/usr/bin/env python3
import json, os, sys, time, uuid
q = os.environ["SIM_BROKER"]
rid = uuid.uuid4().hex
tmp = os.path.join(q, f".{rid}.tmp")
json.dump({"cmd": os.path.basename(sys.argv[0]), "args": sys.argv[1:]}, open(tmp, "w"))
os.replace(tmp, os.path.join(q, f"req-{rid}.json"))
resp = os.path.join(q, f"resp-{rid}.json")
for _ in range(36000):
    if os.path.exists(resp):
        r = json.load(open(resp)); os.unlink(resp)
        sys.stdout.write(r["out"]); sys.stderr.write(r.get("err", "")); sys.exit(r["rc"])
    time.sleep(0.05)
sys.exit("timed out waiting for the world")
'''


class Broker:
    def __init__(self, root, pace):
        self.root, self.pace = Path(root), pace          # pace: {"real", "virtual", "speed"}
        self.q = self.root / ".broker"
        (self.q / "bin").mkdir(parents=True, exist_ok=True)
        for name in ("gh", "pytest", "accept"):
            p = self.q / "bin" / name
            p.write_text(CLIENT)
            p.chmod(0o755)
        self.stopping = threading.Event()
        self.t = threading.Thread(target=self.loop, daemon=True)

    def env(self):
        return {"SIM_BROKER": str(self.q), "PATH": f"{self.q / 'bin'}:{os.environ['PATH']}"}

    def start(self):
        self.t.start()
        return self

    def stop(self):
        self.stopping.set()
        self.t.join(10)

    def now(self):
        p = self.pace
        return p["virtual"] + (time.time() - p["real"]) * p["speed"]

    def handle(self, req):
        cmd, args = req.get("cmd"), req.get("args") or []
        if cmd == "accept":                               # done.md's acceptance test, on the working tree
            ok, log = W.container_tests(self.root, "worktree", ["-m", "pytest", "-q", "-p", "no:cacheprovider",
                                                                W.ACCEPT_AT],
                                        {W.ACCEPT_AT: (self.root / "oracle" / "accept_test.py").read_text()})
            return {"out": log.split("\n", 1)[-1] + "\n", "rc": 0 if ok else 1}
        if cmd == "pytest":
            ok, log = W.container_tests(self.root, "worktree", ["-m", "pytest", "-p", "no:cacheprovider",
                                                                *(args or ["tests/unit/ssg-module"])])
            return {"out": log.split("\n", 1)[-1] + "\n", "rc": 0 if ok else 1}
        W.World(self.root).tick(self.now())
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                W.World(self.root).gh(args)
            return {"out": out.getvalue(), "rc": 0}
        except (KeyError, IndexError, SystemExit) as e:
            return {"out": out.getvalue(), "err": f"gh: {e}\n", "rc": 1}

    def loop(self):
        while not self.stopping.is_set():
            for req in sorted(self.q.glob("req-*.json")):
                rid = req.name[4:-5]
                try:
                    r = self.handle(json.loads(req.read_text()))
                except Exception as e:                        # noqa: BLE001  (said to the session, never fatal)
                    r = {"out": "", "err": f"{type(e).__name__}: {e}\n", "rc": 1}
                req.unlink(missing_ok=True)
                tmp = self.q / f".resp-{rid}.tmp"
                tmp.write_text(json.dumps(r))
                os.replace(tmp, self.q / f"resp-{rid}.json")
            time.sleep(0.05)
