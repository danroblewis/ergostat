"""The band layout (ergostat/layout/bands.py; docs/solver/proposals/bands.md): its catalogue, the master's exact
first-screen fit, and the packer."""

import itertools
import random

import pytest

from ergostat.layout import bands as B
from ergostat.layout import z3page as Z

z3 = pytest.importorskip("z3")

F, GAP = 700, 16


def test_catalogue_is_small_and_on_the_grid():
    cat = B.catalogue()["bands"]
    assert 1 <= len(cat) <= 5
    for t in cat:
        assert sum(t["sides"]) == 12 and all(w in Z.SPANS["wide"] for w in t["sides"])
        assert t["why"] and t["precedent"]


def test_narrow_screens_collapse_to_the_stack():
    assert [t["id"] for t in B.types_for(Z.SPANS["narrow"])] == ["full"]
    assert "main-margin" not in [t["id"] for t in B.types_for(Z.SPANS["medium"])]
    assert len(B.types_for(Z.SPANS["wide"])) == len(B.catalogue()["bands"])


class _M:
    """The master's part ``encode_fits`` reads: one section a panel, its one option on the first screen."""

    def __init__(self, panels, spans):
        self.z3, self.F, self.gap = z3, F, GAP
        self.inst = {"spans": spans}
        ctx = z3.Context()          # (its own: a page solve in another thread of this process renews the main one)
        self.s = z3.Solver(ctx=ctx)
        self.packing_bounds = []
        self.G = {}
        for n, (w, h) in enumerate(panels):
            tb = z3.Bool(f"tb{n}", ctx)
            self.s.add(tb)
            self.G[f"p{n}"] = {"tb": [({"w": w, "h": h}, tb)]}

    def _add(self, fam, c):
        self.s.add(c)


def _items(panels):
    return [{"g": f"p{n}", "w": w, "h": h, "grow": h, "top": True, "imp": len(panels) - n}
            for n, (w, h) in enumerate(panels)]


def test_the_masters_fit_is_exact():
    """For random first screens: the master's pseudo-Boolean fit holds exactly when the packer can lay them out in
    bands (no first screen proposed that cannot be placed, none placeable refused)."""
    rnd = random.Random(7)
    for _ in range(160):
        n = rnd.randint(1, 6)
        panels = [(rnd.choice([3, 4, 4, 6, 6, 8, 9, 12]), rnd.choice([80, 140, 200, 260, 330, 420])) for _ in range(n)]
        M = _M(panels, Z.SPANS["wide"])
        B.encode_fits(M)
        fits = M.s.check() == z3.sat
        placed = B.place(_items(panels), F, GAP, Z.SPANS["wide"])
        assert fits == (placed is not None), panels


def test_a_main_column_and_its_side():
    """An 8 and two 4s: one band, the 8 beside the 4s stacked; the side with the more important panel on the left."""
    got = B.place(_items([(4, 120), (8, 300), (4, 140)]), F, GAP, Z.SPANS["wide"])
    assert [b["type"] for b in got["bands"]] == ["main-side"]
    b = got["bands"][0]
    assert [(s["x"], s["w"], s["keys"]) for s in b["sides"]] == [(0, 4, ["p0", "p2"]), (4, 8, ["p1"])]
    # (the side's stack, 120 + 16 + 140 = 276, under the band's 300: its last panel may not grow, so a hole)
    assert got["holes"] > 0


def test_holes_are_the_least_over_the_arrangements():
    """Four 6-wide panels of 300, 100, 100, 300: two halves of 416 each (the 300s apart), not 600 against 216."""
    got = B.place(_items([(6, 300), (6, 300), (6, 100), (6, 100)]), F, GAP, Z.SPANS["wide"])
    sides = got["bands"][0]["sides"]
    assert sorted(len(s["keys"]) for s in sides) == [2, 2]
    assert got["bands"][0]["h"] == 416


def test_the_rest_is_in_bands_under_the_first_screen():
    items = _items([(12, 300), (8, 200), (4, 100), (4, 100), (6, 200), (6, 150)])
    for i in items[2:]:
        i["top"] = False
    got = B.place(items, F, GAP, Z.SPANS["wide"])
    first = [b for b in got["bands"] if b["top"]]
    rest = [b for b in got["bands"] if not b["top"]]
    assert first and rest and min(b["y"] for b in rest) >= max(b["y"] + b["h"] for b in first)
    # (every panel placed once, none overlapping)
    boxes = [(x, y, i["w"], i["h"]) for i in items for x, y in [got["pos"][i["g"]]]]
    assert len(boxes) == len(items)
    for a, b in itertools.combinations(boxes, 2):
        assert a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1]


def test_the_switch():
    assert Z.settings_of(None)["layout"] == "masonry"
    assert Z.settings_of({"layout": "bands"})["layout"] == "bands"
    assert Z.check_setting({"layout": "bands"}) == []
    assert Z.check_setting({"layout": "rows"})
