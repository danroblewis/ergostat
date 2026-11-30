/* The families that show a distribution (ported from the 2026-11-22 page: plots-dist.js): a histogram, whose bars
   touch because its X is continuous, and a box plot, with a named whisker rule and an optional violin of the same values. */

import * as F from "./frame";
import type { Build, Merged, Note } from "./frame";
import { formatValue, parseUnit } from "./numbers";
import * as M from "./plotMath";

function binned(result: Merged, o: Record<string, any>, off: Set<string>) {
  const shown = result.series.filter((x) => !off.has(x.key));
  if (result.xType === "bins") {
    const out = shown.map((x) => ({ one: x, counts: x.values.map((v) => v ?? 0), edges: result.x?.edges || M.edgesFromX(x.xs, x.values.length) || [0, 1] }));
    return { edges: out[0]?.edges || [0, 1], rows: out, given: true };
  }
  const all = shown.flatMap((x) => M.finite(x.values));
  const bins = o.bins === "auto" || o.bins == null ? M.autoBins(all) : Math.max(1, Math.round(+o.bins));
  const edges = M.edgesOver(all.length ? Math.min(...all) : 0, all.length ? Math.max(...all) : 1, bins);
  return { edges, rows: shown.map((x) => ({ one: x, counts: M.countInto(x.values, edges), edges })), given: false };
}

export const histogram: Build = (result, opts, off) => {
  const o = opts.options, d = opts.config.display || {};
  const { edges, rows } = binned(result, o, off);
  const stacked = o.stack === "stacked" && rows.length > 1;
  const normalize = o.normalize || "count";
  const how = { normalize, cumulative: o.cumulative === "on" };
  const shaped = stacked ? M.shapeStacked(rows.map((r) => r.counts), edges, how) : rows.map((r) => M.shapeCounts(r.counts, edges, how));
  const lows = shaped.map((r) => r.map(() => 0));
  const tops = shaped.map((r) => r.slice());
  if (stacked) for (let k = 1; k < shaped.length; k++) shaped[k].forEach((v, i) => { lows[k][i] = tops[k - 1][i]; tops[k][i] = lows[k][i] + v; });
  const word = o.cumulative === "on"
    ? (normalize === "percent" ? (stacked ? "Share of the running total (%)" : "Cumulative share (%)") : normalize === "density" ? "Cumulative proportion" : "Cumulative count")
    : (normalize === "percent" ? (stacked ? "Share of each bin (%)" : "Share (%)") : normalize === "density" ? "Density" : "Count");
  const xUnit = result.xType === "bins" ? parseUnit(result.x?.unit || "") : opts.unit;
  const q = (opts.config.queries || []).find((c) => !c.hidden) || {};
  const xWord = d.x?.label || result.x?.label || q.label || q.field || q.series || "Value";
  const xTitle = F.titled(xWord, xUnit), plain = parseUnit("");
  const xr = F.range(edges, { ...d.x, log: false }, { pad: 0 });
  const yr = stacked && normalize === "percent" ? { min: 0, max: 100, log: false } : F.range(tops.flat(), { ...d.y, log: false }, { zero: true, pad: 0.06 });
  let hits: any[] = [];
  const paint = (ctx: CanvasRenderingContext2D, w: number, ht: number) => {
    const plot = F.cartesian(ctx, w, ht, { xr, yr, xUnit, yUnit: plain, xTitle, yTitle: word });
    const { box, X, Y } = plot;
    hits = [];
    const overlay = rows.length > 1 && !stacked;
    F.clipTo(ctx, box, () => rows.forEach((r, k) => {
      const grey = r.one.area || r.one.colour;                // a series' bars its grey, never a hue (charts/inks.ts)
      ctx.fillStyle = overlay ? F.alpha(grey, 0.5) : grey;
      ctx.strokeStyle = F.ink("--bg"); ctx.lineWidth = 1;
      tops[k].forEach((top, i) => {
        const x0 = X.at(edges[i]), x1 = X.at(edges[i + 1]), y0 = Y.at(lows[k][i]), y1 = Y.at(top);
        if (top !== lows[k][i]) {
          ctx.fillRect(x0, y1, x1 - x0, y0 - y1);
          if (!overlay && x1 - x0 > 3) ctx.strokeRect(Math.round(x0) + 0.5, y1, Math.round(x1 - x0), y0 - y1);
        }
        hits.push({ x0, x1, y0, y1, px: (x0 + x1) / 2, py: y1, i, k, one: r.one, c: r.counts[i], shown: shaped[k][i] });
      });
      if (overlay) {
        ctx.strokeStyle = r.one.colour; ctx.lineWidth = 1.25; ctx.setLineDash(r.one.dash || []); ctx.beginPath();
        tops[k].forEach((top, i) => { const y = Y.at(top); if (i) ctx.lineTo(X.at(edges[i]), y); else ctx.moveTo(X.at(edges[0]), y); ctx.lineTo(X.at(edges[i + 1]), y); });
        ctx.stroke(); ctx.setLineDash([]);
      }
    }));
    plot.finish();
  };
  const pick = (x: number, y: number) => {
    const here = hits.filter((b) => x >= b.x0 && x < b.x1);
    if (!here.length) return null;
    const b = here.reduce((best, c) => (Math.abs(c.py - y) < Math.abs(best.py - y) ? c : best));
    const span = `${formatValue(edges[b.i], xUnit)} to ${formatValue(edges[b.i + 1], xUnit)}`;
    const tail = normalize === "count" && o.cumulative !== "on" ? "" : `, ${+b.shown.toPrecision(3)}`;
    return { marks: [{ x: b.px, y: b.py, colour: b.one.colour }], text: `${rows.length > 1 ? `${b.one.name}  ` : ""}${span}: ${b.c}${tail}` };
  };
  return { paint, pick, entries: result.series.map((x) => ({ key: x.key, name: x.name, colour: x.colour, off: off.has(x.key), area: x.area || x.colour })),
    model: { edges, counts: rows.map((r) => r.counts), shaped, tops } };
};

const WHISKER_WORD: Record<string, string> = { tukey: "whiskers: furthest value within 1.5 IQR", "min-max": "whiskers: minimum and maximum", "p5-p95": "whiskers: 5th and 95th percentiles" };

export const box: Build = (result, opts, off) => {
  const o = opts.options, d = opts.config.display || {};
  const whiskers = o.whiskers || "tukey";
  const rows = result.series.filter((x) => !off.has(x.key)).map((one) => {
    const stats = one.box ? M.boxFrom(one.box, whiskers, one.values) : M.boxStats(one.values, whiskers);
    return { one, stats, shape: o.violin === "on" ? M.density(one.values) : null };
  }).filter((r) => r.stats) as { one: any; stats: M.Box; shape: { at: number[]; values: number[] } | null }[];
  const horizontal = o.orientation === "horizontal";
  const all = rows.flatMap(({ stats: b }) => [b.lo, b.hi, b.q1, b.q3, ...(o.outliers === "off" ? [] : b.outliers)]);
  const vr = F.range(all, { ...(horizontal ? d.x : d.y) }, { pad: 0.06 });
  const n = F.names(result, opts.config, opts.unit);
  const vTitle = F.titled(n.yWord, opts.unit);
  const value = (v: number | undefined) => formatValue(v, opts.unit);
  let hits: any[] = [];
  const paint = (ctx: CanvasRenderingContext2D, w: number, ht: number) => {
    ctx.font = F.font();
    const catW = horizontal ? Math.min(w * 0.3, Math.ceil(Math.max(...rows.map((r) => ctx.measureText(r.one.name).width))) + 8) : 0;
    const probe = F.ticksOf(F.scale(vr.min, vr.max, ht - 34, 6, vr.log), "number", ht - 40, opts.unit, 34).words;
    const bx = horizontal ? F.layout(ctx, w, ht, { left: catW, xTitle: vTitle }) : F.layout(ctx, w, ht, { yWords: probe, yTitle: vTitle, bottom: 22 });
    const V = horizontal ? F.scale(vr.min, vr.max, bx.left, bx.right, vr.log) : F.scale(vr.min, vr.max, bx.bottom, bx.top, vr.log);
    const vt = F.ticksOf(V, "number", horizontal ? bx.width : bx.height, opts.unit, horizontal ? 56 : 34);
    F.grid(ctx, bx, horizontal ? V : null, horizontal ? null : V, horizontal ? vt : null, horizontal ? null : vt);
    const along = (horizontal ? bx.height : bx.width) / Math.max(1, rows.length);
    const P = (c: number, v: number) => (horizontal ? [V.at(v), c] : [c, V.at(v)]);
    const seg = (c0: number, v0: number, c1: number, v1: number) => { const [a, b] = P(c0, v0), [e, f] = P(c1, v1); F.line(ctx, a, b, e, f); };
    hits = [];
    F.clipTo(ctx, bx, () => rows.forEach((r, k) => {
      const b = r.stats, mid = (horizontal ? bx.top : bx.left) + (k + 0.5) * along, half = Math.min(along * 0.3, 34), cap = half * 0.55;
      if (r.shape) {
        const top = Math.max(...r.shape.values) || 1;
        ctx.beginPath();
        r.shape.at.forEach((v, i) => { const [x, y] = P(mid - (r.shape!.values[i] / top) * along * 0.44, v); if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y); });
        [...r.shape.at].reverse().forEach((v, j) => { const i = r.shape!.at.length - 1 - j; const [x, y] = P(mid + (r.shape!.values[i] / top) * along * 0.44, v); ctx.lineTo(x, y); });
        ctx.closePath();
        ctx.fillStyle = F.alpha(r.one.colour, 0.2); ctx.fill();
      }
      const thin = r.shape ? Math.min(half, 7) : half, thinCap = r.shape ? thin : cap;
      ctx.strokeStyle = r.one.colour; ctx.lineWidth = 1.25;
      seg(mid, b.q3, mid, b.hi); seg(mid, b.q1, mid, b.lo);
      seg(mid - thinCap, b.hi, mid + thinCap, b.hi); seg(mid - thinCap, b.lo, mid + thinCap, b.lo);
      const [x0, y0] = P(mid - thin, b.q3), [x1, y1] = P(mid + thin, b.q1);
      ctx.fillStyle = F.alpha(r.one.colour, r.shape ? 0.55 : 0.22);
      ctx.fillRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0));
      ctx.strokeRect(Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0));
      ctx.lineWidth = 2.5; seg(mid - thin, b.median, mid + thin, b.median); ctx.lineWidth = 1.25;
      if (o.outliers !== "off") for (const v of b.outliers) { const [x, y] = P(mid, v); ctx.beginPath(); ctx.arc(x, y, 2.75, 0, 7); ctx.stroke(); }
      const [px, py] = P(mid, b.median);
      hits.push({ px, py, r, low: (horizontal ? bx.top : bx.left) + k * along, high: (horizontal ? bx.top : bx.left) + (k + 1) * along });
    }));
    if (horizontal) F.xAxis(ctx, bx, V, vt, vTitle); else { F.yAxis(ctx, bx, V, vt, vTitle); F.line(ctx, bx.left, Math.round(bx.bottom) + 0.5, bx.right, Math.round(bx.bottom) + 0.5); }
    ctx.fillStyle = F.ink("--muted");
    const fit = (text: string, room: number) => { let c = text; while (c.length > 1 && ctx.measureText(`${c}…`).width > room) c = c.slice(0, -1); return ctx.measureText(text).width <= room ? text : `${c}…`; };
    if (horizontal) {
      ctx.textAlign = "right"; ctx.textBaseline = "middle";
      F.line(ctx, Math.round(bx.left) + 0.5, bx.top, Math.round(bx.left) + 0.5, bx.bottom);
      rows.forEach((r, k) => ctx.fillText(fit(r.one.name, catW - 6), bx.left - 4, bx.top + (k + 0.5) * along));
    } else {
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      rows.forEach((r, k) => ctx.fillText(fit(r.one.name, along - 4), bx.left + (k + 0.5) * along, bx.bottom + 4));
    }
  };
  const pick = (x: number, y: number) => {
    const at = horizontal ? y : x, hit = hits.find((c) => at >= c.low && at < c.high);
    if (!hit) return null;
    const b = hit.r.stats;
    return { marks: [{ x: hit.px, y: hit.py, colour: hit.r.one.colour }],
      text: `${hit.r.one.name}  median ${value(b.median)}, Q1 ${value(b.q1)}, Q3 ${value(b.q3)}${b.n ? `, n ${b.n}` : ""}` };
  };
  const anyGiven = rows.some((r) => r.one.box && r.one.box.p5 == null);
  const unsent = rows.reduce((a, r) => a + (o.outliers === "off" ? 0 : r.stats.outliers_more || 0), 0);
  const notes: Note[] = [{ mark: { line: { width: 3 } }, text: "median" }, { mark: { rect: true }, text: "box: Q1 to Q3" },
    { mark: { line: {} }, text: anyGiven ? "whiskers as given" : WHISKER_WORD[whiskers] }];
  if (o.outliers !== "off" && whiskers !== "min-max") notes.push({ mark: { dot: { fill: false, r: 2.75 } }, text: "beyond the whiskers" });
  if (unsent) notes.push({ text: `${unsent} nearer outliers not drawn` });
  if (o.outliers !== "off" && rows.some((r) => r.stats.sampled)) notes.push({ text: "outliers from a sample of the values" });
  if (o.violin === "on") notes.push({ text: "shape: kernel density, cut at the data's range" });
  return { paint, pick, notes, entries: result.series.map((x) => ({ key: x.key, name: x.name, colour: x.colour, off: off.has(x.key) })),
    model: { boxes: rows.map((r) => ({ name: r.one.name, ...r.stats })) } };
};
