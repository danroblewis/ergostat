import { clock, fmt } from "../../lib/format";
import { sparkDomain } from "../../lib/sparkScale";

/** A goal's allowed region (state.py `allowed`, correction.band): `lo`/`hi` (null: unbounded that way), `floor` 0 for
 *  a count, which never goes below it. */
export type Allowed = { lo: number | null; hi: number | null; floor?: number | null } | null | undefined;

/** A small line of a series against its goal: the allowed region shaded (the setpoint a band, not a line), the axis
 *  never below a count's floor (details.js sparkSvg). With only `setpoint`, its line as before. With no goal, its scale
 *  includes zero (a count, level or rate starts there: a small change never drawn large), unless `zero` is false; a
 *  scale that leaves zero out (a goal's band sets it) says so: a break at its foot, and the words on hover. */
export function Spark({ points, w, h: hgt, setpoint = null, allowed, zero = true }: {
  points: [number, number][]; w: number; h: number; setpoint?: number | null; allowed?: Allowed; zero?: boolean;
}) {
  const vs = points.map((p) => p[1]);
  const { lo, hi, cut } = sparkDomain(vs, allowed, setpoint, zero);
  const small = hgt < 50, pad = small ? 3 : 6, left = small ? 2 : 34;
  const axis = small ? 0 : 16;           // a time axis under a chart large enough to read as one (its start, middle, end)
  const ph = hgt - axis;
  const y = (v: number) => ph - pad - ((v - lo) / ((hi - lo) || 1)) * (ph - 2 * pad);
  // a level holds between readings: drawn as steps, each reading kept until the next, placed at its time
  const t0 = points[0]?.[0] ?? 0, t1 = points[points.length - 1]?.[0] ?? 1;
  const x = (t: number, i: number) => left + (t1 > t0 ? (t - t0) / (t1 - t0) : i / Math.max(1, vs.length - 1)) * (w - left - 4);
  const d = points.map((p, i) => (i ? `H${x(p[0], i)}V${y(p[1])}` : `M${x(p[0], i)},${y(p[1])}`)).join("");
  const top = allowed ? y(Math.min(hi, allowed.hi ?? hi)) : 0, bottom = allowed ? y(Math.max(lo, allowed.lo ?? lo)) : 0;
  return (
    <svg width={w} height={hgt} className="spark" data-scale={cut ? "cut" : "zero"}>
      {cut && <title>{`its scale from ${fmt(lo)} to ${fmt(hi)}, not from zero`}</title>}
      {allowed && <rect className="chart-allowed" x={left} width={w - 2 - left} y={Math.min(top, bottom) - (top === bottom ? 1.5 : 0)}
        height={Math.max(3, Math.abs(bottom - top))} data-allowed><title>where it should be</title></rect>}
      {!allowed && setpoint != null && <line x1={left} x2={w - 2} y1={y(setpoint)} y2={y(setpoint)} className="chart-set" />}
      {/* its setpoint's edges, each a muted dash (a band of no height, setpoint 0, still reads as its line) */}
      {!small && allowed && [allowed.lo, allowed.hi].filter((e): e is number => e != null && e >= lo && e <= hi).map((e) => (
        <line key={e} x1={left} x2={w - 2} y1={y(e)} y2={y(e)} className="chart-set" data-setpoint={e} />))}
      <path d={d} className="chart-line" />
      {/* zero left out of the scale: the textbook's break, two short strokes across its foot */}
      {cut && <path className="chart-break" data-break={lo}
        d={`M${left - 2},${ph - 1} l4,-3 M${left - 2},${ph - 4} l4,-3`} />}
      {!small && <><text x={0} y={12} className="chart-tick">{fmt(hi)}</text><text x={0} y={ph - 2} className="chart-tick">{fmt(lo)}</text></>}
      {!small && points.length > 1 && <g data-time-axis>
        <line x1={left} x2={w - 4} y1={ph} y2={ph} className="chart-axis" />
        {[0, 0.5, 1].map((f) => {
          const t = t0 + (t1 - t0) * f;
          return <text key={f} x={left + f * (w - left - 4)} y={hgt - 2} className="chart-tick"
            textAnchor={f === 0 ? "start" : f === 1 ? "end" : "middle"}>{clock(t)}</text>;
        })}
      </g>}
    </svg>
  );
}
