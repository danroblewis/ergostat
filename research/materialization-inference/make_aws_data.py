"""Make the aws-sim dataset: every stream of examples/aws-sim in batch mode (the same lines its collectors print live),
recorded as ergostat records a collector's line (source = the daemon's name, type = the line's "event", data = its
"data", item = null: a collector's event carries no item until a materialization takes it), one JSONL file, time-ordered.

The very high-rate, metric-like lines are thinned by a fixed stride so the set stays near 100k events (the access log
already is a 0.5% sample; the per-minute metrics streams keep one minute in STRIDE, the same minutes for every series). Thinning is by source and line
"event" only, never by anything the inference looks at, and each simulator's --expected (its resources' true states)
is kept beside the events for scoring.

    python3 make_aws_data.py OUT_DIR [--days 4] [--seed 6]
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parents[1] / "examples" / "aws-sim"
STRIDE = {"lb.access": 20, "k8s.metrics": 8, "lb.metrics": 4, "aws.metricstream": 4, "load.minute": 4,
          "app.metrics": 4}
FEEDS = [("world-feed", "world.py"), ("k8s-feed", "k8s_stream.py"), ("lb-feed", "lb_stream.py"),
         ("deploy-feed", "deploy_stream.py"), ("paging-feed", "paging_stream.py"), ("rds-feed", "rds_stream.py"),
         ("ecs-feed", "ecs_stream.py"), ("ec2-feed", "ec2_stream.py"), ("ebs-feed", "ebs_stream.py"),
         ("helpdesk-feed", "helpdesk_stream.py")]


def when(w: dict) -> float:
    """The line's own time, wherever its shape keeps it (used only to order the record, as delivery would)."""
    d = w.get("data") or {}
    for k in ("time", "timestamp", "at", "ts"):
        v = d.get(k) if isinstance(d, dict) else None
        if isinstance(v, (int, float)):
            return float(v) / (1000.0 if v > 1e11 else 1.0)
        if isinstance(v, str):
            try:
                return datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp()
            except ValueError:
                pass
    return float("nan")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--days", type=float, default=4)
    ap.add_argument("--seed", type=int, default=6)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    start = "2026-11-20T08:00:00Z"
    events = []
    for source, script in FEEDS:
        ev = out / f"{source}.jsonl"
        cmd = [sys.executable, str(SIM / script), "batch", "--seed", str(a.seed), "--start", start,
               "--days", str(a.days), "--events", str(ev), "--expected", str(out / f"{source}.expected.json")]
        if script == "world.py":
            cmd += ["--world", str(out / "world.jsonl")]
        if script == "helpdesk_stream.py":
            cmd += ["--world", str(out / "world.jsonl"), "--speed", "1"]
        r = subprocess.run(cmd, cwd=out, capture_output=True, text=True)
        if r.returncode:   # an option this simulator lacks: try without the extras
            cmd = [c for c in cmd if c not in ("--expected", str(out / f"{source}.expected.json"))]
            r = subprocess.run(cmd, cwd=out, capture_output=True, text=True)
        print(source, r.returncode, r.stderr.strip().splitlines()[-1:] if r.stderr else "", file=sys.stderr)
        seen = {}
        last = 0.0
        for raw in ev.read_text().splitlines():
            try:
                w = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(w, dict) or "event" not in w:
                continue
            k = w["event"]
            t = when(w)
            t = last if t != t else t
            seen[k] = seen.get(k, 0) + 1
            if k in STRIDE and (int(t // 60) if k != "lb.access" else seen[k]) % STRIDE[k]:
                continue          # thinned by the minute, so every series keeps the same minutes
            last = t
            events.append({"time": t, "type": k, "item": None, "source": source, "data": w["data"]})
    events.sort(key=lambda e: e["time"])
    with open(out / "events.jsonl", "w") as fh:
        for n, e in enumerate(events):
            fh.write(json.dumps({"id": f"e{n}", **e}) + "\n")
    print(len(events), "events:", out / "events.jsonl", file=sys.stderr)


if __name__ == "__main__":
    main()
