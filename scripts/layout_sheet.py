"""The vocabulary's contact sheet: each component of the fixture page (tests/layout_fixture.py) at a grid of widths
and heights, in light and dark, each cell labelled with the form the vocabulary chooses there and its reason. A built
form is the page's own drawing, its skeleton's parts outlined over it (dashed: a part; solid: a click or drag target);
a proposed form (a strip, a pick-list, a word in a title: not drawn by the page yet) is its skeleton drawn alone.

    uv run --with playwright==1.63.0 python scripts/layout_sheet.py OUT_DIR

writes OUT_DIR/cells/*.png, OUT_DIR/contact-sheet.html and its shots, contact-sheet-light.png and -dark.png. A local
server on a free port, a record of its own in a temporary folder: no AI, nothing of the owner's."""

from __future__ import annotations

import html
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ergostat import web  # noqa: E402
from ergostat.layout import vocabulary as v  # noqa: E402
from tests.layout_fixture import FIXTURES, MEASURE, seeded  # noqa: E402

WIDTHS = (200, 300, 420, 640, 900)
HEIGHTS = {                       # None: as tall as the page draws it; the rest: a box the solver might offer
    "table": (None, 120, 80, 50), "stat": (None, 70, 45), "time-chart": (None, 120, 64, 45), "spans": (None, 140, 90, 50)}
SHOWN = ("Tickets", "By state", "Events", "Lanes", "One")

OVERLAY = r"""
([title, w, h, sk]) => {
  const a = document.querySelector(`article.panel[aria-label="${title}"]`);
  document.querySelectorAll(".vocab-overlay").forEach((x) => x.remove());
  let s = document.getElementById("vocab-sized");
  if (!s) { s = document.createElement("style"); s.id = "vocab-sized"; document.head.appendChild(s); }
  s.textContent = `.panel-grid { display: flex !important; flex-direction: column; align-items: flex-start; }
    .panel-grid > article.panel { width: ${w}px !important; flex: none; position: relative; }
    ${h ? `article.panel[aria-label="${title}"] { height: ${h}px !important; overflow: hidden; }` : ""}
    .vocab-overlay { position: absolute; pointer-events: none; box-sizing: border-box; z-index: 5; }`;
  if (!sk) return;
  for (const p of sk.parts) {
    const d = document.createElement("div"); d.className = "vocab-overlay";
    Object.assign(d.style, { left: p.box[0] + "px", top: p.box[1] + "px", width: p.box[2] + "px", height: p.box[3] + "px",
      outline: `1px dashed ${(p.est || "").includes("x") ? "var(--fan-50)" : "var(--muted)"}`, outlineOffset: "-1px" });
    a.appendChild(d);
  }
  for (const t of sk.targets) {
    const d = document.createElement("div"); d.className = "vocab-overlay";
    Object.assign(d.style, { left: t.box[0] + "px", top: t.box[1] + "px", width: t.box[2] + "px", height: t.box[3] + "px",
      outline: "1.5px solid var(--ink)", outlineOffset: "-1px" });
    a.appendChild(d);
  }
}
"""

SKETCH = r"""
([w, h, sk, label]) => {
  let d = document.getElementById("vocab-sketch");
  if (d) d.remove();
  d = document.createElement("div"); d.id = "vocab-sketch";
  Object.assign(d.style, { position: "fixed", left: "0", top: "0", width: w + "px", height: (h || sk.box[3] || 40) + "px",
    background: "var(--bg)", borderTop: "1px solid var(--line)", zIndex: 99, overflow: "hidden", fontFamily: "var(--font)" });
  const t = document.createElement("div");
  Object.assign(t.style, { position: "absolute", left: "0", top: "5px", font: "600 14px var(--font)", color: "var(--ink)" });
  t.textContent = label; d.appendChild(t);
  for (const p of sk.parts) {
    if (p.id === "title") continue;
    const b = document.createElement("div");
    Object.assign(b.style, { position: "absolute", left: p.box[0] + "px", top: p.box[1] + "px", width: p.box[2] + "px",
      height: p.box[3] + "px", background: p.role === "marks" || p.role === "row" ? "var(--fan-90)" : "transparent",
      outline: "1px dashed var(--muted)", outlineOffset: "-1px", font: `${p.font || 11}px var(--font)`, color: "var(--muted)",
      overflow: "hidden", whiteSpace: "nowrap", paddingLeft: "2px", boxSizing: "border-box" });
    b.textContent = p.role === "row" || p.role === "marks" ? "" : p.role;
    d.appendChild(b);
  }
  for (const tg of sk.targets) {
    const b = document.createElement("div");
    Object.assign(b.style, { position: "absolute", left: tg.box[0] + "px", top: tg.box[1] + "px", width: tg.box[2] + "px",
      height: tg.box[3] + "px", outline: "1.5px solid var(--ink)", outlineOffset: "-1px" });
    d.appendChild(b);
  }
  document.body.appendChild(d);
}
"""


def main(out: Path) -> None:
    from playwright.sync_api import sync_playwright
    out.mkdir(parents=True, exist_ok=True)
    (out / "cells").mkdir(exist_ok=True)
    p = seeded(Path(tempfile.mkdtemp()) / "first-loop")
    server, url = web.serve(p, 0)
    cells: list[dict] = []
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            for theme in ("light", "dark"):
                pg = b.new_page(viewport={"width": 1400, "height": 1000})
                pg.goto(url + "/sheet")
                pg.locator("article.panel[aria-label='Lanes'] .spans-lane").first.wait_for(timeout=20000)
                pg.evaluate(f"() => {{ document.documentElement.dataset.theme = '{theme}'; }}")
                pg.wait_for_timeout(500)
                for title in SHOWN:
                    kind, cfg, stats = FIXTURES[title]
                    if kind == "time-chart":     # (the lines it says under it are its answer's)
                        stats = {**stats, "said": (pg.evaluate(MEASURE, title) or {}).get("_said", 0)}
                    for h in HEIGHTS[kind]:
                        for w in WIDTHS:
                            f = v.choose(kind, cfg, stats, w, h)
                            drawn = v.choose(kind, cfg, stats, w, None, built_only=True)
                            name = f"{title.replace(' ', '-').lower()}-{w}x{h or 'nat'}-{theme}.png"
                            sk = v.skeleton(kind, f["id"], cfg, stats, w, h)
                            if f["built"] and f["id"] == drawn["id"]:
                                pg.evaluate(OVERLAY, [title, w, h, sk])
                                pg.wait_for_timeout(250)
                                pg.locator(f"article.panel[aria-label='{title}']").screenshot(path=str(out / "cells" / name))
                            else:
                                pg.evaluate(SKETCH, [w, h, sk, title])
                                pg.wait_for_timeout(60)
                                pg.locator("#vocab-sketch").screenshot(path=str(out / "cells" / name))
                                pg.evaluate("() => document.getElementById('vocab-sketch')?.remove()")
                            if theme == "light":
                                cells.append({"title": title, "kind": kind, "w": w, "h": h, "form": f["id"],
                                              "built": f["built"], "legal": f["legal"], "reason": f["reason"], "fits": f["fits"],
                                              "drawn": drawn["id"], "name": name.replace("-light.png", "")})
                pg.close()
            b.close()
    finally:
        server.shutdown()
        server.server_close()
    write_sheet(out, cells)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for theme in ("light", "dark"):
            pg = b.new_page(viewport={"width": 2700, "height": 1000}, color_scheme=theme)
            pg.goto((out / f"contact-sheet-{theme}.html").as_uri())
            pg.wait_for_timeout(500)
            pg.screenshot(path=str(out / f"contact-sheet-{theme}.png"), full_page=True)
        b.close()


def write_sheet(out: Path, cells: list[dict]) -> None:
    for theme in ("light", "dark"):
        bg, ink, muted, line = (("#ffffff", "#23292f", "#666d74", "#dee2e6") if theme == "light"
                                else ("#171a1d", "#dfe2e6", "#969ca3", "#2c3035"))
        rows = []
        for title in SHOWN:
            kind = FIXTURES[title][0]
            rows.append(f"<h2>{html.escape(title)} <span>({kind})</span></h2>")
            for h in HEIGHTS[kind]:
                tds = []
                for c in [c for c in cells if c["title"] == title and c["h"] == h]:
                    tag = ("built" if c["built"] else "proposed") + ("" if c["legal"] else ", not legal: it drops a declared gesture") \
                        + ("" if c["fits"] else "; nothing fits this box, its smallest form shown")
                    drawn = "" if c["drawn"] == c["form"] else f"<br><i>the page draws {c['drawn']} here today</i>"
                    tds.append(f"<td><img src='cells/{c['name']}-{theme}.png' alt=''><p><b>{c['form']}</b> · {tag}<br>"
                               f"{html.escape(c['reason'])}{drawn}</p></td>")
                label = "as tall as it draws" if h is None else f"{h} px tall"
                rows.append(f"<table><tr><th>{label}</th>{''.join(f'<th>{w} px</th>' for w in WIDTHS)}</tr>"
                            f"<tr><td></td>{''.join(tds)}</tr></table>")
        (out / f"contact-sheet-{theme}.html").write_text(f"""<!doctype html><meta charset=utf-8><title>Vocabulary contact sheet</title>
<style>body{{background:{bg};color:{ink};font:13px system-ui;margin:16px}} h1{{font-size:18px}} h2{{font-size:15px;margin:24px 0 4px;border-top:1px solid {line};padding-top:8px}}
h2 span,p i,th{{color:{muted};font-weight:400}} table{{border-collapse:collapse}} td,th{{vertical-align:top;text-align:left;padding:4px 8px 8px 0}}
td p{{margin:4px 0 0;max-width:260px;font-size:12px}} img{{border:1px solid {line}}}</style>
<h1>The vocabulary at a grid of sizes ({theme})</h1>
<p>Each cell: the form the vocabulary chooses in that box and why. Built: the page's own drawing, the skeleton's parts
dashed over it and its click and drag targets solid. Proposed: the skeleton alone (a Bible addition to draft).</p>
{''.join(rows)}""")


if __name__ == "__main__":
    main((Path(sys.argv[1]) if len(sys.argv) > 1 else Path("layout-sheet")).resolve())
