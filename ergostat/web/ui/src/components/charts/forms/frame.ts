/* What every drawn chart family shares (ported from the 2026-11-22 page: plots-frame.js): scales, ranges, ticks, axes
   with their names and units, a grid, and the plot's box. Every colour is read from the design tokens at each paint,
   so a change of theme is a repaint. Canvas only: the canvases themselves, the cursor and the legend are FormView's. */

import { axisLabels, chipOf, DURATION_STEPS, formatValue, parseUnit, type Unit } from "./numbers";
import * as M from "./plotMath";

export const ink = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const SUP: Record<string, string> = { "-": "⁻", 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹" };
export const power = (v: number) => `10${String(Math.round(Math.log10(v))).replace(/./g, (c) => SUP[c])}`;
const TIME_TICKS = [60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800, 2592000];
export const font = () => `${ink("--canvas-sm") || "11px"} ${ink("--font") || "sans-serif"}`;

const hex6 = (c: string) => (/^#[0-9a-f]{6}$/i.test(c) ? c : /^#[0-9a-f]{3}$/i.test(c) ? `#${c[1]}${c[1]}${c[2]}${c[2]}${c[3]}${c[3]}` : "#808080");
export function mix(a: string, b: string, share: number): string {
  const x = hex6(a), y = hex6(b);
  const part = (hex: string, i: number) => parseInt(hex.slice(i, i + 2), 16);
  return "#" + [1, 3, 5].map((i) => Math.round(part(x, i) * share + part(y, i) * (1 - share)).toString(16).padStart(2, "0")).join("");
}
export const alpha = (hex: string, a: number) => `${hex6(hex)}${Math.round(Math.max(0, Math.min(1, a)) * 255).toString(16).padStart(2, "0")}`;

export interface Scale { d0: number; d1: number; r0: number; r1: number; log: boolean; at: (v: number) => number; inv: (p: number) => number }
export function scale(d0: number, d1: number, r0: number, r1: number, log = false): Scale {
  const f = log ? Math.log10 : (v: number) => v, g = log ? (v: number) => 10 ** v : (v: number) => v;
  const a = f(d0), b = f(d1), span = b - a || 1;
  return { d0, d1, r0, r1, log, at: (v) => r0 + ((f(v) - a) / span) * (r1 - r0), inv: (p) => g(a + ((p - r0) / (r1 - r0)) * span) };
}
export interface Range { min: number; max: number; log: boolean }
export interface Asked { min?: number | null; max?: number | null; log?: boolean; label?: string; thresholds?: any[] }
/** A range from the data and what the panel asked for; a log axis keeps to positive values. */
export function range(values: (number | null | undefined)[], asked: Asked = {}, { pad = 0.05, zero = false } = {}): Range {
  const log = !!asked?.log;
  const xs = M.finite(values).filter((v) => !log || v > 0);
  let lo = xs.length ? Math.min(...xs) : log ? 1 : 0, hi = xs.length ? Math.max(...xs) : log ? 10 : 1;
  if (zero && !log) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  if (lo === hi) { const d = log ? lo * 0.5 : Math.abs(lo) * 0.1 || 1; lo -= d; hi += d; }
  if (log) { const k = (hi / lo) ** pad; lo = zero ? lo : lo / k; hi *= k; }
  else { const d = (hi - lo) * pad; lo = zero && lo === 0 ? 0 : lo - d; hi = zero && hi === 0 ? 0 : hi + d; }
  const min = asked?.min != null && (!log || asked.min > 0) ? asked.min : lo;
  const max = asked?.max != null && (!log || asked.max > 0) ? asked.max : hi;
  return { min, max: max > min ? max : min + (Math.abs(min) || 1), log };
}
const spaced = (ticks: number[], sc: Scale, gap: number) => {
  let last = -Infinity;
  const dir = sc.r1 >= sc.r0 ? 1 : -1;
  return ticks.filter((t) => { const p = sc.at(t) * dir; if (p - last < gap) return false; last = p; return true; });
};
export interface Ticks { major: number[]; minor: number[]; words: string[] }
/** Ticks and their words for an axis: time, decades, or plain numbers in the unit's own steps. */
export function ticksOf(sc: Scale, kind: string, px: number, unit: Unit | null, gap: number): Ticks {
  const count = Math.max(2, Math.floor(px / gap));
  if (kind === "time") {
    const ticks = M.linearTicks(sc.d0, sc.d1, count, TIME_TICKS);
    const span = sc.d1 - sc.d0;
    const text = (t: number) => {
      const d = new Date(t * 1000);
      return span > 172800 ? d.toLocaleDateString([], { month: "short", day: "numeric" })
        : d.toLocaleTimeString([], { hour12: false, hour: "2-digit", minute: "2-digit" });
    };
    return { major: ticks, minor: [], words: ticks.map(text) };
  }
  if (sc.log) {
    const { major, minor } = M.logTicks(sc.d0, sc.d1);
    if (major.length >= 2) {
      const kept = spaced(major, sc, Math.min(gap, 34));
      return { major: kept, minor: Math.log10(sc.d1 / sc.d0) <= 6 ? minor : [], words: kept.map(power) };
    }
    const fine = spaced([...major, ...minor].sort((a, b) => a - b), sc, gap);
    return { major: fine, minor: [], words: axisLabels(fine, unit || parseUnit(""), true) };
  }
  const major = M.linearTicks(sc.d0, sc.d1, count, unit?.kind === "dur" ? DURATION_STEPS.map((x) => x / unit.mult) : null);
  return { major, minor: [], words: axisLabels(major, unit || parseUnit("")) };
}
export const titled = (word: string, unit: Unit | null) => {
  const chip = unit ? chipOf(unit) : "";
  return word && chip ? `${word} (${chip})` : word || (chip ? `(${chip})` : "");
};

export interface Box { left: number; top: number; right: number; bottom: number; readonly width: number; readonly height: number }
export const boxOf = (left: number, top: number, right: number, bottom: number): Box => ({ left, top, right, bottom,
  get width() { return this.right - this.left; }, get height() { return this.bottom - this.top; } });
/** The plot's box: room for the y ticks and the two axis names, the rest for the data. */
export function layout(ctx: CanvasRenderingContext2D, w: number, h: number, { yWords = [] as string[], xTitle = "", yTitle = "", right = 10, top = 6,
  bottom = null as number | null, left = null as number | null } = {}): Box {
  ctx.font = font();
  const widest = Math.max(0, ...yWords.map((t) => ctx.measureText(t).width));
  const l = left ?? Math.ceil(widest) + 8 + (yTitle ? 16 : 0);
  const b = bottom ?? 18 + (xTitle ? 15 : 0);
  return boxOf(l, top, Math.max(l + 20, w - right), Math.max(top + 20, h - b));
}
export const line = (ctx: CanvasRenderingContext2D, x0: number, y0: number, x1: number, y1: number) => {
  ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
};
const crisp = (v: number) => Math.round(v) + 0.5;

export function grid(ctx: CanvasRenderingContext2D, box: Box, X: Scale | null, Y: Scale | null, xt: Ticks | null, yt: Ticks | null) {
  ctx.save();
  ctx.lineWidth = 1;
  ctx.strokeStyle = ink("--fill");
  if (X) for (const t of xt?.minor || []) line(ctx, crisp(X.at(t)), box.top, crisp(X.at(t)), box.bottom);
  if (Y) for (const t of yt?.minor || []) line(ctx, box.left, crisp(Y.at(t)), box.right, crisp(Y.at(t)));
  ctx.strokeStyle = ink("--line");
  if (X) for (const t of xt?.major || []) line(ctx, crisp(X.at(t)), box.top, crisp(X.at(t)), box.bottom);
  if (Y) for (const t of yt?.major || []) line(ctx, box.left, crisp(Y.at(t)), box.right, crisp(Y.at(t)));
  ctx.restore();
}
export function xAxis(ctx: CanvasRenderingContext2D, box: Box, X: Scale, xt: Ticks, title: string, { words = true } = {}) {
  ctx.save();
  ctx.font = font(); ctx.fillStyle = ink("--muted"); ctx.strokeStyle = ink("--line-strong");
  line(ctx, box.left, crisp(box.bottom), box.right, crisp(box.bottom));
  if (words) {
    ctx.textBaseline = "top";
    let edge = -Infinity;
    xt.major.forEach((t, i) => {
      const p = X.at(t), w = ctx.measureText(xt.words[i]).width;
      const at = Math.max(box.left - 4 + w / 2, Math.min(box.right + 6 - w / 2, p));
      if (at - w / 2 < edge + 6) return;
      ctx.textAlign = "center";
      ctx.fillText(xt.words[i], at, box.bottom + 4);
      edge = at + w / 2;
    });
    if (title) { ctx.textAlign = "center"; ctx.fillText(title, (box.left + box.right) / 2, box.bottom + 18, box.width); }
  }
  ctx.restore();
}
export function yAxis(ctx: CanvasRenderingContext2D, box: Box, Y: Scale, yt: Ticks, title: string) {
  ctx.save();
  ctx.font = font(); ctx.fillStyle = ink("--muted"); ctx.strokeStyle = ink("--line-strong");
  line(ctx, crisp(box.left), box.top, crisp(box.left), box.bottom);
  ctx.textAlign = "right"; ctx.textBaseline = "middle";
  yt.major.forEach((t, i) => ctx.fillText(yt.words[i], box.left - 4, Math.max(box.top + 5, Math.min(box.bottom - 5, Y.at(t)))));
  if (title) {
    ctx.translate(7, (box.top + box.bottom) / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(title, 0, 0, box.height);
  }
  ctx.restore();
}
export const clipTo = (ctx: CanvasRenderingContext2D, box: Box, fn: () => void) => {
  ctx.save(); ctx.beginPath(); ctx.rect(box.left, box.top, box.width, box.height); ctx.clip(); fn(); ctx.restore();
};

export interface Plotted { box: Box; X: Scale; Y: Scale; xt: Ticks; yt: Ticks; finish: () => void }
/** Axes for two numeric or time scales, with grid; what each family draws goes inside the box this returns. */
export function cartesian(ctx: CanvasRenderingContext2D, w: number, ht: number, { xr, yr, xKind = "number", xUnit, yUnit, xTitle = "", yTitle = "",
  right = 10, top = 6, equal = false, yTicks = null }: { xr: Range; yr: Range; xKind?: string; xUnit?: Unit | null; yUnit?: Unit | null;
  xTitle?: string; yTitle?: string; right?: number; top?: number; equal?: boolean; yTicks?: Ticks | null }): Plotted {
  const yScale = scale(yr.min, yr.max, ht - 34, top, yr.log);
  let yt = yTicks || ticksOf(yScale, "number", ht - 40, yUnit || null, 34);
  const box = layout(ctx, w, ht, { yWords: yt.words, xTitle, yTitle, right, top });
  let X = scale(xr.min, xr.max, box.left, box.right, xr.log);
  let Y = scale(yr.min, yr.max, box.bottom, box.top, yr.log);
  if (equal) {
    const per = Math.max((xr.max - xr.min) / box.width, (yr.max - yr.min) / box.height);
    const cx = (xr.min + xr.max) / 2, cy = (yr.min + yr.max) / 2;
    X = scale(cx - (per * box.width) / 2, cx + (per * box.width) / 2, box.left, box.right);
    Y = scale(cy - (per * box.height) / 2, cy + (per * box.height) / 2, box.bottom, box.top);
  }
  yt = yTicks || ticksOf(Y, "number", box.height, yUnit || null, 34);
  let xt = ticksOf(X, xKind, box.width, xUnit || null, 56);
  if (equal) {                                         // one unit, one tick spacing, on both axes
    const step = M.niceStep(((X.d1 - X.d0) / box.width) * 56, 1);
    const every = (sc: Scale) => { const out: number[] = []; for (let k = Math.ceil(sc.d0 / step); k * step <= sc.d1; k++) out.push(+(k * step).toPrecision(12)); return out; };
    const said = (major: number[], unit: Unit | null | undefined): Ticks => ({ major, minor: [], words: axisLabels(major, unit || parseUnit("")) });
    xt = said(every(X), xUnit);
    yt = said(every(Y), yUnit);
  }
  grid(ctx, box, X, Y, xt, yt);
  return { box, X, Y, xt, yt, finish() { xAxis(ctx, box, X, xt, xTitle); yAxis(ctx, box, Y, yt, yTitle); } };
}

export interface Config { display?: Record<string, any>; queries?: Record<string, any>[] }
/** The axis names: what the panel asked for, else what the answer calls its X and what the query measures. */
export function names(result: any, config: Config, unit: Unit) {
  const d = config.display || {}, x = result.x || {};
  const q = (config.queries || []).find((c) => !c.hidden) || {};
  const xUnit = parseUnit(x.unit || "");
  const yWord = d.y?.label || q.label || q.field || q.series || q.measure || q.type || "";
  return { xUnit, xKind: x.type === "time" || !x.type ? "time" : "number",
    xTitle: titled(d.x?.label || x.label || (x.type === "time" || !x.type ? "Time" : ""), xUnit), yTitle: titled(yWord, unit), yWord };
}
export function nearest<T extends { px: number; py: number }>(points: T[], x: number, y: number, limit = 40): T | null {
  let best: T | null = null, gap = limit * limit;
  for (const p of points) { const d = (p.px - x) ** 2 + (p.py - y) ** 2; if (d < gap) { gap = d; best = p; } }
  return best;
}
export const whenText = (t: number | null | undefined) => (t == null ? "" : new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }));
export { formatValue, parseUnit };

/* ---- what each family's build gives FormView */

/** A mark in the legend's notes, drawn in a 16×10 box: a line, a dot, a path or a rectangle. */
export type Mark = { line: { dash?: string; width?: number; opacity?: number } } | { dot: { fill?: boolean; r?: number } }
  | { path: string; fill?: boolean; stroke?: string; width?: number } | { rect: true } | { swatch: string };
export interface Note { text: string; mark?: Mark; colour?: string }
/** A legend's entry: its ink (a line in its dash, or with `area` a band or bar in its grey: never a hue). */
export interface Entry { key: string; name: string; colour: string; off?: boolean; value?: string; dash?: number[]; area?: string }
export interface Hit { lines?: [number, number, number, number][]; marks?: { x: number; y: number; colour?: string }[]; text?: string }
export interface Built {
  paint: (ctx: CanvasRenderingContext2D, w: number, h: number) => void;
  pick?: (x: number, y: number) => Hit | null;
  entries?: Entry[];
  notes?: Note[];
  /** what was drawn, in numbers: read by tests/test_plot_forms.py from the figure's data-model */
  model?: any;
}
/** The series as a family reads them: each with its key, colour, its X values (xs) and its times. */
export interface Series { key: string; name: string; colour: string; dash?: number[]; width?: number; area?: string; xs: any[]; values: (number | null)[]; times?: number[] | null;
  ids?: string[] | null; sizes?: number[]; colors?: string[]; open?: (number | null)[]; high?: (number | null)[]; low?: (number | null)[];
  close?: (number | null)[]; count?: (number | null)[]; box?: any }
export interface Merged { shape: string; x: any; series: Series[]; unit?: string; step?: number; meta?: any; [k: string]: any }
export interface Opts { options: Record<string, any>; unit: Unit; config: Config }
export type Build = (result: Merged, opts: Opts, off: Set<string>) => Built;
