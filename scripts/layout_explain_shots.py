"""Screenshots of a solved page with the solver's explain view on (docs/DESIGNING-PAGES.md, "Why the solver laid a page
out so"): its margin notes, and with --drawer the page-level explanation, in light and dark at a width, plus the trace.

    uv run --with playwright==1.63.0 python scripts/layout_explain_shots.py URL OUT_PREFIX [--width 1280] [--drawer] [--plain]

writes OUT_PREFIX-light.png, OUT_PREFIX-dark.png and OUT_PREFIX-trace.json, and prints the console's explain output.
The page is laid out by the solver (this browser's `ergostat.layout` set to `solve`).

For the blind A/B pairs of the judging work: take the pair's shots with --plain (no explain) for the pick, and the
explained shots only AFTER the pick is recorded, never before: the notes say which layout the solver prefers and why,
and would bias the pick. Run it against a copy of an example (ERGOSTAT_HOME a temporary folder, its own
VictoriaMetrics), never the owner's."""

from __future__ import annotations

import argparse
import json
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from playwright.sync_api import sync_playwright

TALL = """() => Math.max(document.body.scrollHeight, ...[...document.querySelectorAll('*')].map((e) =>
  e.scrollHeight > e.clientHeight + 4 && getComputedStyle(e).overflowY !== 'visible' ? e.scrollHeight + e.getBoundingClientRect().top : 0))"""


def with_explain(url: str, value: str | None) -> str:
    u = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k != "explain"]
    if value is not None:
        q.append(("explain", value))
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(q), u.fragment))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--drawer", action="store_true", help="open the page-level explanation too")
    ap.add_argument("--plain", action="store_true", help="no explain (the shots for a blind pick)")
    a = ap.parse_args()
    url = with_explain(a.url, None if a.plain else ("drawer" if a.drawer else "1"))
    with sync_playwright() as p:
        b = p.chromium.launch()
        for scheme in ("light", "dark"):
            ctx = b.new_context(viewport={"width": a.width, "height": 900}, color_scheme=scheme)
            ctx.add_init_script("try { localStorage.setItem('ergostat.layout', 'solve') } catch (e) {}")
            pg = ctx.new_page()
            logs: list[str] = []
            pg.on("console", lambda m: logs.append(m.text))
            pg.on("pageerror", lambda e: logs.append(f"page error: {e}"))
            pg.goto(url, wait_until="networkidle")
            pg.wait_for_selector(".dash-solved", timeout=60000)
            if not a.plain:
                pg.wait_for_selector(".explain-note", timeout=60000)
            pg.wait_for_timeout(1500)
            pg.set_viewport_size({"width": a.width, "height": min(int(pg.evaluate(TALL)) + 40, 8000)})
            pg.wait_for_timeout(1000)
            pg.screenshot(path=f"{a.out}-{scheme}.png", full_page=True)
            if scheme == "light":
                if not a.plain:
                    json.dump(pg.evaluate("() => window.__ergostatLayout.trace"), open(f"{a.out}-trace.json", "w"), indent=1)
                print("\n".join(x for x in logs if "React Router" not in x))
            ctx.close()
        b.close()


if __name__ == "__main__":
    main()
