"""How long a new kind of object takes to become a materialization folded on the page under modelling2, step by step: a
copy of examples/aws-sim (AI off) with `use: modelling2, accept: all` runs; once its first wave of candidates has
settled (--warm minutes), a new kind (parcels: created, picked, shipped, delivered, keyed by parcel_id) is pushed
(POST /api/events), two events a second; then each step is timed from the parcels' first event: their 30th event, the
candidate suspected, folded and validated, the change made (proposed), testing, passed and accepted (written), the
engine's reload of the model (its log), and the first parcel item the page answers (GET /api/query, SQL over the item
views). Run it in the container:

    scripts/in_container.sh uv run python scripts/modelling2_latency.py [--warm 6] [--after 6]

Standard library and ergostat only."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIND = "parcel.changed"


def ints(x) -> list[int]:
    """Every whole number in a query's answer but its times (the count is the only one)."""
    if isinstance(x, bool):
        return []
    if isinstance(x, int):
        return [x] if x < 10**9 else []
    if isinstance(x, dict):
        return [n for k, v in x.items() if k not in ("since", "until", "step", "now", "t", "time") for n in ints(v)]
    if isinstance(x, list):
        return [n for v in x for n in ints(v)]
    return []


def push(url: str, token: str, evs: list[dict]) -> None:
    req = urllib.request.Request(f"{url}/api/events", data=json.dumps(evs).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    urllib.request.urlopen(req, timeout=30).read()


def parcels(url: str, token: str, sent: list, stop: threading.Event) -> None:
    """Parcels, one event each half second: 60 parcels, each created, picked, shipped and delivered, interleaved."""
    n = 0
    live: list = []
    while not stop.is_set() and n < 60 * 4:
        if len(live) < 6 and n // 4 < 60:
            live.append([f"pcl-{7000 + len(sent) // 4 + len(live)}", 0])
        pid, k = live.pop(0)
        steps = ["created", "picked", "shipped", "delivered"]
        e = {"event": KIND, "data": {"parcel_id": pid, "status": steps[k], "carrier": f"carrier-{int(pid[-1]) % 3}",
                                     "weight_g": 200 + 37 * (int(pid[-2:]) % 9)}}
        push(url, token, [e])
        sent.append(time.time())
        n += 1
        if k + 1 < 4:
            live.append([pid, k + 1])
        time.sleep(0.5)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--warm", type=float, default=6)
    ap.add_argument("--after", type=float, default=6)
    ap.add_argument("--port", type=int, default=8797)
    a = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="m2-lat-"))
    sim = work / "chirp"
    shutil.copytree(ROOT / "examples" / "aws-sim", sim)
    text = (sim / "ergostat.example.yaml").read_text()
    text = re.sub(r"(?m)^  modelling: \{use: modelling, with: \{[^}]*\}\}.*$",
                  "  modelling: {use: modelling2, with: {accept: all}}", text)
    (sim / "ergostat.yaml").write_text(text)
    env = {**os.environ, "ERGOSTAT_HOME": str(work / "home"), "ERGOSTAT_AI": f"python3 {sim / 'route_ticket.py'}"}
    os.environ["ERGOSTAT_HOME"] = env["ERGOSTAT_HOME"]
    log = open(work / "run.log", "w")
    proc = subprocess.Popen([sys.executable, "-m", "ergostat", "-C", str(sim), "run", "--foreground", "--port",
                             str(a.port)], cwd=sim, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    url = f"http://127.0.0.1:{a.port}"
    from ergostat import model as mdl
    from ergostat.store import Project
    sent: list = []
    stop = threading.Event()
    page: dict = {}
    reloads: list = []
    probes: list = []
    try:
        time.sleep(a.warm * 60)
        p = Project(mdl.load(sim))
        token = (p.dir / "intake.token").read_text().strip()
        t0 = time.time()
        th = threading.Thread(target=parcels, args=(url, token, sent, stop), daemon=True)
        th.start()
        end = t0 + a.after * 60
        while time.time() < end and proc.poll() is None:
            time.sleep(1)
            n_reloads = len(re.findall(r"changed: version", (work / "run.log").read_text()))
            if n_reloads > len(reloads):
                reloads += [time.time()] * (n_reloads - len(reloads))   # (the engine's log line has no time: seen here)
            names = [n for n in re.findall(r"(?m)^  ([a-z][a-z0-9_-]*):\n", (sim / "ergostat.yaml").read_text())
                     if "parcel" in n]
            for n in names:
                if n in page:
                    continue
                q = {"since": 3600 * 24 * 30, "points": 10, "queries": [{"id": "q0", "source": "sql", "text":
                     f"SELECT count(*) AS n FROM item_list WHERE materialization = '{n}'"}]}
                enc = base64.urlsafe_b64encode(json.dumps(q).encode()).decode().rstrip("=")
                w0 = time.time()
                try:
                    with urllib.request.urlopen(f"{url}/api/query?q={enc}", timeout=60) as r:
                        got = json.loads(r.read())
                except Exception as e:              # noqa: BLE001
                    got = {"error": str(e)}
                n_ = max(ints(got.get("results") or []), default=0)
                probes.append((round(time.time() - t0, 1), n, n_, str(got)[:300]))
                if n_:
                    page[n] = (time.time(), time.time() - w0, n_)
    finally:
        stop.set()
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    p = Project(mdl.load(sim))
    evs = p.events.query(n=None)
    first = sent[0] if sent else t0
    thirty = sent[29] if len(sent) >= 30 else None
    steps = [("30th parcel event", thirty)]
    cands = [e for e in evs if str(e["type"]).startswith("ergostat.candidate.") and "parcel" in str(e.get("item"))]
    for s in ("suspected", "folded", "validated"):
        steps.append((f"candidate {s}", next((e["time"] for e in cands if e["type"].endswith("." + s)), None)))
    chg = next((e["data"].get("change") for e in cands if e["type"].endswith(".written") and e["data"].get("change")),
               next((e["data"].get("change") for e in cands if e["type"].endswith(".validated") and e["data"].get("change")), None))
    cid = str(chg or "").rsplit("/", 1)[-1]
    mc = [e for e in evs if str(e["type"]).startswith("ergostat.model-change.") and cid and str(e.get("item")).endswith(cid)]
    for s in ("made", "testing", "passed", "accepted"):
        steps.append((f"change {s}", next((e["time"] for e in mc if e["type"].endswith("." + s)), None)))
    acc = dict(steps).get("change accepted")
    steps.append(("model reloaded by the engine", next((t for t in reloads if acc and t >= acc - 1), None)))
    pg = min(page.values(), default=None)
    steps.append(("first parcel item on the page", pg[0] if pg else None))
    steps.append(("candidate written", next((e["time"] for e in cands if e["type"].endswith(".written")), None)))
    print(f"parcels pushed: {len(sent)} events from {datetime.fromtimestamp(first, timezone.utc):%H:%M:%S}")
    prev = first
    for what, t in steps:
        if t is None:
            print(f"  {what:34} never")
            continue
        print(f"  {what:34} {t - first:7.1f} s after the first event  (+{t - prev:6.1f} s)")
        prev = max(prev, t)
    if pg:
        print(f"  (the page's first answer naming it took {pg[1]:.2f} s, {pg[2]} items)")
    for e in cands:
        print("  candidate", e["type"].rsplit(".", 1)[-1], round(e["time"] - first, 1), str(e["data"].get("why") or "")[:160],
              e["data"].get("change") or "")
    for e in mc:
        print("  change", e["type"].rsplit(".", 1)[-1], round(e["time"] - first, 1), e.get("source"))
    for x in probes[:2] + [x for x in probes if x[2]][:1]:
        print("  probe", x)
    print("work:", work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
