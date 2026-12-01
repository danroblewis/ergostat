"""Measures examples/aws-sim's metric samples through ergostat (docs/SPEC.md section 6, *Metric samples*): the
example installed with AI off, a world whose orders database is slow from 40 minutes ago, ergostat run for a few
minutes; then the free series and the samples a minute in the metrics store, and the page's PromQL
(``GET /api/query``) reading RDS's read latency beside the api's queued requests. Run it in the container:

    scripts/in_container.sh uv run python scripts/aws_sim_metrics_measure.py --minutes 8

Standard library and ergostat only; it starts its own VictoriaMetrics (``ergostat run`` does, when none answers)."""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VM = "http://127.0.0.1:8428"


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read())


def promql(q: str) -> list:
    return get(f"{VM}/api/v1/query?" + urllib.parse.urlencode({"query": q}))["data"]["result"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=8)
    ap.add_argument("--port", type=int, default=8799)
    a = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="aws-sim-"))
    sim = work / "chirp"
    shutil.copytree(ROOT / "examples" / "aws-sim", sim)
    text = (sim / "ergostat.example.yaml").read_text().replace("ai: true", "ai: false").replace(", discover: true", "")
    (sim / "ergostat.yaml").write_text(text)
    now = time.time() // 60 * 60
    (sim / ".world.json").write_text(json.dumps({"seed": 6, "scenarios": ["dependency-outage@-40m", "none"],
                                                 "start": now - 86400, "origin": now, "speed": 1.0}))
    env = {**os.environ, "ERGOSTAT_HOME": str(work / "home")}
    log = open(work / "run.log", "w")
    p = subprocess.Popen([sys.executable, "-m", "ergostat", "-C", str(sim), "run", "--foreground", "--port", str(a.port)],
                         cwd=sim, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        end = time.time() + a.minutes * 60
        while time.time() < end:
            time.sleep(30)
            if p.poll() is not None:
                print((work / "run.log").read_text()[-3000:])
                return 1
            try:
                n = promql('count({ergostat_sensor!=""})')
                print(f"{(a.minutes * 60 - (end - time.time())) / 60:4.1f} min: "
                      f"{n[0]['value'][1] if n else 0} free series", flush=True)
            except OSError as e:
                print(f"waiting: {e}", flush=True)
        live = promql('count(last_over_time({ergostat_sensor!=""}[10m]))')
        per = promql('sum(count_over_time({ergostat_sensor!=""}[10m] offset 5m)) / 10')
        by = promql('count by (ergostat_sensor) (last_over_time({ergostat_sensor!=""}[10m]))')
        names = promql('count by (__name__) (last_over_time({ergostat_sensor!=""}[10m]))')
        print(f"live series (a sample in the last 10 min): {live[0]['value'][1]}")
        print(f"samples a minute (the 10 min before the last 5, every delayed one in): {float(per[0]['value'][1]):.0f}")
        print("by collector: " + ", ".join(f"{x['metric']['ergostat_sensor']} {x['value'][1]}" for x in by))
        print(f"{len(names)} metric names: " + ", ".join(sorted(x["metric"]["__name__"] for x in names)))
        q = {"since": 5400, "until": None, "points": 90, "queries": [
            {"id": "rds", "source": "promql", "text": "max(aws_rds_read_latency_average)"},
            {"id": "queued", "source": "promql", "text": 'sum(http_server_queued_requests{service="api"})'},
            {"id": "used", "source": "promql", "text": 'sum(db_client_connections_usage{service="api",state="used"})'}]}
        enc = base64.urlsafe_b64encode(json.dumps(q).encode()).decode().rstrip("=")
        got = get(f"http://127.0.0.1:{a.port}/api/query?q={enc}")
        answers = got.get("answers") or got.get("results") or got
        print("the page's PromQL (GET /api/query), the last 90 minutes by the minute:")
        print(json.dumps(answers)[:200])
        for x in (answers if isinstance(answers, list) else []):
            vals = [v for s in x.get("series", []) for v in s.get("values", []) if v is not None]
            print(f"  {x.get('id')}: {len(vals)} points, min {min(vals) if vals else None}, "
                  f"max {max(vals) if vals else None}")
        return 0
    finally:
        os.killpg(p.pid, signal.SIGTERM)
        try:
            p.wait(30)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)


if __name__ == "__main__":
    sys.exit(main())
