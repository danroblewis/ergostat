/* The PREDICTED elements: a panel's visual elements before it is drawn, from its component's skeleton (lib/vocabulary:
   the boxes of its parts by the stylesheet's arithmetic) and its answer's characteristics (chars.ts), so the
   generator can price a rendering it never draws (docs/solver/MODEL.md: `looks[p,r,w]`). Pure, no DOM, deterministic,
   memoised by the caller. Ids are the measured ones (measure.ts), so the two can be held together (compare.ts).

   What the skeleton gives exactly (a row's top, a pane's height) is kept; what follows the width of words or the data
   (a cell's words' width, where a line's peak is, a node's place) is estimated and said so in `est`. Words' ink: a
   character is CHAR_W of its font wide, a line of words its font × INK_H tall (calibrated against the measured page:
   compare.ts). */

import { GEOMETRY as G, skeleton, type Kind, type PanelCfg, type Part, type Skeleton, type Stats } from "../../vocabulary";
import type { ElementChars } from "./chars";
import { isDataRole, markAnswers, rankElements } from "./features";
import type { Box, El, ElRole, PanelElements } from "./types";

/** A character's width as a share of its font size (the page's system sans; digits tabular), and a line's ink height. */
export const CHAR_W = 0.52, DIGIT_W = 0.56, INK_H = 1.2;

const r1 = (x: number) => Math.round(x * 10) / 10;
const bx = (x: number, y: number, w: number, h: number): Box => [r1(x), r1(y), r1(Math.max(0, w)), r1(Math.max(0, h))];

interface Out { els: El[]; add: (id: string, role: ElRole, box: Box, extra?: Partial<El>) => El }
function out(): Out {
  const els: El[] = [];
  return { els, add: (id, role, box, extra = {}) => { const e: El = { id, role, box, data: isDataRole(role), ...extra }; els.push(e); return e; } };
}
/** A run of words' ink inside a line box: `chars` characters of `font`, left (or right) aligned, centred vertically. */
function inkOf(line: Box, chars: number, font: number, align: "left" | "right" = "left", digits = false): Box {
  const w = Math.min(line[2], Math.max(1, chars) * font * (digits ? DIGIT_W : CHAR_W)), h = Math.min(line[3] || font * INK_H, font * INK_H);
  return bx(align === "right" ? line[0] + line[2] - w : line[0], line[1] + Math.max(0, (line[3] - h) / 2), w, h);
}

/** A panel's predicted elements, panel-relative, for a component `kind` drawn in `form` at width `w` (height `h` when
 *  the page fixes it). */
export function predictElements(kind: Kind | string, form: string, cfg: PanelCfg, stats: Stats, chars: ElementChars, w: number, h: number | null = null): El[] {
  const k = (kind === "graph" ? "diagram" : kind) as Kind;
  let sk: Skeleton;
  try { sk = skeleton(k, form, cfg, stats, w, h); } catch { return []; }
  const o = out();
  const part = (id: string) => sk.parts.find((p) => p.id === id);
  const title = part("title");
  if (title) o.add("title", "title", inkOf(title.box, (cfg.title || "").length, G.TEXT), { font: G.TEXT, weight: 600, chars: (cfg.title || "").length, est: "w" });
  const note = part("note");
  if (note) {
    // (its words as configured: a note's own characters, or a `says:` template's, its filled values estimated; the
    // note is the template's ink, a `says:` the data's for the characters its values fill)
    const n = cfg.note_chars || Math.round(note.box[2] / (G.TEXT_SM * CHAR_W));
    o.add("note", "note", inkOf(note.box, n, G.TEXT_SM), { font: G.TEXT_SM, chars: n, est: cfg.note_chars ? "h" : "wh",
      ...(cfg.says ? { data: true, dataChars: Math.min(n, cfg.note_data ?? 0) } : {}) });
  }
  const fill = PREDICT[k];
  if (fill) fill(o, sk, form, cfg, stats, chars, w);
  for (const p of sk.parts) if (p.id === "empty") o.add("empty", "empty", inkOf(p.box, cfg.empty_chars || 16, G.TEXT), { font: G.TEXT, chars: cfg.empty_chars || 16, est: "w" });
  markAnswers(k, o.els);
  return rankElements(k, o.els);
}

type Filler = (o: Out, sk: Skeleton, form: string, cfg: PanelCfg, stats: Stats, chars: ElementChars, w: number) => void;

const PREDICT: Partial<Record<Kind, Filler>> = {
  // ---- C1: a header and its cells, a row a row, a cell a column; a red cell where its row says off
  table(o, sk, form, cfg, _stats, ch) {
    if (form === "tiny") {
      const v = sk.parts.find((p) => p.id === "value"), l = sk.parts.find((p) => p.id === "label");
      if (v) { o.add("tile0", "tile", v.box); o.add("tile0/number", "number", inkOf(v.box, 2, G.TEXT_XL * 1.9, "left", true), { parent: "tile0", font: G.TEXT_XL * 1.9, weight: 600, est: "w" }); }
      if (l) o.add("tile0/label", "label", inkOf(l.box, 6, G.TEXT_SM), { parent: "tile0", font: G.TEXT_SM, est: "w" });
      return;
    }
    const cols = sk.parts.filter((p) => p.id.startsWith("col:"));
    const names = cols.map((p) => p.id.slice(4));
    const numeric = new Set((cfg.columns || []).filter((c) => c.num || ["number", "duration", "ago", "bar", "share"].includes(c.format || "")).map((c) => c.name));
    const header = sk.parts.find((p) => p.id === "header");
    if (header) {
      o.add("header", "header", header.box, { est: header.est });
      cols.forEach((c, j) => {
        const name = names[j], t = (cfg.columns || []).find((x) => x.name === name)?.title ?? name;
        o.add(`h${j}`, "header-cell", inkOf([c.box[0], c.box[1] + G.CELL_PAD_Y, c.box[2] - (j < cols.length - 1 ? G.CELL_PAD_R : 0), G.LINE_SM], t.length, G.TEXT_SM, numeric.has(name) ? "right" : "left"),
          { parent: "header", font: G.TEXT_SM, weight: 600, chars: t.length, est: "xw" });
      });
    }
    const off = new Set((ch.off || []).map(([r, c]) => `${r}|${c}`));
    for (const p of sk.parts.filter((q) => q.role === "row")) {
      const i = Number(p.id.slice(3));
      o.add(p.id, "row", p.box, { est: p.est });
      cols.forEach((c, j) => {
        const name = names[j], n = ch.cellChars?.[name]?.[i] ?? Math.max(1, Math.round((c.box[2] - G.CELL_PAD_R) / (G.TEXT * CHAR_W) * 0.6));
        if (!n) return;
        const line: Box = [c.box[0], p.box[1] + G.CELL_PAD_Y, c.box[2] - (j < cols.length - 1 ? G.CELL_PAD_R : 0), G.LINE];
        const e = o.add(`${p.id}/c${j}`, "cell", inkOf(line, n, G.TEXT, numeric.has(name) ? "right" : "left", numeric.has(name)), { parent: p.id, font: G.TEXT, chars: n, est: "xw" });
        if (off.has(`${i}|${name}`)) e.hue = "off";
      });
    }
  },
  // ---- C2: a tile its number (and unit beside it), its label under, its line of words, its sparkline
  stat(o, sk, _form, _cfg, stats, ch) {
    const n = Math.max(1, Number(stats.tiles) || 1), font = n === 1 ? G.TEXT_XL * 1.9 : G.TEXT_XL;
    for (const p of sk.parts) {
      const m = /^(tile|num|label|of|spark)(\d+)$/.exec(p.id);
      if (!m) continue;
      const i = Number(m[2]), tile = `tile${i}`, t = ch.tiles?.[i];
      if (m[1] === "tile") o.add(tile, "tile", p.box);
      else if (m[1] === "num") {
        const num = inkOf(p.box, t?.num ?? 2, font, "left", true);
        o.add(`${tile}/number`, "number", num, { parent: tile, font, weight: 600, chars: t?.num ?? 2, est: "w" });
        if (t?.unit) o.add(`${tile}/unit`, "unit", inkOf([num[0] + num[2] + font * 0.28, p.box[1], p.box[2], p.box[3]], t.unit, font), { parent: tile, font, weight: 600, chars: t.unit, est: "xw" });
      } else if (m[1] === "label") o.add(`${tile}/label`, "label", inkOf(p.box, t?.label || 6, G.TEXT_SM), { parent: tile, font: G.TEXT_SM, chars: t?.label, est: "w" });
      else if (m[1] === "of") o.add(`${tile}/of`, "label", inkOf(p.box, t?.of || 12, G.TEXT_SM), { parent: tile, font: G.TEXT_SM, est: "w" });
      else o.add(`${tile}/spark`, "spark", p.box, { parent: tile, est: "wh" });
    }
  },
  // ---- C3: a pane, its head, its plot; each series' line, latest value, peak; its ticks, the time axis, the brush
  "time-chart"(o, sk, form, cfg, stats, ch, w) {
    if (form === "sparks") {
      for (const p of sk.parts.filter((q) => /^spark\d+$/.test(q.id))) {
        const line = sk.parts.find((q) => q.id === `sparkline${p.id.slice(5)}`);
        o.add(p.id, "row", p.box);
        if (line) o.add(`${p.id}/line`, "line", line.box, { parent: p.id, est: "x" });
        const x0 = (line ? line.box[0] + line.box[2] : 0) + 8;
        o.add(`${p.id}/w0`, "label", inkOf([x0, p.box[1], 100, p.box[3]], 10, G.TEXT_SM), { parent: p.id, font: G.TEXT_SM, est: "xw" });
        o.add(`${p.id}/w1`, "latest", inkOf([x0 + 100, p.box[1], 60, p.box[3]], 4, G.TEXT_SM, "left", true), { parent: p.id, font: G.TEXT_SM, est: "xw" });
      }
      return;
    }
    if (form !== "whole") return;
    const s = Math.max(1, Number(stats.series) || 1), panes = sk.parts.filter((p) => /^pane\d+$/.test(p.id));
    const plotW = Math.max(40, w - G.AXIS_LEFT - (cfg.shared ? G.AXIS_RIGHT : cfg.legend === "end" ? G.RIGHT_END : G.RIGHT_PLAIN));
    // (series split across panes as the page splits them: by series when split, else all in the first)
    const perPane = panes.map((_, i) => (panes.length >= s ? (i < s ? [i] : []) : i === 0 ? Array.from({ length: s }, (_, k) => k) : []));
    panes.forEach((p, i) => {
      const pane = p.id, head = sk.parts.find((q) => q.id === `${pane}:head`);
      o.add(pane, "pane", head ? bx(0, head.box[1], w, head.box[3] + p.box[3]) : p.box);
      if (head) o.add(`${pane}/head`, "pane-head", inkOf(head.box, 24, G.TEXT_SM), { parent: pane, font: G.TEXT_SM, est: "w" });
      const plot = bx(G.AXIS_LEFT, p.box[1], plotW, p.box[3]);
      o.add(`${pane}/plot`, "plot", plot, { parent: pane });
      const inner = bx(G.AXIS_LEFT, p.box[1] + G.PANE_TOP, plotW, p.box[3] - G.PANE_TOP - G.PANE_FOOT);
      const yAt = (f: number) => inner[1] + (1 - f) * inner[3];
      perPane[i].forEach((k) => {
        const se = ch.series?.[k];
        o.add(`${pane}/line${k}`, "line", inner, { parent: pane, weight: 150, est: "xywh" });
        if (cfg.legend === "end") o.add(`${pane}/latest${k}`, "latest", inkOf([inner[0] + inner[2] + 6, yAt(se?.lastY ?? 0.5) - G.CANVAS_SM * 0.6, 120, G.CANVAS_SM * INK_H], 12, G.CANVAS_SM), { parent: pane, font: G.CANVAS_SM, est: "xyw" });
        else o.add(`${pane}/latest${k}`, "latest", bx(inner[0] + inner[2] - 3, yAt(se?.lastY ?? 0.5) - 3, 6, 6), { parent: pane, est: "xywh" });
        if (!se || se.points > 2) o.add(`${pane}/peak${k}`, "peak", bx(inner[0] + (se?.peakAt ?? 0.5) * inner[2] - 3, yAt(se?.peakY ?? 1) - 3, 6, 6), { parent: pane, est: "xy" });
      });
      for (let j = 0; j < (ch.thresholds || 0) && i === 0; j++) o.add(`${pane}/threshold${j}`, "threshold", bx(inner[0], yAt(0.5), inner[2], 1), { parent: pane, est: "y" });
      // (the value axis' words: about one every 36 px of the plot, at least two)
      const nt = Math.max(2, Math.min(5, Math.floor(inner[3] / 36) + 1));
      for (let j = 0; j < nt; j++) o.add(`${pane}/tick${j}`, "tick", inkOf([G.AXIS_LEFT - 8 - 40, inner[1] + (j / Math.max(1, nt - 1)) * inner[3] - G.CANVAS_SM * 0.6, 40, G.CANVAS_SM * INK_H], 3, G.CANVAS_SM, "right", true),
        { parent: pane, font: G.CANVAS_SM, est: "xyw" });
    });
    const xa = sk.parts.find((q) => q.id === "xaxis");
    if (xa) {
      o.add("xaxis", "axis", xa.box);
      // (a clock's own steps, at least 96 px apart: about one every 200 px)
      const n = Math.max(2, Math.round(xa.box[2] / 200));
      for (let j = 0; j < n; j++) o.add(`xtick${j}`, "tick", inkOf([xa.box[0] + (j / n) * xa.box[2], xa.box[1] + G.SP[1], 60, G.LINE_SM], 5, G.TEXT_SM, "left", true), { parent: "xaxis", font: G.TEXT_SM, est: "xw" });
    }
    const drag = sk.targets.find((t) => t.gesture === "drag");
    if (drag && panes.length) {
      const top = panes[0].box[1], last = panes[panes.length - 1];
      o.add("brush", "brush", bx(G.AXIS_LEFT, top, plotW, last.box[1] + last.box[3] - top));
    }
    const lg = sk.parts.find((q) => q.id === "legend");
    if (lg) {
      o.add("legend", "legend", lg.box, { est: lg.est });
      const per = 22 + 4 + 12 * G.TEXT_SM * G.CHAR + 4 * G.TEXT_SM * G.CHAR + G.SP[3];
      const across = Math.max(1, Math.floor(lg.box[2] / per));
      for (let k = 0; k < s; k++) o.add(`legend${k}`, "legend-entry", inkOf([lg.box[0] + (k % across) * per, lg.box[1] + Math.floor(k / across) * G.LINE_SM, per - G.SP[3], G.LINE_SM], 14, G.TEXT_SM),
        { parent: "legend", font: G.TEXT_SM, est: "xw" });
    }
    const said = sk.parts.find((q) => q.id === "said");
    if (said) for (let j = 0; j < Math.round(said.box[3] / G.LINE_SM); j++) o.add(`said${j}`, "said", inkOf([said.box[0], said.box[1] + j * G.LINE_SM, said.box[2], G.LINE_SM], 40, G.TEXT_SM), { font: G.TEXT_SM, est: "w" });
  },
  // ---- C4: a bar a row: its name, the bar, its numbers
  bars(o, sk, _form, cfg, stats, ch, w) {
    const label = Math.min(G.BAR_LABEL_MAX, Math.max(1, Number(stats.label_chars) || 8) * G.TEXT_SM * G.CHAR) + G.SP[2];
    const beside = Math.max(0, Math.trunc(cfg.beside || 0)) + 1, barW = Math.max(40, w - label - beside * G.BAR_NUM_W);
    for (const p of sk.parts.filter((q) => q.role === "row")) {
      const i = Number(p.id.slice(3));
      o.add(p.id, "row", p.box);
      o.add(`${p.id}/label`, "bar-label", inkOf([0, p.box[1], label, p.box[3]], Number(stats.label_chars) || 8, G.TEXT_SM), { parent: p.id, font: G.TEXT_SM, est: "w" });
      o.add(`${p.id}/bar`, "bar", bx(label, p.box[1] + 2, barW * (ch.bars?.[i] ?? 0.6), p.box[3] - 4), { parent: p.id, est: "xwh" });
      for (let j = 0; j < beside; j++) o.add(`${p.id}/v${j}`, "bar-value", inkOf([label + barW + j * G.BAR_NUM_W, p.box[1], G.BAR_NUM_W, p.box[3]], 3, G.TEXT_SM, "right", true), { parent: p.id, font: G.TEXT_SM, est: "xw" });
    }
  },
  // ---- C5: a lane, its name, its spans; the axis and its four times
  spans(o, sk, _form, _cfg, _stats, ch) {
    for (const p of sk.parts.filter((q) => /^lane\d+$/.test(q.id))) {
      const i = Number(p.id.slice(4)), name = sk.parts.find((q) => q.id === `${p.id}:name`);
      o.add(p.id, "lane", p.box);
      if (name) o.add(`${p.id}/name`, "lane-label", inkOf(name.box, 10, G.TEXT_SM), { parent: p.id, font: G.TEXT_SM, est: "w" });
      const n = ch.spans?.[i] ?? 3;
      for (let k = 0; k < n; k++) {
        const sb = bx(p.box[0] + (k / n) * p.box[2], p.box[1] + G.SP[0], p.box[2] / n, p.box[3] - 2 * G.SP[0]);
        o.add(`${p.id}/span${k}`, "span", sb, { parent: p.id, est: "xw" });
        // (its words: inside it, or beside it when it is too short for them)
        o.add(`${p.id}/words${k}`, "span-label", inkOf([sb[0] + 4, sb[1], sb[2], sb[3]], 7, G.CANVAS_SM), { parent: p.id, font: G.CANVAS_SM, est: "xyw" });
      }
    }
    const ax = sk.parts.find((q) => q.id === "axis");
    if (ax) {
      o.add("axis", "axis", ax.box, { est: ax.est });
      for (let j = 0; j < 4; j++) o.add(`axis/tick${j}`, "tick", inkOf([ax.box[0] + (j / 4) * ax.box[2], ax.box[1], ax.box[2] / 4, ax.box[3]], 8, G.TEXT_SM, "left", true),
        { parent: "axis", font: G.TEXT_SM, est: (ax.est || "").includes("h") ? "xywh" : "xw" });
    }
  },
  // ---- C9-C11: nodes on a layered grid in the drawing's box, each its name; an edge between neighbours
  diagram(o, sk, _form, _cfg, stats, ch) {
    const d = sk.parts.find((q) => q.id === "drawing");
    const ids = ch.nodeIds?.length ? ch.nodeIds : Array.from({ length: Number(stats.nodes) || 0 }, (_, i) => String(i));
    if (!d || !ids.length) return;
    const layers = Math.max(1, Number(stats.layers) || Math.ceil(Math.sqrt(ids.length))), per = Math.ceil(ids.length / layers);
    const cw = d.box[2] / layers, rh = d.box[3] / Math.max(1, per), nw = Math.min(cw * 0.6, 120), nh = Math.min(rh * 0.5, 40);
    const at = ids.map((_, i) => [d.box[0] + Math.floor(i / per) * cw + (cw - nw) / 2, d.box[1] + (i % per) * rh + (rh - nh) / 2] as const);
    ids.forEach((id, i) => {
      const n = `node:${id}`;
      o.add(n, "node", bx(at[i][0], at[i][1], nw, nh), { est: "xywh" });
      // (its name, and its value or kind under it: the drawings say two lines a part)
      o.add(`${n}/t0`, "node-label", inkOf(bx(at[i][0], at[i][1] + nh / 2 - G.CANVAS_SM, nw, G.CANVAS_SM * 1.4), Math.min(14, id.length), G.CANVAS_SM), { parent: n, font: G.CANVAS_SM, est: "xywh" });
      o.add(`${n}/t1`, "node-label", inkOf(bx(at[i][0], at[i][1] + nh / 2 + G.CANVAS_SM * 0.4, nw, G.CANVAS_SM * 1.4), 6, G.CANVAS_SM, "left", true), { parent: n, font: G.CANVAS_SM, est: "xywh" });
    });
    const e = Math.min(ch.edges ?? ids.length - 1, 4 * ids.length);
    for (let j = 0; j < e; j++) {
      const a = at[j % ids.length], b = at[(j + per) % ids.length] || at[(j + 1) % ids.length];
      o.add(`edge:${j}`, "edge", bx(Math.min(a[0], b[0]) + nw / 2, Math.min(a[1], b[1]) + nh / 2, Math.abs(a[0] - b[0]) || 2, Math.abs(a[1] - b[1]) || 2), { est: "xywh" });
    }
  },
  // ---- C7: a header, a row an event (its words across)
  log(o, sk) {
    for (const p of sk.parts) {
      if (p.id === "header") o.add("header", "header", p.box);
      else if (p.role === "row") { o.add(p.id, "row", p.box); o.add(`${p.id}/c0`, "cell", inkOf([0, p.box[1], p.box[2], p.box[3]], 40, p.font || G.TEXT), { parent: p.id, font: p.font, est: "w" }); }
    }
  },
  // ---- C8: its head's name, its fields and lines
  document(o, sk) {
    let n = 0;
    for (const p of sk.parts as Part[]) {
      if (p.id === "title" || p.id === "note") continue;
      const role: ElRole = p.id === "name" ? "heading" : /^field/.test(p.id) ? "field" : p.id === "code" ? "code" : "paragraph";
      const lh = p.font && p.font >= G.TEXT ? G.LINE : G.LINE_SM, lines = Math.max(1, Math.round(p.box[3] / lh));
      for (let j = 0; j < lines; j++) o.add(`${role}${n++}`, role, inkOf([p.box[0], p.box[1] + j * lh, p.box[2], lh], Math.round(p.box[2] / ((p.font || G.TEXT) * CHAR_W)), p.font || G.TEXT), { font: p.font, est: "xywh" });
    }
  },
  // ---- C12: an entry a decision, its head, its words, its buttons
  decisions(o, sk) {
    for (const p of sk.parts.filter((q) => q.role === "row")) {
      o.add(p.id.replace("entry", "entry"), "entry", p.box, { est: p.est });
      o.add(`${p.id}/head`, "heading", inkOf([p.box[0], p.box[1] + G.SP[1], p.box[2], G.LINE_SM], 12, G.TEXT_SM), { parent: p.id, font: G.TEXT_SM, est: "w" });
    }
    sk.targets.filter((t) => t.what === "answer").forEach((t, i) => {
      for (let k = 0; k < t.count; k++) o.add(`entry${i}/button${k}`, "button", bx(t.box[0] + k * (t.box[2] + 8), t.box[1], t.box[2], t.box[3]), { parent: `entry${i}`, est: "xw" });
    });
  },
};

/** A panel's predicted elements as the page geometry places it (page px, panel box), memoised by the caller. */
export function predictPanel(id: string, kind: string, form: string, cfg: PanelCfg, stats: Stats, chars: ElementChars, box: Box): PanelElements {
  return { panel: id, kind, form, box, source: "predicted", elements: predictElements(kind, form, cfg, stats, chars, box[2], cfg.fit ? null : box[3]) };
}
