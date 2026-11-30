import { useEffect, useRef } from "react";
import uPlot from "uplot";
import "uplot/dist/uPlot.min.css";
import { dur, fmt } from "../../lib/format";
import { useTime } from "../../state/time";
import { useScope } from "../../state/variables";
import { hoverPlugin } from "./hover";
import { themedAxes, useScheme } from "./theme";

/* A panel's plot over time (uPlot), filling its box in both directions (the shared Chart takes a fixed height):
   lines, areas, areas stacked, steps and bars, its Y axis in the panel's unit. */

export interface PlotSeries { label: string; values: (number | null)[] }
export interface PlotProps {
  times: number[];
  series: PlotSeries[];
  kind: "line" | "bar";
  fill?: boolean;
  stacked?: boolean;
  step?: boolean;
  unit?: string;
  yMin?: number;
  legend?: boolean;
  /** a drag across time sets the page's window (B4) */
  brush?: boolean;
  /** this plot's own name on the dashboard's shared axis (B5): a time hovered here is shown on the others, theirs here */
  share?: string;
}

const FALLBACK = ["#3b6fd4", "#d4823b", "#3ba86b", "#a03bd4", "#d43b5c", "#2a9db0", "#8a8a2a", "#b04a8a"];
export function colour(i: number): string {
  const css = getComputedStyle(document.documentElement);
  return css.getPropertyValue(`--c${(i % 8) + 1}`).trim() || FALLBACK[i % FALLBACK.length];
}
const alpha = (c: string, a: number) => (/^#[0-9a-f]{6}$/i.test(c) ? c + Math.round(a * 255).toString(16).padStart(2, "0") : c);

export const valueText = (v: number | null | undefined, unit = ""): string =>
  v == null ? "–" : unit === "s" ? dur(v) : `${fmt(v)}${unit ? (unit.startsWith("/") ? "" : " ") + unit : ""}`;

/** Each series added to those before it, so the areas stack. */
function stack(series: PlotSeries[]): PlotSeries[] {
  let acc: (number | null)[] = [];
  return series.map((s) => {
    acc = s.values.map((v, i) => (v == null && acc[i] == null ? null : (v ?? 0) + (acc[i] ?? 0)));
    return { label: s.label, values: acc };
  });
}

export function Plot({ times, series, kind, fill, stacked, step, unit = "", yMin, legend, brush, share }: PlotProps) {
  const box = useRef<HTMLDivElement>(null);
  const plot = useRef<uPlot | null>(null);
  const shown = stacked ? stack(series) : series;
  const scheme = useScheme();
  const { setRange } = useTime();
  const { hover: store } = useScope();          // (read when it changes, never a render of its own)
  const ranged = useRef(setRange);
  ranged.current = setRange;
  const applying = useRef(false);                 // (a hover shown from elsewhere is not hovered here again)
  const shape = JSON.stringify([series.map((s) => s.label), kind, fill, stacked, step, unit, yMin, legend, scheme, brush, share]);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const bars = kind === "bar" ? uPlot.paths.bars!({ size: [0.8, 40], align: stacked ? 0 : 0 }) : undefined;
    const stepped = step ? uPlot.paths.stepped!({ align: 1 }) : undefined;
    const opts: uPlot.Options = {
      width: Math.max(80, el.clientWidth),
      height: Math.max(60, el.clientHeight),
      legend: { show: !!legend },
      cursor: { drag: { x: !!brush, y: false, setScale: false } },
      // the hover readout; a stacked area's own value (not the running total it is drawn at)
      plugins: [hoverPlugin((_v, i, idx) => valueText((stacked ? [...series].reverse() : series)[i - 1]?.values[idx] ?? null, unit))],
      hooks: {
        // B4: the times a drag went across, the page's window; the selection let go at once
        setSelect: brush ? [(u: uPlot) => {
          if (u.select.width < 3) return;
          const from = u.posToVal(u.select.left, "x"), until = u.posToVal(u.select.left + u.select.width, "x");
          u.setSelect({ left: 0, top: 0, width: 0, height: 0 }, false);
          if (until > from) ranged.current(from, until);
        }] : [],
        // B5: the time hovered here, for the panels that share the axis
        setCursor: share ? [(u: uPlot) => {
          if (applying.current) return;
          const left = u.cursor.left ?? -1;
          store.set(left >= 0 ? u.posToVal(left, "x") : null, share);
        }] : [],
      },
      scales: { y: yMin != null ? { range: (_u, lo, hi) => [Math.min(yMin, lo ?? 0), hi == null || hi <= yMin ? yMin + 1 : hi * 1.05] } : {} },
      series: [
        {},
        ...series.map((s, i) => {
          const c = colour(i);
          return {
            label: s.label, stroke: c, width: kind === "bar" ? 0 : 1.5, spanGaps: false,
            fill: kind === "bar" ? alpha(c, 0.8) : fill || stacked ? alpha(c, 0.25) : undefined,
            paths: bars || stepped, points: { show: kind !== "bar" && s.values.filter((v) => v != null).length < 40, size: 4 },
            value: (_u: uPlot, v: number | null) => valueText(v, unit),
          };
        }),
      ],
      axes: themedAxes({}, { size: 76, values: (_u, vals) => vals.map((v) => valueText(v, unit)) }),
    };
    // later series drawn first, so a stacked area's lower bands lie over the upper ones
    const order = stacked ? [...shown].reverse() : shown;
    if (stacked) opts.series = [opts.series[0], ...opts.series.slice(1).reverse()];
    plot.current = new uPlot(opts, [times, ...order.map((s) => s.values)] as uPlot.AlignedData, el);
    const ro = new ResizeObserver(() => plot.current?.setSize({ width: Math.max(80, el.clientWidth), height: Math.max(60, el.clientHeight) }));
    ro.observe(el);
    return () => { ro.disconnect(); plot.current?.destroy(); plot.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shape]);

  useEffect(() => {
    const order = stacked ? [...shown].reverse() : shown;
    plot.current?.setData([times, ...order.map((s) => s.values)] as uPlot.AlignedData);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [times, series]);

  useEffect(() => {                                // B5: a time hovered on another panel, shown here as the cursor
    if (!share) return;
    return store.subscribe(() => {
      const u = plot.current;
      if (!u || store.from === share) return;
      applying.current = true;
      try {
        if (store.t == null) u.setCursor({ left: -10, top: -10 });
        else u.setCursor({ left: u.valToPos(store.t, "x"), top: u.bbox.height / (2 * (window.devicePixelRatio || 1)) });
      } finally {
        applying.current = false;
      }
    });
  }, [share, store]);

  return <div ref={box} className="panel-plot" data-brush={brush ? "" : undefined} data-share={share ? "" : undefined}
    style={{ position: "relative", overflow: "hidden" }} />;
}
