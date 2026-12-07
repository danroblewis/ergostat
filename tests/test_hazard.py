"""``dyninfer.hazard``: a controller scored as when it acts plus how much, held out, against persistence, its decisions'
own momentum, every copy of a number its record carries and its sensor shifted in time."""
import math
import random

from ergostat.numbers.dyninfer import hazard as hz


def _daily(t: float) -> float:
    return 1 + 0.6 * math.sin(2 * math.pi * (t / 86400.0 - 0.3))


def _world(kind: str, seed: int, days: float = 3.0) -> dict:
    """A queue served by a staffing level decided every 15 minutes: a program with a deadbanded integral law on the
    queue (setpoint 8, clamped 1..12), a schedule on the time of day the arrivals share, or a random walk."""
    rng = random.Random(seed)
    x, d, t = 5.0, 3, 0.0
    ts, u, xs, hour = [], [], [], []
    while t < days * 86400:
        served = min(x, 2.0 * d * rng.uniform(0.7, 1.1))
        x = max(0.0, x + sum(1 for _ in range(int(18 * _daily(t))) if rng.random() < 1 / 3) - served)
        seen = round(x)
        if kind == "program":
            e = seen - 8
            d = max(1, min(12, d + (round(0.25 * e) if abs(e) > 2 else 0)))
        elif kind == "schedule":
            d = max(1, min(12, round(3 + 4 * (_daily(t) - 1) + rng.choice([0, 0, 0, 1, -1]))))
        else:
            d = max(1, min(12, d + rng.choice([0, 0, 0, 0, 1, -1])))
        ts.append(t)
        u.append(d)
        xs.append(seen)
        hour.append(int(t // 3600) % 24)
        t += 900.0
    return hz.rows_of(["o"] * len(ts), ts, u, xs, "level", fields={"rec:hour": hour})


def test_a_program_is_found_with_its_setpoint_and_almost_no_slips():
    for s in (1, 2):
        ev = hz.evaluate(_world("program", s), shifts=19, seed=s)
        assert ev["ok"], ev
        assert abs(ev["law"]["sp"] - 8) < 1.0 and ev["law"]["eps"] < 0.05
        assert ev["p"] <= 1 / 20


def test_a_random_walk_and_a_schedule_are_no_controllers_of_the_queue():
    for kind in ("random", "schedule"):
        for s in (1, 2):
            assert not hz.evaluate(_world(kind, s), shifts=19, seed=s)["ok"], (kind, s)


def test_an_alias_of_the_decision_is_neither_a_copy_to_beat_nor_a_setpoint():
    r = _world("program", 3)
    r["fields"]["rec:current"] = list(r["u"])
    r.pop("_capped", None)
    assert "rec:current" in hz.aliases(r)
    assert hz.evaluate(r, shifts=0)["ok"]
