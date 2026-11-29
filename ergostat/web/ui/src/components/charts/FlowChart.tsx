import { useMemo } from "react";
import { Chart, type Series } from "./Chart";

const STATE_COLOURS = ["#3b6fd4", "#d4823b", "#3ba86b", "#a03bd4", "#d43b5c", "#2fa3a3", "#8a8a2f", "#7a5c3b"];
const GROUP_COLOURS: Record<string, string> = { waiting: "#d4823b", working: "#3b6fd4", stopped: "#d43b5c", done: "#3ba86b" };

/** States stacked over the window (a cumulative flow diagram): each state's count at each time, the first on top. */
export function FlowChart({ times, states, counts, height = 120, xAxis = true, legend = false }: {
  times: number[]; states: string[]; counts: Record<string, number[]>; height?: number; xAxis?: boolean;
  /** its states named under it, each in its colour (a small chart with no axis: what it plots said) */
  legend?: boolean;
}) {
  const series: Series[] = useMemo(() => {
    const shown = states.filter((s) => counts[s]?.some((x) => x));    // a state never held in the window: not drawn, not named
    // stacked: each series the sum of itself and those drawn under it (the last state at the bottom)
    const acc = times.map(() => 0);
    const out: Series[] = [];
    for (let i = shown.length - 1; i >= 0; i--) {
      const s = shown[i], c = counts[s];
      for (let j = 0; j < acc.length; j++) acc[j] += c[j] || 0;
      const colour = GROUP_COLOURS[s] || STATE_COLOURS[i % STATE_COLOURS.length];
      out.unshift({ label: s, values: [...acc], stroke: colour, fill: colour + "55", points: false });
    }
    return out;
  }, [times, states, counts]);
  const options = useMemo(() => (xAxis ? undefined : { axes: [{ show: false }, { size: 36 }] }), [xAxis]);
  // the readout says each state's own count, not the stack's height at it
  const hover = useMemo(() => (v: number | null, i: number, idx: number) => {
    if (v == null) return "–";
    const under = series[i]?.values[idx] ?? null;       // i counts uPlot's series (0 the times): series[i] the one under
    return String(+(v - (i < series.length ? (under ?? 0) : 0)).toPrecision(4));
  }, [series]);
  if (!series.length) return null;
  const chart = <Chart times={times} series={series} height={height} options={options} className="flow-chart" hover={hover} />;
  if (!legend) return chart;
  return (
    <figure className="flow-chart-fig">
      {chart}
      <figcaption className="flow-legend small muted">
        <span>in each state over the window:</span>
        {series.map((s) => <span key={s.label} className="flow-key" data-state={s.label}><i style={{ background: s.stroke }} />{s.label}</span>)}
      </figcaption>
    </figure>
  );
}
