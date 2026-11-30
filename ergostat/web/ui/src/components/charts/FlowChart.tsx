import { useMemo } from "react";
import { Chart, type Series } from "./Chart";
import { areaEdge, areaTone, bandMiddle, endLabels, endRoom } from "./inks";
import { InkKey } from "./Plot";

/** States stacked over the window (a cumulative flow diagram): each state's count at each time, the first on top. Its
 *  bands are greys stepping darker toward the bottom with a hairline between (never a hue: invariant 13), each named
 *  in place at its end, or under it when `legend`. */
export function FlowChart({ times, states, counts, height = 120, xAxis = true, legend = false }: {
  times: number[]; states: string[]; counts: Record<string, number[]>; height?: number; xAxis?: boolean;
  /** its states named under it, each by its grey (a small chart with no axis: what it plots said) */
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
      const n = shown.length;
      out.unshift({ label: s, values: [...acc], stroke: areaEdge, fill: () => areaTone(i, n), width: 1, points: false });
    }
    return out;
  }, [times, states, counts]);
  const names = series.map((s) => s.label).join("\u0000");
  const options = useMemo(() => {
    const labels = names ? names.split("\u0000") : [];
    const inPlace = !legend && labels.length > 0;       // no legend under it: each band named at its end
    return {
      // a stack's y starts at zero: its bands' heights are their counts (not from ~210, where the bottom band is a sliver)
      scales: { y: { range: (_u: unknown, _lo: number | null, hi: number | null): [number, number] => [0, hi == null || hi <= 0 ? 1 : hi * 1.05] } },
      ...(xAxis ? {} : { axes: [{ show: false }, { size: 36 }] }),
      ...(inPlace ? { plugins: [endLabels(labels, bandMiddle)], padding: [null, endRoom(labels), null, null] as any } : {}),
    };
  }, [xAxis, legend, names]);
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
        {series.map((s, i) => <span key={s.label} className="flow-key" data-state={s.label}>
          <InkKey n={i} count={series.length} band />{s.label}</span>)}
      </figcaption>
    </figure>
  );
}
