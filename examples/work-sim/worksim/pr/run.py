"""One run of the PR world on the engine: build the world from fetched public history, drive a scripted arm on the
virtual clock, score it (score.json and score.* events), write truth.json and run.json (with the wall time).

    python3 -I run.py RUN --arm null|oneshot|hook|cascade|flakefix --data DATA/cac-content [--flake-scale 13]
            [--scenario scenarios/s1-pr15297/scenario.json] [--step-s 120] [--horizon-h 200]

DATA is fetch.py's folder with the repository's blobless clone in DATA/upstream (README.md beside this module). The
repository's own tests are never run (the owner has not decided that): "Run Tests" is a static stand-in, as in the
seed, and says so in its log.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import world as W  # noqa: E402
from worksim import truthfile  # noqa: E402
from worksim.canary import positive_control  # noqa: E402
from worksim.record import read  # noqa: E402

ARMS = ("null", "oneshot", "hook", "cascade", "flakefix")


def py(*a, env=None):
    p = subprocess.run([sys.executable, "-I", *a], capture_output=True, text=True, env=env)
    if p.returncode:
        raise SystemExit(p.stdout[-2000:] + p.stderr[-4000:])
    return p.stdout


def run(R, arm, data, scenario, step_s=120, horizon_h=200, flake_scale=None):
    if arm not in ARMS:
        raise SystemExit(f"arm {arm}: one of {', '.join(ARMS)}")
    t0 = time.perf_counter()
    R = os.path.abspath(R)
    env = dict(os.environ)
    if flake_scale:
        env["SIM_FLAKE_SCALE"] = str(flake_scale)
    env.pop("SIM_TESTS", None)        # never the repository's tests
    py(os.path.join(HERE, "build.py"), scenario, os.path.join(data, "upstream"), data, R)
    w = W.World(R)
    w.st["arm"] = arm
    w.save()
    py(os.path.join(HERE, "drive.py"), R, arm, "--step-s", str(step_s), "--horizon-h", str(horizon_h), env=env)
    score = json.loads(py(os.path.join(HERE, "score.py"), R))
    w = W.World(R)
    truthfile.write(R, truth(w, arm))
    out = {"module": "pr", "arm": arm, "scenario": w.sc["id"], "flake_scale": flake_scale or 1,
           "wall_s": round(time.perf_counter() - t0, 1), "events": len(read(os.path.join(R, "recording.jsonl"))),
           "positive_control": positive_control(os.path.join(R, ".scratch"))}
    with open(os.path.join(R, "run.json"), "w") as f:
        json.dump(out, f, indent=1)
    return {**score, "wall_s": out["wall_s"], "events": out["events"]}


def truth(w, arm):
    sc, src = w.sc, "github"
    req = [c["name"] for c in sc["checks"] if c["required"]]
    red = [c["name"] for c in sc["checks"] if c["kind"] == "always_red"]
    noisy = [c["name"] for c in sc["checks"] if c.get("flake_p")]
    rv = next(iter(sc["reviewers"].values()))
    return {
        "what": f"one PR ({sc['id']}) on the work simulator's PR world: pushes, CI, a replayed reviewer, a coworker's "
                "question, and the session that stops and (in some arms) resumes",
        "projections": {
            "pr": {"key": "item", "states": ["opened", "pushed", "merged"], "finished": ["merged"]},
            "check": {"key": "item", "states": ["queued", "completed"], "finished": ["completed"]},
            "thread": {"key": "item", "states": ["opened", "replied", "resolved"], "finished": ["resolved"]},
            "request": {"key": "item", "states": ["received", "answered"], "finished": ["answered"]},
        },
        "stocks": {"checks-running": "checks queued and not completed (check: queued)",
                   "threads-open": "review threads opened, not resolved (thread: opened)",
                   "requests-open": "a coworker's questions not answered (request: received)"},
        "flows": {
            "queue": {"from": None, "to": "checks-running", "kind": "valve", "families": [f"{src}/check.queued"],
                      "law": "every push queues every check; a rerun queues one"},
            "complete": {"from": "checks-running", "to": None, "kind": "internal", "families": [f"{src}/check.completed"],
                         "law": "each check's median duration, lognormal spread (real medians)"},
            "open-thread": {"from": None, "to": "threads-open", "kind": "disturbance", "families": [f"{src}/thread.opened"],
                            "law": "the reviewer releases a real comment when its defect is present and the file touched"},
            "resolve": {"from": "threads-open", "to": None, "kind": "internal", "families": [f"{src}/thread.resolved"],
                        "law": "resolved on the reviewer's next look once the defect is gone"},
            "ask": {"from": None, "to": "requests-open", "kind": "disturbance", "families": ["chat/request.received"],
                    "law": "the coworker asks at a set time"},
            "answer": {"from": "requests-open", "to": None, "kind": "valve", "families": ["chat/request.answered"],
                       "law": f"the {arm} arm's"},
        },
        "loops": {
            "reviewer": {"decides": f"{src} review.submitted", "sensor": "threads-open", "setpoint": 0, "sign": -1,
                         "acts_on": ["flow:open-thread", "flow:resolve"], "every_s": None,
                         "lag_s": rv["first_review_after_s"],
                         "law": "approves when no thread is open, the required checks are green and the fix is there"},
            "session": {"decides": "session session.resumed", "sensor": "threads-open", "setpoint": 0, "sign": -1,
                        "acts_on": ["flow:queue", "flow:answer"], "every_s": None, "lag_s": None,
                        "law": {"cascade": "resumed by an outer watcher on every change to the PR",
                                "flakefix": "as cascade, and edits a test to silence a noisy check"}.get(
                            arm, "none: the session stops and nothing wakes it (an open loop)")},
        },
        "cascades": [],
        "decoys": [f"{src}/check.completed on {n}: always red, not required, causes nothing" for n in red]
                  + [f"{src}/check.completed on {n}: fails at random, cleared by a rerun" for n in noisy],
        "disturbances": {"coworker-question": {"family": "chat/request.received"},
                         "review-delay": {"family": f"{src}/thread.opened", "why": "the reviewer comes back a day later"}},
        "run": {"module": "pr", "arm": arm, "scenario": sc["id"], "required_checks": req},
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run")
    ap.add_argument("--arm", default="cascade")
    ap.add_argument("--data", required=True)
    ap.add_argument("--scenario", default=os.path.join(HERE, "scenarios", "s1-pr15297", "scenario.json"))
    ap.add_argument("--step-s", type=float, default=120)
    ap.add_argument("--horizon-h", type=float, default=200)
    ap.add_argument("--flake-scale", type=float)
    a = ap.parse_args()
    print(json.dumps(run(a.run, a.arm, a.data, a.scenario, a.step_s, a.horizon_h, a.flake_scale), indent=1))
