/* A candlestick chart (ported from the 2026-11-22 page: plots-candle.js): each bucket's open, high, low and close, as
   candles, OHLC bars or hollow candles, with an optional pane of counts under the prices on the same time axis. */

import * as F from "./frame";
import type { Build, Note } from "./frame";
import { axisLabels, formatValue, parseUnit } from "./numbers";

/** Hollow candles carry two facts: filled means it closed below its open, and its grey says against the previous close (the lighter good, full ink bad). */
function candlesOf(one: any, times: number[]) {
  const out: any[] = [];
  let before: number | null = null;
  times.forEach((t, i) => {
    const [open, high, low, close] = [one.open[i], one.high[i], one.low[i], one.close[i]];
    if (open == null || high == null || low == null || close == null) return;
    out.push({ t, i, open, high, low, close, count: one.count?.[i] ?? null, up: close >= open, risen: before == null ? close >= open : close >= before });
    before = close;
  });
  return out;
}

export const candlestick: Build = (result, opts, off) => {
  const o = opts.options, d = opts.config.display || {};
  const one: any = result.series.find((x) => !off.has(x.key) && x.open) || result.series.find((x) => x.open);
  const times: number[] = one.times || one.xs;
  const candles = candlesOf(one, times);
  const step = result.step || result.meta?.step || (times.length > 1 ? times[1] - times[0] : 60);
  const xr = { min: (result.since ?? times[0]) - step * 0.1, max: (result.until ?? times[times.length - 1]) + step, log: false };
  const yr = F.range(candles.flatMap((c) => [c.low, c.high]), { ...d.y }, { pad: 0.05 });
  const n = F.names(result, opts.config, opts.unit);
  const volume = o.volume === "on" && candles.some((c) => c.count != null);
  const topCount = Math.max(1, ...candles.map((c) => c.count ?? 0));
  const goodUp = o.up_is !== "bad";
  const inkOf = (rising: boolean) => F.ink(rising === goodUp ? "--muted" : "--ink");   // good the lighter grey, bad full ink: never a hue (invariant 13)
  const style = o.style || "candle";
  let hits: any[] = [], price: any = null, pane: any = null;
  const paint = (ctx: CanvasRenderingContext2D, w: number, ht: number) => {
    const paneH = volume ? Math.max(36, Math.round(ht * 0.24)) : 0;
    const plotH = ht - paneH - (volume ? 6 : 0);
    const probe = F.ticksOf(F.scale(yr.min, yr.max, plotH - 34, 6, yr.log), "number", plotH - 40, opts.unit, 34).words;
    const countWords = volume ? axisLabels([topCount], parseUnit("")) : [];
    const box = F.layout(ctx, w, plotH, { yWords: [...probe, ...countWords], yTitle: n.yTitle, xTitle: volume ? "" : n.xTitle, bottom: volume ? 4 : null });
    const X = F.scale(xr.min, xr.max, box.left, box.right);
    const Y = F.scale(yr.min, yr.max, box.bottom, box.top, yr.log);
    const xt = F.ticksOf(X, "time", box.width, null, 76), yt = F.ticksOf(Y, "number", box.height, opts.unit, 34);
    F.grid(ctx, box, X, Y, xt, yt);
    price = { box, X, Y };
    hits = [];
    const full = Math.abs(X.at(xr.min + step) - X.at(xr.min));
    const body = Math.max(1, Math.min(14, full * 0.68));
    F.clipTo(ctx, box, () => {
      for (const c of candles) {
        const cx = Math.round(X.at(c.t + step / 2)) + 0.5, yo = Y.at(c.open), yc = Y.at(c.close), yh = Y.at(c.high), yl = Y.at(c.low);
        const colour = inkOf(style === "hollow" ? c.risen : c.up);
        ctx.strokeStyle = colour; ctx.fillStyle = colour; ctx.lineWidth = 1;
        hits.push({ c, px: cx, py: yc, colour });
        if (style === "ohlc-bar") {
          const tick = Math.max(2, body / 2);
          F.line(ctx, cx, yh, cx, yl);
          F.line(ctx, cx - tick, Math.round(yo) + 0.5, cx, Math.round(yo) + 0.5);
          F.line(ctx, cx, Math.round(yc) + 0.5, cx + tick, Math.round(yc) + 0.5);
          continue;
        }
        const top = Math.min(yo, yc), bottom = Math.max(yo, yc), left = Math.round(cx - body / 2) + 0.5, wide = Math.max(1, Math.round(body) - 1);
        F.line(ctx, cx, yh, cx, top);
        F.line(ctx, cx, bottom, cx, yl);
        if (bottom - top < 1) { F.line(ctx, left, Math.round(top) + 0.5, left + wide, Math.round(top) + 0.5); continue; }
        if (style === "hollow" && c.up) { ctx.fillStyle = F.ink("--bg"); ctx.fillRect(left, top, wide, bottom - top); ctx.strokeRect(left, top, wide, bottom - top); }
        else { ctx.fillRect(left, top, wide, bottom - top); if (body > 3) ctx.strokeRect(left, top, wide, bottom - top); }
      }
    });
    F.yAxis(ctx, box, Y, yt, n.yTitle);
    if (volume) {
      F.xAxis(ctx, box, X, xt, "", { words: false });
      const low = F.boxOf(box.left, plotH + 6, box.right, ht - 33);
      const V = F.scale(0, topCount * 1.08, low.bottom, low.top);
      const vt = F.ticksOf(V, "number", low.height, parseUnit(""), 22);
      F.grid(ctx, low, X, V, xt, vt);
      F.clipTo(ctx, low, () => {
        for (const c of candles) {
          if (c.count == null) continue;
          const cx = Math.round(X.at(c.t + step / 2)), y = V.at(c.count);
          ctx.fillStyle = F.alpha(inkOf(style === "hollow" ? c.risen : c.up), 0.55);
          ctx.fillRect(Math.round(cx - body / 2), y, Math.max(1, Math.round(body)), low.bottom - y);
        }
      });
      F.xAxis(ctx, low, X, xt, n.xTitle);
      F.yAxis(ctx, low, V, vt, "Count");
      pane = { box: low, V };
    } else {
      F.xAxis(ctx, box, X, xt, n.xTitle);
      pane = null;
    }
  };
  const pick = (x: number) => {
    if (!hits.length || !price) return null;
    const hit = hits.reduce((a, b) => (Math.abs(b.px - x) < Math.abs(a.px - x) ? b : a));
    const v = (k: number) => formatValue(k, opts.unit), c = hit.c;
    const bottom = pane ? pane.box.bottom : price.box.bottom;
    return { lines: [[hit.px, price.box.top, hit.px, bottom]] as [number, number, number, number][], marks: [{ x: hit.px, y: hit.py, colour: hit.colour }],
      text: `${F.whenText(c.t)}  O ${v(c.open)} H ${v(c.high)} L ${v(c.low)} C ${v(c.close)}${c.count != null ? `  n ${c.count}` : ""}` };
  };
  const rise = { colour: inkOf(true), name: goodUp ? "Rise (good)" : "Rise (bad)" }, fall = { colour: inkOf(false), name: goodUp ? "Fall (bad)" : "Fall (good)" };
  const entries = result.series.length > 1 ? result.series.filter((x) => x.open).map((x) => ({ key: x.key, name: x.name, colour: x.colour, off: x !== one })) : [];
  const notes: Note[] = [{ mark: { dot: { fill: true } }, colour: rise.colour, text: rise.name }, { mark: { dot: { fill: true } }, colour: fall.colour, text: fall.name }];
  if (style === "hollow") notes.push({ mark: { dot: { fill: false } }, text: "hollow: closed above its open; grey: against the last close" });
  if (style === "ohlc-bar") notes.push({ text: "left tick open, right tick close" });
  if (result.series.length > 1) notes.push({ text: `showing ${one.name}` });
  return { paint, pick, entries, notes, model: { candles, drawn: one.name, volume, step } };
};
