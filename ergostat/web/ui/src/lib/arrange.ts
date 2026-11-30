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
  { before: string | null; line: { x: number; top: number; height: number } } | null {
  if (!rects.length) return null;
  const dist = (r: DOMRect) => Math.hypot(x < r.left ? r.left - x : x > r.right ? x - r.right : 0,
    y < r.top ? r.top - y : y > r.bottom ? y - r.bottom : 0);
  let k = 0;
  rects.forEach((e, i) => { if (dist(e.r) < dist(rects[k].r)) k = i; });
  const { r } = rects[k];
  const after = x > r.left + r.width / 2;
  return {
    before: after ? (rects[k + 1]?.id ?? null) : rects[k].id,
    line: { x: after ? r.right : r.left, top: r.top, height: r.height },
  };
}
