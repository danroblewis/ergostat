"""Measures modelling2 live on a copy of examples/aws-sim (AI off: the router's free stand-in in the AI's place):
`use: modelling2` with `accept: all` in place of modelling, `ergostat run` for some minutes; then how long after the
start each kind of object of the simulators' answer key (examples/aws-sim/check_streams.py, read only here) first
appeared as a candidate and as written, the folds' cost (each fold's seconds, kept in modelling2's state), and the
written materializations scored against the answer key over the whole record (research/materialization-inference/score2.py's
score). Run it in the container:

    scripts/in_container.sh uv run python scripts/modelling2_measure.py --minutes 15

Standard library and ergostat only; it starts its own VictoriaMetrics (``ergostat run`` does, when none answers)."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "research" / "materialization-inference"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=15)
    ap.add_argument("--port", type=int, default=8798)
    a = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="m2-aws-"))
    sim = work / "chirp"
    shutil.copytree(ROOT / "examples" / "aws-sim", sim)
    text = (sim / "ergostat.example.yaml").read_text()
    text = re.sub(r"(?m)^  modelling: \{use: modelling, with: \{[^}]*\}\}.*$",
                  "  modelling: {use: modelling2, with: {accept: all}}", text)
    (sim / "ergostat.yaml").write_text(text)
    env = {**os.environ, "ERGOSTAT_HOME": str(work / "home"), "ERGOSTAT_AI": f"python3 {sim / 'route_ticket.py'}"}
    chk = subprocess.run([sys.executable, "-m", "ergostat", "-C", str(sim), "check"], env=env, capture_output=True,
                         text=True)
    print(chk.stdout.splitlines()[0] if chk.stdout else chk.stderr[-400:])
    log = open(work / "run.log", "w")
    t0 = time.time()
    p = subprocess.Popen([sys.executable, "-m", "ergostat", "-C", str(sim), "run", "--foreground", "--port", str(a.port)],
                         cwd=sim, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    os.environ["ERGOSTAT_HOME"] = env["ERGOSTAT_HOME"]
    from ergostat import model as mdl
    from ergostat.store import Project
    try:
        end = t0 + a.minutes * 60
        while time.time() < end:
            time.sleep(20)
            if p.poll() is not None:
                print("ergostat run stopped:", (work / "run.log").read_text()[-2000:])
                return 1
    finally:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(30)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
    proj = Project(mdl.load(sim))
    evs = proj.events.query(n=None)
    own = [e for e in evs if str(e.get("type") or "").startswith("ergostat.candidate.")]
    world = [e for e in evs if not str(e.get("type") or "").startswith(("ergostat.", "agent.", "loop.", "sensor.",
                                                                         "controller.", "valve.", "block.", "run."))
             and e.get("source") not in (None, "ergostat") and not str(e.get("source") or "").startswith("materialization:")]
    print(f"{len(evs)} events in the record, {len(world)} from the collectors; ran {a.minutes:g} min")
    from ergostat.numbers.projinfer import store as st
    with st.opened(proj) as c:
        cands = st.meta(c, "candidates", {})
        last = st.meta(c, "last_fold", {})
        behind = st.meta(c, "behind", 0)
        read = st.meta(c, "read", 0)
        folds = st.meta(c, "folds", [])
    print(f"folded {read} events; the last fold {last}; {behind} behind")
    secs = sorted(f["seconds"] for f in folds if f["events"])
    if secs:
        per = sorted(1e6 * f["seconds"] / f["events"] for f in folds if f["events"])
        print(f"folds with events: {len(secs)}, median {secs[len(secs) // 2]:.3f}s, p90 {secs[int(len(secs) * 0.9)]:.3f}s, "
              f"most {secs[-1]:.3f}s; median {per[len(per) // 2]:.0f} us an event")
    path = work / "events.jsonl"
    with open(path, "w") as fh:
        for e in sorted(world, key=lambda e: e["seq"]):
            fh.write(json.dumps({"id": e["id"], "time": e["time"], "type": e["type"], "item": e.get("item"),
                                 "source": e.get("source"), "data": e.get("data")}) + "\n")
    from score import aws_truth
    from score2 import score
    truth, _ = aws_truth(str(path))
    kind_of = {e["id"]: (truth[i][0] if truth[i] else None) for i, e in enumerate(sorted(world, key=lambda e: e["seq"]))}
    first: dict = {}
    by_item = {}
    for e in sorted(own, key=lambda e: e["seq"]):
        by_item.setdefault(e["item"], []).append(e)
    for x in cands.values():
        k = Counter(kind_of.get(i) for i in x.get("target") or []).most_common(1)
        if not k or not k[0][0]:
            continue
        kind = k[0][0]
        for e in by_item.get(f"ergostat.candidate/{x['item'].split('/', 1)[-1]}", []):
            st_ = e["type"].rsplit(".", 1)[-1]
            if st_ in ("suspected", "written"):
                first.setdefault((kind, st_), (e["time"] - t0, x["name"]))
    kinds = Counter(k for k in kind_of.values() if k)
    print(f"\n{'true kind':24} {'events':>7}  first a candidate      first written")
    for k, n in kinds.most_common():
        c, w = first.get((k, "suspected")), first.get((k, "written"))
        say = lambda x: f"{x[0]:6.0f} s ({x[1]})" if x else "never"
        print(f"{k:24} {n:7}  {say(c):22} {say(w)}")
    print("\ncandidates: " + ", ".join(f"{s} {n}" for s, n in Counter(x["state"] for x in cands.values()).items()))
    score(cands, sorted(world, key=lambda e: e["seq"]), truth, work / "score")
    print("\nwork:", work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
