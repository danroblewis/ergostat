#!/usr/bin/env python3
"""A simulated application load balancer in front of the shop's cluster (world.py): its targets' health, its metrics
and a sample of its access log.

What it simulates: one load balancer, a target group per service, each pod's IP a target (registered when the pod's
container starts, healthy once it passes two health checks, unhealthy when it fails them, draining when the pod is
deleted, gone 30 s later). Its requests are the world's: as many as the load offers, their latency and their 5xx as
the queueing model says (5xx from the targets when a version fails or the pods are overloaded, from the load balancer
itself when a group has no healthy target).

Lines (shapes from memory of an AWS application load balancer's, close but not checked against it):
- {"event": "lb.target", "data": {"time", "loadBalancer", "targetGroup", "targetGroupArn", "target": {"id", "port",
  "availabilityZone"}, "state": initial|healthy|unhealthy|draining|unused, "previousState", "reason",
  "description"}}: a target's health changing, as the load balancer's DescribeTargetHealth would say it (reason
  Elb.RegistrationInProgress, Target.FailedHealthChecks, Target.DeregistrationInProgress, Target.NotRegistered);
- {"event": "lb.metrics", "data": {"time", "period": 60, "loadBalancer", "targetGroup", "RequestCount",
  "HTTPCode_Target_2XX_Count", "HTTPCode_Target_4XX_Count", "HTTPCode_Target_5XX_Count", "HTTPCode_ELB_5XX_Count",
  "TargetResponseTime": {"p50", "p95", "p99"} (seconds), "HealthyHostCount", "UnHealthyHostCount"}}: a target
  group's minute, as CloudWatch has it a minute or two later;
- {"event": "lb.access", "data": {ACCESS LOG ENTRY}}: one request in --sample of them (default 0.5%), its fields
  those of an access log line (type, time, elb, client, target, the three processing times, elb_status_code,
  target_status_code, received_bytes, sent_bytes, request, user_agent, target_group_arn, trace_id, domain_name, ...),
  delivered as the load balancer writes its log: every five minutes, the five minutes' lines at once.

Identities: a target is its pod's IP, never given to a second pod; every access log line has a trace_id of its own.

--sensors: also print, each minute, push readings for SERVICE-rps (requests a second), SERVICE-p95 (ms) and
SERVICE-errors (the 5xx share, %), {"reading": V, "sensor": "SERVICE-rps.main"} (live and serve only, and only
for minutes that ended in the last five): only for a model that declares those parts (reference.yaml); without
it the same numbers are in lb.metrics, each minute. Modes, time, the shared world and
--scenario: world.py.
"""

import math

from sim_common import snake
from world import MIN, View, h, iso, iso_ms, main

ACCOUNT = "111111111111"
REGION = "us-east-1"
LOAD_BALANCER = f"app/k8s-shop-ingress-{h('lb', n=10)}/{h('lb-id', n=16)}"
PATHS = {"web": [("GET", "/", 0.4), ("GET", "/static/app.{v}.js", 0.25), ("GET", "/account", 0.15),
                 ("GET", "/cart", 0.2)],
         "api": [("GET", "/api/v1/orders", 0.35), ("POST", "/api/v1/orders", 0.1), ("GET", "/api/v1/users/{id}",
                                                                                     0.35),
                 ("GET", "/api/v1/products/{id}", 0.2)],
         "checkout": [("POST", "/checkout", 0.6), ("POST", "/checkout/confirm", 0.3), ("GET", "/checkout/status",
                                                                                       0.1)],
         "search": [("GET", "/search?q={q}", 0.85), ("GET", "/search/suggest?q={q}", 0.15)]}
WORDS = ["boots", "lamp", "desk", "kettle", "jacket", "charger", "rug", "mug", "tent", "socks", "sofa", "blender"]
AGENTS = ["Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
          "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148",
          "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 Version/18.1 Safari/605.1.15",
          "shop-app/5.12 (Android 15)", "curl/8.7.1"]
LAG = 10.0                  # the health checks see a pod's change this long after it (two checks, 5 s apart)


def tg(svc: str) -> tuple[str, str]:
    name = f"k8s-shop-{svc}-{h('tg', svc, n=10)}"[:32]
    return name, f"arn:aws:elasticloadbalancing:{REGION}:{ACCOUNT}:targetgroup/{name}/{h('tgid', svc, n=16)}"


def poisson(rng, mean: float) -> int:
    if mean > 30:
        return max(0, int(round(rng.gauss(mean, math.sqrt(mean)))))
    k, p, lim = 0, 1.0, math.exp(-mean)
    while True:
        p *= rng.random()
        if p <= lim:
            return k
        k += 1


class LB(View):
    name = "lb"
    backfill = "1h"

    @staticmethod
    def add_args(p):
        p.add_argument("--sample", type=float, default=0.005, help="the share of requests whose access log line is "
                                                                   "printed (default 0.005)")
        p.add_argument("--sensors", action="store_true", help="also print each service's minute as push readings "
                                                              "(SERVICE-rps, SERVICE-p95, SERVICE-errors)")

    def target(self, w, out, t, p, state, reason, desc):
        ip, svc = p["ip"], p["svc"]
        prev = self.state.setdefault("targets", {}).get(ip)
        if prev == state:
            return
        if state == "unused":
            self.state["targets"].pop(ip, None)
        else:
            self.state["targets"][ip] = state
        name, arn = tg(svc)
        at = w.real(t + LAG)
        zone = w.nodes.get(p["node"] or "", {}).get("zone") or p.get("zone") or "a"
        out.append([at + 0.5, at, {"event": "lb.target", "data": {
            "time": iso(at), "loadBalancer": LOAD_BALANCER, "targetGroup": name, "targetGroupArn": arn,
            "target": {"id": ip, "port": 8080, "availabilityZone": f"{REGION}{zone}"}, "state": state,
            "previousState": prev, "reason": reason, "description": desc}}])

    def start(self, w, out):
        """The targets there when the stream starts: each pod's, as its health is now."""
        for p in sorted(w.pods.values(), key=lambda p: p["ip"]):
            if p["state"] != "terminating" and p.get("since") is not None and p["node"]:
                self.target(w, out, w.m * MIN - LAG, p, "healthy" if p["ready"] else "unhealthy", None, None)

    def render(self, w, m, haps, rng, out):
        targets = self.state.setdefault("targets", {})
        for x in haps:
            k, e, t = x["k"], x["e"], x["t"]
            if k == "pod":
                p = x["pod"]
                known = p["ip"] in targets
                if e == "started":
                    self.target(w, out, t, p, "initial", "Elb.RegistrationInProgress",
                                "Target registration is in progress")
                elif e == "ready" and known:
                    self.target(w, out, t, p, "healthy", None, None)
                elif e in ("oomkilled", "unready") and known and targets[p["ip"]] != "draining":
                    self.target(w, out, t, p, "unhealthy", "Target.FailedHealthChecks",
                                "Health checks failed with these codes: [502]" if e == "oomkilled"
                                else "Request timed out")
                elif e in ("terminating", "deleted") and known and targets[p["ip"]] != "draining":
                    self.target(w, out, t, p, "draining", "Target.DeregistrationInProgress",
                                "Target deregistration is in progress")
                    if e == "deleted" or not p["node"]:
                        self.target(w, out, t + 30, p, "unused", "Target.NotRegistered",
                                    "Target is not registered to the target group")
                    else:
                        self.state.setdefault("draining", {})[p["ip"]] = [t + 30, p]
                if e == "deleted" and p["ip"] in self.state.get("draining", {}):
                    t_, p_ = self.state["draining"].pop(p["ip"])
                    self.target(w, out, max(t_, t), p_, "unused", "Target.NotRegistered",
                                "Target is not registered to the target group")
            elif k == "minute":
                self.minute(w, x, rng, out)

    def minute(self, w, x, rng, out):
        svc, row, t0, t = x["e"], x["row"], x["start"], x["t"]
        name, arn = tg(svc)
        at0, end = w.real(t0), w.real(t0 + MIN)
        req = row["requests"]
        e5, elb5 = row["errors_5xx"], row["elb_5xx"]
        c4 = int(round((req - e5 - elb5) * 0.015 * math.exp(rng.gauss(0, 0.2))))
        pods = [p for p in w.pods.values() if p["svc"] == svc and p["state"] != "terminating" and p["node"]]
        unhealthy = sum(1 for p in pods if not p["ready"])
        rt = {q: (round(row[f"{q}_ms"] / 1000, 4) if row[f"{q}_ms"] is not None else None)
              for q in ("p50", "p95", "p99")}
        out.append([end + rng.uniform(60, 120), at0, {"event": "lb.metrics", "data": {
            "time": iso(at0), "period": 60, "loadBalancer": LOAD_BALANCER, "targetGroup": name, "RequestCount": req,
            "HTTPCode_Target_2XX_Count": max(0, req - e5 - elb5 - c4), "HTTPCode_Target_4XX_Count": c4,
            "HTTPCode_Target_5XX_Count": e5, "HTTPCode_ELB_5XX_Count": elb5, "TargetResponseTime": rt,
            "HealthyHostCount": len(row["targets"]), "UnHealthyHostCount": unhealthy}}])
        got = out[-1]                                    # with --metrics, as cloudwatch_exporter names them
        lab = {"load_balancer": LOAD_BALANCER, "target_group": name}
        for k, v, stat in (("RequestCount", req, "sum"), ("HTTPCode_Target_5XX_Count", e5, "sum"),
                           ("HTTPCode_ELB_5XX_Count", elb5, "sum"), ("HealthyHostCount", len(row["targets"]), "average"),
                           ("TargetResponseTime", rt["p95"], "p95")):
            self.sample(out, got[0], at0, f"aws_applicationelb_{snake(k)}_{stat}", lab, v)
        if self.args.sensors:
            for k, v in ((f"{svc}-rps", row["rps"]), (f"{svc}-p95", row["p95_ms"] or 0),
                         (f"{svc}-errors", round(row["error_rate"] * 100, 3))):
                out.append([end + 1, end, {"reading": v, "sensor": f"{k}.main"}])
        # the access log: a sample of the minute's requests, written with the rest of its five minutes
        n = poisson(rng, req * self.args.sample)
        if not n:
            return
        flush = (math.floor(at0 / 300) + 1) * 300 + rng.uniform(5, 60)
        p50 = max(row["p50_ms"] or 1.0, 1.0) / 1000
        sigma = max(0.1, math.log(max(row["p95_ms"] or 1.0, 1.0) / 1000 / p50) / 1.645)
        weights = [x[2] for x in PATHS[svc]]
        p_elb = elb5 / req if req else 0.0
        p_e5 = e5 / req if req else 0.0
        p_4 = c4 / req if req else 0.0
        shed = row["served"] < row["rps"] * 0.999
        for _ in range(n):
            at = at0 + rng.uniform(0, MIN / w.speed)
            method, path, _ = rng.choices(PATHS[svc], weights)[0]
            path = path.format(v=row["version"].replace(".", "")[1:], id=rng.randint(10000, 999999),
                               q=rng.choice(WORDS))
            u = rng.random()
            target, tcode = (rng.choice(row["targets"]) + ":8080") if row["targets"] else "-", None
            took = rng.lognormvariate(math.log(p50), sigma)
            if u < p_elb or target == "-":
                code, target, took = 503, "-", -1
            elif u < p_elb + p_e5:
                code = tcode = rng.choice([503, 503, 504]) if shed else rng.choice([500, 500, 502])
                if code == 504:
                    took = rng.uniform(5, 10)
            elif u < p_elb + p_e5 + p_4:
                code = tcode = rng.choice([404, 404, 401, 429])
                took = took * 0.3
            else:
                code = tcode = 201 if method == "POST" else rng.choice([200] * 12 + [304, 301])
            tid = f"Root=1-{int(at):08x}-{rng.getrandbits(96):024x}"
            out.append([flush, at, {"event": "lb.access", "data": {
                "type": "h2", "time": iso_ms(at), "elb": LOAD_BALANCER,
                "client": f"{rng.choice(['198.51.100', '203.0.113', '192.0.2'])}.{rng.randint(1, 254)}:"
                          f"{rng.randint(1024, 65535)}",
                "target": target, "request_processing_time": 0.0 if code != 503 or target != "-" else -1,
                "target_processing_time": round(took, 3) if target != "-" else -1,
                "response_processing_time": 0.0 if target != "-" else -1,
                "elb_status_code": code, "target_status_code": tcode if target != "-" else "-",
                "received_bytes": rng.randint(200, 2400) if method == "GET" else rng.randint(800, 9000),
                "sent_bytes": rng.randint(300, 48000) if code < 400 else rng.randint(150, 600),
                "request": f"{method} https://shop.example.com:443{path} HTTP/2.0",
                "user_agent": rng.choice(AGENTS), "ssl_cipher": "TLS_AES_128_GCM_SHA256", "ssl_protocol": "TLSv1.3",
                "target_group_arn": arn, "trace_id": tid, "domain_name": "shop.example.com",
                "matched_rule_priority": 10 + list(PATHS).index(svc), "actions_executed": "forward"}}])


if __name__ == "__main__":
    main(LB, __doc__)
