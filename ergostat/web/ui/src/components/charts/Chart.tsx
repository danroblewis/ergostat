import { useEffect, useRef } from "react";
import uPlot from "uplot";
import "uplot/dist/uPlot.min.css";
import { hoverPlugin } from "./hover";
import { lineInk } from "./inks";
import { themedAxis, useScheme } from "./theme";

/* A time series chart (uPlot): ``times`` in epoch seconds, each series its values at those times (null: no reading).
   It fills its box's width and redraws on resize; the options are built by the caller for anything beyond a line. */

export interface Series {
  label: string;
  values: (number | null)[];
  /** its colours, or functions giving them at each draw (so a change of theme holds): ink and greys, never a hue */
  stroke?: string | (() => string);
  dash?: number[];
  fill?: string | (() => string);
  width?: number;
  /** its points marked (none: uPlot's own choice, by how dense they are) */
  points?: boolean;
}

interface ChartProps {
  times: number[];
  series: Series[];
  height?: number;
  title?: string;
  /** Extra uPlot options, merged over the defaults (axes, scales, hooks). */
  options?: Partial<uPlot.Options>;
  className?: string;
  /** what the hover readout says for a value (series i, at index idx): its own number, say, of a stacked series */
  hover?: (v: number | null, i: number, idx: number) => string;
}

export function Chart({ times, series, height = 180, title, options, className, hover }: ChartProps) {
  const box = useRef<HTMLDivElement>(null);
  const plot = useRef<uPlot | null>(null);
  const scheme = useScheme();

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const opts: uPlot.Options = {
      width: el.clientWidth || 400,
      height,
      title,
      legend: { show: series.length > 1 },
      series: [{}, ...series.map((s, i) => {                // ink, never a hue: the n-th line its tone and dash (inks.ts)
        const ink = lineInk(i);
        return { label: s.label, stroke: (s.stroke ?? ink.stroke) as any, dash: s.dash ?? (s.stroke ? undefined : ink.dash), fill: s.fill as any,
          width: s.width ?? (s.stroke ? 1.5 : ink.width), spanGaps: false, ...(s.points != null ? { points: { show: s.points } } : {}) };
      })],
      ...options,
      plugins: [hoverPlugin(hover), ...(options?.plugins || [])],   // the hover readout: names and values at the cursor
      axes: (options?.axes || [{}, { size: 50 }]).map((a) => themedAxis(a)),   // the caller's axes, in the theme
    };
    const data = [times, ...series.map((s) => s.values)] as uPlot.AlignedData;
    plot.current = new uPlot(opts, data, el);
    const ro = new ResizeObserver(() => plot.current?.setSize({ width: el.clientWidth, height }));
    ro.observe(el);
    return () => {
      ro.disconnect();
      plot.current?.destroy();
      plot.current = null;
    };
    // a new chart when its shape changes; new data alone is set in place (below)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [series.length, height, title, options, scheme]);

  useEffect(() => {
    plot.current?.setData([times, ...series.map((s) => s.values)] as uPlot.AlignedData);
  }, [times, series]);

  return <div ref={box} className={`chart ${className ?? ""}`.trim()} />;
}

