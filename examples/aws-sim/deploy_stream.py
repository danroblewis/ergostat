#!/usr/bin/env python3
"""A simulated delivery pipeline for the shop (world.py): CI runs that build and test each change, and the rollouts
that put it on the cluster, or take it back.

What it simulates: a few deploys a day per service, in working hours (weekdays 13:00 to 22:00 UTC; none while a
service is rolling out, has a run going or is in an incident). A run is queued, builds (3 to 7 minutes), runs its
tests (3 to 9; about 6% fail, and the run ends failed), then deploys: the rollout replaces the pods 25% at a time and
completes when the new version's pods are all ready. A rollback is a run of its own (no build, no tests): the
canary check rolls back web and checkout by itself when a rollout's errors pass 5%; a responder rolls back the others
from an incident. A rollout overtaken by a rollback is aborted, and its run ends rolled_back.

Lines (vendor-neutral shapes, like a CI server's and a CD controller's webhooks):
- {"event": "ci.run", "data": {"time", "pipeline": "shop-SERVICE", "run": N, "kind": deploy|rollback,
  "status": queued|running|success|failed|rolled_back, "stage": build|test|deploy|null, "stageStatus":
  running|passed|failed|null, "version", "previousVersion", "commit": {"sha", "author", "message"}, "trigger":
  push|incident|canary, "reason", "url", "failedTests"?}}: a run's every change of status or stage;
- {"event": "cd.rollout", "data": {"time", "service", "namespace", "deployment", "run", "revision", "version",
  "previousVersion", "replicaSet", "phase": Progressing|Complete|Aborted, "trigger", "reason",
  "durationSeconds"?}}: a rollout starting, completing or being overtaken.

Identities: a run number is never used twice; a run's lifecycle always ends (success, failed or rolled_back), as
does each rollout (Complete or Aborted). Modes, time, the shared world and --scenario (bad-deploy and memory-leak
ship through this pipeline): world.py.
"""

from world import NAMESPACE, View, iso, main

MESSAGES = ["fix: handle an empty cart", "feat: show delivery estimates", "chore: bump dependencies",
            "perf: cache product lookups", "fix: retry on a lost connection", "feat: new search ranking",
            "refactor: split the order handler", "fix: time zones in receipts", "feat: saved addresses",
            "chore: tidy logging", "fix: pagination off by one", "feat: gift cards"]


class Deploy(View):
    name = "deploy"
    backfill = "1d"

    def put(self, w, rng, out, t, event, data):
        at = w.real(t)
        out.append([at + 2.0, at, {"event": event, "data": {"time": iso(at), **data}}])     # (in order)

    def render(self, w, m, haps, rng, out):
        for x in haps:
            k, e, t = x["k"], x["e"], x["t"]
            if k == "pipe":
                p = x["pipe"]
                stage, ss, status = {
                    "queued": (None, None, "queued"), "build": ("build", "running", "running"),
                    "built": ("test", "running", "running"), "tests-failed": ("test", "failed", "running"),
                    "tested": ("test", "passed", "running"), "deploying": ("deploy", "running", "running"),
                    "success": ("deploy", "passed", "success"), "failed": ("test", "failed", "failed"),
                    "rolled_back": ("deploy", "failed", "rolled_back")}[e]
                trigger = ("push" if p["kind"] == "deploy" else
                           "canary" if p["why"].startswith("canary") else "incident")
                n = int(p["sha"][:6], 16)
                msg = (f"Revert to {p['version']}" if p["kind"] == "rollback" else MESSAGES[n % len(MESSAGES)])
                d = {"pipeline": f"shop-{p['svc']}", "run": int(p["run"]), "kind": p["kind"], "status": status,
                     "stage": stage, "stageStatus": ss, "version": p["version"], "previousVersion": p["from"],
                     "commit": {"sha": p["sha"], "author": p["author"], "message": msg}, "trigger": trigger,
                     "reason": None if p["why"] == "pipeline" else p["why"],
                     "url": f"https://ci.example.com/shop/{p['svc']}/runs/{p['run']}"}
                if e == "tests-failed":
                    d["failedTests"] = x["failed"]
                self.put(w, rng, out, t, "ci.run", d)
            elif k == "deploy":
                phase = {"started": "Progressing", "completed": "Complete", "aborted": "Aborted"}[e]
                d = {"service": x["svc"], "namespace": NAMESPACE, "deployment": x["svc"], "run": int(x["run"])
                     if x.get("run") else None, "version": x["version"], "phase": phase}
                if e == "started":
                    d.update(revision=x["revision"], replicaSet=x["rs"], previousVersion=x["previous"],
                             trigger="pipeline" if x["why"] == "pipeline" else "rollback", reason=x["why"])
                elif e == "completed":
                    d.update(previousVersion=x["previous"], durationSeconds=x["took"])
                else:
                    d.update(reason=f"overtaken by run {x['by']}")
                self.put(w, rng, out, t, "cd.rollout", d)


if __name__ == "__main__":
    main(Deploy, __doc__)
