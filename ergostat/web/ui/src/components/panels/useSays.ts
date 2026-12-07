import { useMemo } from "react";
import { expand, usePresets } from "../../lib/presets";
import type { Panel, Result } from "../../lib/query";
import { saidParts, saysOf, type Said } from "../../lib/says";
import { bucketed, seriesOf, type Drawn } from "../../lib/timechart";
import { useScope, varsFor } from "../../state/variables";
import { usePanelResults } from "../charts/QueryPanel";
import { inUnit, isHours, rowsOf } from "../general";
import type { PanelDef } from "./types";

/* A panel's `says:` (the Design Bible 4.3, an option of the panel frame): its words under its heading filled from an
   answer's rows (lib/says.ts), in place of its `note` when they can be said. The answer is the panel's own (its
   `from:` query's, else its rows' query's, else its first), or the `says:` query's own when it has one (a diagram's,
   whose answer is a drawing, not rows). Never code: a template of the answer's columns in the page's formats. */

const NONE: Panel[] = [];

/** The words the panel says of its answer (and the characters its answer filled), or undefined (its note is said
 *  instead). */
export function useSays(def: PanelDef, results?: Result[], rowsId?: string, opts: { every?: number | null; refreshKey?: unknown } = {}): Said | undefined {
  const s = useMemo(() => saysOf(def.says), [JSON.stringify(def.says)]); // eslint-disable-line react-hooks/exhaustive-deps
  const presets = usePresets();
  const { bound } = useScope();
  const panels = useMemo<Panel[]>(() => {
    if (!s?.query || !presets) return NONE;
    const exp = expand(s.query, presets);
    if (exp.error || !exp.queries.length) return NONE;
    return [{ id: `${def.id || "panel"}:says`, title: "", form: "component", queries: exp.queries.map((q) => {
      const vars = varsFor(q.text, q.source, bound);
      return { ...q, ...(vars ? { vars } : {}) };
    }) }];
  }, [s, presets, def.id, bound]);
  const { byPanel } = usePanelResults(panels, { every: opts.every, refreshKey: opts.refreshKey });
  if (!s) return undefined;
  const own = panels.length ? byPanel.get(panels[0].id) : undefined;
  const pool = own || results || [];
  const want = s.from ?? (own ? undefined : rowsId);
  const r = want != null ? pool.find((x) => String(x.id) === want) : pool[0];
  if (!r || r.error) return undefined;
  // (a Time chart's own series read as it draws them: per its `bucket`, so its words and its drawing say one number)
  const bucket = !own && def.panel === "time-chart" ? Number((def.draw as any)?.bucket) || 0 : 0;
  return saidParts(s, bucket > 0 && Array.isArray(r.series) ? bucketedRows(r, def, bucket) : rowsOfAnswer(r)) ?? undefined;
}

/** A series answer's rows (as rowsOfAnswer), its series first merged into buckets of `seconds` as the Time chart
 *  merges them (lib/timechart.ts `bucketed`: counts summed, a rate their mean, a level its last). */
function bucketedRows(r: Result, def: PanelDef, seconds: number): Record<string, any>[] {
  const drawn: Drawn[] = (Array.isArray(def.query) ? def.query : def.query ? [def.query] : []).map((e: any, i: number) =>
    ({ id: String(e?.id ?? i), kind: e?.kind, role: e?.role, unit: e?.unit, name: e?.name }));
  const series = bucketed(seriesOf([r], drawn, new Set()), seconds);
  return rowsOfAnswer({ ...r, series: series.map((x) => ({ name: x.name, values: x.values })) } as Result);
}

/** An answer's rows as a template reads them: a table's rows; a series answer a row a series (its `name`, its last
 *  `value`, its `min`, `max`, `mean` and `sum` over the window, and the answer's `step`, the seconds a point: an
 *  item's events in buckets say "{sum(sum)} events, a bar each {step|duration}"). */
export function rowsOfAnswer(r: Result): Record<string, any>[] {
  if (Array.isArray(r.series)) return (r.series as any[]).map((x) => {
    const vs: number[] = (x.values || []).filter((v: unknown) => v != null && Number.isFinite(Number(v))).map(Number);
    const sum = vs.reduce((a, b) => a + b, 0);
    return { name: x.name ?? x.label, value: vs.length ? vs[vs.length - 1] : null, min: vs.length ? Math.min(...vs) : null,
             max: vs.length ? Math.max(...vs) : null, mean: vs.length ? sum / vs.length : null, sum: vs.length ? sum : null,
             step: r.step ?? null };
  });
  // (a column kept in hours, a goal's value of a time, said as the duration it is: 38m beside its ≤ 45m)
  const timed = ((r as any).columns || []).filter((c: any) => c?.type === "number" && c.unit && isHours(c.unit)).map((c: any) => String(c.name));
  const rows = rowsOf(r).rows;
  return timed.length ? rows.map((x) => {
    const o = { ...x };
    for (const k of timed) if (typeof o[k] === "number") o[k] = inUnit(o[k], "h");
    return o;
  }) : rows;
}
