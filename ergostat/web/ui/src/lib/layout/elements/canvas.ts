/* A canvas's marks, reported by its own drawing code: a drawing context that records each mark's box as it is painted
   (a path filled or stroked, a rectangle, a word), in CSS px from the canvas's top left. FormView paints through it
   (components/charts/forms), so every family drawn on a canvas reports its marks without each family saying so. The
   registry is keyed by the canvas element; measure.ts reads it. Recording costs a bounding box a call. */

import type { Box } from "./types";

export interface CanvasMark {
  kind: "fill" | "stroke" | "text";
  box: Box;
  /** the colour it was painted in (a CSS colour string), its stroke width, a word's characters and size */
  colour?: string;
  width?: number;
  chars?: number;
  font?: number;
}

const MARKS = new WeakMap<Element, CanvasMark[]>();

/** The marks last painted on a canvas (empty: none recorded). */
export const canvasMarks = (c: Element): CanvasMark[] => MARKS.get(c) || [];

/** A context that paints on `ctx` and records each mark into the canvas's registry (cleared first). `scale` is the
 *  device pixel ratio the context's transform carries (the marks are kept in CSS px). */
export function recording(ctx: CanvasRenderingContext2D, canvas: Element, scale = 1): CanvasRenderingContext2D {
  const marks: CanvasMark[] = [];
  MARKS.set(canvas, marks);
  // (the path's extent so far, kept as a running min and max: a path of a hundred thousand points costs no array)
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const reset = () => { x0 = y0 = Infinity; x1 = y1 = -Infinity; };
  // (the transform read once until it changes: a heatmap's thousands of cells cost no DOMMatrix each)
  let tm: DOMMatrix | null = null;
  const at = (x: number, y: number) => {
    const m = tm || (tm = ctx.getTransform());
    const px = (m.a * x + m.c * y + m.e) / scale, py = (m.b * x + m.d * y + m.f) / scale;
    if (px < x0) x0 = px; if (px > x1) x1 = px; if (py < y0) y0 = py; if (py > y1) y1 = py;
  };
  const pathBox = (pad = 0): Box | null => (x1 < x0 ? null : [x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad]);
  /** a mark's box apart from the path being built (a rectangle or a word painted at once) */
  const apart = (f: () => void) => { const k = [x0, y0, x1, y1]; reset(); f(); [x0, y0, x1, y1] = k; };
  const colourOf = (s: unknown) => (typeof s === "string" ? s : undefined);
  const moved = (f: () => void) => { tm = null; f(); };
  const rec: Partial<CanvasRenderingContext2D> = {
    setTransform(...a: unknown[]) { moved(() => (ctx.setTransform as (...x: unknown[]) => void)(...a)); },
    resetTransform() { moved(() => ctx.resetTransform()); },
    transform(a: number, b: number, c: number, d: number, e: number, f: number) { moved(() => ctx.transform(a, b, c, d, e, f)); },
    translate(x: number, y: number) { moved(() => ctx.translate(x, y)); },
    scale(x: number, y: number) { moved(() => ctx.scale(x, y)); },
    rotate(a: number) { moved(() => ctx.rotate(a)); },
    save() { ctx.save(); },
    restore() { moved(() => ctx.restore()); },
    beginPath() { reset(); ctx.beginPath(); },
    moveTo(x: number, y: number) { at(x, y); ctx.moveTo(x, y); },
    lineTo(x: number, y: number) { at(x, y); ctx.lineTo(x, y); },
    rect(x: number, y: number, w: number, h: number) { at(x, y); at(x + w, y + h); ctx.rect(x, y, w, h); },
    arc(x: number, y: number, r: number, a0: number, a1: number, ccw?: boolean) { at(x - r, y - r); at(x + r, y + r); ctx.arc(x, y, r, a0, a1, ccw); },
    ellipse(x: number, y: number, rx: number, ry: number, rot: number, a0: number, a1: number, ccw?: boolean) {
      at(x - rx, y - ry); at(x + rx, y + ry); ctx.ellipse(x, y, rx, ry, rot, a0, a1, ccw);
    },
    quadraticCurveTo(cx: number, cy: number, x: number, y: number) { at(cx, cy); at(x, y); ctx.quadraticCurveTo(cx, cy, x, y); },
    bezierCurveTo(a: number, b: number, c: number, d: number, x: number, y: number) { at(a, b); at(c, d); at(x, y); ctx.bezierCurveTo(a, b, c, d, x, y); },
    fill(...args: unknown[]) {
      const b = pathBox(); if (b) marks.push({ kind: "fill", box: b, colour: colourOf(ctx.fillStyle) });
      (ctx.fill as (...a: unknown[]) => void)(...args);
    },
    stroke(...args: unknown[]) {
      const b = pathBox(ctx.lineWidth / 2); if (b) marks.push({ kind: "stroke", box: b, colour: colourOf(ctx.strokeStyle), width: ctx.lineWidth });
      (ctx.stroke as (...a: unknown[]) => void)(...args);
    },
    fillRect(x: number, y: number, w: number, h: number) {
      apart(() => { at(x, y); at(x + w, y + h); const b = pathBox(); if (b) marks.push({ kind: "fill", box: b, colour: colourOf(ctx.fillStyle) }); });
      ctx.fillRect(x, y, w, h);
    },
    strokeRect(x: number, y: number, w: number, h: number) {
      apart(() => { at(x, y); at(x + w, y + h); const b = pathBox(ctx.lineWidth / 2); if (b) marks.push({ kind: "stroke", box: b, colour: colourOf(ctx.strokeStyle), width: ctx.lineWidth }); });
      ctx.strokeRect(x, y, w, h);
    },
    fillText(text: string, x: number, y: number, maxWidth?: number) {
      const m = ctx.measureText(text);
      const w = maxWidth != null ? Math.min(maxWidth, m.width) : m.width;
      const left = x - (m.actualBoundingBoxLeft ?? (ctx.textAlign === "center" ? w / 2 : ctx.textAlign === "right" || ctx.textAlign === "end" ? w : 0));
      const top = y - (m.actualBoundingBoxAscent ?? 0), h = (m.actualBoundingBoxAscent ?? 0) + (m.actualBoundingBoxDescent ?? 0);
      const font = Number((/(\d+(?:\.\d+)?)px/.exec(ctx.font) || [])[1]) || undefined;
      apart(() => { at(left, top); at(left + w, top + h); const b = pathBox(); if (b) marks.push({ kind: "text", box: b, colour: colourOf(ctx.fillStyle), chars: text.length, font }); });
      if (maxWidth != null) ctx.fillText(text, x, y, maxWidth); else ctx.fillText(text, x, y);
    },
  };
  return new Proxy(ctx, {
    get(target, prop) {
      if (prop in rec) return (rec as Record<string | symbol, unknown>)[prop];
      const v = Reflect.get(target, prop, target);
      return typeof v === "function" ? v.bind(target) : v;
    },
    set(target, prop, value) { return Reflect.set(target, prop, value, target); },
  });
}
