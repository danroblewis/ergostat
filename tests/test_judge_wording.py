"""The judge's words: an estimate and its bound read the same way, whether the change lowers the error or raises it."""

import re

from ergostat.numbers import judge


def _pcts(text: str) -> list[int]:
    return [int(x) for x in re.findall(r"(-?\d+)%", text)]


def test_a_rise_reads_as_a_rise_with_its_bound_about_it(monkeypatch):
    # the error went 0.0298 to 0.886: the change raises it by 2877%, the bound about that rise 459% to 5295%
    s = {"before": 0.0298, "after": 0.886, "est": -28.77, "lo": -52.95, "hi": -4.59, "half": 24.18, "se": 1.0,
         "readings": 65, "moved": True}
    monkeypatch.setattr(judge, "pooled", lambda *a, **k: dict(s))
    monkeypatch.setattr(judge, "floor_of", lambda ev: 0.0)
    ev = {"near": {"tasks-active": [(0, 0.0, 0.0, 0.0)]}, "rest": {}, "goals": {}, "scored": ["stock.tasks-active"]}
    verdict, why, _ = judge.decide(ev, 0.05, 0, 0, 1320.0, 60.0)
    assert verdict == "dropped"
    said = why.split("rises by ", 1)[1]
    est, lo, hi = _pcts(said)[:3]
    assert (est, lo, hi) == (2877, 459, 5295)
    assert lo <= est <= hi                                      # the estimate lies inside its own bound


def test_a_fall_keeps_its_signs():
    s = {"before": 1.0, "after": 0.5, "est": 0.5, "lo": 0.3, "hi": 0.7}
    est, lo, hi = _pcts(judge._says(s))[:3]
    assert (est, lo, hi) == (50, 30, 70)
    est, lo, hi = _pcts(judge._says(s, rise=True))[:3]
    assert (est, lo, hi) == (-50, -70, -30) and lo <= est <= hi
