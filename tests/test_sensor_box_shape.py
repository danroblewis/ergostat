"""A sensor's block keeps a near-golden shape (layout.sensorLines, bdSize): the owner, 2026-12-02, on a sensor whose line
"materialization: model, updated, leased, evaluated, perturbed, saved, every 2s" made the Blocks diagram very wide. Its lines
are wrapped so its box is near 1.6 wide to 1 high, never cut and never a long thin strip. Run in node from the page's
own source."""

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

LONG = "materialization: model, updated, leased, evaluated, perturbed, saved, every 2s"


def test_a_long_sensor_line_wraps_to_a_near_golden_box(tmp_path):
    out = tmp_path / "layout.mjs"
    subprocess.run([str(ESBUILD), "src/components/diagram/layout.ts", "--bundle", "--format=esm", "--platform=node",
                    f"--outfile={out}", "--log-level=error"], cwd=UI, check=True)
    nodes = [{"role": "sensor", "label": "H", "fn": {"head": "H", "reads": [LONG]}},
             {"role": "sensor", "label": "H", "fn": {"head": "H", "reads": ["every 2s"]}},
             {"role": "sensor", "label": "H", "fn": {"head": "H", "reads": [LONG, "the newest 500 items, kept 7 days"]}}]
    js = (f"import({json.dumps(out.as_uri())}).then(m => console.log(JSON.stringify("
          f"{json.dumps(nodes)}.map(n => ({{lines: m.sensorLines(n), size: m.bdSize(n)}})))))")
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    long_, short, two = got
    w, h = long_["size"]
    assert len(long_["lines"]) > 1 and 1.2 <= w / h <= 2.2, long_                    # wrapped, near golden
    assert " ".join(long_["lines"]) == LONG                                          # nothing cut or left out
    assert short["lines"] == ["every 2s"]                                            # a short line stays as it is
    w2, h2 = two["size"]
    assert 1.2 <= w2 / h2 <= 2.2 and " ".join(two["lines"]).count("every 2s") == 1, two
