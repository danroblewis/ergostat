"""Try to break hazard.evaluate: a queue served by a staffing level, decided every 15 minutes by
- program: desired = clamp(desired_prev + round(0.25 (x - 8)) outside a deadband |x - 8| <= 2), 1..12
- person:  the same law, but with probability eps a slip (no action, or the move off by 1-2)
- schedule: desired = round(3 + 4 daily(t)) + noise, no feedback (the open-loop decoy whose sensor shares its driver)
- random:  desired a random walk, independent of x (no loop)
The queue's arrivals follow a daily cycle; service grows with desired. Accepted = beats persistence, every copy, the
circular shift within the object, and is no copy.  uv run python killtest.py REPS DAYS
"""
import math
import random
import sys

from ergostat.numbers.dyninfer import hazard as hz


def daily(t, amp=0.6):
    return 1 + amp * math.sin(2 * math.pi * (t / 86400.0 - 0.3))


def world(kind, seed, days, eps=0.0):
    rng = random.Random(seed)
    P = 900.0
    x, d = 5.0, 3
    t = 0.0
    obj, ts, u, xs, fields = [], [], [], [], {"rec:hour": []}
    while t < days * 86400:
        lam = 6.0 * daily(t)                  # arrivals per period
        served = min(x, 2.0 * d * rng.uniform(0.7, 1.1))
        x = max(0.0, x + sum(1 for _ in range(int(lam * 3)) if rng.random() < 1 / 3) - served)
        seen = round(x)
        if kind in ("program", "person"):
            e = seen - 8
            want = d + (round(0.25 * e) if abs(e) > 2 else 0)
            if kind == "person" and rng.random() < eps:
                want = d if rng.random() < 0.5 else want + rng.choice([-2, -1, 1, 2])
            d = max(1, min(12, want))
        elif kind == "schedule":
            d = max(1, min(12, round(3 + 4 * (daily(t) - 1) / 0.6 * 0.6 + rng.choice([0, 0, 0, 1, -1]))))
        else:
            d = max(1, min(12, d + rng.choice([0, 0, 0, 0, 1, -1])))
        obj.append("o")
        ts.append(t)
        u.append(d)
        xs.append(seen)
        fields["rec:hour"].append(int(t // 3600) % 24)
        t += P
    return obj, ts, u, xs, fields


def main():
    reps, days = int(sys.argv[1]), float(sys.argv[2])
    for kind, eps in (("program", 0.0), ("person", 0.3), ("person", 0.5), ("schedule", 0.0), ("random", 0.0)):
        acc = 0
        sps, epss = [], []
        for k in range(reps):
            obj, ts, u, xs, fields = world(kind, 1000 + k, days, eps)
            r = hz.rows_of(obj, ts, u, xs, "level", fields=fields)
            ev = hz.evaluate(r, shifts=19, seed=k)
            if ev.get("ok"):
                acc += 1
                sps.append(ev["law"]["sp"])
                epss.append(ev["law"]["eps"])
        med = lambda v: sorted(v)[len(v) // 2] if v else None
        print(f"{kind:8s} eps {eps:.1f} days {days:g}: accepted {acc}/{reps}; median sp {med(sps)}; median slip {med(epss)}")


if __name__ == "__main__":
    main()
