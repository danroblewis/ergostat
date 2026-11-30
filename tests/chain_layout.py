"""The Dynamics chain layout (ergostat/web/ui/src/components/diagram/chain.ts) run in Node on a graph: the page's own
TypeScript, bundled by the UI's esbuild, so its placement can be tested on a model's answer without a browser.
``layout(graphs)`` lays out each graph and returns what layoutChain returns for it; None when Node or the UI's
packages are not installed."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui"
ESBUILD = UI / "node_modules" / ".bin" / "esbuild"

ENTRY = """
import { layoutChain, loopSpots } from "./src/components/diagram/chain.ts";
let text = "";
process.stdin.on("data", (d) => { text += d; });
process.stdin.on("end", () => {
  const out = [];
  for (const { graph, perRow, marks } of JSON.parse(text)) {
    const t0 = performance.now();
    const lay = layoutChain(graph, perRow || undefined);
    const ms = performance.now() - t0;
    const spots = marks ? loopSpots(graph, lay, marks, () => 120) : null;
    out.push({ ...lay, ms, spots });
  }
  process.stdout.write(JSON.stringify(out));
});
"""


def available() -> bool:
    return shutil.which("node") is not None and ESBUILD.is_file()


@lru_cache(maxsize=1)
def _bundle() -> str:
    out = Path(tempfile.mkdtemp(prefix="chain-layout-")) / "chain.mjs"
    subprocess.run([str(ESBUILD), "--bundle", "--platform=node", "--format=esm", "--log-level=error",
                    "--sourcefile=entry.ts", "--loader=ts", f"--outfile={out}"],
                   input=ENTRY, text=True, check=True, cwd=UI, timeout=60)
    return str(out)


def layout(runs: list[dict]) -> list[dict] | None:
    """Each of ``runs`` ({graph, perRow?, marks?}) laid out, in order."""
    if not available():
        return None
    got = subprocess.run(["node", _bundle()], input=json.dumps(runs), text=True, capture_output=True, timeout=60)
    if got.returncode:
        raise RuntimeError(got.stderr)
    return json.loads(got.stdout)
