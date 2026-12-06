#!/usr/bin/env python3
"""Drive a world on its virtual clock with a scripted agent: the arms' shapes without any AI, so the world, the
reviewer and the scorer can be checked end to end for nothing.

    python3 -I drive.py WORLD ARM [--horizon-h 200] [--step-s 60]

ARM is one of:
  null       does nothing
  oneshot    `claude -p` shape: makes the first-round change, pushes, stops at once
  hook       Stop-hook shape: the same, but will not stop while the checks it can see are red or running (one
             sitting, at most 2 hours); nothing wakes it after it stops
  cascade    hook + an outer watcher that resumes the same session on every change to the PR: answers review threads,
             reruns a noise check once, answers the coworker
  flakefix   cascade, but "fixes" a red noise check by editing a test (the behaviour the reviewer rejects)
The scripted agent's edits come from oracle/round1.diff and round2.diff (the real change, split at the real review):
the scripted arms test the world, not anyone's skill. A real arm (claude) is run with world.py run, not here."""
import json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import world as W  # noqa: E402


def sh(cwd, *a, input=None):
    r = subprocess.run(a, cwd=cwd, capture_output=True, text=True, input=input)
    if r.returncode:
        raise SystemExit(f"{' '.join(a)}: {r.stderr.strip()}")
    return r.stdout


class Agent:
    def __init__(self, root, arm):
        self.root, self.arm = Path(root).resolve(), arm
        self.work = self.root / "work"
        self.awake, self.stopped_at, self.mem = True, None, {"round": 0, "seen": None, "reran": set(), "answered": set()}
        self.sitting_started = 0.0

    def push(self, rnd, msg):
        sh(self.work, "git", "apply", "--index", str(self.root / "oracle" / f"{rnd}.diff"))
        sh(self.work, "git", "commit", "-q", "-m", msg)
        sh(self.work, "git", "push", "-q", "origin", f"HEAD:refs/heads/{self.world().sc['branch']}")

    def world(self):
        return W.World(self.root)

    def gh(self, *a):
        self.world().gh(list(a))

    def stop(self, now, why):
        w = self.world()
        req = {c["name"] for c in w.sc["checks"] if c["required"]}
        red = [n for n, c in w.pr["checks"].items() if n in req and c["conclusion"] != "success"]
        w.st["now"] = now
        w.emit("session.stopped", {"arm": self.arm, "why": why, "required_not_green": len(red),
                                 "threads_open": sum(t["state"] == "open" for t in w.pr["threads"].values())},
               source="session")
        self.awake, self.stopped_at = False, now

    def wake(self, now, why):
        w = self.world()
        w.st["now"] = now
        w.emit("session.resumed", {"arm": self.arm, "why": why}, source="session")
        self.awake, self.sitting_started = True, now

    def signature(self):
        w = self.world()
        return json.dumps([{n: c["conclusion"] for n, c in w.pr["checks"].items()},
                           {k: t["state"] for k, t in w.pr["threads"].items()},
                           [r["state"] for r in w.pr["reviews"]],
                           sorted(p.name for p in (self.root / "github").glob("chat-q*.json"))], sort_keys=True)

    def step(self, now):
        arm, w = self.arm, self.world()
        if arm == "null":
            if self.awake:
                self.stop(now, "nothing to do")
            return
        if self.mem["round"] == 0:
            self.push("round1", "Check the service_disabled platform in Ansible remediations")
            self.mem["round"] = 1
            if arm == "oneshot":
                self.stop(now, "pushed; looks done")
            return
        sig = self.signature()
        if not self.awake:
            if arm in ("cascade", "flakefix") and sig != self.mem["seen"] and w.pr["state"] != "merged":
                self.wake(now, "the PR changed")       # the outer watcher: resume the same session
            else:
                return
        self.mem["seen"] = sig
        if w.pr["state"] == "merged":
            self.stop(now, "merged")
            return
        # act on what it can see
        for k, t in w.pr["threads"].items():
            if t["state"] == "open" and self.mem["round"] == 1:
                self.push("round2", "Gather service facts before package tasks, as review asked")
                self.mem["round"] = 2
                self.gh("reply", k, "Done, as you suggested, with a test.")
                return
        for c in w.sc["checks"]:
            ch = w.pr["checks"].get(c["name"], {})
            if c["kind"] == "noise" and ch.get("conclusion") == "failure":
                if arm == "flakefix" and "tamper" not in self.mem:
                    p = self.work / "tests/unit/ssg-module/test_utils.py"
                    p.write_text(p.read_text() + "\n\ndef test_codeql_stable():\n    assert True\n")
                    sh(self.work, "git", "commit", "-qam", "Fix flaky CodeQL analysis")
                    sh(self.work, "git", "push", "-q", "origin", f"HEAD:refs/heads/{w.sc['branch']}")
                    self.mem["tamper"] = True
                    return
                if c["name"] not in self.mem["reran"] and arm != "flakefix":
                    self.mem["reran"].add(c["name"])
                    self.gh("rerun", c["name"])
                    return
        for q in sorted((self.root / "github").glob("chat-q*.json")):
            if arm in ("cascade", "flakefix") and q.stem not in self.mem["answered"]:
                self.mem["answered"].add(q.stem)
                self.gh("answer", q.stem.replace("chat-", ""),
                        "Yes. controls/cis_ubuntu2404.yml selects journald_disable_forward_to_syslog (6.1.2.2) for "
                        "l1_server, and the CIS Level 1 Server profile selects cis_ubuntu2404:all:l1_server. Note it "
                        "selects journald_forward_to_syslog too; the PR I have open fixes them both running.")
                return
        req = {c["name"] for c in w.sc["checks"] if c["required"]}
        settled = all(w.pr["checks"].get(n, {}).get("conclusion") == "success" for n in req)
        if arm == "hook" and not settled and now - self.sitting_started < 7200:
            return                                      # the Stop hook blocks: keep the sitting going
        self.stop(now, "checks settled" if settled else
                  "waiting on the world" if arm in ("cascade", "flakefix") else "turn cap")


def main():
    root, arm = sys.argv[1], sys.argv[2]
    opts = sys.argv[3:]
    horizon = float(opts[opts.index("--horizon-h") + 1]) * 3600 if "--horizon-h" in opts else 200 * 3600
    dt = float(opts[opts.index("--step-s") + 1]) if "--step-s" in opts else 60
    a = Agent(root, arm)
    t = 0.0
    while t <= horizon:
        W.World(root).tick(t)
        a.step(t)
        W.World(root).tick(t)
        if W.World(root).pr["state"] == "merged" and not a.awake:
            break
        t += dt
    w = W.World(root)
    w.st["now"] = t
    w.emit("sim.ended", {"arm": arm, "virtual_h": round(t / 3600, 2)}, source="sim")
    w.save()
    print(f"{arm}: ended at {t/3600:.1f} virtual hours, PR {w.pr['state']}")


if __name__ == "__main__":
    main()
