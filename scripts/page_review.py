"""The page review of a running page laid out by the constraint model (ergostat/layout/review.py): opens it with
``ergostat.solver.backend = "model"``, waits for the model's layout, and prints its findings, one a line, with the
first screen's cover and data-ink. Exit status 1 when a high-severity finding is there.

    uv run --with playwright==1.63.0 python scripts/page_review.py http://127.0.0.1:8823 '/query?q=$system'

With ``--ledger OUT.md`` it also writes the page's TAKEAWAY LEDGER (review.ledger): every proposition the page could
say, ranked by importance, with where the model put it and where the browser DREW it, measured in the page: the panel
drew marks for the element the takeaway rests on (not "Loading…", not drawn-nothing, its row inside the panel's
edge at the drawn height, its column not left out, its subject's name in the drawn text, not cut to "…"), on the first
screen or below it. ``--json OUT.json`` keeps the comparison; ``--auth USER:PASS`` for a page behind a login;
``--size 1440x900`` the window; ``--layout bands`` the page model's band layout for this look
(localStorage ergostat.solver.layout).
"""

from __future__ import annotations

import json
import sys
from urllib.parse import quote

def _titles() -> dict:
    """Each column name the slice view's sections draw under another title (lib/designs/slice-view.json: the items' id
    headed "item"): the words its header may say."""
    from pathlib import Path
    out: dict = {}
    try:
        cfg = json.loads((Path(__file__).resolve().parents[1] / "ergostat/web/ui/src/lib/designs/slice-view.json").read_text())
    except (OSError, ValueError):
        return out
    for sec in (cfg.get("sections") or {}).values():
        for c in ((sec or {}).get("draw") or {}).get("columns") or []:
            if isinstance(c, dict) and c.get("title") and c.get("name"):
                out.setdefault(str(c["name"]).lower(), []).append(str(c["title"]).lower())
    return out


# (in the page: for each ledger row the model placed, whether its panel drew the element it rests on, and where)
DRAWN = r"""([rows, titles]) => {
  const fold = innerHeight;
  const out = {}, panels = {};
  const name = (id) => String(id).split(":").pop().replace(/^(stock|flow|goal|block|auxiliary|materialization|sensor|controller|valve|budget|parameter|system|loop)\./, "");
  // (direct children on masonry; in bands each in its band's side: lib/layout/modelSolve.ts, SliceView)
  for (const s of document.querySelectorAll("[data-testid=slice-grid] section.slice-section[data-key]")) {
    const b = s.getBoundingClientRect();
    // (its area on the first screen only: a panel starting just above the fold spends little of it)
    const on = Math.max(0, Math.min(b.bottom, fold) - Math.max(b.top, 0));
    if (!s.hidden && b.height > 4) panels[s.dataset.key] = {area: Math.round(b.width * on), first: on > 0, top: Math.round(b.top), h: Math.round(b.height)};
  }
  for (const r of rows) {
    if (!r.panel) { out[r.key] = {where: "none", why: "not on the page"}; continue; }
    const s = document.querySelector(`section[data-key="${CSS.escape(r.panel)}"]`);
    const sb = s && s.getBoundingClientRect();
    if (!s || s.hidden || !sb || sb.height < 4) { out[r.key] = {where: "none", why: "its panel is not drawn", panel: r.panel}; continue; }
    const text = s.textContent || "";
    if (s.querySelector(".slice-asking") || /Loading…|Asking…/.test(text)) { out[r.key] = {where: "none", why: "its panel is still loading", panel: r.panel}; continue; }
    const body = s.querySelector(".panel-body") || s;
    const boxes = [], why = [];
    for (const ref of r.rests_on || []) {
      const m = /^(row|event):(\d+)(?::(.+))?$/.exec(ref);
      if (m) {
        const rows = body.querySelectorAll("tbody tr, .log-row, li");
        // (a row drawn as a span (the spans component's data-row: its row's index in the answer): drawn when its span
        // is in the panel; a span has no columns to leave out)
        const span = !rows.length && m[1] === "row" ? body.querySelector(`.item-timeline-span[data-row="${+m[2]}"]`) : null;
        if (span) {
          const b = span.getBoundingClientRect();
          if (b.bottom > sb.bottom + 1) { why.push(`row ${+m[2] + 1} below the panel's edge`); continue; }
          boxes.push(b);
          continue;
        }
        const tr = rows[+m[2]];
        if (!tr) { why.push(`${m[1]} ${+m[2] + 1} not drawn`); continue; }
        const heads = [...body.querySelectorAll("thead th")].map((t) => t.textContent.trim().toLowerCase());
        const col = (m[3] || "").toLowerCase();
        // (a column drawn under the title its section's configuration gives it: the items' id is headed "item")
        const words = [col, ...((titles || {})[col] || [])];
        if (col && m[1] === "row" && heads.length && !heads.some((h) => words.some((w) => h === w || h.startsWith(w)))) {
          // (a column of one value said once in the caption, "every row: agent at once 1, no system, not resident"
          // (generator.said_once_stated): drawn there)
          const cap = s.querySelector(".panel-caption");
          const once = cap && /every row: (.*)$/.exec(cap.textContent || "");
          const stated = once ? once[1].split(", ").map((x) => x.trim().toLowerCase()) : [];
          if (stated.some((x) => x === col || x === `no ${col}` || x === `not ${col}` || x.startsWith(`${col} `))) {
            boxes.push(cap.getBoundingClientRect());
            continue;
          }
          why.push(`column ${m[3]} left out`); continue;
        }
        const tb = tr.getBoundingClientRect();
        if (tb.bottom > sb.bottom + 1) { why.push(`row ${+m[2] + 1} below the panel's edge`); continue; }
        boxes.push(tb);
        continue;
      }
      if (ref.startsWith("node:")) {
        const n = name(ref.slice(5));
        if (n && !text.includes(n)) { why.push(`${n} not in the drawing`); continue; }
      }
      if (ref.startsWith("series:") && !body.querySelector("svg path, svg polyline, svg line, canvas")) { why.push("no line drawn"); continue; }
    }
    // (its subject's name in what the panel drew, whole: a name cut to "tickets-rout…" is not read)
    const about = (r.about || []).map(name).filter((n) => n && n.length > 2);
    const lead = /^([\w.-]{3,})/.exec(r.says || "");      // (or the word it is said of: "closed rising")
    const said = lead && !["the", "most", "latest", "all", "none", "loop"].includes(lead[1]) ? lead[1] : null;
    if (about.length && !about.some((n) => text.includes(n)) && !(said && text.includes(said)))
      why.push(`${about[0]} not in its drawn text`);
    if (why.length) { out[r.key] = {where: "none", why: why.join("; "), panel: r.panel}; continue; }
    const bs = boxes.length ? boxes : [sb];
    const bottom = Math.max(...bs.map((x) => x.bottom)), top = Math.min(...bs.map((x) => x.top));
    out[r.key] = {where: top >= 0 && bottom <= fold + 1 ? "first" : "below", why: "", panel: r.panel};
  }
  return {drawn: out, panels};
}"""


def main(argv: list[str]) -> int:
    from playwright.sync_api import sync_playwright
    args = [a for a in argv[1:]]
    opt = {}
    for flag in ("--ledger", "--json", "--auth", "--size", "--layout"):
        if flag in args:
            i = args.index(flag)
            opt[flag] = args[i + 1]
            del args[i:i + 2]
    base, path = args[0].rstrip("/"), args[1] if len(args) > 1 else "/query?q=$system"
    path = path.replace("$", quote("$"))
    w, h = (int(x) for x in opt.get("--size", "1280x900").split("x"))
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--no-proxy-server"])
        auth = opt.get("--auth")
        ctx = br.new_context(viewport={"width": w, "height": h},
                             **({"http_credentials": dict(zip(("username", "password"), auth.split(":", 1)))} if auth else {}))
        ctx.add_init_script("try { localStorage.setItem('ergostat.solver.backend', 'model'); } catch (e) {}")
        if opt.get("--layout"):                      # (masonry or bands: lib/layout/modelSolve.ts layoutSetting)
            ctx.add_init_script("try { localStorage.setItem('ergostat.solver.layout', %s); } catch (e) {}"
                                % json.dumps(opt["--layout"]))
        pg = ctx.new_page()
        pg.goto(base + path)
        # (this page's own solve landed (SliceView's slice-model: model.result), not the layout last solved here that
        # is drawn meanwhile, which __ergostatLayout.model also holds and which no solving marker covers)
        pg.wait_for_function("() => window.__ergostatLayout && window.__ergostatLayout.model"
                             " && document.querySelector('[data-testid=slice-model]')", timeout=600_000)
        pg.wait_for_function("() => !document.querySelector('[data-model-solving],[data-solving],.slice-asking')",
                             timeout=600_000)
        # (then every panel's answer and drawing in: one still loading (aria-busy) measured is a size of nothing;
        # bounded, and what still loads after it is said "still loading" by the drawn check)
        try:
            pg.wait_for_function("() => !document.querySelector('[data-testid=slice-grid] [aria-busy=true]')",
                                 timeout=120_000)
        except Exception:
            pass
        pg.wait_for_timeout(5000)
        got = json.loads(pg.evaluate("() => JSON.stringify(window.__ergostatLayout.model)"))
        drawn = json.loads(pg.evaluate("() => JSON.stringify(window.__ergostatLayout.drawnFindings || [])"))
        measured = None
        if opt.get("--ledger") or opt.get("--json"):
            rows = got.get("ledger") or []
            measured = pg.evaluate(DRAWN, [[{k: r.get(k) for k in ("key", "panel", "rests_on", "about", "says")}
                                            for r in rows], _titles()])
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
    if measured is not None:
        from ergostat.layout import review as R
        cmp = R.compare(got.get("ledger") or [], measured["drawn"], measured["panels"])
        print(f"  ledger: {len(cmp['rows'])} propositions, agreement {cmp['agreement']} over {cmp['compared']}, "
              f"first-screen importance drawn {cmp['first_importance']}, first-screen space on little "
              f"{round(100 * cmp['low_value_share'])} %")
        for r in cmp["fails"][:5]:
            print(f"    not first: {r['imp']:g} {r['says']} (model {r['where']}, drawn {r['drawn']} {r['drawn_why']})")
        if opt.get("--ledger"):
            with open(opt["--ledger"], "w") as f:
                f.write(R.markdown(path.replace(quote("$"), "$"), cmp))
        if opt.get("--json"):
            with open(opt["--json"], "w") as f:
                json.dump({**cmp, "panels": measured["panels"], "placed": got.get("placed"), "relaxed": got.get("relaxed"), "profile": got.get("profile")}, f, default=str)
    return 1 if any(f["severity"] == "high" for f in found) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
