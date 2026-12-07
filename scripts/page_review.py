"""The page review of a running page laid out by the constraint model (ergostat/layout/review.py): opens it with
``ergostat.solver.backend = "model"``, waits for the model's layout, and prints its findings, one a line, with the
first screen's cover and data-ink. Exit status 1 when a high-severity finding is there.

    uv run --with playwright==1.63.0 python scripts/page_review.py http://127.0.0.1:8823 '/query?q=$system'
"""

from __future__ import annotations

import json
import sys
from urllib.parse import quote


def main(argv: list[str]) -> int:
    from playwright.sync_api import sync_playwright
    base, path = argv[1].rstrip("/"), argv[2] if len(argv) > 2 else "/query?q=$system"
    path = path.replace("$", quote("$"))
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--no-proxy-server"])
        ctx = br.new_context(viewport={"width": 1280, "height": 900})
        ctx.add_init_script("try { localStorage.setItem('ergostat.solver.backend', 'model'); } catch (e) {}")
        pg = ctx.new_page()
        pg.goto(base + path)
        pg.wait_for_function("() => window.__ergostatLayout && window.__ergostatLayout.model", timeout=600_000)
        pg.wait_for_timeout(5000)              # (the panels drawn and placed: the drawn checks measured)
        got = json.loads(pg.evaluate("() => JSON.stringify(window.__ergostatLayout.model)"))
        drawn = json.loads(pg.evaluate("() => JSON.stringify(window.__ergostatLayout.drawnFindings || [])"))
        br.close()
    print(f"{path}: {len(got.get('order') or [])} drawn, first screen {got.get('fill_first')} covered, "
          f"data-ink {got.get('data_ink_page')}, solved in {got.get('profile', {}).get('total')} s")
    found = (got.get("review") or []) + drawn
    first = [k for k in got.get("order") or [] if (got.get("placed") or {}).get(k, {}).get("top")]
    print("  first screen: " + "; ".join(f"{k} ({got['placed'][k]['rid']})" for k in first))
    for f in found:
        print(f"  [{f['check']}] {f['severity']}: {f['finding']}" + (f" -- {f['because']}" if f.get("because") else ""))
    if not found:
        print("  no findings")
    return 1 if any(f["severity"] == "high" for f in found) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
