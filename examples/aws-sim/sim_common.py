"""What the four AWS simulators share: the clock and its anchor to real time, unique ids, AWS's event shapes (the
EventBridge envelope, a CloudTrail record), EventBridge's delivery (delays, at-least-once), the wrapper line, and
the modes (batch, tick, live, serve).

A simulator subclasses Sim: ``launch(rng, out, t)`` starts one new resource at simulated time t, ``step(rng, out, r)``
runs the step due at r["next"] (setting the next step and when, or None: it is gone), ``truth()`` says each
resource's true state. Standard library only.

Time. The simulation runs on its own clock (simulated seconds, from 0), and every event is stamped with the real time
that clock maps to: an anchor (simulated S0 at real R0) and a speed, with

    real = R0 + (sim - S0) / speed

so --speed 60 makes everything happen 60 times sooner than it would in AWS, and a tick only ever runs the simulation
up to the simulated time that maps to now: no event is stamped later than the moment it is printed. The anchor is
kept in the state file, so a restart catches up from where it stopped (its backlog stamped in the past, when it
happened). On a first start, R0 is now minus --backfill: the first tick prints that whole history at once.
"""

import argparse
import base64
import heapq
import json
import os
import random
import re
import sys
import time
import uuid
from datetime import datetime, timezone

ACCOUNTS = ["111111111111", "222222222222"]
REGIONS = ["us-east-1", "eu-west-1"]
HOUR = 3600.0
TRAIL = "AWS API Call via CloudTrail"
KEEP = 86400.0              # a finished resource is kept in the state (and --expected) this long, in real seconds


def iso(t: float) -> str:
    """Real time t as EventBridge writes it (whole seconds, rounded down: never later than t)."""
    return datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_ms(t: float) -> str:
    ms = int(t * 1000)
    return datetime.fromtimestamp(ms // 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms % 1000:03d}Z"


def duration(s: str) -> float:
    """'90s', '30m', '6h', '2d', '0' (or a bare number of seconds) in seconds."""
    s = str(s).strip()
    unit = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(s[-1:], None)
    try:
        return float(s[:-1]) * unit if unit else float(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{s!r}: a duration like 90s, 30m, 6h or 2d") from None


def when(s: str) -> float:
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        raise argparse.ArgumentTypeError(f"{s!r}: a UTC time like 2026-11-20T08:00:00Z") from None


def eventbridge(rng, detail_type, at, account, region, detail, resources=(), source="aws.x") -> dict:
    """An EventBridge event stamped at real time ``at``."""
    return {"version": "0", "id": str(uuid.UUID(int=rng.getrandbits(128), version=4)), "detail-type": detail_type,
            "source": source, "account": account, "time": iso(at), "region": region, "resources": list(resources),
            "detail": detail}


def iam_user(rng, account, user) -> dict:
    return {"type": "IAMUser", "principalId": f"AIDA{Sim.base32(rng, 17)}",
            "arn": f"arn:aws:iam::{account}:user/{user}", "accountId": account, "userName": user}


def assumed_role(account, role, session, invoked_by=None) -> dict:
    """A CloudTrail userIdentity for a role's session (a service's, or a controller's in the cluster)."""
    d = {"type": "AssumedRole", "principalId": f"AROA{role.upper()[:12]}:{session}",
         "arn": f"arn:aws:sts::{account}:assumed-role/{role}/{session}", "accountId": account,
         "sessionContext": {"sessionIssuer": {"type": "Role", "arn": f"arn:aws:iam::{account}:role/{role}",
                                              "accountId": account, "userName": role}}}
    if invoked_by:
        d["invokedBy"] = invoked_by
    return d


def cloudtrail(rng, at, account, region, service, name, request, response=None, user=None, identity=None,
               source=None) -> dict:
    """A CloudTrail record of an API call at real time ``at``, as EventBridge delivers it: by an IAM user (``user``)
    or by whoever ``identity`` says (an assumed role)."""
    detail = {"eventVersion": "1.09", "eventSource": f"{service}.amazonaws.com", "eventName": name,
              "awsRegion": region, "eventTime": iso(at), "eventType": "AwsApiCall",
              "eventID": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
              "requestID": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
              "userIdentity": identity or iam_user(rng, account, user),
              "sourceIPAddress": (identity or {}).get("invokedBy") or f"203.0.113.{rng.randint(1, 254)}",
              "userAgent": (identity or {}).get("invokedBy") or "aws-cli/2.17.0",
              "requestParameters": request, "responseElements": response,
              "readOnly": False, "managementEvent": True, "recipientAccountId": account}
    return eventbridge(rng, TRAIL, at, account, region, detail, source=source or f"aws.{service}")


def deliveries(rng, e) -> list[float]:
    """When EventBridge delivers an event, in seconds after its time: a service's own event 0-10 s after, a
    CloudTrail record 5-120 s, about 1% of either 2-15 min; about 2% a second time (the same id) up to 10 min
    later (at-least-once)."""
    if rng.random() < 0.01:
        lag = rng.uniform(120, 900)
    elif e["detail-type"] == TRAIL:
        lag = rng.uniform(5, 120)
    else:
        lag = rng.uniform(0, 10)
    return [lag] + ([lag + rng.uniform(1, 600)] if rng.random() < 0.02 else [])


def metric(namespace, name, dims, at, value, unit, account=ACCOUNTS[0], region=REGIONS[0], stream="shop-metrics",
           count=1) -> dict:
    """A CloudWatch metric stream's record (its JSON output format): one metric's minute, starting at real time
    ``at``, as Firehose delivers it."""
    v = round(float(value), 6)
    return {"metric_stream_name": stream, "account_id": account, "region": region, "namespace": namespace,
            "metric_name": name, "dimensions": dims, "timestamp": int(at) * 1000,
            "value": {"max": v, "min": v, "sum": round(v * count, 6), "count": count}, "unit": unit}


def snake(s: str) -> str:
    """CamelCase as a Prometheus exporter writes it: ReadLatency -> read_latency, HTTPCode_ELB_5XX -> httpcode_elb_5xx."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")


def exposition(name: str, labels: dict, value: float, at: float | None = None) -> dict:
    """One sample in Prometheus's text exposition format, as a line to print raw (``{"_text": ...}``): what a
    collector with ``metrics:`` prints (ergostat SPEC §6, *Metric samples*). ``at``: real time (epoch seconds)."""
    esc = lambda v: str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")   # noqa: E731
    lab = ",".join(f'{k}="{esc(v)}"' for k, v in labels.items())
    text = f"{name}{{{lab}}} {float(value)!r}" + (f" {int(at * 1000)}" if at is not None else "")
    return {"_text": text}


def cloudwatch_sample(record: dict, stat: str = "average") -> dict:
    """A metric stream record as cloudwatch_exporter names it: aws_rds_read_latency_average{db_instance_identifier=..}."""
    ns = snake(record["namespace"].split("/", 1)[1])
    labels = {snake(k): v for k, v in record["dimensions"].items()}
    v = record["value"]["sum"] if stat == "sum" else record["value"]["max"]
    return exposition(f"aws_{ns}_{snake(record['metric_name'])}_{stat}", labels, v, record["timestamp"] / 1000)


def printed(x: dict) -> str:
    """A line as printed: a sample's text raw, anything else as JSON."""
    return x["_text"] if "_text" in x else json.dumps(x)


class Sim:
    source = "aws.x"
    name = "x"                  # the default state file is .NAME-sim.json
    size = 15                   # the live count it keeps near (--size)
    speed = 60                  # the default --speed of tick, live and serve
    backfill = "6h"             # the default --backfill

    def __init__(self, seed: int, size: int, r0: float, speed: float):
        self.seed, self.size, self.ticks = seed, size, 0
        self.clock = 0.0                          # simulated seconds, from the start
        self.anchor = [0.0, r0, speed]            # [S0, R0, speed]: real = R0 + (sim - S0) / speed
        self.res: dict[str, dict] = {}            # key: the resource's truth, its next step ("step") and when ("next")
        self.held: list[list] = []                # [deliver at (real), event]: made, not delivered yet
        self.used: set[str] = set()               # every id and name given out, ever: none is given out twice
        self.extra: dict = {}                     # a simulator's own state

    # ---- state
    def dump(self) -> dict:
        d = dict(vars(self))
        d["used"] = sorted(self.used)
        return {k: v for k, v in d.items() if not k.startswith("_")}

    @classmethod
    def load(cls, d: dict):
        s = cls(d["seed"], d["size"], d["anchor"][1], d["anchor"][2])
        vars(s).update(d)
        s.used = set(d["used"])
        return s

    def save(self, path: str) -> None:
        tmp = f"{path}.tmp"
        with open(tmp, "w") as fh:
            json.dump(self.dump(), fh)
        os.replace(tmp, path)                     # (another feed may read it at any moment: never half written)

    # ---- time
    def real(self, sim: float) -> float:
        s0, r0, speed = self.anchor
        return r0 + (sim - s0) / speed

    def sim(self, real: float) -> float:
        s0, r0, speed = self.anchor
        return s0 + (real - r0) * speed

    def reanchor(self, real: float, speed: float) -> None:
        """From now on the clock's present (self.clock) is at real time ``real``, at ``speed``."""
        self.anchor = [self.clock, real, speed]

    # ---- ids
    def uid(self, make) -> str:
        """A new id from ``make()``, never one given out before (kept in the state, so across restarts too)."""
        while (x := make()) in self.used:
            pass
        self.used.add(x)
        return x

    @staticmethod
    def hex17(rng) -> str:
        return f"{rng.getrandbits(68):017x}"[-17:]

    @staticmethod
    def base32(rng, n: int) -> str:
        return base64.b32encode(rng.getrandbits(5 * n).to_bytes((5 * n + 7) // 8, "big")).decode()[:n]

    # ---- AWS's shapes
    def envelope(self, rng, detail_type, t, account, region, detail, resources=(), source=None):
        """An EventBridge event at simulated time t (stamped with the real time it maps to)."""
        at = self.real(t)
        return at, {"version": "0", "id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                    "detail-type": detail_type, "source": source or self.source, "account": account,
                    "time": iso(at), "region": region, "resources": list(resources), "detail": detail}

    def call(self, rng, out, t, account, region, service, name, user, request, response=None, source=None):
        """A CloudTrail record of an API call, as EventBridge delivers it."""
        at = self.real(t)
        detail = {"eventVersion": "1.09", "eventSource": f"{service}.amazonaws.com", "eventName": name,
                  "awsRegion": region, "eventTime": iso(at), "eventType": "AwsApiCall",
                  "eventID": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                  "requestID": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                  "userIdentity": {"type": "IAMUser", "principalId": f"AIDA{self.base32(rng, 17)}",
                                   "arn": f"arn:aws:iam::{account}:user/{user}", "accountId": account,
                                   "userName": user},
                  "sourceIPAddress": f"203.0.113.{rng.randint(1, 254)}", "userAgent": "aws-cli/2.17.0",
                  "requestParameters": request, "responseElements": response,
                  "readOnly": False, "managementEvent": True, "recipientAccountId": account}
        out.append(self.envelope(rng, TRAIL, t, account, region, detail, source=source))

    # ---- the simulation
    def launch(self, rng, out, t):
        raise NotImplementedError

    def step(self, rng, out, r):
        raise NotImplementedError

    def truth(self) -> dict:
        raise NotImplementedError

    def before(self, rng, out) -> float | None:
        """Called at the start of each advance; may return the latest simulated time this tick may reach."""
        return None

    def advance(self, until: float) -> list[tuple[float, dict]]:
        """Every launch and step from the clock up to ``until`` (simulated), in time order; the events they made,
        each with its real time. Launches come as a Poisson process at (size - live) an hour, so the live count
        stays near size."""
        rng = random.Random(f"{type(self).__name__}:{self.seed}:{self.ticks}")
        self.ticks += 1
        out: list[tuple[float, dict]] = []
        cap = self.before(rng, out)
        if cap is not None:
            until = min(until, cap)
        queue = [(r["next"], k) for k, r in self.res.items() if r["next"] is not None]
        heapq.heapify(queue)
        t = self.clock
        while True:
            live = len(queue)
            launch_at = t + rng.expovariate(max(self.size - live, 0.3) / HOUR)    # (memoryless: drawn afresh)
            step_at = queue[0][0] if queue else float("inf")
            if min(launch_at, step_at) > until:
                break
            if launch_at < step_at:
                t = launch_at
                had = set(self.res)
                self.launch(rng, out, t)
                for k in set(self.res) - had:
                    if self.res[k]["next"] is not None:
                        heapq.heappush(queue, (self.spaced(self.res[k], t), k))
            else:
                t, k = heapq.heappop(queue)
                r = self.res[k]
                self.step(rng, out, r)
                if r["next"] is not None:
                    heapq.heappush(queue, (self.spaced(r, t), k))
                else:
                    r["ended"] = self.real(t)
        self.clock = max(self.clock, until)
        return sorted(out, key=lambda x: x[0])

    def spaced(self, r: dict, t: float) -> float:
        """A resource's next step at least a real second after its last (at t), so that its events, which
        EventBridge stamps to the second, never share a second and their order stays in their times: at --speed 60,
        a 20-second transition in AWS would otherwise be a third of a second."""
        r["next"] = max(r["next"], self.sim(self.real(t) + 1.0))
        return r["next"]

    def deliver(self, events, by: float) -> list[dict]:
        """What EventBridge has delivered by real time ``by``, in the order it arrives. Each event is delayed in real
        seconds: a service's own event 0-10 s, a CloudTrail record 5-120 s (CloudTrail is slower), about 1% of either
        by 2-15 min; about 2% are delivered a second time (the same "id": at-least-once delivery) up to 10 min
        later. What is not due yet is held over to a later tick."""
        rng = random.Random(f"{type(self).__name__}:{self.seed}:deliver:{self.ticks}")
        for at, e in events:
            if rng.random() < 0.01:
                lag = rng.uniform(120, 900)
            elif e["detail-type"] == TRAIL:
                lag = rng.uniform(5, 120)
            else:
                lag = rng.uniform(0, 10)
            self.held.append([at + lag, e])
            if rng.random() < 0.02:
                self.held.append([at + lag + rng.uniform(1, 600), e])
        self.held.sort(key=lambda x: x[0])
        n = next((i for i, x in enumerate(self.held) if x[0] > by), len(self.held))
        due, self.held = [e for _, e in self.held[:n]], self.held[n:]
        return due

    def line(self, e: dict) -> dict:
        """The line ergostat records for one delivered event (a stream that is not EventBridge's says its own)."""
        return line(e)

    def readings(self) -> list[dict]:
        """Lines a tick prints after its events, such as a push sensor's ``{"reading": V, "sensor": "STOCK.SENSOR"}``
        (live, tick and serve; none by default)."""
        return []

    def prune(self, now: float) -> None:
        """Forget the resources gone more than KEEP ago (their ids stay used)."""
        self.res = {k: r for k, r in self.res.items() if r["next"] is not None or r.get("ended", now) > now - KEEP}


def line(e: dict) -> dict:
    """The light wrapper ergostat records: where it came from, and AWS's event whole."""
    return {"event": "aws.eventbridge", "data": e}


def main(cls, doc, add_args=None):
    ap = argparse.ArgumentParser(description=doc.strip().split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    b = sub.add_parser("batch", help="a whole stream at once, as files")
    t = sub.add_parser("tick", help="one step of a fleet kept in --state: what was delivered since, to stdout")
    lv = sub.add_parser("live", help="tick every --every seconds, forever")
    sv = sub.add_parser("serve", help="an ergostat daemon (SPEC 9.7): one tick for each run it is handed")
    for p in (b, t, lv, sv):
        p.add_argument("--seed", type=int, default=7, help="the same seed, the same fleet (default 7)")
        p.add_argument("--size", "--instances", type=int, default=cls.size,
                       help=f"the live count it keeps near (default {cls.size})")
        p.add_argument("--expected", help="write each resource's true state here (batch: default expected.json)")
        if add_args:
            add_args(p)
    b.add_argument("--start", type=when, default=when("2026-11-20T08:00:00Z"), help="the first event's time (UTC)")
    b.add_argument("--days", type=float, default=3, help="real days of events (default 3)")
    b.add_argument("--speed", type=float, default=1, help="lifecycles this many times faster than AWS (default 1)")
    b.add_argument("--events", default="events.jsonl")
    b.add_argument("--state", help="also write the final state here (what ebs_stream.py --ec2 reads)")
    for p in (t, lv, sv):
        p.add_argument("--speed", type=float, default=cls.speed,
                       help="lifecycles this many times faster than AWS; events are never stamped in the future "
                            f"(default {cls.speed:g})")
        p.add_argument("--backfill", type=duration, default=duration(cls.backfill),
                       help="on a first start, the real time of history to print at once, stamped in the past "
                            f"(default {cls.backfill})")
        p.add_argument("--catch-up", type=duration, default=duration("12h"),
                       help="after a stop longer than this, only this much of the gap is simulated (default 12h)")
        p.add_argument("--state", default=f".{cls.name}-sim.json", help="where the fleet is kept between ticks")
    lv.add_argument("--every", type=float, default=10, help="seconds between ticks (default 10)")
    a = ap.parse_args()
    a.expected = a.expected or ("expected.json" if a.mode == "batch" else None)

    def write_expected(f):
        if a.expected:
            tmp = f"{a.expected}.tmp"
            with open(tmp, "w") as fh:
                json.dump(f.truth(), fh, indent=2)
            os.replace(tmp, a.expected)

    def tick(f):
        now = time.time()
        if not getattr(f, "_fresh", False) and f.real(f.clock) < now - a.catch_up:            # stopped a long while: the sim skips to catch-up ago
            print(f"{cls.name}: {(now - f.real(f.clock)) / 3600:.1f} h since the last tick; simulating the last "
                  f"{a.catch_up / 3600:g} h of it", file=sys.stderr)
            f.reanchor(now - a.catch_up, a.speed)
        elif f.anchor[2] != a.speed:                      # a new speed: from the clock's present on
            f.reanchor(f.real(f.clock), a.speed)
        f._args, f._fresh = a, False
        due = f.deliver(f.advance(f.sim(now)), now)
        f.prune(now)
        f.save(a.state)
        write_expected(f)
        return due

    def fleet():
        try:
            with open(a.state) as fh:
                return cls.load(json.load(fh))
        except FileNotFoundError:
            f = cls(a.seed, a.size, time.time() - a.backfill, a.speed)
            f._fresh = True                               # (its backfill is not a stop to catch up on)
            return f

    if a.mode == "batch":
        f = cls(a.seed, a.size, a.start, a.speed)
        f._args = a
        made = f.advance(f.sim(a.start + a.days * 86400))
        delivered = f.deliver(made, float("inf"))
        with open(a.events, "w") as out:
            out.writelines(json.dumps(f.line(e)) + "\n" for e in delivered)
        write_expected(f)
        if a.state:
            f.save(a.state)
        print(f"{len(delivered)} lines ({len(made)} events) for {len(f.res)} resources: {a.events}", file=sys.stderr)
    elif a.mode == "tick":
        f = fleet()
        for e in tick(f):
            print(json.dumps(f.line(e)))
        for x in f.readings():
            print(printed(x))
    elif a.mode == "serve":         # the daemon protocol: {"op": "item", "run": ID} in; the run's lines out, tagged
        f = fleet()                 # with it, then {"done": 0, "run": ID}; {"op": "stop"} ends it
        for raw in sys.stdin:
            try:
                op = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(op, dict) or op.get("op") == "stop":
                break
            if op.get("op") == "item":
                run = op.get("run")
                for e in tick(f):
                    sys.stdout.write(json.dumps({**f.line(e), "run": run}) + "\n")
                for x in f.readings():
                    sys.stdout.write(printed(x) + "\n")
                print(json.dumps({"done": 0, "run": run}), flush=True)
    else:
        f = fleet()
        while True:
            for e in tick(f):
                print(json.dumps(f.line(e)), flush=True)
            for x in f.readings():
                print(printed(x), flush=True)
            sys.stdout.flush()
            time.sleep(a.every)
