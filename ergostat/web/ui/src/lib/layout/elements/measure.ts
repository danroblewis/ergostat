/* The MEASURED elements: each panel's visual elements read from the drawn page after paint. One reader per general
   component, by the classes and data attributes the component already draws (components/general.tsx and the
   diagrams), so no component changes to be measured; a canvas reports its marks from its own drawing code
   (canvas.ts). Words are measured to their ink (a Range over the text), not their box: a number "3" in a wide tile is
   small to the eye. Colours are read from the computed style and named only where a token means something (--bad
   off, --warn a warning, --accent interaction). Boxes are panel-relative. DOM only: never imported by the solver. */

import { canvasMarks } from "./canvas";
import { isDataRole, markAnswers, rankElements } from "./features";
import { TEXT_ROLES, union, type Box, type El, type ElRole, type Hue, type PanelElements } from "./types";

type Rgb = [number, number, number];

function parseColour(s: string | null | undefined): Rgb | null {
  if (!s) return null;
  s = s.trim();
  let m = /^#([0-9a-f]{6})$/i.exec(s);
  if (m) return [parseInt(m[1].slice(0, 2), 16), parseInt(m[1].slice(2, 4), 16), parseInt(m[1].slice(4, 6), 16)];
  m = /^#([0-9a-f]{3})$/i.exec(s);
  if (m) return [...m[1]].map((c) => parseInt(c + c, 16)) as Rgb;
  m = /^rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)$/.exec(s);
  if (m) {
    if (m[4] != null && parseFloat(m[4]) === 0) return null;          // (transparent: no colour)
    return [Number(m[1]), Number(m[2]), Number(m[3])];
  }
  return null;
}
const lum = ([r, g, b]: Rgb) => {
  const f = (c: number) => { const x = c / 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
};
export const contrastOf = (a: Rgb, b: Rgb) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const near = (a: Rgb, b: Rgb) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]) < 24;

interface Tokens { bg: Rgb; off: Rgb | null; warn: Rgb | null; accent: Rgb | null }
function tokens(): Tokens {
  const cs = getComputedStyle(document.documentElement);
  const v = (n: string) => parseColour(cs.getPropertyValue(n));
  return { bg: v("--bg") || parseColour(getComputedStyle(document.body).backgroundColor) || [255, 255, 255], off: v("--bad"), warn: v("--warn"), accent: v("--accent") };
}
function hueOf(c: Rgb | null, t: Tokens): Hue | undefined {
  if (!c) return undefined;
  if (t.off && near(c, t.off)) return "off";
  if (t.warn && near(c, t.warn)) return "warn";
  if (t.accent && near(c, t.accent)) return "accent";
  return undefined;
}

/** One panel's elements, as drawn. `a` is its `article.panel` (or any box that holds one panel). */
export function measurePanel(a: HTMLElement): PanelElements {
  const o = a.getBoundingClientRect();
  const tk = tokens();
  const els: El[] = [];
  const ids = new Set<string>();
  const rel = (r: DOMRect | Box): Box => (Array.isArray(r) ? r : [round(r.left - o.left), round(r.top - o.top), round(r.width), round(r.height)]);
  const boxOf = (el: Element | null | undefined): Box | null => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return r.width > 0 || r.height > 0 ? rel(r) : null;
  };
  /** the ink of an element's words: a Range over its contents (null: no words drawn) */
  const textBox = (el: Element | null | undefined): Box | null => {
    if (!el || !(el.textContent || "").trim()) return null;
    const rg = document.createRange();
    rg.selectNodeContents(el);
    const r = rg.getBoundingClientRect();
    return r.width > 0 && r.height > 0 ? rel(r) : boxOf(el);
  };
  const add = (id: string, role: ElRole, box: Box | null, el?: Element | null, extra: Partial<El> = {}): El | null => {
    if (!box || (box[2] <= 0 && box[3] <= 0)) return null;
    let k = id, n = 1;
    while (ids.has(k)) k = `${id}~${n++}`;
    ids.add(k);
    const e: El = { id: k, role, box, data: isDataRole(role), ...extra };
    if (el) { styleInto(e, el, tk); inkInto(e, el); }
    els.push(e);
    return e;
  };
  const words = (el: Element) => (el.textContent || "").trim().length;
  /** whether its ink is the data's or the template's, where the component says (`data-ink` on it or a box that holds
   *  it, inside this panel), and how many of its characters a template filled from the answer (`data-ink-data`) */
  const inkInto = (e: El, el: Element) => {
    const m = el.closest("[data-ink]");
    if (m && a.contains(m)) e.data = m.getAttribute("data-ink") !== "template";
    const n = el.getAttribute("data-ink-data");
    if (n != null && Number.isFinite(Number(n))) { e.data = true; e.dataChars = Number(n); }
  };

  // ---- the frame
  // (no title is drawn since 2026-12-06, the textbook page: one shown while its dashboard is edited is measured; its
  //  caption's words under the figure are its note)
  const title = a.querySelector(".panel-title");
  if (title && title.getClientRects().length) add("title", "title", textBox(title), title, { chars: words(title) });
  const note = a.querySelector(".panel-caption [data-says]");
  if (note) add("note", "note", textBox(note), note, { chars: words(note) });

  let kind = a.dataset.kind || "";
  const seen = new Set<Element>();

  // ---- C2 stat tiles (and a table drawn as its count)
  const tiles = [...a.querySelectorAll(".panel-stat")];
  tiles.forEach((t, i) => {
    seen.add(t);
    const tile = `tile${i}`;
    add(tile, "tile", boxOf(t), null);
    const num = t.querySelector(".panel-stat-num");
    if (num) numberAndUnit(num, tile);
    const name = t.querySelector(".panel-stat-name");
    if (name) add(`${tile}/label`, "label", textBox(name), name, { parent: tile, chars: words(name) });
    const of = t.querySelector(".panel-stat-of");
    if (of) add(`${tile}/${/[+\-−]\s*\d|\d\s*%|\bsince\b|\bfrom\b/.test(of.textContent || "") ? "delta" : "of"}`,
      /[+\-−]\s*\d|\d\s*%|\bsince\b|\bfrom\b/.test(of.textContent || "") ? "delta" : "label", textBox(of), of, { parent: tile, chars: words(of) });
    const sp = t.querySelector(".panel-stat-spark");
    if (sp) add(`${tile}/spark`, "spark", boxOf(sp.querySelector("svg") || sp), sp.querySelector("path, polyline") || sp, { parent: tile });
  });
  if (tiles.length && !kind) kind = "stat";

  /** a stat's number and its unit, apart ("12 s": 12 the number, s the unit) */
  function numberAndUnit(num: Element, tile: string) {
    const text = num.textContent || "";
    const m = /^(\s*[^\s]*\d[^\s]*)\s+([^\d\s][^\s]*)\s*$/.exec(text);
    const node = num.firstChild;
    if (m && node && node.nodeType === Node.TEXT_NODE && node.textContent === text) {
      const r1 = document.createRange(); r1.setStart(node, 0); r1.setEnd(node, m[1].length);
      const r2 = document.createRange(); r2.setStart(node, text.length - m[2].length - (text.length - text.trimEnd().length)); r2.setEnd(node, text.trimEnd().length);
      add(`${tile}/number`, "number", rel(r1.getBoundingClientRect()), num, { parent: tile, chars: m[1].trim().length });
      add(`${tile}/unit`, "unit", rel(r2.getBoundingClientRect()), num, { parent: tile, chars: m[2].length });
    } else add(`${tile}/number`, "number", textBox(num), num, { parent: tile, chars: text.trim().length });
  }

  // ---- C1 tables, C7 logs (any table that is not bars or spans' own)
  const tables = [...a.querySelectorAll("table")].filter((t) => !t.classList.contains("stays") && !t.closest(".general-spans"));
  tables.forEach((tb, ti) => {
    const pre = ti === 0 ? "" : `t${ti}/`;
    const head = tb.querySelector("thead tr");
    if (head) {
      add(`${pre}header`, "header", boxOf(head));
      [...head.children].forEach((th, j) => add(`${pre}h${j}`, "header-cell", textBox(th), th, { parent: `${pre}header`, chars: words(th) }));
    }
    // (a row scrolled out of the box that clips the table is not seen: the first ancestor that clips, inside the panel)
    let clip = o.bottom;
    for (let p = tb.parentElement; p && p !== a; p = p.parentElement) {
      if (getComputedStyle(p).overflowY !== "visible") { clip = Math.min(clip, p.getBoundingClientRect().bottom); break; }
    }
    const rows = [...tb.querySelectorAll("tbody > tr")].filter((tr) => !tr.classList.contains("group-head") && !tr.classList.contains("table-cut")
      && tr.getBoundingClientRect().top < clip - 1);
    rows.forEach((tr, i) => {
      const row = `${pre}row${i}`;
      if (!add(row, "row", boxOf(tr))) return;
      [...tr.children].forEach((td, j) => {
        const off = td.querySelector("[data-off], .cell-off");
        const svg = td.querySelector("svg");
        if (svg && !words(td)) add(`${row}/c${j}`, "spark", boxOf(svg), svg.querySelector("path, polyline, rect") || svg, { parent: row });
        else add(`${row}/c${j}`, "cell", textBox(td), off || td, { parent: row, chars: words(td) });
      });
    });
  });
  if (tables.length && !kind) kind = a.querySelector("table.general-table") ? "table" : "log";

  // ---- C3 time chart (SVG panes)
  const tc = a.querySelector(".time-chart");
  if (tc) {
    if (!kind) kind = "time-chart";
    const xa = tc.querySelector(".tc-xaxis");
    const xb = boxOf(xa);
    const panes = [...tc.querySelectorAll(".tc-pane")];
    let firstTop = Infinity, lastBottom = -Infinity;
    panes.forEach((p, i) => {
      const pane = `pane${i}`;
      add(pane, "pane", boxOf(p));
      const head = p.querySelector(".tc-head");
      if (head) add(`${pane}/head`, "pane-head", textBox(head), head, { parent: pane, chars: words(head) });
      const svg = p.querySelector("svg");
      if (!svg) return;
      const sr = svg.getBoundingClientRect(), sb = rel(sr);
      firstTop = Math.min(firstTop, sb[1]); lastBottom = Math.max(lastBottom, sb[1] + sb[3]);
      const plot: Box = xb ? [xb[0], sb[1], xb[2], sb[3]] : sb;
      add(`${pane}/plot`, "plot", plot, null, { parent: pane });
      // each series: its line (every run and lone point), its latest point, its highest point
      const series = new Map<string, Element[]>();
      for (const el of svg.querySelectorAll(".tc-line[data-series], .tc-dot[data-series]")) {
        const s = el.getAttribute("data-series") || "";
        if (!series.has(s)) series.set(s, []);
        series.get(s)!.push(el);
      }
      [...series.entries()].forEach(([name, xs], k) => {
        const line = `${pane}/line${k}`;
        add(line, "line", union(xs.map((x) => boxOf(x)).filter((b): b is Box => !!b)), xs[0], { parent: pane });
        const pts = xs.flatMap((x) => pointsOf(x)).map(([px, py]) => [px + sb[0], py + sb[1]] as [number, number]);
        const end = tc.querySelector(`text.tc-end[data-legend-end="${CSS.escape(name)}"]`);
        if (end) add(`${pane}/latest${k}`, "latest", textBox(end), end, { parent: pane, chars: words(end) });
        else if (pts.length) { const [lx, ly] = pts.reduce((p, q) => (q[0] >= p[0] ? q : p)); add(`${pane}/latest${k}`, "latest", [lx - 3, ly - 3, 6, 6], xs[0], { parent: pane }); }
        if (pts.length > 2) { const [hx, hy] = pts.reduce((p, q) => (q[1] < p[1] ? q : p)); add(`${pane}/peak${k}`, "peak", [hx - 3, hy - 3, 6, 6], xs[0], { parent: pane }); }
      });
      const bars = [...svg.querySelectorAll("rect.tc-bar")];
      if (bars.length) {
        // (bars over time: the series as one mark, its latest bar's top and its tallest bar's top)
        const bb = bars.map((b) => boxOf(b)).filter((b): b is Box => !!b && b[3] > 0);
        add(`${pane}/bars`, "line", union(bb), bars[0], { parent: pane });
        if (bb.length) {
          const last = bb.reduce((p, q) => (q[0] >= p[0] ? q : p)), top = bb.reduce((p, q) => (q[1] < p[1] ? q : p));
          if (!series.size) add(`${pane}/latest0`, "latest", [last[0] + last[2] / 2 - 3, last[1] - 3, 6, 6], bars[0], { parent: pane });
          if (!series.size && bb.length > 2) add(`${pane}/peak0`, "peak", [top[0] + top[2] / 2 - 3, top[1] - 3, 6, 6], bars[0], { parent: pane });
        }
      }
      [...svg.querySelectorAll("[data-outside-label]")].forEach((t, j) => add(`${pane}/out${j}`, "peak", textBox(t), t, { parent: pane, chars: words(t) }));
      [...svg.querySelectorAll(".tc-setpoint, .tc-limit, .tc-centre")].forEach((t, j) => add(`${pane}/threshold${j}`, "threshold", boxOf(t), t, { parent: pane }));
      [...svg.querySelectorAll("line.tc-mark")].forEach((t, j) => add(`${pane}/mark${j}`, "mark", boxOf(t), t, { parent: pane }));
      [...svg.querySelectorAll("[data-mark-label]")].forEach((t, j) => add(`${pane}/markword${j}`, "mark-label", textBox(t), t, { parent: pane, chars: words(t) }));
      [...svg.querySelectorAll("text.tc-tick")].forEach((t, j) => add(`${pane}/tick${j}`, "tick", textBox(t), t, { parent: pane, chars: words(t) }));
      const ends = [...svg.querySelectorAll("text.tc-end:not([data-legend-end])")];
      ends.forEach((t, j) => add(`${pane}/end${j}`, "legend-entry", textBox(t), t, { parent: pane, chars: words(t) }));
    });
    if (xa) {
      add("xaxis", "axis", xb, xa);
      [...xa.children].forEach((t, j) => add(`xtick${j}`, "tick", textBox(t), t, { parent: "xaxis", chars: words(t) }));
    }
    if (tc.querySelector(".tc-panes[data-brush]") && xb && firstTop < lastBottom) add("brush", "brush", [xb[0], firstTop, xb[2], lastBottom - firstTop]);
    const lg = tc.querySelector(".tc-legend");
    if (lg) {
      add("legend", "legend", boxOf(lg));
      [...lg.querySelectorAll("li")].forEach((li, j) => add(`legend${j}`, "legend-entry", textBox(li), li, { parent: "legend", chars: words(li) }));
    }
    const sd = tc.querySelector(".tc-said");
    if (sd) [...sd.querySelectorAll("li")].forEach((li, j) => add(`said${j}`, "said", textBox(li), li, { chars: words(li) }));
  }
  // the sparks form: a sparkline a series, its name and value beside it
  [...a.querySelectorAll(".spark-row")].forEach((r, i) => {
    if (!kind) kind = "time-chart";
    const row = `spark${i}`;
    add(row, "row", boxOf(r));
    const svg = r.querySelector("svg");
    if (svg) add(`${row}/line`, "line", boxOf(svg), svg.querySelector("path, polyline") || svg, { parent: row });
    [...r.children].filter((c) => c.tagName !== "svg" && words(c)).forEach((c, j) => add(`${row}/w${j}`, /\d/.test(c.textContent || "") && j > 0 ? "latest" : "label", textBox(c), c, { parent: row, chars: words(c) }));
  });

  // ---- C4 bars
  const bars = a.querySelector("table.stays");
  if (bars) {
    if (!kind) kind = "bars";
    const head = bars.querySelector("thead tr");
    if (head) add("header", "header", boxOf(head));
    [...bars.querySelectorAll("tbody > tr")].forEach((tr, i) => {
      const row = `row${i}`, warn = tr.classList.contains("lvl-warn");
      add(row, "row", boxOf(tr));
      const th = tr.querySelector("th");
      add(`${row}/label`, "bar-label", textBox(th), th, { parent: row, chars: th ? words(th) : 0 });
      const ink = [...tr.querySelectorAll(".stay-p50, .stay-p90")].map((x) => boxOf(x)).filter((b): b is Box => !!b);
      const bar = tr.querySelector(".stay-p50") || tr.querySelector(".stay-bar");
      const e = add(`${row}/bar`, "bar", union(ink), bar, { parent: row });
      if (e && warn) e.hue = "warn";
      const mk = tr.querySelector(".stay-mark");
      if (mk) add(`${row}/mark`, "mark", boxOf(mk), mk, { parent: row });
      [...tr.querySelectorAll("td.num")].forEach((td, j) => add(`${row}/v${j}`, "bar-value", textBox(td), td, { parent: row, chars: words(td) }));
    });
  }

  // ---- C5 spans
  const sp = a.querySelector(".general-spans");
  if (sp) {
    if (!kind) kind = "spans";
    [...sp.querySelectorAll(".spans-lane")].forEach((l, i) => {
      const lane = `lane${i}`;
      add(lane, "lane", boxOf(l.querySelector(".item-timeline-band") || l));
      const n = l.querySelector(".spans-lane-name");
      if (n) add(`${lane}/name`, "lane-label", textBox(n), n, { parent: lane, chars: words(n) });
      [...l.querySelectorAll(".item-timeline-span")].forEach((s, k) => add(`${lane}/span${k}`, "span", boxOf(s), s, { parent: lane }));
      [...l.querySelectorAll(".span-words, .span-after")].forEach((s, k) => add(`${lane}/words${k}`, "span-label", textBox(s), s, { parent: lane, chars: words(s) }));
    });
    const ax = sp.querySelector(".item-timeline-axis");
    if (ax) {
      add("axis", "axis", boxOf(ax), ax);
      [...ax.children].forEach((t, j) => add(`axis/tick${j}`, "tick", textBox(t), t, { parent: "axis", chars: words(t) }));
    }
  }

  // ---- drawings: a diagram's nodes and edges (SVG), a state graph's states
  const nodes = [...a.querySelectorAll("svg g.node[data-id]")];
  if (nodes.length && !kind) kind = "diagram";
  nodes.forEach((g) => {
    const id = `node:${g.getAttribute("data-id")}`;
    const shape = [...g.children].find((c) => /^(rect|circle|ellipse|path|polygon)$/.test(c.tagName) && !c.classList.contains("hit")) || g;
    const off = g.classList.contains("unmeasured") || g.querySelector(".s-stuck, .s-off");
    const e = add(id, "node", boxOf(shape) || boxOf(g), shape);
    if (e && off) e.hue = "off";
    [...g.querySelectorAll("text")].forEach((t, k) => add(`${id}/t${k}`, "node-label", textBox(t), t, { parent: id, chars: words(t) }));
  });
  [...a.querySelectorAll("svg g.edge[data-id], svg g[data-nodes]")].forEach((g) => {
    if (g.classList.contains("node")) return;
    const id = `edge:${g.getAttribute("data-id") || g.getAttribute("data-nodes")}`;
    const path = [...g.querySelectorAll("path")].find((p) => !p.classList.contains("edge-hit"));
    add(id, "edge", boxOf(path || g), path || g);
    [...g.querySelectorAll("text")].forEach((t, k) => add(`${id}/t${k}`, "edge-label", textBox(t), t, { parent: id, chars: words(t) }));
  });
  const sg = a.querySelector(".sg-canvas");
  if (sg) {
    if (!kind) kind = "diagram";
    [...sg.querySelectorAll("[data-state]")].forEach((s) => {
      const id = `node:${s.getAttribute("data-state")}`;
      add(id, "node", boxOf(s), s);
      add(`${id}/t0`, "node-label", textBox(s), s, { parent: id, chars: words(s) });
    });
    [...sg.querySelectorAll("[data-from][data-to]")].forEach((e) => add(`edge:${e.getAttribute("data-from")}>${e.getAttribute("data-to")}`, "edge", boxOf(e), e));
  }

  // ---- canvases: the marks their drawing code recorded
  [...a.querySelectorAll("canvas")].forEach((c, ci) => {
    const marks = canvasMarks(c);
    if (!marks.length) return;
    const cb = c.getBoundingClientRect();
    if (!kind) kind = "chart";
    marks.forEach((m, k) => {
      const b: Box = [round(cb.left - o.left + m.box[0]), round(cb.top - o.top + m.box[1]), round(m.box[2]), round(m.box[3])];
      const e = add(`canvas${ci}/${m.kind}${k}`, m.kind === "text" ? "label" : m.kind === "stroke" ? "line" : "bar", b, null,
        // (a canvas's words are its axes' and keys' as far as its marks say: the template's; its marks the data's)
        m.kind === "text" ? { chars: m.chars, font: m.font, data: false } : { weight: Math.round((m.width ?? 1) * 100) });
      if (e) {
        const rgb = parseColour(m.colour);
        if (rgb) { e.contrast = round(contrastOf(rgb, tk.bg)); const h = hueOf(rgb, tk); if (h) e.hue = h; }
      }
    });
  });

  // ---- C8 documents, C12 decisions
  [...a.querySelectorAll(".wait-card")].forEach((c, i) => {
    seen.add(c);
    if (!kind) kind = "decisions";
    const entry = `entry${i}`;
    add(entry, "entry", boxOf(c));
    const h = c.querySelector(".wait-head");
    if (h) add(`${entry}/head`, "heading", textBox(h), h, { parent: entry, chars: words(h) });
    [...c.querySelectorAll(".wait-why, .wait-field-value, p")].forEach((p, k) => add(`${entry}/p${k}`, "paragraph", textBox(p), p, { parent: entry, chars: words(p) }));
    [...c.querySelectorAll("button")].forEach((b, k) => add(`${entry}/button${k}`, "button", boxOf(b), b, { parent: entry, chars: words(b) }));
  });
  const doc = [...a.querySelectorAll(".general-doc, .general-fields, .page-head")];
  if (doc.length && !kind) kind = "document";
  doc.forEach((d, di) => {
    const pre = di ? `d${di}/` : "";
    let n = 0;
    for (const el of d.querySelectorAll("h1, h2, h3, h4, h5, h6, .page-head-name, p, li, blockquote, dt, dd, pre")) {
      if (el.closest(".wait-card") || (el.tagName === "P" && el.closest("li"))) continue;
      const role: ElRole = /^H\d$/.test(el.tagName) || el.classList.contains("page-head-name") ? "heading" : el.tagName === "DT" ? "field-label"
        : el.tagName === "DD" ? "field" : el.tagName === "PRE" ? "code" : "paragraph";
      add(`${pre}${role}${n++}`, role, textBox(el), el, { chars: words(el) });
    }
  });

  // ---- nothing to show
  if (els.length <= 2) {
    const empty = [...a.querySelectorAll("p.muted")].find((p) => !p.closest(".panel-head") && !seen.has(p));
    if (empty) add("empty", "empty", textBox(empty), empty, { chars: words(empty) });
  }

  if (!kind) kind = a.dataset.kind || "";
  const form = a.querySelector("[data-fit=tiny]") ? "tiny" : a.querySelector(".table-narrow") ? "narrow" : undefined;
  // (what lies outside the panel's box is not seen: a fixed-height table's rows scrolled below it, a drawing panned)
  const seenEls = els.filter((e) => e.box[1] < o.height - 1 && e.box[1] + e.box[3] > 1 && e.box[0] < o.width - 1 && e.box[0] + e.box[2] > 1);
  markAnswers(kind, seenEls);
  const ranked = rankElements(kind, seenEls);
  const section = (a.closest("[data-key]") as HTMLElement | null)?.dataset.key;
  return { panel: a.dataset.panel || a.getAttribute("aria-label") || "", kind, ...(form ? { form } : {}), ...(section ? { section } : {}),
    box: [round(o.left + window.scrollX), round(o.top + window.scrollY), round(o.width), round(o.height)], source: "measured", elements: ranked };
}

const round = (x: number) => Math.round(x * 10) / 10;

/** An element's words' or mark's look: font size and weight, its colour's contrast against the page, a hue that means
 *  something. */
function styleInto(e: El, el: Element, tk: Tokens): void {
  const cs = getComputedStyle(el);
  const svg = el instanceof SVGElement && el.tagName !== "text" && el.tagName !== "svg";
  if (TEXT_ROLES.has(e.role) || !svg) {
    const f = parseFloat(cs.fontSize);
    if (TEXT_ROLES.has(e.role) && f) e.font = round(f);
    if (TEXT_ROLES.has(e.role)) e.weight = Number(cs.fontWeight) || 400;
  }
  let rgb: Rgb | null;
  if (svg) {
    rgb = parseColour(cs.stroke) && cs.stroke !== "none" ? parseColour(cs.stroke) : parseColour(cs.fill);
    const sw = parseFloat(cs.strokeWidth);
    if (!TEXT_ROLES.has(e.role) && sw) e.weight = Math.round(sw * 100);
  } else if (el.tagName === "text") rgb = parseColour(cs.fill);
  else if (TEXT_ROLES.has(e.role)) rgb = parseColour(cs.color);
  else rgb = parseColour(cs.backgroundColor) || parseColour(cs.color);
  if (!rgb) return;
  e.contrast = round(contrastOf(rgb, tk.bg));
  const h = hueOf(rgb, tk);
  if (h) e.hue = h;
}

/** The points of an SVG line or dot, in its SVG's own px (absolute M, L, H, V commands; a circle its centre). */
export function pointsOf(el: Element): [number, number][] {
  if (el.tagName === "circle") return [[Number(el.getAttribute("cx")), Number(el.getAttribute("cy"))]];
  if (el.tagName === "polyline") return (el.getAttribute("points") || "").trim().split(/\s+/).map((p) => p.split(",").map(Number) as [number, number]);
  const d = el.getAttribute("d") || "";
  const out: [number, number][] = [];
  let x = 0, y = 0;
  const re = /([MLHVCSQTAZmlhvcsqtaz])([^MLHVCSQTAZmlhvcsqtaz]*)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(d))) {
    const n = (m[2].match(/-?\d*\.?\d+(?:e[-+]?\d+)?/gi) || []).map(Number);
    switch (m[1]) {
      case "M": case "L": case "T": for (let i = 0; i + 1 < n.length; i += 2) { x = n[i]; y = n[i + 1]; out.push([x, y]); } break;
      case "H": for (const v of n) { x = v; out.push([x, y]); } break;
      case "V": for (const v of n) { y = v; out.push([x, y]); } break;
      case "C": for (let i = 0; i + 5 < n.length; i += 6) { x = n[i + 4]; y = n[i + 5]; out.push([x, y]); } break;
      case "S": case "Q": for (let i = 0; i + 3 < n.length; i += 4) { x = n[i + 2]; y = n[i + 3]; out.push([x, y]); } break;
      default: break;
    }
  }
  return out;
}

/** Every panel on the page, measured (a dashboard's `article.panel`s, in the page's order). */
export function measurePage(root: ParentNode = document): PanelElements[] {
  return [...root.querySelectorAll<HTMLElement>("article.panel")].filter((a) => a.getBoundingClientRect().width > 0).map(measurePanel);
}

/** What the eye models and the data-ink count of a page OUTSIDE its panels: its heads, its sections' heads and notes,
 *  its buttons and lines of words (the Query page's section heads and count lines), and each panel's head's tools
 *  ("Open in Query": a panel's elements are its title, note and body, measurePanel), as one
 *  pseudo-panel `page` of kind `chrome`, boxes relative to the page's main box. A run of words is a heading (`title`),
 *  a `button`, or a line (`note`); all of it the template's ink unless a box holding it says `data-ink="data"`. The
 *  header's navigation (outside #main), the query editor and inputs (the owner's own words), and the explain layers
 *  are not counted. Never in `measurePage` (whose panels are each an `article.panel`). */
export function measureChrome(root: Document = document): PanelElements | null {
  const main = root.getElementById("main");
  if (!main) return null;
  const o = main.getBoundingClientRect();
  const els: El[] = [];
  const seen = new Map<Element, number>();
  const skip = ".cm-editor, textarea, input, select, option, [aria-hidden=true], .elements-layer, .xo-layer, .explain-layer, script, style, svg";
  const walker = root.createTreeWalker(main, NodeFilter.SHOW_TEXT);
  for (let t = walker.nextNode(); t; t = walker.nextNode()) {
    const text = (t.textContent || "").trim();
    const host = t.parentElement;
    if (!text || !host || host.closest(skip)) continue;
    // (inside a panel, only its head's tools ("Open in Query", "Open"): its title, note and body are the panel's own)
    const inPanel = host.closest("article.panel");
    if (inPanel && (!host.closest(".panel-head") || host.closest(".panel-title, .panel-note, .panel-caption"))) continue;
    const rg = root.createRange();
    rg.selectNodeContents(t);
    const r = rg.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    const box: Box = [round(r.left - o.left), round(r.top - o.top), round(r.width), round(r.height)];
    const role: ElRole = inPanel || host.closest("button, [role=button]") ? "button" : host.closest("h1, h2, h3, h4, legend, .page-head-name") ? "title" : "note";
    const m = host.closest("[data-ink]");
    const k = seen.get(host) ?? 0;
    seen.set(host, k + 1);
    const tag = host.tagName.toLowerCase() + (host.id ? `#${host.id}` : "");
    const e: El = { id: `chrome${els.length}:${tag}${k ? `~${k}` : ""}`, role, box, chars: text.length, data: !!m && main.contains(m) && m.getAttribute("data-ink") !== "template" };
    const n = host.getAttribute("data-ink-data");
    if (n != null && Number.isFinite(Number(n))) { e.data = true; e.dataChars = Number(n); }
    const cs = getComputedStyle(host);
    e.font = round(parseFloat(cs.fontSize) || 0);
    e.weight = Number(cs.fontWeight) || 400;
    els.push(e);
  }
  // (its box the page's whole height, below the first screen too: the page scrolls inside it)
  const bottom = Math.max(o.height, ...els.map((e) => e.box[1] + e.box[3]));
  return { panel: "page", kind: "chrome", box: [round(o.left + window.scrollX), round(o.top + window.scrollY), round(o.width), round(bottom)], source: "measured",
    elements: els.map((e, i) => ({ ...e, rank: i })) };
}
