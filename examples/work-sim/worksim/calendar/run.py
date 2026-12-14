"""One run of the calendar world (a real document review replayed on a compressed calendar) on the engine: build the
world from the fetched public history, replay it through ergostat (``run --replay --fast``) with the arm's blocks, a
fresh ERGOSTAT_HOME and a VictoriaMetrics of its own, score the record, scan for canaries (the home's files, the
VictoriaMetrics data folder, and its HTTP API), and write score.json, truth.json and run.json (with the wall time).

    python3 -I run.py RUN --arm programs|plain --data DATA --port 18467 [--behind] [--meeting-share 0.75]

``plain`` is the person alone (the triage and minutes blocks cut from the model); ``--behind`` sets the person's
meeting share to 0.75 ("very far behind"). Never ~/.ergostat, never 127.0.0.1:8428. Needs ``victoria-metrics`` and
``uv`` on the PATH; ergostat is this repository's (``uv run --project REPO``).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REPO = os.path.dirname(os.path.dirname(ROOT))
sys.path.insert(0, ROOT)
from worksim import canary, scoring, truthfile  # noqa: E402
from worksim.clock import Clock  # noqa: E402
from worksim.record import Recorder, read  # noqa: E402


def start_vm(folder: str, port: int):
    if port == 8428:
        raise SystemExit("never the owner's VictoriaMetrics port")
    log = open(folder + ".log", "w")
    p = subprocess.Popen(["victoria-metrics", f"-storageDataPath={folder}", "-retentionPeriod=100y",
                          f"-httpListenAddr=127.0.0.1:{port}"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in p.stdout:          # wait for it by its own word, not by sleeping
        log.write(line)
        if "started server at" in line:
            break
    else:
        raise SystemExit("victoria-metrics did not start")
    import threading

    def drain():                   # keep reading, or a full pipe would stall it
        for line in p.stdout:
            log.write(line)
    threading.Thread(target=drain, daemon=True).start()
    return p, log


def run(R, arm, data, port, behind=False, meeting_share=None, seed=1):
    if arm not in ("programs", "plain"):
        raise SystemExit("arm: programs or plain")
    t0 = time.perf_counter()
    R = os.path.abspath(R)
    if os.path.exists(R):
        shutil.rmtree(R)
    os.makedirs(R)
    world, model, home, vm = (os.path.join(R, x) for x in ("world", "model", "home", "vm"))
    subprocess.run([sys.executable, "-I", os.path.join(HERE, "build_world.py"), data, world, "--seed", str(seed)],
                   check=True, capture_output=True)
    shutil.copytree(os.path.join(HERE, "model"), model)
    os.symlink(world, os.path.join(model, "world"))
    if arm == "plain":   # the person alone: no triage, no minutes reader
        y = open(os.path.join(model, "ergostat.yaml")).read()
        y = re.sub(r"\n  triage:\n(    .*\n)+", "\n", y)
        y = re.sub(r"\n  minutes:\n(    .*\n)+", "\n", y)
        open(os.path.join(model, "ergostat.yaml"), "w").write(y)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ERGOSTAT_", "PERSON_"))}
    env.update(ERGOSTAT_HOME=home, ERGOSTAT_METRICS_URL=f"http://127.0.0.1:{port}", SIM_WORLD=world)
    share = meeting_share if meeting_share is not None else (0.75 if behind else None)
    if share is not None:
        env["PERSON_MEETING_SHARE"] = str(share)
    p, vmlog = start_vm(vm, port)
    try:
        t_replay = time.perf_counter()
        r = subprocess.run(["uv", "run", "--project", REPO, "ergostat", "run", "--replay", "world/recording.jsonl",
                            "--fast", "--after", "1h"], cwd=model, env=env, capture_output=True, text=True)
        replay_s = time.perf_counter() - t_replay
        with open(os.path.join(R, "replay.log"), "w") as f:
            f.write(r.stdout + r.stderr)
        ev = subprocess.run(["uv", "run", "--project", REPO, "ergostat", "event", "--json", "-n", "1000000", "--since",
                             "3000d"], cwd=model, env=env, capture_output=True, text=True, check=True).stdout
        with open(os.path.join(R, "events.json"), "w") as f:
            f.write(ev)
        tag = arm + ("-behind" if share is not None else "")
        sc = subprocess.run([sys.executable, "-I", os.path.join(HERE, "score.py"), os.path.join(R, "events.json"),
                             os.path.join(world, "oracle", "truth.json"), home, vm, tag],
                            capture_output=True, text=True, check=True).stdout
        score = json.loads(sc)
        key = json.load(open(os.path.join(world, "oracle", "truth.json")))
        vm_found = canary.scan_vm(f"http://127.0.0.1:{port}", key["canaries"])
    finally:
        p.terminate()
        p.wait()
        vmlog.close()
    score["canary_leaks"]["vm_api_found"] = len(vm_found)
    score["canary_leaks"]["vm_api_where"] = sorted({w for v in vm_found.values() for w in v})[:5]
    # the recording of this run: the world's, then the score as score.* events at the round's end
    shutil.copyfile(os.path.join(world, "recording.jsonl"), os.path.join(R, "recording.jsonl"))
    cal = key["calendar"]
    rec = Recorder(R, Clock(cal["t_end"]), canaries=key["canaries"])
    scoring.emit(rec, score, {"module": "calendar", "arm": tag, "seed": seed})
    rec.finish()
    truthfile.write(R, truth(key, tag, seed))
    m = re.search(r"replay: .*\((\d+)x\)", r.stdout + r.stderr)
    out = {"module": "calendar", "arm": tag, "seed": seed, "wall_s": round(time.perf_counter() - t0, 1),
           "replay_s": round(replay_s, 1), "replay_speed": m.group(0) if m else None,
           "events": len(read(os.path.join(R, "recording.jsonl"))),
           "positive_control": canary.positive_control(os.path.join(R, ".scratch"))}
    with open(os.path.join(R, "run.json"), "w") as f:
        json.dump(out, f, indent=1)
    return {**score, "wall_s": out["wall_s"]}


def truth(key, arm, seed):
    return {
        "what": "a real document review (public IETF QUIC drafts, issues, minutes) replayed on a compressed calendar: "
                "reviewers' comments, coworkers' requests, a meeting whose minutes decide, a due date",
        "materializations": {
            "comment": {"key": "item", "states": ["received", "triaged", "decided", "dispositioned"],
                        "finished": ["dispositioned"]},
            "request": {"key": "item", "states": ["received", "answered"], "finished": ["answered"]},
            "meeting": {"key": "item", "states": ["held"], "finished": ["held"]},
        },
        "stocks": {"comments-open": "comments received, not yet dispositioned (comment: received)",
                   "requests-open": "coworkers' requests not yet answered (request: received)"},
        "flows": {
            "comments-received": {"from": None, "to": "comments-open", "kind": "disturbance",
                                  "families": ["reviewers/comment.received"],
                                  "law": "the real issues' creation times, compressed; 14 carried over arrive at t0"},
            "dispositions": {"from": "comments-open", "to": None, "kind": "valve",
                             "families": ["*/comment.dispositioned"], "law": "the person's capacity model (fake minutes)"},
            "requests-received": {"from": None, "to": "requests-open", "kind": "disturbance",
                                  "families": ["coworker-pm/request.received", "coworker-eng/request.received",
                                               "coworker-lead/request.received"],
                                  "law": "scripted coworkers, 0.25 a working hour"},
            "answers": {"from": "requests-open", "to": None, "kind": "valve", "families": ["*/request.answered"],
                        "law": "the person's, requests first"},
        },
        "loops": {
            "person": {"decides": "* comment.dispositioned", "sensor": "comments-open", "setpoint": 0, "sign": -1,
                       "acts_on": ["flow:dispositions", "flow:answers"], "every_s": 60, "lag_s": None,
                       "law": "every simulated minute (a working hour) the person spends the minutes left after meetings"},
        },
        "cascades": [],
        "decoys": ["reviewers/comment.replied: follow-ups that change no stock"],
        "disturbances": {
            "meeting": {"family": "calendar/meeting.held", "why": "the room decides 27 comments at once (a step)"},
            "due": {"family": "calendar/round.due", "at": key["calendar"]["t_end"]},
        },
        "run": {"module": "calendar", "arm": arm, "seed": seed, "comments": len(key["comments"]),
                "requests": len(key["requests"])},
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run")
    ap.add_argument("--arm", default="programs")
    ap.add_argument("--data", required=True)
    ap.add_argument("--port", type=int, default=18467)
    ap.add_argument("--behind", action="store_true")
    ap.add_argument("--meeting-share", type=float)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    print(json.dumps(run(a.run, a.arm, a.data, a.port, a.behind, a.meeting_share, a.seed), indent=1))
