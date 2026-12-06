"""Variants of solved pages for the owner to judge (invariant 14: we can only verify that outcomes look good to him).

For each page in a pages file: load it once in the judging build (the shipped solver with a hook that takes the
terms' weights from the page's globalThis.__judgeWeights; hook.patch) and capture what the solver was given (its
facts, width, fold, the YAML's links); solve that page in node under many weight vectors (the shipped TERMS, only
their weights changed: the current weights, each term's weight times 4 and divided by 4, and random mixes); keep each
distinct layout once; load each in the browser under its weights and screenshot it, full page, 1280 wide, light;
record the term values of the layout as the page drew it. The hand-built page (the YAML's own layout) is one more
contestant, its term values the critic's.

The judging build, in a scratch worktree (never committed):

    git worktree add --detach WT github/main && cd WT && git apply scripts/page_judge/hook.patch
    (cd ergostat/web/ui && npm ci && npm run build)       # the page ergostat serves from WT now takes weights
    ergostat/web/ui/node_modules/.bin/esbuild scripts/page_judge/many.ts --bundle --platform=node --outfile=many.cjs

then a copy of an example run from WT (its own ERGOSTAT_HOME and VictoriaMetrics), and:

    uv run --with playwright==1.63.0 python gen.py --pages pages.json --out DIR --runner many.cjs
    python3 serve.py --root DIR --port 18650           # the judging page
    python3 fit.py --root DIR                            # after picks: the report and DIR/proposed-weights.json

With --explain each solved variant is shot a second time with the solver's explain view on (V.explain.png: why each
panel is there, docs/DESIGNING-PAGES.md); the judging page shows it only after the pair is picked (serve.py refuses
it before), so it never biases a pick.

pages.json: [{"id": "aws-overview", "base": "http://127.0.0.1:18640", "path": "/", "kind": "dash"}, ...]
(kind: dash, a dashboard laid out by SolvedDashboard; query, the Query page's slice view.)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

WORKER_BUDGET = 1500000      # DashboardView.tsx's
QUERY_BUDGET = 20000         # SliceView.tsx's
SKIP = {"stability"}         # no last layout in a judged page: always 0, nothing to learn

LAYOUT_JS = """() => { const x = window.__ergostatLayout; if (!x || !x.layout) return null; const l = x.layout;
  const sig = JSON.stringify([l.order.map((id) => [id, l.placed[id].span, l.placed[id].fit, l.placed[id].row]),
    [...l.folded].sort(), l.links.map((k) => [k.dim, k.writer, [...k.readers].sort()])]);
  return { sig, values: l.terms, said: l.said, total: l.total, hand: x.hand ? { values: x.hand.terms, said: x.hand.said, total: x.hand.total } : null,
    order: l.order, folded: l.folded, links: l.links.map((k) => ({ dim: k.dim, writer: k.writer, readers: k.readers })) }; }"""

CAPTURE_JS = """() => { const x = window.__ergostatLayout; return { facts: x.facts, width: x.width, fixed: x.fixed || null, query: x.query || null }; }"""

SETTLED_JS = """() => { const t = (document.querySelector('.page') || document.body).innerText; return !/Loading(…|\\.\\.\\.)/.test(t); }"""


def vectors(base: dict[str, float], mixes: int, seed: int) -> dict[str, dict[str, float]]:
    out = {"current": dict(base)}
    for t, w in base.items():
        if t in SKIP:
            continue
        out[f"{t}x4"] = {**base, t: w * 4}
        out[f"{t}/4"] = {**base, t: w / 4}
    rnd = random.Random(seed)
    for i in range(mixes):
        out[f"mix{i}"] = {t: (w if t in SKIP else round(w * math.exp(rnd.gauss(0, 0.8)), 4)) for t, w in base.items()}
    return out


def spread(by_sig: dict, solved: dict, vecs: dict, base: dict, cap: int) -> list:
    """At most `cap` distinct layouts, as different from each other as the pool allows: the current weights' first,
    then each the farthest from those taken (farthest-point, on the term values weighted by the current weights: the
    score's own units)."""
    items = sorted(by_sig.items(), key=lambda kv: min(logdist(vecs[n], base) for n in kv[1]))
    pt = lambda kv: [base[t] * solved[kv[1][0]]["values"].get(t, 0) for t in base]
    dist = lambda a, b: math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
    pts = [pt(kv) for kv in items]
    take = [0]
    while len(take) < min(cap, len(items)):
        k = max((i for i in range(len(items)) if i not in take), key=lambda i: min(dist(pts[i], pts[j]) for j in take))
        take.append(k)
    return [items[i] for i in take]


def logdist(a: dict, b: dict) -> float:
    return sum(abs(math.log(a[k] / b[k])) for k in a if b.get(k))


def open_page(browser, url: str, init: str, settle_ms: int = 1500):
    ctx = browser.new_context(viewport={"width": 1280, "height": 900}, color_scheme="light")
    pg = ctx.new_page()
    errs: list[str] = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.add_init_script(init)
    pg.goto(url)
    return ctx, pg, errs


def settle(pg, need_layout: bool, timeout_s: float = 240) -> None:
    t0 = time.time()
    if need_layout:
        pg.wait_for_function("() => window.__ergostatLayout && window.__ergostatLayout.layout", timeout=int(timeout_s * 1000))
    pg.wait_for_timeout(1500)
    while time.time() - t0 < timeout_s:
        if pg.evaluate(SETTLED_JS):
            break
        pg.wait_for_timeout(500)
    pg.wait_for_timeout(1500)        # (the diagrams' own layout, the charts' first draw)


def shoot(pg, path: Path) -> int:
    """The whole page: the viewport made as tall as the page's scroller (the layout is solved per width band, so a
    taller viewport never re-solves it), then a screenshot."""
    h = pg.evaluate("""() => { const s = [...document.querySelectorAll('*')].filter((e) => e.scrollHeight > e.clientHeight + 20
        && ['auto', 'scroll'].includes(getComputedStyle(e).overflowY)).sort((a, b) => b.scrollHeight - a.scrollHeight)[0];
      return s ? Math.ceil(s.getBoundingClientRect().top + s.scrollHeight) : document.documentElement.scrollHeight; }""")
    h = max(900, min(int(h), 12000))
    pg.set_viewport_size({"width": 1280, "height": h})
    pg.wait_for_timeout(800)
    pg.screenshot(path=str(path), full_page=True)
    return h


def init_js(mode: str, weights: dict | None, explain: bool = False) -> str:
    # (the page's environment variables, ergostat/web/ui/src/lib/env.ts: the layout mode, and explain on or off)
    ex = "localStorage.setItem('ergostat.explain', 'on');" if explain else "localStorage.removeItem('ergostat.explain');"
    js = f"try {{ localStorage.setItem('ergostat.layout', '{mode}'); {ex} }} catch (e) {{}}"
    if weights is not None:
        js += f" globalThis.__judgeWeights = {json.dumps(weights)};"
    return js


def run_page(browser, spec: dict, out: Path, runner: Path, mixes: int, seed: int, cap: int = 10, explain: bool = False) -> dict:
    pid = spec["id"]
    d = out / "pages" / pid
    (d / "shots").mkdir(parents=True, exist_ok=True)
    url = spec["base"].rstrip("/") + spec["path"]
    query = spec.get("kind") == "query"
    # 1. what the solver is given, from the page as it loads
    ctx, pg, errs = open_page(browser, url, init_js("solve", {}))
    settle(pg, True)
    given = pg.evaluate(CAPTURE_JS)
    first = pg.evaluate(LAYOUT_JS)
    ctx.close()
    page = {"panels": given["facts"], "width": given["width"], "fold": 780}
    if not query:
        page["last"] = None
        page["fixed"] = given["fixed"] or []
    (d / "page.json").write_text(json.dumps(page))
    # 2. the layouts each weight vector gives, in node
    probe = json.loads(subprocess.run(["node", str(runner)], input=json.dumps({"page": page, "budget": 0, "vectors": {}}),
                                      capture_output=True, text=True, check=True).stdout)
    base = probe["__weights"]
    vecs = vectors(base, mixes, seed + int(hashlib.md5(pid.encode()).hexdigest()[:6], 16))
    res = subprocess.run(["node", str(runner)], input=json.dumps({"page": page, "budget": QUERY_BUDGET if query else WORKER_BUDGET,
                                                                  "vectors": vecs}), capture_output=True, text=True, check=True)
    (d / "solved.json").write_text(res.stdout)
    solved = json.loads(res.stdout)
    solved.pop("__weights", None)
    by_sig: dict[str, list[str]] = {}
    for name, r in solved.items():
        by_sig.setdefault(r["sig"], []).append(name)
    # 3. each distinct layout drawn and shot, under the weights nearest the current ones that give it
    variants = []
    seen: set[str] = set()
    for k, (sig, names) in enumerate(spread(by_sig, solved, vecs, base, cap)):
        rep = min(names, key=lambda n: (logdist(vecs[n], base), n))
        ctx, pg, errs = open_page(browser, url, init_js("solve", vecs[rep]))
        try:
            settle(pg, True)
            got = pg.evaluate(LAYOUT_JS)
            if got["sig"] in seen:      # (the page's own data moved on: the same layout drawn as another's)
                ctx.close()
                continue
            seen.add(got["sig"])
            vid = f"v{len(variants):02d}"
            h = shoot(pg, d / "shots" / f"{vid}.png")
        except Exception as e:   # noqa: BLE001
            print(f"  {pid} {rep}: {e}", file=sys.stderr)
            ctx.close()
            continue
        ctx.close()
        if explain:
            # (the same weights, the explain view on: its margin notes, for after the pick)
            ctx, pg, _ = open_page(browser, url, init_js("solve", vecs[rep], explain=True))
            try:
                settle(pg, True)
                pg.wait_for_selector(".xo-box, .explain-note", timeout=120000)
                shoot(pg, d / "shots" / f"{vid}.explain.png")
            except Exception as e:   # noqa: BLE001
                print(f"  {pid} {vid} explained: {e}", file=sys.stderr)
            finally:
                ctx.close()
        variants.append({"id": vid, "page": pid, "kind": "solved", "weights": vecs[rep], "vector": rep, "from": names,
                         "node_values": solved[rep]["values"], "values": got["values"], "said": got["said"], "total": got["total"],
                         "sig": got["sig"], "matches_node": got["sig"] == sig, "height": h, "errors": errs[:3]})
        print(f"  {pid} {vid} ({rep}, {len(names)} vectors) {h}px", flush=True)
    # 4. the hand-built page, as one contestant (its term values the critic's, on a dashboard; none on the Query page)
    ctx, pg, errs = open_page(browser, url, init_js("hand", None))
    try:
        settle(pg, False)
        h = shoot(pg, d / "shots" / "hand.png")
        hv = first.get("hand") if first else None
        variants.append({"id": "hand", "page": pid, "kind": "hand", "weights": None, "values": hv["values"] if hv else None,
                         "said": hv["said"] if hv else None, "total": hv["total"] if hv else None, "height": h, "errors": errs[:3]})
    finally:
        ctx.close()
    meta = {"id": pid, "title": spec.get("title", pid), "url": url, "base_weights": base, "variants": variants,
            "vectors_tried": len(vecs), "distinct_in_node": len(by_sig)}
    (d / "variants.json").write_text(json.dumps(meta, indent=1))
    return meta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--runner", required=True, help="many.cjs (many.ts bundled with esbuild)")
    ap.add_argument("--mixes", type=int, default=10)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--only", default=None, help="page ids, comma-separated")
    ap.add_argument("--cap", type=int, default=10, help="at most this many solved layouts a page (the most different)")
    ap.add_argument("--redo", action="store_true", help="solve again a page whose variants.json is there")
    ap.add_argument("--explain", action="store_true", help="also shoot each solved variant with the explain view on (shown after its pick)")
    a = ap.parse_args()
    specs = json.loads(Path(a.pages).read_text())
    if a.only:
        specs = [s for s in specs if s["id"] in a.only.split(",")]
    out = Path(a.out)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for s in specs:
            if not a.redo and (out / "pages" / s["id"] / "variants.json").exists():
                print(f"{s['id']}: done before", flush=True)
                continue
            t = time.time()
            try:
                m = run_page(browser, s, out, Path(a.runner), a.mixes, a.seed, a.cap, a.explain)
                print(f"{s['id']}: {len(m['variants'])} variants ({m['distinct_in_node']} distinct of {m['vectors_tried']} vectors) in {time.time() - t:.0f} s", flush=True)
            except Exception as e:   # noqa: BLE001
                print(f"{s['id']}: failed: {e}", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
