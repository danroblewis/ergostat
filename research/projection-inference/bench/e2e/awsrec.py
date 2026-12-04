"""A recording of aws-sim's world for ``ergostat run --replay`` (the e2e bench's ``aws`` case, ``--replay``), made at
once from its streams' batch mode rather than recorded live: a live run at speed 1 is the world's own minutes (20 of
them held one HPA rescale and one pod made, too few for any loop), while a batch is hours of it in seconds, with the
scenarios that move the controllers (``SCENARIOS``: two traffic spikes the HPA climbs and the ReplicaSets follow, and
the pod-loss workers whose lost pods the ReplicaSet controller replaces).

    python3 awsrec.py MINUTES [--seed N] [--start ISO] > recording.jsonl

Each line ``{at, event, source, data}``: ``source`` the collector ``ergostat.example.yaml`` names for the stream, ``at``
when it would arrive: its own time (``data.time``, or a metric stream's ``data.timestamp`` in ms) and a delivery lag
like live mode's (a service's own event 0-10 s; a metric stream's record and a load balancer's minute a minute or
three; the access log at the next five minutes), in the order it arrives."""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

AWS = Path(__file__).resolve().parents[4] / "examples" / "aws-sim"
STREAMS = {"world": "world-feed", "k8s_stream": "k8s-feed", "lb_stream": "lb-feed", "deploy_stream": "deploy-feed",
           "paging_stream": "paging-feed", "ec2_stream": "ec2-feed", "ebs_stream": "ebs-feed", "ecs_stream": "ecs-feed",
           "rds_stream": "rds-feed"}
SCENARIOS = ["traffic-spike@30m", "traffic-spike@150m", "pod-loss:mailer,resizer,exporter"]


def when(data: dict) -> float | None:
    t = data.get("time")
    if isinstance(t, str):
        return datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()
    ts = data.get("timestamp")
    return float(ts) / 1000.0 if isinstance(ts, int | float) else None


def lag(rng: random.Random, event: str, t: float) -> float:
    if event == "aws.metricstream":
        return rng.uniform(60, 180)
    if event == "lb.metrics":
        return rng.uniform(60, 120)
    if event == "lb.access":
        return (300 - t % 300) + rng.uniform(0, 5)
    return rng.uniform(0, 10)


def make(minutes: float, seed: int = 6, start: str = "2026-11-20T08:00:00Z") -> list[dict]:
    days = f"{minutes / 1440:.6f}"
    common = ["--seed", str(seed), "--days", days, "--start", start, "--loss-every", "10m"]
    for s in SCENARIOS:
        common += ["--scenario", s]
    out = []
    with tempfile.TemporaryDirectory() as d:
        procs = [subprocess.Popen([sys.executable, str(AWS / f"{s}.py"), "batch", *common, "--events",
                                   str(Path(d) / f"{s}.jsonl")], cwd=d, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL) for s in STREAMS]
        for p in procs:
            p.wait()
        subprocess.run([sys.executable, str(AWS / "helpdesk_stream.py"), "batch", "--days", days, "--speed", "1",
                        "--seed", "5", "--world", str(Path(d) / "world.jsonl"), "--events",
                        str(Path(d) / "helpdesk.jsonl")], cwd=d, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=True)
        rng = random.Random(seed)
        for s, src in [*STREAMS.items(), ("helpdesk", "helpdesk-feed")]:
            f = Path(d) / f"{s}.jsonl"
            if not f.exists():
                continue
            for x in f.read_text().splitlines():
                r = json.loads(x)
                t = when(r.get("data") or {})
                if t is None:
                    continue
                out.append({"at": round(t + lag(rng, r["event"], t), 3), "event": r["event"], "source": src,
                            "data": r["data"]})
    out.sort(key=lambda r: r["at"])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("minutes", type=float)
    ap.add_argument("--seed", type=int, default=6)
    ap.add_argument("--start", default="2026-11-20T08:00:00Z")
    a = ap.parse_args(argv)
    for r in make(a.minutes, a.seed, a.start):
        sys.stdout.write(json.dumps(r, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
