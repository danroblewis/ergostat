"""The small lines' scales (lib/sparkScale.ts), run in node from the page's own source. The rows of a table's sparkline
column share a scale (a scale a unit), so that a row rising from 2 to 3 never draws as tall as one rising from 200 to
300; a goal or narrow time chart's Spark with no goal includes zero, and a scale that leaves zero out says so."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"
ESBUILD = UI / "node_modules" / ".bin" / "esbuild"

pytestmark = pytest.mark.skipif(not ESBUILD.exists() or not shutil.which("node"),
                                reason="the page's node_modules (esbuild) or node is not installed")


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    out = tmp_path_factory.mktemp("spark") / "sparkScale.mjs"
    subprocess.run([str(ESBUILD), "src/lib/sparkScale.ts", "--bundle", "--format=esm", "--platform=node",
                    f"--outfile={out}", "--log-level=error"], cwd=UI, check=True)

    def call(expr: str):
        got = subprocess.run(["node", "-e", f"import({json.dumps(out.as_uri())}).then(m => console.log(JSON.stringify({expr})))"],
                             capture_output=True, text=True, check=True)
        return json.loads(got.stdout)
    return call


def y(v, s):
    """A value's height on a scale, as a share of it."""
    return (v - s["bottom"]) / (s["top"] - s["bottom"])


def test_a_column_s_rows_share_one_scale_so_a_small_rise_draws_small(run):
    small, large = run("m.sharedScales([{values: [2, 3]}, {values: [200, 300]}])")
    assert small == large and small["shared"] == 2 and small["bottom"] == 0 and small["top"] == 300
    assert y(3, small) - y(2, small) == pytest.approx(1 / 300)   # 1 of 300: drawn a hundredth as tall
    assert y(300, large) - y(200, large) == pytest.approx(1 / 3)


def test_rows_of_different_units_each_unit_its_scale(run):
    a, b, c, none = run("m.sharedScales([{values: [1, 2], unit: 'items'}, {values: [50, 80], unit: 'h'},"
                        " {values: [4], unit: 'items'}, {values: [null]}])")
    assert a == c and a["top"] == 4 and a["shared"] == 2 and a["unit"] == "items"
    assert b["top"] == 80 and b["shared"] == 1
    assert none is None
    assert run("m.scaleCount(m.sharedScales([{values: [1], unit: 'a'}, {values: [2], unit: 'b'}, {values: [3], unit: 'a'}]))") == 2


def test_a_shared_scale_holds_the_dashes_and_the_cap(run):
    s = run("m.sparkScaleOf([{values: [1, 2], lo: -1, hi: 9}, {values: [3]}])")
    assert s == {"bottom": -1, "top": 9}
    assert run("m.sparkScaleOf([{values: [1, 4000]}], 30)")["top"] == 30
    assert run("m.sparkScaleOf([{values: [0, 0]}])")["top"] > 0                      # all zero: still a scale


def test_a_spark_with_no_goal_starts_at_zero(run):
    d = run("m.sparkDomain([100, 101, 102])")
    assert d == {"lo": 0, "hi": 102, "cut": False}                                    # not 100 to 102: a small change small
    assert run("m.sparkDomain([-3, -1])") == {"lo": -3, "hi": 0, "cut": False}
    assert run("m.sparkDomain([5, 5])") == {"lo": 0, "hi": 5, "cut": False}


def test_a_scale_that_leaves_zero_out_says_so(run):
    band = run("m.sparkDomain([100, 104], {lo: 95, hi: 105})")                       # a goal's band sets the scale
    assert band == {"lo": 95, "hi": 105, "cut": True}
    assert run("m.sparkDomain([100, 104], null, 90)") == {"lo": 90, "hi": 104, "cut": True}
    assert run("m.sparkDomain([100, 104], null, null, false)")["cut"] is True        # zero means nothing here: said
    assert run("m.sparkDomain([3, 9], {lo: null, hi: 5, floor: 0})") == {"lo": 0, "hi": 9, "cut": False}
