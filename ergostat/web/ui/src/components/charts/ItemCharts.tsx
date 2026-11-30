import { useMemo, useState } from "react";
import { dur, fmt, stamp, timeField } from "../../lib/format";
import { Chart } from "./Chart";
import { areaVar, lineInk } from "./inks";

/* One item's own history as charts (the item-field-chart and item-events-histogram panels): each numeric field's
   values at each change, and its events per time bucket by kind. Each is worked out from the item's answers (GET
   /api/items/ID: its fields' history; ?buckets=30: its events counted) and draws nothing when there is nothing to show
   (`numericSeries`, `eventBuckets` say whether there is). Its states over time are a Spans panel of the model query's
   `item I | items | spans` (the item-state-timeline kind, deleted). */

const NUMERIC = new Set(["number", "integer", "duration"]);
const TIMES = new Set(["time", "timestamp", "date", "datetime"]);   // (a time is not a number to chart)

/** An event's name on an item's page: the projection's kind of event that took it, else its type (less the
 *  projection's name, when the type begins with it: `ergostat.modelling-request.proposed` is `proposed`). */
export function eventName(e: any, projection?: string | null): string {
  if (e?.kind) return String(e.kind);
  const t = String(e?.type || "event");
  return projection && t.startsWith(projection + ".") ? t.slice(projection.length + 1) : t;
}

/** The fields worth asking the history of: declared numeric (number, integer, duration) or a number now, changed at
 *  least twice (`field`: that one alone, whatever it is). */
export function numericCandidates(d: any, field?: string): string[] {
  const changes: Record<string, number> = d?.changes || {};
  const declared: Record<string, any> = d?.projection_of?.fields || {};
  const fields: Record<string, unknown> = d?.fields || {};
  return Object.keys(changes).filter((f) => f && (field ? f === field : true) && changes[f] >= 2
    && (field || ((NUMERIC.has(declared[f]?.type) || typeof fields[f] === "number")
      && !TIMES.has(declared[f]?.type) && !timeField(f, fields[f]))));
}

const asNumber = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** Each candidate's values at each change, oldest first: those with at least two numbers. */
export function numericSeries(d: any, fields: string[]): { field: string; times: number[]; values: (number | null)[] }[] {
  return fields.map((f) => {
    const cs = (d?.history?.[f] || []).filter((c: any) => c.op !== "refused" && c.path === `/${f.replace(/~/g, "~0").replace(/\//g, "~1")}`);
    return { field: f, times: cs.map((c: any) => c.time), values: cs.map((c: any) => asNumber(c.after)) };
  }).filter((s) => s.values.filter((v) => v != null).length >= 2);
}

/** A line chart of each numeric field's values, a point at each change, one under another, each as wide as the panel,
 *  titled by its field (and its unit, when the projection declares one). */
export function FieldCharts({ series, units = {} }: { series: { field: string; times: number[]; values: (number | null)[] }[]; units?: Record<string, string> }) {
  if (!series.length) return null;
  return (
    <div className="item-field-charts">
      {series.map((s) => (
        <figure key={s.field} className="item-field-chart" data-field={s.field}>
          <figcaption><strong>{s.field}</strong>{units[s.field] ? <span className="muted"> ({units[s.field]})</span> : null}{" "}
            <span className="muted small">now {fmt(s.values[s.values.length - 1])}, after {s.values.length} changes</span></figcaption>
          <FieldChart s={s} />
        </figure>
      ))}
    </div>
  );
}

function FieldChart({ s }: { s: { field: string; times: number[]; values: (number | null)[] } }) {
  const series = useMemo(() => [{ label: s.field, values: s.values }], [s.field, s.values]);
  const options = useMemo(() => ({ series: [{}, { label: s.field, stroke: lineInk(0).stroke, width: 1.5, points: { show: true, size: 5 } }] } as any), [s.field]);
  return <Chart times={s.times} series={series} height={120} options={options} />;
}

export interface Buckets { start: number; size: number; kinds: string[]; counts: number[][] }

// the bucket sizes a histogram uses, in seconds, and how each is said
const SIZES: [number, string][] = [[1, "second"], [5, "5 seconds"], [15, "15 seconds"], [30, "30 seconds"], [60, "minute"],
  [300, "5 minutes"], [600, "10 minutes"], [900, "15 minutes"], [1800, "30 minutes"], [3600, "hour"], [7200, "2 hours"],
  [10800, "3 hours"], [21600, "6 hours"], [43200, "12 hours"], [86400, "day"], [172800, "2 days"], [604800, "week"],
  [2592000, "30 days"]];

/** A bucket's size in words: "10 minutes", "hour". */
export const bucketWords = (size: number) => SIZES.find(([s]) => s === size)?.[1] ?? dur(size);

/** Events per round time bucket by kind, as the server counts them (GET /api/items/ID?buckets=30):
 *  each kind of event (the projection's kind that took it, else its type) named as an item's
 *  page names it. Null: no events. */
export function eventBuckets(d: any, projection?: string | null): Buckets | null {
  if (!d?.kinds?.length || !d.counts?.length || !d.counts[0]?.length) return null;
  return { start: d.start, size: d.size, kinds: d.kinds.map((k: string) => eventName({ kind: null, type: k }, projection ?? d.projection)),
    counts: d.counts };
}

/** Its events per time bucket as stacked bars, a grey each kind, with each kind's count. A bucket hovered says its
 *  time span and its count of each kind. */
export function EventsHistogram({ b, whose = "Its" }: { b: Buckets | null; whose?: string }) {
  const [on, setOn] = useState<number | null>(null);
  if (!b) return null;
  const m = b.counts[0].length;
  const stack = Array.from({ length: m }, (_, i) => b.counts.reduce((a, c) => a + c[i], 0));
  const top = Math.max(1, ...stack);
  const W = 600, H = 120, w = W / m;
  return (
    <div className="item-histogram" onMouseLeave={() => setOn(null)}>
      <div className="item-histogram-plot">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={`${whose} events per ${bucketWords(b.size)}, by kind`}>
          {Array.from({ length: m }, (_, i) => {
            let y = H;
            return b.kinds.map((k, j) => {
              const n = b.counts[j][i];
              if (!n) return null;
              const h = (H * n) / top;
              y -= h;
              return <rect key={`${i}|${k}`} data-kind={k} x={i * w + 0.5} y={y} width={Math.max(1, w - 1)} height={h} fill={areaVar(j, b.kinds.length)}
                stroke="var(--bg)" strokeWidth={1} vectorEffect="non-scaling-stroke" />;
            });
          })}
          {Array.from({ length: m }, (_, i) => (
            <rect key={`hover|${i}`} className={`item-histogram-hit${on === i ? " on" : ""}`} data-bucket={i} x={i * w} y={0}
              width={w} height={H} onMouseEnter={() => setOn(i)} />
          ))}
        </svg>
        {on != null && (
          <div className="chart-tip item-histogram-tip" data-testid="histogram-tip"
            style={{ left: `${(100 * (on + 0.5)) / m}%`, transform: on > m / 2 ? "translateX(calc(-100% - 8px))" : "translateX(8px)" }}>
            <div className="chart-tip-time">{stamp(b.start + on * b.size)} to {stamp(b.start + (on + 1) * b.size)}</div>
            {b.kinds.map((k, j) => b.counts[j][on] ? (
              <div key={k} data-kind={k}><span className="item-swatch" style={{ background: areaVar(j, b.kinds.length) }} />{k} <b>{b.counts[j][on]}</b></div>
            ) : null)}
            {!stack[on] && <div className="muted">no events</div>}
          </div>
        )}
      </div>
      <div className="item-timeline-axis muted small"><span>{stamp(b.start)}</span><span>at most {top} in a {bucketWords(b.size)}</span>
        <span>{stamp(b.start + m * b.size)}</span></div>
      <ul className="item-histogram-kinds" aria-label={`${whose} events by kind`}>
        {b.kinds.map((k, j) => (
          <li key={k} data-kind={k}><span className="item-swatch" style={{ background: areaVar(j, b.kinds.length) }} />{k}{" "}
            <span className="muted">{b.counts[j].reduce((a, x) => a + x, 0)}</span></li>
        ))}
      </ul>
    </div>
  );
}
