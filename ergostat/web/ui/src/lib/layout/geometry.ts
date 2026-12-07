/* The page geometry the reader models read (ARCHITECTURE §4.1, the shared substrate's first structure): every panel
   on a laid-out page and every part of it (its title, its figure's main mark, its values, its axes, its rows, its
   legend), as boxes in page pixels at the band's width (the width the solver judges a band at: BAND_MIN), and in
   degrees of visual angle. Built from the layout description and the components' skeletons (lib/vocabulary, held to
   the drawn page within 2 px for the kinds it describes); a kind it does not describe gets an ESTIMATED frame (a
   title line and one body box), said so on each part (`est`).

   Pure, deterministic, no DOM: the same description gives the same geometry. Memoised per panel, form, width and
   height class, so a page-level term may call `geometryOf` on every candidate it re-ranks (ARCHITECTURE §4.6: page
   level ≤ 200 µs). Nothing here is a reader model: it is where things are, not where the eye goes. */

import { skeleton as vSkeleton, type Kind, type PanelCfg, type Skeleton } from "../vocabulary";
import { BAND_MIN, GAPS, type LayoutDescription, type PanelFacts, type Placed } from "./description";

/** A box: x, y, width, height (page px, from the page's top-left, at the band's width). */
export type Box = [x: number, y: number, w: number, h: number];

/** The CSS reference pixel at the reference viewing distance: 1° ≈ 47 px (ARCHITECTURE §2.2 `degPerPx`). */
export const DEG_PER_PX = 0.0213;
/** Fovea ≈ 2°, parafovea ≈ 5° (§4.1), in px. */
export const FOVEA_PX = 2 / DEG_PER_PX, PARAFOVEA_PX = 5 / DEG_PER_PX;

/** The part roles of ARCHITECTURE §2.2 (the vocabulary's skeleton uses a subset). */
export type PartRole = "title" | "value" | "number" | "text" | "label" | "tick" | "legend" | "marks" | "axis" | "row" | "node" | "control" | "empty";

export interface GeoPart {
  /** `panel/part` (unique on the page) */
  id: string;
  panel: string;
  /** the part's id inside its panel (the skeleton's: title, note, value0, plot, axis-x, row3 ...) */
  part: string;
  role: PartRole | string;
  box: Box;
  /** its centre, page px */
  c: [number, number];
  font?: number;
  /** ink, ink-2, muted (the skeleton's foreground); hue none, amber, red or accent */
  fg?: string;
  hue?: string;
  /** an estimate (the vocabulary's `est`, or a frame for a kind it does not describe) */
  est?: string;
}

export interface GeoPanel {
  id: string;
  kind: string;
  form: string;
  box: Box;
  c: [number, number];
  /** its row on the page, and its place in the reading order (row-major, derived from the tree) */
  row: number;
  rank: number;
  /** above the fold (its top on the first screen) */
  firstScreen: boolean;
  /** described by the vocabulary (true) or an estimated frame (false) */
  vocab: boolean;
  parts: GeoPart[];
  /** the parts a glance at it lands on, in the generic internal scan order (title → value/main mark → the rest):
   *  ARCHITECTURE §2.1; a component's `internalScan` override will replace it */
  title?: GeoPart;
  main?: GeoPart;
  values: GeoPart[];
  axes: GeoPart[];
  legend?: GeoPart;
  /** the skeleton's hidden counts (rows, cols, series ... a smaller form leaves out) */
  hidden: Record<string, number>;
  /** gesture targets in page px */
  targets: { gesture: string; what: string; box: Box; count: number; pitch: number }[];
}

export interface PageGeometry {
  band: LayoutDescription["band"];
  /** the grid's width at this band (BAND_MIN) and its column unit (one twelfth plus a gutter) */
  width: number;
  colUnit: number;
  height: number;
  fold: number;
  degPerPx: number;
  panels: GeoPanel[];
  byId: Map<string, GeoPanel>;
  /** every part on the page, panels in reading order, parts in skeleton order */
  parts: GeoPart[];
}

const centre = (b: Box): [number, number] => [b[0] + b[2] / 2, b[1] + b[3] / 2];
const VOCAB_KIND: Record<string, Kind> = { table: "table", stat: "stat", "time-chart": "time-chart", spans: "spans", document: "document",
  diagram: "diagram", graph: "diagram", log: "log", bars: "bars", decisions: "decisions" };

const SKELETONS = new WeakMap<PanelFacts, Map<string, Skeleton | null>>();

/** A placed panel's skeleton (relative to the panel), memoised; null for a kind the vocabulary does not describe or
 *  a form it was not sized by. */
export function skeletonOf(f: PanelFacts, p: Placed, writes: { click: boolean; drag: boolean }): Skeleton | null {
  const kind = VOCAB_KIND[f.kind];
  if (!kind || p.form.vocab === false) return null;
  const hc = p.form.heightClass ?? "fit";
  const key = `${p.fit}|${p.px}|${hc}|${writes.click ? 1 : 0}${writes.drag ? 1 : 0}`;
  let m = SKELETONS.get(f);
  if (!m) { m = new Map(); SKELETONS.set(f, m); }
  if (m.has(key)) return m.get(key)!;
  const cfg: PanelCfg = { ...(f.cfg || {}), writes: { click: writes.click ? "picked" : null, drag: writes.drag },
    ...(hc === "fit" ? { fit: true, tall: false } : { fit: false, tall: hc === "tall" }) };
  let sk: Skeleton | null = null;
  try { sk = vSkeleton(kind, p.fit, cfg, f.stats || {}, p.px); } catch { sk = null; }
  m.set(key, sk);
  return sk;
}

const MAIN_ROLES = ["value", "number", "marks", "node", "row"];
/** Each panel's geometry at a place, memoised (a candidate re-ranked often puts the same panel in the same place):
 *  shared between calls, so a term must never change what it is given. */
const PANELS = new WeakMap<PanelFacts, Map<string, GeoPanel>>();

/** The page's geometry: each placed panel's box and its parts' boxes in page px at the band's width. */
export function geometryOf(d: LayoutDescription, byId: Map<string, PanelFacts>): PageGeometry {
  const W = BAND_MIN[d.band] ?? d.width, g = GAPS[d.band] ?? d.gap;
  const colUnit = (W + g.column) / 12;
  const writers = new Map<string, { click: boolean; drag: boolean }>();
  for (const l of d.links) { const w = writers.get(l.writer) || { click: false, drag: false }; if (l.dim === "time") w.drag = true; else w.click = true; writers.set(l.writer, w); }
  const panels: GeoPanel[] = [];
  const order = d.order.filter((id) => d.placed[id] && !byId.get(id)?.silent);
  for (const [rank, id] of order.entries()) {
    const p = d.placed[id], f = byId.get(id);
    // (a silent panel is drawn as nothing: no box, nothing to look at)
    if (!f || f.silent) continue;
    const x = Math.floor(p.col * colUnit), box: Box = [x, p.y, p.px, p.height];
    const wr = writers.get(id) || { click: false, drag: false };
    const pk = `${p.fit}|${p.px}|${p.form.heightClass ?? "fit"}|${p.form.vocab === false ? 0 : 1}|${wr.click ? 1 : 0}${wr.drag ? 1 : 0}|${x}|${p.y}|${p.height}|${p.row}|${rank}|${p.y < d.fold ? 1 : 0}`;
    let pm = PANELS.get(f);
    if (!pm) { pm = new Map(); PANELS.set(f, pm); }
    const hit = pm.get(pk);
    if (hit) { panels.push(hit); continue; }
    const sk = skeletonOf(f, p, wr);
    const parts: GeoPart[] = [];
    const add = (part: string, role: string, b: Box, extra: Partial<GeoPart> = {}) => {
      const pb: Box = [x + b[0], p.y + b[1], b[2], b[3]];
      parts.push({ id: `${id}/${part}`, panel: id, part, role, box: pb, c: centre(pb), ...extra });
    };
    if (sk) {
      for (const q of sk.parts) add(q.id, q.role, q.box as Box, { ...(q.font !== undefined ? { font: q.font, fg: q.fg } : {}), ...(q.hue ? { hue: q.hue } : {}), ...(q.est ? { est: q.est } : {}) });
    } else {
      // (a kind the vocabulary does not describe: its frame, estimated: its body alone, no title row over it)
      add("body", "marks", [0, 0, p.px, Math.max(0, p.height)], { est: "frame" });
    }
    const targets = (sk?.targets || []).map((t) => ({ gesture: t.gesture, what: t.what, box: [x + t.box[0], p.y + t.box[1], t.box[2], t.box[3]] as Box, count: t.count, pitch: t.pitch }));
    const gp: GeoPanel = {
      id, kind: f.kind, form: p.fit, box, c: centre(box), row: p.row, rank, firstScreen: p.y < d.fold, vocab: !!sk, parts,
      // (where the eye lands on it: its title once; since 2026-12-06 none is drawn, so its first part, its top left)
      title: parts.find((q) => q.role === "title") ?? [...parts].sort((a, b) => a.box[1] - b.box[1] || a.box[0] - b.box[0])[0],
      main: MAIN_ROLES.map((r) => parts.find((q) => q.role === r)).find((q) => q),
      values: parts.filter((q) => q.role === "value" || q.role === "number"),
      axes: parts.filter((q) => q.role === "axis" || q.role === "tick"),
      legend: parts.find((q) => q.role === "legend"),
      hidden: sk?.hidden ?? {}, targets,
    };
    pm.set(pk, gp);
    panels.push(gp);
  }
  return { band: d.band, width: W, colUnit, height: d.height, fold: d.fold, degPerPx: DEG_PER_PX, panels,
    byId: new Map(panels.map((q) => [q.id, q])), parts: panels.flatMap((q) => q.parts) };
}

/** Distance between two points in degrees of visual angle. */
export const degBetween = (a: [number, number], b: [number, number], degPerPx = DEG_PER_PX) => Math.hypot(a[0] - b[0], a[1] - b[1]) * degPerPx;
/** A box's area in px². */
export const area = (b: Box) => Math.max(0, b[2]) * Math.max(0, b[3]);
