"""Synthetic event records for the materialization-inference benchmark, each with its answer key. Standard library only.

Every case is a seeded simulation of objects with lifecycles, written as ergostat records a collector's line:
``{"id", "time", "type", "source", "item": null, "causedby": null, "data"}``. Beside the events, the answer key:

- ``truth.jsonl``: one line an event, ``{"id": EVENT_ID, "of": [[TYPE, OBJECT, STATE], ...]}``: the object(s) the event
  is about (several when it is about several: an overlap), and each one's state after it. ``of`` is empty for an event
  about no object (a reading, a log line of noise).
- ``key.json``: ``{"types": {TYPE: {"keys": {"SOURCE/TYPE": [PATH, ...]}, "states", "start", "finished",
  "attributes", "note"}}, "non_objects": {"SOURCE/TYPE": WHY}}``: each object type's key fields per kind of event (the
  same id under different paths on different kinds of event), its states, start and finished states, and its
  attributes (set once). A path is the flattened path into the event (``data.invoice.id``, ``data.ref[]``); a key
  embedded in free text is ``data.msg~text``.

The cases (``CASES``):

    single      an order: one string key; each step its own event type with its own fields; readings beside it
    composite2  a ticket keyed by (org, number): each alone repeats
    composite3  a job keyed by (region, cluster, seq): each alone and each pair repeats; node readings whose node
                names are values on the jobs' events
    numeric     an invoice: integer ids under a different path on every event type, among integer amounts and
                payment numbers from the same range
    longlife    subscriptions and documents that live the whole record (dozens of events each), among many short sessions
    shared      a CI run and its steps (1:N, the step keyed by run + step), a rollout named by its run's number
                (another object, the same value), issues and pull requests numbered from one sequence
    overlap     a dispatch event about an order, a courier and a vehicle at once; a transfer about two accounts
    logtext     every event the same type; the ids inside log messages ("Job 4f2a1c started on w-3")
    mix         all of the above in one record

Every event carries a ``meta`` block of things that are not objects: a constant (``schema``, ``env``), a per-event
unique id (``request_id``), a few-valued host, a float.

    python3 gen.py CASE OUT_DIR [--seed N] [--events N] [--drift rename|rename-key|newkind|keyformat [--drift-at 0.5]]

``--drift`` changes the record upstream from halfway on (``drift``): a field renamed, a new kind of event, a key's
format; for the self-healing bench (heal.py).
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

T0 = 1767225600.0          # 2026-01-01T00:00:00Z
DAY = 86400.0
WORDS = ("alpha bravo cedar delta ember fable grove harbor ivory juniper kelp lumen maple nectar onyx pine quartz "
         "raven sable tundra umber velvet willow xenon yarrow zephyr").split()


def hexid(rng: random.Random, n: int = 8) -> str:
    return f"{rng.getrandbits(4 * n):0{n}x}"


def words(rng: random.Random, k: int) -> str:
    return " ".join(rng.choice(WORDS) for _ in range(k))


class Case:
    """The events of one case and its key, filled by the case's function."""

    def __init__(self, name: str, rng: random.Random, n: int, horizon: float):
        self.name, self.rng, self.n, self.H = name, rng, n, horizon
        self.recs: list = []          # (t, source, type, data, [[type, obj, state], ...])
        self.types: dict = {}
        self.non_objects: dict = {}

    def type(self, name: str, keys: dict, states: list, start: list, finished: list, attributes: list,
             note: str = "") -> str:
        q = f"{self.name}:{name}"
        self.types[q] = {"keys": keys, "states": states, "start": start, "finished": finished,
                         "attributes": attributes, "note": note}
        return q

    def emit(self, t: float, source: str, typ: str, data: dict, of: list) -> None:
        if 0 <= t < self.H:
            self.recs.append((t, source, typ, data, of))

    def walk(self, t: float, first: str, nxt: dict, dwell: float, most: int = 400) -> list:
        """A lifecycle: [(time, step)] from ``first``, each next step drawn from ``nxt[step]`` ([(step, weight)]), an
        exponential dwell between; ends at a step with no next, or past the horizon."""
        out, s = [(t, first)], first
        while s in nxt and len(out) < most:
            t += self.rng.expovariate(1.0 / dwell)
            if t >= self.H:
                break
            steps, w = zip(*nxt[s])
            s = self.rng.choices(steps, w)[0]
            out.append((t, s))
        return out

    def readings(self, source: str, typ: str, series: list[dict], share: float, value) -> None:
        """Metric-like series: each of ``series`` (its labels) every interval, about ``share`` of the case's events."""
        k = max(1, int(self.n * share))
        every = self.H * len(series) / k
        for j, labels in enumerate(series):
            t = self.rng.uniform(0, every)
            while t < self.H:
                self.emit(t, source, typ, {**labels, "value": value(self.rng)}, [])
                t += every
        self.non_objects[f"{source}/{typ}"] = "readings: a metric series"

    def full(self, share: float = 1.0) -> bool:
        return len(self.recs) >= self.n * share


# ---------------------------------------------------------------- the cases


def single(c: Case) -> None:
    rng, src = c.rng, "shop"
    T = c.type("order", {f"{src}/order.{s}": ["data.order_id"] for s in
                         ("created", "paid", "shipped", "delivered", "cancelled", "refunded")},
               ["open", "paid", "shipped", "delivered", "cancelled", "refunded"], ["open"],
               ["delivered", "cancelled", "refunded"], ["data.customer", "data.currency"],
               "one string key; each step its own event type")
    nxt = {"created": [("paid", 85), ("cancelled", 15)], "paid": [("shipped", 95), ("refunded", 5)],
           "shipped": [("delivered", 1)]}
    state = {"created": "open", "paid": "paid", "shipped": "shipped", "delivered": "delivered",
             "cancelled": "cancelled", "refunded": "refunded"}
    c.readings(src, "shop.queue", [{"queue": q} for q in ("pick", "pack", "ship")], 0.2,
               lambda r: r.randint(0, 40))
    i = 0
    while not c.full():
        i += 1
        oid = f"ord-{hexid(rng, 6)}{i}"
        cust, cur = f"cust-{rng.randint(1, 800)}", rng.choice(["EUR", "USD", "GBP"])
        for t, s in c.walk(rng.uniform(0, c.H), "created", nxt, 3 * 3600):
            d = {"order_id": oid}
            if s == "created":
                d |= {"customer": cust, "currency": cur, "amount": round(rng.uniform(5, 500), 2),
                      "lines": [{"sku": f"sku-{rng.randint(1, 300)}", "qty": rng.randint(1, 4)}
                                for _ in range(rng.randint(1, 3))]}
            elif s == "paid":
                d |= {"payment": {"method": rng.choice(["card", "wallet", "transfer"]), "txn": hexid(rng, 12)}}
            elif s == "shipped":
                d |= {"carrier": rng.choice(["post", "parcelco", "rapid"]), "tracking": hexid(rng, 10).upper()}
            elif s == "delivered":
                d |= {"signed_by": rng.choice(WORDS).title()}
            elif s == "cancelled":
                d |= {"reason": rng.choice(["customer", "stock", "fraud"])}
            else:
                d |= {"amount": round(rng.uniform(5, 500), 2)}
            c.emit(t, src, f"order.{s}", d, [[T, oid, state[s]]])


def composite2(c: Case) -> None:
    rng, src = c.rng, "desk"
    kinds = ("opened", "assigned", "commented", "resolved", "reopened", "closed")
    T = c.type("ticket", {f"{src}/ticket.{s}": ["data.org", "data.number"] for s in kinds},
               ["open", "assigned", "resolved", "closed"], ["open"], ["closed"], ["data.subject", "data.priority"],
               "(org, number): the number restarts in each org")
    nxt = {"opened": [("assigned", 8), ("commented", 2)], "assigned": [("commented", 5), ("resolved", 5)],
           "commented": [("commented", 3), ("resolved", 5), ("assigned", 1)], "resolved": [("closed", 8), ("reopened", 2)],
           "reopened": [("assigned", 1)]}
    state = {"opened": "open", "assigned": "assigned", "resolved": "resolved", "reopened": "open", "closed": "closed"}
    orgs = [f"org{k:02d}" for k in range(1, 26)]
    seq = {o: 0 for o in orgs}
    starts = sorted(rng.uniform(0, c.H) for _ in range(max(1, c.n // 5)))
    for t0 in starts:
        if c.full():
            break
        o = rng.choice(orgs)
        seq[o] += 1
        num, oid = seq[o], f"{o}#{seq[o]}"
        subj, prio, now = words(rng, 3), rng.choice(["low", "normal", "high"]), "open"
        for t, s in c.walk(t0, "opened", nxt, 5 * 3600):
            now = state.get(s, now)
            d = {"org": o, "number": num}
            if s == "opened":
                d |= {"subject": subj, "priority": prio, "channel": rng.choice(["mail", "web", "phone"])}
            elif s == "assigned":
                d |= {"assignee": f"agent{rng.randint(1, 30)}"}
            elif s == "commented":
                d |= {"author": f"agent{rng.randint(1, 30)}", "body": words(rng, 6)}
            elif s == "resolved":
                d |= {"resolution": rng.choice(["fixed", "duplicate", "wontfix"])}
            c.emit(t, src, f"ticket.{s}", d, [[T, oid, now]])


def composite3(c: Case) -> None:
    rng, src = c.rng, "sched"
    kinds = ("queued", "started", "progress", "succeeded", "failed")
    T = c.type("job", {f"{src}/job.{s}": ["data.region", "data.cluster", "data.seq"] for s in kinds},
               ["queued", "running", "succeeded", "failed"], ["queued"], ["succeeded", "failed"],
               ["data.image", "data.user"], "(region, cluster, seq): each alone and each pair repeats")
    nxt = {"queued": [("started", 1)], "started": [("progress", 1)],
           "progress": [("progress", 3), ("succeeded", 3), ("failed", 1)]}
    state = {"queued": "queued", "started": "running", "progress": "running", "succeeded": "succeeded",
             "failed": "failed"}
    regions, clusters = [f"r{k}" for k in range(1, 5)], [f"c{k}" for k in range(1, 7)]
    nodes = [f"node-{k:02d}" for k in range(1, 25)]
    c.readings(src, "node.metrics", [{"node": x, "metric": m} for x in nodes for m in ("cpu", "mem")], 0.25,
               lambda r: round(r.random(), 3))
    seq = {}
    starts = sorted(rng.uniform(0, c.H) for _ in range(max(1, c.n // 5)))
    for t0 in starts:
        if c.full():
            break
        rg, cl = rng.choice(regions), rng.choice(clusters)
        seq[(rg, cl)] = seq.get((rg, cl), 0) + 1
        n = seq[(rg, cl)]
        oid = f"{rg}/{cl}/{n}"
        image, user = f"img-{rng.choice(WORDS)}:{rng.randint(1, 9)}", f"user{rng.randint(1, 60)}"
        for t, s in c.walk(t0, "queued", nxt, 600):
            d = {"region": rg, "cluster": cl, "seq": n}
            if s == "queued":
                d |= {"image": image, "user": user}
            elif s == "started":
                d |= {"node": rng.choice(nodes)}
            elif s == "progress":
                d |= {"pct": rng.randint(1, 99)}
            elif s == "succeeded":
                d |= {"duration_s": rng.randint(10, 5000)}
            else:
                d |= {"exit_code": rng.choice([1, 2, 137, 139])}
            c.emit(t, src, f"job.{s}", d, [[T, oid, state[s]]])


def numeric(c: Case) -> None:
    rng, src = c.rng, "billing"
    T = c.type("invoice", {f"{src}/invoice.issued": ["data.invoice.id"], f"{src}/invoice.sent": ["data.doc_no"],
                           f"{src}/payment.received": ["data.applies_to"], f"{src}/invoice.reminded": ["data.ref[]"],
                           f"{src}/invoice.written_off": ["data.target.id"]},
               ["issued", "sent", "overdue", "paid", "written_off"], ["issued"], ["paid", "written_off"],
               ["data.invoice.customer", "data.invoice.total_cents"],
               "an integer id under a different path on each event type, among integers of the same range")
    nxt = {"issued": [("sent", 1)], "sent": [("paid", 7), ("reminded", 3)],
           "reminded": [("reminded", 3), ("paid", 4), ("written_off", 3)]}
    state = {"issued": "issued", "sent": "sent", "paid": "paid", "reminded": "overdue", "written_off": "written_off"}
    typ = {"issued": "invoice.issued", "sent": "invoice.sent", "paid": "payment.received",
           "reminded": "invoice.reminded", "written_off": "invoice.written_off"}
    starts = sorted(rng.uniform(0, c.H) for _ in range(max(1, c.n // 3)))
    hi = 1000 + len(starts)
    for k, t0 in enumerate(starts):
        if c.full():
            break
        inv = 1000 + k
        cust, total = rng.randint(1, 500), rng.randint(1000, hi)       # amounts in the ids' own range
        level = 0
        for t, s in c.walk(t0, "issued", nxt, 2 * DAY):
            if s == "issued":
                d = {"invoice": {"id": inv, "customer": cust, "total_cents": total, "lines": rng.randint(1, 9)}}
            elif s == "sent":
                d = {"doc_no": inv, "channel": rng.choice(["email", "post"]), "copies": rng.randint(1, 3)}
            elif s == "paid":
                d = {"payment_id": rng.randint(1000, hi), "applies_to": inv, "amount_cents": total}
            elif s == "reminded":
                level += 1
                d = {"ref": [inv], "level": level}
            else:
                d = {"target": {"kind": "invoice", "id": inv}, "approved_by": rng.randint(1, 500)}
            c.emit(t, src, typ[s], d, [[T, str(inv), state[s]]])


def longlife(c: Case) -> None:
    rng = c.rng
    S = c.type("subscription", {f"subs/sub.{s}": ["data.sub_id"] for s in
                                ("started", "renewed", "plan_changed", "paused", "resumed", "cancelled")},
               ["active", "paused", "cancelled"], ["active"], ["cancelled"], ["data.country"],
               "lives the whole record: dozens of renewals")
    D = c.type("document", {f"docs/doc.{s}": ["data.doc_id"] for s in ("created", "updated", "archived")},
               ["draft", "archived"], ["draft"], ["archived"], ["data.owner", "data.title"],
               "created, then updated many times, then archived")
    X = c.type("session", {"web/session.begin": ["data.sid"], "web/session.end": ["data.sid"]},
               ["live", "ended"], ["live"], ["ended"], ["data.user"], "short and many: most of the record")
    nsub = max(8, c.n // 300)
    for k in range(nsub):
        sid, plan, country = f"s-{hexid(rng, 7)}", rng.choice(["basic", "plus", "pro"]), rng.choice(["DE", "FR", "US", "JP"])
        nxt = {"started": [("renewed", 1)], "renewed": [("renewed", 40), ("plan_changed", 3), ("paused", 2), ("cancelled", 1)],
               "plan_changed": [("renewed", 1)], "paused": [("resumed", 3), ("cancelled", 1)], "resumed": [("renewed", 1)]}
        st = "active"
        period = 0
        for t, s in c.walk(rng.uniform(0, 0.1 * c.H), "started", nxt, c.H / 60):
            st = {"paused": "paused", "cancelled": "cancelled", "resumed": "active", "started": "active"}.get(s, st)
            d = {"sub_id": sid}
            if s == "started":
                d |= {"plan": plan, "country": country}
            elif s == "renewed":
                period += 1
                d |= {"period": period, "amount": {"basic": 5, "plus": 10, "pro": 25}[plan]}
            elif s == "plan_changed":
                new = rng.choice(["basic", "plus", "pro"])
                d |= {"from_plan": plan, "to_plan": new}
                plan = new
            elif s == "cancelled":
                d |= {"reason": rng.choice(["price", "moved", "unknown"])}
            c.emit(t, "subs", f"sub.{s}", d, [[S, sid, st]])
    ndoc = max(8, c.n // 300)
    for k in range(ndoc):
        did, owner, title = f"doc{hexid(rng, 9)}", f"u{rng.randint(1, 200)}", words(rng, 2)
        rev = 0
        nxt = {"created": [("updated", 1)], "updated": [("updated", 60), ("archived", 1)]}
        for t, s in c.walk(rng.uniform(0, 0.1 * c.H), "created", nxt, c.H / 120):
            d = {"doc_id": did}
            if s == "created":
                d |= {"owner": owner, "title": title}
            elif s == "updated":
                rev += 1
                d |= {"rev": rev, "editor": f"u{rng.randint(1, 200)}", "chars": rng.randint(10, 9000)}
            c.emit(t, "docs", f"doc.{s}", d, [[D, did, "archived" if s == "archived" else "draft"]])
    while not c.full():
        sid, user = hexid(rng, 12), f"u{rng.randint(1, 200)}"
        t0 = rng.uniform(0, c.H)
        c.emit(t0, "web", "session.begin", {"sid": sid, "user": user, "agent": rng.choice(["ff", "cr", "sf"])},
               [[X, sid, "live"]])
        c.emit(t0 + rng.expovariate(1 / 900), "web", "session.end", {"sid": sid, "secs": rng.randint(1, 5000)},
               [[X, sid, "ended"]])


def shared(c: Case) -> None:
    rng = c.rng
    R = c.type("run", {"ci/run.started": ["data.run"], "ci/run.finished": ["data.run"]},
               ["running", "success", "failure"], ["running"], ["success", "failure"],
               ["data.repo", "data.branch", "data.sha"], "the parent of steps")
    P = c.type("step", {"ci/step.started": ["data.run", "data.step"], "ci/step.finished": ["data.run", "data.step"]},
               ["running", "passed", "failed"], ["running"], ["passed", "failed"], ["data.runner"],
               "a child of a run: (run, step), the step name repeats in every run")
    O = c.type("rollout", {f"cd/rollout.{s}": ["data.run"] for s in ("started", "progress", "completed", "aborted")},
               ["rolling", "completed", "aborted"], ["rolling"], ["completed", "aborted"], ["data.service"],
               "named by the run that built it: the same value, another object")
    I_ = c.type("issue", {"forge/issue.opened": ["data.number"], "forge/issue.closed": ["data.number"]},
                ["open", "closed"], ["open"], ["closed"], ["data.author"], "numbered from the same sequence as pulls")
    Q = c.type("pull", {f"forge/pull.{s}": ["data.number"] for s in ("opened", "merged", "closed")},
               ["open", "merged", "closed"], ["open"], ["merged", "closed"], ["data.author", "data.head"],
               "numbered from the same sequence as issues")
    run, number = 100, 1
    steps = ["checkout", "build", "test", "package", "publish"]
    while not c.full():
        t = rng.uniform(0, c.H)
        if rng.random() < 0.6:
            run += 1
            repo, sha = rng.choice(["api", "web", "worker"]), hexid(rng, 10)
            c.emit(t, "ci", "run.started", {"run": run, "repo": repo, "branch": rng.choice(["main", "dev"]),
                                            "sha": sha}, [[R, str(run), "running"]])
            ok = True
            for s in steps:
                t += rng.uniform(5, 30)
                runner = f"runner-{rng.randint(1, 8)}"
                c.emit(t, "ci", "step.started", {"run": run, "step": s, "runner": runner},
                       [[P, f"{run}/{s}", "running"]])
                t += rng.expovariate(1 / 120)
                ok = rng.random() < 0.93
                c.emit(t, "ci", "step.finished", {"run": run, "step": s, "outcome": "passed" if ok else "failed",
                                                  "secs": rng.randint(1, 600)}, [[P, f"{run}/{s}", "passed" if ok else "failed"]])
                if not ok:
                    break
            t += rng.uniform(1, 10)
            c.emit(t, "ci", "run.finished", {"run": run, "conclusion": "success" if ok else "failure"},
                   [[R, str(run), "success" if ok else "failure"]])
            if ok and rng.random() < 0.7:
                svc = f"svc-{repo}"
                t += rng.uniform(30, 300)
                c.emit(t, "cd", "rollout.started", {"run": run, "service": svc, "replicas": rng.randint(2, 9)},
                       [[O, str(run), "rolling"]])
                for _ in range(rng.randint(1, 4)):
                    t += rng.uniform(20, 120)
                    c.emit(t, "cd", "rollout.progress", {"run": run, "service": svc, "pct": rng.randint(10, 95)},
                           [[O, str(run), "rolling"]])
                end = "completed" if rng.random() < 0.9 else "aborted"
                c.emit(t + rng.uniform(20, 120), "cd", f"rollout.{end}", {"run": run, "service": svc}, [[O, str(run), end]])
        else:
            number += 1
            who = f"dev{rng.randint(1, 40)}"
            if rng.random() < 0.5:
                c.emit(t, "forge", "issue.opened", {"number": number, "title": words(rng, 4), "author": who},
                       [[I_, str(number), "open"]])
                if rng.random() < 0.8:
                    c.emit(t + rng.expovariate(1 / DAY), "forge", "issue.closed", {"number": number, "by": f"dev{rng.randint(1, 40)}"},
                           [[I_, str(number), "closed"]])
            else:
                c.emit(t, "forge", "pull.opened", {"number": number, "author": who, "head": f"feat/{rng.choice(WORDS)}"},
                       [[Q, str(number), "open"]])
                end = "merged" if rng.random() < 0.75 else "closed"
                c.emit(t + rng.expovariate(1 / (DAY / 2)), "forge", f"pull.{end}", {"number": number, "by": f"dev{rng.randint(1, 40)}"},
                       [[Q, str(number), end]])


def overlap(c: Case) -> None:
    rng = c.rng
    O = c.type("order", {"dispatch/order.placed": ["data.order"], "dispatch/order.assigned": ["data.order"],
                         "dispatch/order.delivered": ["data.order"]},
               ["placed", "assigned", "delivered"], ["placed"], ["delivered"], ["data.address"],
               "an assignment is about the order, its courier and its vehicle at once")
    C = c.type("courier", {"dispatch/courier.shift_started": ["data.courier"], "dispatch/courier.shift_ended": ["data.courier"],
                           "dispatch/order.assigned": ["data.courier"], "dispatch/order.delivered": ["data.courier"],
                           "dispatch/vehicle.checked_out": ["data.courier"]},
               ["idle", "busy", "off"], ["idle"], [], [], "long-lived: a shift every day")
    V = c.type("vehicle", {"dispatch/vehicle.checked_out": ["data.vehicle"], "dispatch/vehicle.returned": ["data.vehicle"],
                           "dispatch/order.assigned": ["data.vehicle"]},
               ["out", "in"], ["out"], [], ["data.plate"], "long-lived")
    A = c.type("account", {"bank/account.opened": ["data.account"], "bank/account.frozen": ["data.account"],
                           "bank/account.closed": ["data.account"], "bank/transfer.posted": ["data.from", "data.to"]},
               ["open", "frozen", "closed"], ["open"], ["closed"],
               ["data.holder"], "a transfer is about two accounts: data.from and data.to, each a key alone")
    days = max(1, int(c.H // DAY))
    couriers = [f"c-{k:03d}" for k in range(1, 3 + max(3, c.n // (days * 60)))]
    vehicles = {f"v{k:03d}": f"{rng.choice('ABCDEFGH')}{rng.randint(100, 999)}" for k in range(1, len(couriers) + 1)}
    accounts, acct_state = [], {}
    k = 0
    for day in range(days):
        if c.full(0.65):
            break
        base = day * DAY
        crew = rng.sample(couriers, max(2, len(couriers) * 2 // 3))
        vs = rng.sample(sorted(vehicles), len(crew))
        for cr, v in zip(crew, vs):
            t = base + 8 * 3600 + rng.uniform(0, 1800)
            c.emit(t, "dispatch", "courier.shift_started", {"courier": cr}, [[C, cr, "idle"]])
            c.emit(t + 60, "dispatch", "vehicle.checked_out", {"vehicle": v, "courier": cr, "plate": vehicles[v]},
                   [[V, v, "out"], [C, cr, "idle"]])
            t += 600
            while t < base + 17 * 3600:
                k += 1
                order = f"o{day:03d}{k:06d}"
                c.emit(t, "dispatch", "order.placed", {"order": order, "address": f"{rng.randint(1, 300)} {rng.choice(WORDS)} st",
                                                       "items": rng.randint(1, 5)}, [[O, order, "placed"]])
                t += rng.uniform(60, 900)
                c.emit(t, "dispatch", "order.assigned", {"order": order, "courier": cr, "vehicle": v,
                                                         "eta_min": rng.randint(5, 60)},
                       [[O, order, "assigned"], [C, cr, "busy"], [V, v, "out"]])
                t += rng.uniform(600, 3600)
                c.emit(t, "dispatch", "order.delivered", {"order": order, "courier": cr, "proof": hexid(rng, 10)},
                       [[O, order, "delivered"], [C, cr, "idle"]])
                t += rng.uniform(60, 1200)
            c.emit(t, "dispatch", "vehicle.returned", {"vehicle": v, "km": rng.randint(10, 300)}, [[V, v, "in"]])
            c.emit(t + 60, "dispatch", "courier.shift_ended", {"courier": cr}, [[C, cr, "off"]])
    while not c.full():
        t = rng.uniform(0, c.H)
        live = [a for a in accounts if acct_state[a] == "open"]
        if len(live) < 20 or rng.random() < 0.05:
            a = f"AC{rng.randint(10 ** 7, 10 ** 8 - 1)}"
            accounts.append(a)
            acct_state[a] = "open"
            c.emit(t, "bank", "account.opened", {"account": a, "holder": words(rng, 2).title()}, [[A, a, "open"]])
            continue
        if rng.random() < 0.02:
            a = rng.choice(live)
            acct_state[a] = rng.choice(["frozen", "closed"])
            c.emit(t, "bank", f"account.{acct_state[a]}", {"account": a}, [[A, a, acct_state[a]]])
            continue
        f, to = rng.sample(live, 2)
        c.emit(t, "bank", "transfer.posted", {"from": f, "to": to, "amount": round(rng.uniform(1, 2000), 2),
                                              "ref": hexid(rng, 10)}, [[A, f, "open"], [A, to, "open"]])
    c.recs.sort(key=lambda r: r[0])
    # (accounts: their events are made out of time order above; the state each one is in is re-derived in time order)
    now: dict = {}
    for r in c.recs:
        if r[1] == "bank":
            for x in r[4]:
                if r[2] == "account.opened":
                    now[x[1]] = "open"
                elif r[2] in ("account.frozen", "account.closed"):
                    now[x[1]] = r[2].split(".")[1]
                x[2] = now.get(x[1], "open")


def logtext(c: Case) -> None:
    rng = c.rng
    J = c.type("job", {"worker/log": ["data.msg~text"]}, ["queued", "running", "finished", "failed"], ["queued"],
               ["finished", "failed"], [], "the id is inside the message: \"Job 4f2a1c started on w-3\"")
    U = c.type("user", {"worker/log": ["data.msg~text"]}, ["in", "out"], ["in"], [], [],
               "inside the message: \"User u1234 logged in from 10.0.0.5\"; logs in and out again and again")
    users = [f"u{rng.randint(1000, 9999)}" for _ in range(max(5, c.n // 200))]
    nxt = {"queued": [("started", 1)], "started": [("progress", 2), ("finished", 3), ("failed", 1)],
           "progress": [("progress", 1), ("finished", 3), ("failed", 1)]}
    state = {"queued": "queued", "started": "running", "progress": "running", "finished": "finished", "failed": "failed"}

    def log(t, level, logger, msg, of):
        c.emit(t, "worker", "log", {"level": level, "logger": logger, "msg": msg}, of)

    every = c.H / max(1, int(c.n * 0.15))
    t = 0.0
    while t < c.H:
        log(t, "debug", "cache", f"Cache hit ratio {rng.random():.3f} over {rng.randint(100, 900)} lookups", [])
        t += every
    c.non_objects["worker/log (cache)"] = "readings inside log messages: \"Cache hit ratio 0.412 over 311 lookups\""
    c.non_objects["worker/log (gc)"] = "noise: \"GC pause 12 ms\""
    while not c.full():
        if rng.random() < 0.2:
            u = rng.choice(users)
            t = rng.uniform(0, c.H)
            log(t, "info", "auth", f"User {u} logged in from 10.0.{rng.randint(0, 255)}.{rng.randint(1, 254)}", [[U, u, "in"]])
            log(t + rng.expovariate(1 / 1800), "info", "auth", f"User {u} logged out after {rng.randint(5, 9000)}s",
                [[U, u, "out"]])
            continue
        if rng.random() < 0.1:
            log(rng.uniform(0, c.H), "debug", "gc", f"GC pause {rng.randint(1, 90)} ms", [])
            continue
        j = hexid(rng, 6)
        for t, s in c.walk(rng.uniform(0, c.H), "queued", nxt, 120):
            msg = {"queued": f"Job {j} queued by {rng.choice(users)}",
                   "started": f"Job {j} started on w-{rng.randint(1, 12)}",
                   "progress": f"Job {j} progress {rng.randint(1, 99)}%",
                   "finished": f"Job {j} finished in {rng.randint(5, 90000)} ms",
                   "failed": f"Job {j} failed: {rng.choice(['timeout after 30 s', 'exit code 137', 'lost worker'])}"}[s]
            log(t, "error" if s == "failed" else "info", "jobs", msg, [[J, j, state[s]]])
    # users log in and out many times: their state after each event, in time order
    c.recs.sort(key=lambda r: r[0])


CASES = {"single": single, "composite2": composite2, "composite3": composite3, "numeric": numeric,
         "longlife": longlife, "shared": shared, "overlap": overlap, "logtext": logtext}


def make(case: str, seed: int, events: int, days: float = 14.0) -> tuple[list, dict]:
    """The case's records ((time, source, type, data, of) in time order, ids not yet given) and its key."""
    names = list(CASES) if case == "mix" else [case]
    recs, key = [], {"types": {}, "non_objects": {}}
    for k, name in enumerate(names):
        rng = random.Random(f"{seed}/{name}")
        c = Case(name, rng, events // len(names), days * DAY)
        CASES[name](c)
        recs += c.recs
        key["types"].update(c.types)
        key["non_objects"].update(c.non_objects)
    recs.sort(key=lambda r: r[0])
    return recs, key


DRIFTS = ("rename", "rename-key", "newkind", "keyformat")


def drift(recs: list, key: dict, how: str, seed: int, at: float = 0.5) -> tuple[list, dict]:
    """The record changed upstream from ``at`` of its time on (the self-healing bench, modelling2 step 9), for the
    first object type of the key; the answer key says what changed (``key["drift"]``), and what each event is about
    is unchanged (an object stays itself, whatever its events now say):

    - ``rename``: an attribute's field renamed (its last name part given another: ``customer`` -> ``customer_ref``);
    - ``rename-key``: the key's field renamed alike, on every kind of event of the type;
    - ``newkind``: a new kind of event about the type's objects (``<prefix>.noted``, the key under a field of its own,
      ``ref``), after a third of their events, the object's state unchanged;
    - ``keyformat``: the key's values written in another format (upper case, ``:`` for ``-``: ``ord-4f2a`` ->
      ``ORD:4F2A``), the same objects."""
    if how not in DRIFTS:
        raise ValueError(f"drift: one of {', '.join(DRIFTS)}")
    rng = random.Random(f"{seed}/drift/{how}")
    tq = next(iter(key["types"]))
    T = key["types"][tq]
    cut = at * max(r[0] for r in recs)
    paths = sorted({p for ps in T["keys"].values() for p in ps})
    kpath = paths[0]
    fams = set(T["keys"])

    def mine(src, typ, of):
        return f"{src}/{typ}" in fams and any(o[0] == tq for o in of)

    def leaf_set(d: dict, path: str, fn):
        parts = path.split(".")[1:]                       # (data.X.Y: under data)
        cur = d
        for x in parts[:-1]:
            if not isinstance(cur.get(x), dict):
                return d
            cur[x] = dict(cur[x])
            cur = cur[x]
        if parts and parts[-1] in cur:
            fn(cur, parts[-1])
        return d

    out = []
    said = {"how": how, "at": round(cut, 3), "type": tq}
    if how in ("rename", "rename-key"):
        old = kpath if how == "rename-key" else next(p for p in T["attributes"] if p.startswith("data."))
        new = old.rsplit(".", 1)[0] + "." + old.rsplit(".", 1)[1] + "_ref"
        said.update(old=old, new=new)

        def ren(cur, leaf):
            cur[leaf + "_ref"] = cur.pop(leaf)
        for t, src, typ, data, of in recs:
            if t >= cut and mine(src, typ, of):
                data = leaf_set(dict(data), old, ren)
            out.append((t, src, typ, data, of))
    elif how == "keyformat":
        def val(data, path):
            for x in path.split(".")[1:]:
                data = data.get(x) if isinstance(data, dict) else None
            return data
        texts = [p for p in paths if any(isinstance(val(r[3], p), str) for r in recs[:2000] if mine(r[1], r[2], r[4]))]
        if not texts:
            raise ValueError("keyformat: the type's key holds no text (whole numbers have one format)")
        kpath = texts[0]
        said.update(field=kpath, format="upper case, ':' for '-'")

        def fmt(cur, leaf):
            v = cur[leaf]
            if isinstance(v, str):
                cur[leaf] = v.upper().replace("-", ":")
        for t, src, typ, data, of in recs:
            if t >= cut and mine(src, typ, of):
                data = leaf_set(dict(data), kpath, fmt)
            out.append((t, src, typ, data, of))
    else:                                             # newkind
        src0, typ0 = next(iter(fams)).split("/", 1)
        newt = typ0.split(".")[0] + ".noted"
        said.update(kind=f"{src0}/{newt}")
        seen: dict = {}
        for t, src, typ, data, of in recs:
            out.append((t, src, typ, data, of))
            if t < cut or not mine(src, typ, of):
                continue
            o = next(o for o in of if o[0] == tq)
            seen[o[1]] = seen.get(o[1], 0) + 1
            if rng.random() < 0.35:
                kv = data
                for x in kpath.split(".")[1:]:
                    kv = kv.get(x) if isinstance(kv, dict) else None
                if kv is None:
                    continue
                out.append((t + rng.uniform(1, 300), src0, newt,
                            {"ref": kv, "note": rng.choice(["checked", "flagged", "audited"]),
                             "by": f"agent{rng.randint(1, 9)}"}, [[tq, o[1], o[2]]]))
        T["keys"][f"{src0}/{newt}"] = ["data.ref"]
    out.sort(key=lambda r: r[0])
    key = {**key, "drift": said}
    return out, key


def write(recs: list, key: dict, out: Path, seed: int, meta: bool = True) -> int:
    """events.jsonl, truth.jsonl and key.json under ``out``; each event given a ``meta`` block of non-objects."""
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(f"{seed}/ids")
    hosts = [f"h{k}" for k in range(1, 7)]
    with open(out / "events.jsonl", "w") as ev, open(out / "truth.jsonl", "w") as tr:
        for t, src, typ, data, of in recs:
            eid = hexid(rng, 16)
            if meta:
                data = {**data, "meta": {"request_id": hexid(rng, 12), "host": rng.choice(hosts), "schema": 3,
                                         "env": "prod", "latency_ms": round(rng.lognormvariate(3, 1), 2)}}
            ev.write(json.dumps({"id": eid, "time": round(T0 + t, 3), "type": typ, "source": src, "item": None,
                                 "causedby": None, "data": data}) + "\n")
            tr.write(json.dumps({"id": eid, "of": of}) + "\n")
    key["non_objects"]["*/meta"] = "every event: constants (schema, env), a per-event unique request_id, a host, a float"
    (out / "key.json").write_text(json.dumps(key, indent=1))
    return len(recs)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case", choices=[*CASES, "mix"])
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--events", type=int, default=20_000)
    ap.add_argument("--drift", choices=DRIFTS, help="the record changed upstream halfway (the self-healing bench)")
    ap.add_argument("--drift-at", type=float, default=0.5, help="the share of the record's time the drift starts at")
    a = ap.parse_args()
    recs, key = make(a.case, a.seed, a.events)
    if a.drift:
        recs, key = drift(recs, key, a.drift, a.seed, a.drift_at)
    n = write(recs, key, Path(a.out), a.seed)
    print(f"{a.case} seed {a.seed}: {n} events, {len(key['types'])} object types -> {a.out}")


if __name__ == "__main__":
    main()
