"""A recording of aws-sim's world for ``ergostat run --replay`` (the e2e bench's ``aws`` case, ``--replay``), made at
once from its streams' batch mode rather than recorded live: a live run at speed 1 is the world's own minutes (20 of
them held one HPA rescale and one pod made, too few for any loop), while a batch is hours of it in seconds, with the
scenarios that move the controllers (``RECIPES``). ``loops-act`` (the default, round 10E) is a Monday's working
afternoon in which each of the nine true loops acts: a threefold traffic spike every 15 minutes, a bad canary every 5
(web and checkout in turn, each rolled back by the pipeline), versions of the api and search that leak memory (the
kubelet restarts their pods; the on-call rolls them back in the incidents that page), a node failing every 5 minutes
(the taint manager evicts its pods, the Auto Scaling group replaces it) and the pod-loss workers. ``two-spike`` is the
recording rounds 1 to 10 replayed: a Friday morning before the deploys start, two traffic spikes and pod loss.

    python3 awsrec.py MINUTES [--recipe loops-act|two-spike] [--seed N] [--start ISO] > recording.jsonl

Seeded and reproducible: the same recipe, seed and minutes make the same file, byte for byte.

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
# A recipe: the world's start, its seed and its scenarios (world.py's --scenario, each NAME[:TARGET][@WHEN], WHEN after
# the start). ``two-spike`` is rounds 1 to 10's recording (a Friday at 08:00, before the working day's deploys: two
# traffic spikes and the pod-loss workers); ``loops-act`` (round 10E, the default) one where each true loop acts.
RECIPES = {
    "two-spike": {"start": "2026-11-20T08:00:00Z", "seed": 6, "loss_every": "10m",
                  "scenarios": ["traffic-spike@30m", "traffic-spike@150m", "pod-loss:mailer,resizer,exporter"]},
    "loops-act": {"start": "2026-11-23T13:00:00Z", "seed": 10, "loss_every": "10m", "scenarios": [
        # load that varies: a threefold spike of 30 to 60 minutes every 15 minutes, on a different pair each time
        *[f"traffic-spike:{t}@{m}m" for m, t in zip(range(5, 240, 15), ["web,api", "checkout,search", "web",
                                                                         "api,search", "web,checkout", "api"] * 3)],
        # rollouts with a bad canary, web and checkout in turn every 5 minutes: the pipeline rolls each back
        *[f"bad-deploy:{['web', 'checkout'][i % 2]}@{-10 + 5 * i}m" for i in range(50)],
        # versions that leak memory, the kubelet restarting their pods; shipped again each hour, as the on-call rolls
        # them back in an incident
        *[f"memory-leak:api@{m}m" for m in range(-52, 240, 60)],
        *[f"memory-leak:search@{m}m" for m in range(-46, 240, 60)],
        # a node fails every 5 minutes: the taint manager evicts its pods, the Auto Scaling group replaces it
        *[f"node-failure@{m}m" for m in range(1, 240, 5)],
        "pod-loss:mailer,resizer,exporter"]},
}
RECIPE = "loops-act"
SCENARIOS = RECIPES["two-spike"]["scenarios"]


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


def make(minutes: float, seed: int | None = None, start: str | None = None, recipe: str = RECIPE) -> list[dict]:
    rc = RECIPES[recipe]
    seed = rc["seed"] if seed is None else seed
    start = start or rc["start"]
    days = f"{minutes / 1440:.6f}"
    common = ["--seed", str(seed), "--days", days, "--start", start, "--loss-every", rc["loss_every"]]
    for s in rc["scenarios"]:
        common += ["--scenario", s]
    out = []
    with tempfile.TemporaryDirectory() as d:
        procs = [subprocess.Popen([sys.executable, str(AWS / f"{s}.py"), "batch", *common, "--events",
                                   str(Path(d) / f"{s}.jsonl")], cwd=d, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL) for s in STREAMS]
        for p in procs:
            p.wait()
        subprocess.run([sys.executable, str(AWS / "helpdesk_stream.py"), "batch", "--days", days, "--start", start, "--speed", "1",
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
    ap.add_argument("--recipe", choices=sorted(RECIPES), default=RECIPE)
    ap.add_argument("--seed", type=int, help="the world's seed (default the recipe's)")
    ap.add_argument("--start", help="the first minute shown, ISO (default the recipe's)")
    a = ap.parse_args(argv)
    for r in make(a.minutes, a.seed, a.start, a.recipe):
        sys.stdout.write(json.dumps(r, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
