"""M3 perception's models, the stdlib mirror of ``ergostat/web/ui/src/lib/layout/perception.ts`` (one specification,
two implementations: ARCHITECTURE rule 7; ``tests/test_layout_m3.py`` holds them equal). The constants, their sources
and the gates are in ``docs/solver/proposals/m3-perception.md``.

- reading a value off a plot at a size: Heer, Kong & Agrawala 2009 (knee, slope), checked on Heer & Bostock 2010;
- finding the off thing: guided search (Wolfe 2021; Duncan & Humphreys 1989), fitted on Wolfe, Palmer & Horowitz 2010;
- seeing groups: the pure distance law (Kubovy, Holcombe & Wagemans 1998; Claessens & Wagemans 2005)."""

from __future__ import annotations

import math

READ = {"c": 0.6, "slope": 3.5 / 200, "precision": 1 / 40}
SEARCH = {"tSel": 86, "gammaColour": 0.97, "gammaOrient": 0.6, "fixationMs": 250, "thinRedRadiusDeg": 2.5}
GROUP = {"s": 10.3, "align": 1.08, "region": 3}
DEG_PER_PX = 0.0213
_SQRT_HALF_PI = math.sqrt(math.pi / 2)


def phi(x: float) -> float:
    """The standard normal CDF (Abramowitz & Stegun 26.2.17), as the page computes it."""
    t = 1 / (1 + 0.2316419 * abs(x))
    d = 0.3989422804014327 * math.exp(-x * x / 2)
    p = d * t * (0.31938153 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))))
    return 1 - p if x >= 0 else p


def _beyond(m: float, tol: float) -> float:
    return 0.0 if m <= 0 else 2 * (1 - phi(tol / (m * _SQRT_HALF_PI)))


def knee(precision: float = READ["precision"]) -> float:
    return READ["c"] / precision


def read_error(height_px: float, precision: float = READ["precision"], bands: int = 1, mirrored: bool = False) -> float:
    v = max(0.5, height_px) * bands * (2 if mirrored else 1)
    return READ["slope"] * max(0.0, math.log2(knee(precision) / v))


def misread(height_px: float, precision: float = READ["precision"], bands: int = 1, mirrored: bool = False) -> float:
    add = read_error(height_px, precision, bands, mirrored)
    if add <= 0:
        return 0.0
    return _beyond(precision + add, precision) - _beyond(precision, precision)


def selections(distractors: list[tuple[int, str]]) -> float:
    """``distractors``: (count, differs) with differs one of hue, shape, none."""
    cand = 0.0
    for count, differs in distractors:
        g = SEARCH["gammaColour"] if differs == "hue" else SEARCH["gammaOrient"] if differs == "shape" else 0.0
        cand += count * (1 - g)
    return (cand + 2) / 2


def selections_to_fixations(k: float) -> float:
    return k * SEARCH["tSel"] / SEARCH["fixationMs"]


def bind_log_odds(gap_intended: float, gap_competitor: float, align_intended: bool = False, align_competitor: bool = False,
                  region_intended: bool = False, region_competitor: bool = False) -> float:
    a, b = max(1.0, gap_intended), max(1.0, gap_competitor)
    prox = GROUP["s"] * (b / a - 1) if b >= a else -GROUP["s"] * (a / b - 1)
    return (prox + GROUP["align"] * (int(align_intended) - int(align_competitor))
            + GROUP["region"] * (int(region_intended) - int(region_competitor)))
