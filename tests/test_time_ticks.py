"""A time axis's ticks each say their own words (plotMath.timeTicks): ticks under a second apart say their thousandths
whatever the span. The browser test of close times (test_react_component_query) failed now and then when its times
spread 2-3 s: half-second ticks said to the second, 23:54:50 twice. Run in node from the page's own source."""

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


def test_every_tick_of_a_close_span_says_its_own_words(tmp_path):
    out = tmp_path / "plotMath.mjs"
    subprocess.run([str(ESBUILD), "src/components/charts/forms/plotMath.ts", "--bundle", "--format=esm", "--platform=node",
                    f"--outfile={out}", "--log-level=error"], cwd=UI, check=True)
    spans = [0.004, 0.5, 1.5, 1.99, 2.0, 2.2, 2.6, 3.0, 4.5, 10, 90, 600, 7200, 3 * 86400]
    got = subprocess.run(["node", "-e", f"import({json.dumps(out.as_uri())}).then(m => console.log(JSON.stringify("
                          f"{json.dumps(spans)}.map(s => m.timeTicks(1796160890.123, 1796160890.123 + s, 400, 56).words))))"],
                         capture_output=True, text=True, check=True)
    for span, words in zip(spans, json.loads(got.stdout), strict=True):
        assert len(words) >= 2 and len(set(words)) == len(words), (span, words)
