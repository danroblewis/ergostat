/* Arranging a dashboard's panels where it is drawn, while it is edited: the order they are in and the widths and
   heights the grid has (styles/panels.css: twelve columns; a panel's `size` spans s 4, m 6, l 8, full 12; `tall`, the
   taller of its two heights). What these change is the draft, saved exactly as the panel editor's Size would be. */

import type { PanelDef } from "../components/panels/types";

export type Width = "s" | "m" | "l" | "full";

/** The widths the grid has, narrowest first, and the columns of twelve each spans. */
export const WIDTHS: Width[] = ["s", "m", "l", "full"];
export const SPAN: Record<Width, number> = { s: 4, m: 6, l: 8, full: 12 };
export const WIDTH_WORDS: Record<Width, string> = { s: "a third", m: "half", l: "two thirds", full: "full width" };

export const widthOf = (d: PanelDef): Width => (WIDTHS.includes(d.size as Width) ? (d.size as Width) : "m");

/** The list with panel `id` put just before panel `before` (null: at the end). */
export function placed(list: PanelDef[], id: string, before: string | null): PanelDef[] {
  const moving = list.find((x) => x.id === id);
  if (!moving || before === id) return list;
  const rest = list.filter((x) => x.id !== id);
  const at = before == null ? rest.length : rest.findIndex((x) => x.id === before);
  if (at < 0) return list;
  return [...rest.slice(0, at), moving, ...rest.slice(at)];
}

/** The list with panel `id` moved `by` places (earlier < 0, later > 0), kept within it. */
export function stepped(list: PanelDef[], id: string, by: number): PanelDef[] {
  const i = list.findIndex((x) => x.id === id);
  if (i < 0) return list;
  const j = Math.max(0, Math.min(list.length - 1, i + by));
  if (j === i) return list;
  const rest = list.filter((x) => x.id !== id);
  return [...rest.slice(0, j), list[i], ...rest.slice(j)];
}

/** A panel a width narrower (by < 0) or wider, kept within the grid's widths. */
export function widened(d: PanelDef, by: number): PanelDef {
  const i = WIDTHS.indexOf(widthOf(d));
  return { ...d, size: WIDTHS[Math.max(0, Math.min(WIDTHS.length - 1, i + by))] };
}

/** A panel at its taller height or its usual one (`tall` left out: what the editor writes for the usual). */
export function heightened(d: PanelDef, tall: boolean): PanelDef {
  const { tall: _, ...rest } = d;
  return tall ? { ...rest, tall: true } : rest;
}

/** The grid's width nearest `px` wide, in a grid `grid` wide with `gap` between its twelve columns. */
export function nearestWidth(px: number, grid: number, gap: number): Width {
  const col = (grid - 11 * gap) / 12;
  const spans = (px + gap) / (col + gap);
  return WIDTHS.reduce((a, b) => (Math.abs(SPAN[b] - spans) < Math.abs(SPAN[a] - spans) ? b : a));
}

/** Taller or not, from its height `h` now: whichever of the two heights `h` is nearer (`h0`, its height when the drag
 *  began, at `tall0`; the taller is half as tall again, as the grid's are). */
export function nearestTall(h: number, h0: number, tall0: boolean): boolean {
  const usual = tall0 ? h0 / 1.5 : h0, taller = tall0 ? h0 : h0 * 1.5;
  return Math.abs(h - taller) < Math.abs(h - usual);
}

/** Where a dragged panel goes: before the panel under (or nearest) the point, or after it when the point is past its
 *  middle. `rects`: the other panels' boxes, in order. Answers the panel it goes before (null: the end) and the line
 *  to draw: at the left edge of the panel it goes before, or the right edge of the one it goes after. */
export function dropAt(x: number, y: number, rects: { id: string; r: DOMRect }[]):
  { before: string | null; near: string; after: boolean; line: { x: number; top: number; height: number } } | null {
  if (!rects.length) return null;
  const dist = (r: DOMRect) => Math.hypot(x < r.left ? r.left - x : x > r.right ? x - r.right : 0,
    y < r.top ? r.top - y : y > r.bottom ? y - r.bottom : 0);
  let k = 0;
  rects.forEach((e, i) => { if (dist(e.r) < dist(rects[k].r)) k = i; });
  const { r } = rects[k];
  const after = x > r.left + r.width / 2;
  return {
    before: after ? (rects[k + 1]?.id ?? null) : rects[k].id,
    near: rects[k].id,
    after,
    line: { x: after ? r.right : r.left, top: r.top, height: r.height },
  };
}

/* Rows (components/panels/normalize.ts): a row's mark (`panel: "row"`) in the list, its panels after it, each saying
   the row it is in (`inRow`). A panel moved goes into a row or out of every row; a row moved takes its panels along,
   and goes only between rows and panels in no row, so a row's panels stay together after it. */

const isMark = (d: PanelDef | undefined) => d?.panel === "row";

/** The list with panel `id` taken out and put at `at` among the rest, in row `inRow` (none: in no row). */
export function moved(list: PanelDef[], id: string, at: number, inRow?: string): PanelDef[] {
  const d = list.find((x) => x.id === id);
  if (!d) return list;
  const rest = list.filter((x) => x.id !== id);
  const { inRow: _, ...p } = d;
  const put: PanelDef = inRow ? { ...p, inRow } : p;
  const i = Math.max(0, Math.min(rest.length, at));
  return [...rest.slice(0, i), put, ...rest.slice(i)];
}

/** A row's mark and its panels, in order. */
export const rowBlock = (list: PanelDef[], id: string): PanelDef[] =>
  list.filter((x) => x.id === id || x.inRow === id);

/** The list with row `id` (its mark and its panels) put just before `before` (a row's mark or a panel in no row;
 *  null: at the end). */
export function rowPlaced(list: PanelDef[], id: string, before: string | null): PanelDef[] {
  const block = rowBlock(list, id);
  if (!block.length || before === id) return list;
  const rest = list.filter((x) => !block.includes(x));
  const at = before == null ? rest.length : rest.findIndex((x) => x.id === before);
  if (at < 0) return list;
  return [...rest.slice(0, at), ...block, ...rest.slice(at)];
}

/** The list cut into its parts: each row with its panels, and each panel in no row on its own. */
export function parts(list: PanelDef[]): PanelDef[][] {
  const out: PanelDef[][] = [];
  for (const d of list) {
    const last = out[out.length - 1];
    if (d.inRow && last && (last[0].id === d.inRow)) last.push(d);
    else out.push([d]);
  }
  return out;
}

/** The list with row `id` moved past the part before it (by < 0) or after it. */
export function rowStepped(list: PanelDef[], id: string, by: number): PanelDef[] {
  const ps = parts(list);
  const i = ps.findIndex((p) => p[0].id === id);
  const j = i + (by < 0 ? -1 : 1);
  if (i < 0 || j < 0 || j >= ps.length) return list;
  [ps[i], ps[j]] = [ps[j], ps[i]];
  return ps.flat();
}

/** Panel `id` stepped `by` places, in the row of what is then just before it (a row's mark: that row); one already
 *  last steps out of its row. */
export function steppedInRows(list: PanelDef[], id: string, by: number): PanelDef[] {
  const i = list.findIndex((x) => x.id === id);
  if (i < 0) return list;
  const next = stepped(list, id, by);
  if (next === list) return by > 0 && list[i].inRow ? moved(list, id, i) : list;
  const j = next.findIndex((x) => x.id === id);
  const prev = next[j - 1];
  return moved(next, id, j, isMark(prev) ? prev!.id : prev?.inRow);
}

/** The list with row `id`'s mark taken out, its panels left where they are, in no row. */
export function rowRemoved(list: PanelDef[], id: string): PanelDef[] {
  return list.filter((x) => x.id !== id).map((x) => {
    if (x.inRow !== id) return x;
    const { inRow: _, ...p } = x;
    return p;
  });
}
