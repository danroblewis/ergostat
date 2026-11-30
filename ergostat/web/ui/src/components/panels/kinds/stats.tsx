import type { ReactNode } from "react";
import { dur, fmt, stamp } from "../../../lib/format";
import { Bars } from "../../charts/Bars";
import { PanelFrame } from "../../charts/PanelView";
import { Loading } from "../../ui";
import { usePanelAnswer } from "../shared";
import type { PanelBodyProps, PanelDef, PanelKind } from "../types";
import { asQueryPanel } from "./core";

/* What a projection's objects hold, and how one item compares with its peers, as panels (each also declared in
   ergostat/spec/dashboards.py, its items block): each field's distribution across its objects; one item's time in each
   state against its projection's median and 90th percentile, and its fields among its peers'. Each asks its own
   bounded endpoint (ergostat/spec/itemstats.py), so any dashboard may hold them. Its events, items in each state over
   time, arrivals and stays are components and presets now (lib/designs/current.json; ergostat/web/presets.yaml). */

type FrameProps = PanelBodyProps & { tools?: ReactNode };

function Framed({ def, title, note, tools, children }: { def: PanelDef; title: string; note?: string; tools?: ReactNode; children: ReactNode }) {
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title || title, note: def.note || note }} tools={tools}
      className={`panel-kind-${def.panel}`}>
      {def.fit ? children : <div className="panel-table">{children}</div>}
    </PanelFrame>
  );
}

/** The answer drawn, its error said, or loading. */
function Answer<T>({ got, children }: { got: { data?: T; error: Error | null }; children: (d: T) => ReactNode }) {
  if (got.data != null) return <>{children(got.data)}</>;
  return got.error ? <p className="note lvl-error">{got.error.message}</p> : <Loading />;
}

const n = (x: number) => x.toLocaleString();
const pct = (x: number) => `${Math.round(100 * x)}%`;
const short = (v: unknown, most = 40) => {
  const s = typeof v === "string" ? v : JSON.stringify(v);
  return s.length > most ? s.slice(0, most - 1) + "…" : s;
};
const ord = (k: number) => (k === 1 ? "" : `${k}${k % 10 === 2 && k % 100 !== 12 ? "nd" : k % 10 === 3 && k % 100 !== 13 ? "rd" : "th"} `);

// ---- a projection's fields

/** A small histogram: a bar a bucket, each hovered says its range and count. */
function MiniHist({ rows, label, says }: { rows: [unknown, unknown, number][]; label: string; says: (r: [unknown, unknown, number]) => string }) {
  const top = Math.max(1, ...rows.map((r) => r[2]));
  const W = 200, H = 36, w = W / Math.max(1, rows.length);
  return (
    <svg className="field-hist" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={label}>
      {rows.map((r, i) => (
        <rect key={i} x={i * w + 0.5} y={H - (H * r[2]) / top} width={Math.max(1, w - 1)} height={(H * r[2]) / top || 0.5}>
          <title>{says(r)}</title>
        </rect>
      ))}
    </svg>
  );
}

function FieldRow({ f }: { f: any }) {
  const marks = [f.key && "key field", f.computed && "computed", !f.declared && f.field !== "state" && "not declared"].filter(Boolean);
  let body: ReactNode = null;
  const iso = typeof f.min === "string";
  if (f.histogram && iso) {
    body = (
      <>
        <p className="small">earliest {stamp(Date.parse(f.min) / 1000)}, latest {stamp(Date.parse(f.max) / 1000)}</p>
        <MiniHist rows={f.histogram} label={`${f.field}: over time`} says={(r) => `${stamp(Date.parse(String(r[0])) / 1000)} to ${stamp(Date.parse(String(r[1])) / 1000)}: ${r[2]}`} />
      </>
    );
  } else if (f.histogram) {
    body = (
      <>
        <p className="small">min <b>{fmt(f.min)}</b> · median <b>{fmt(f.median)}</b> · max <b>{fmt(f.max)}</b></p>
        <MiniHist rows={f.histogram} label={`${f.field}: a histogram`} says={(r) => `${fmt(r[0])} to ${fmt(r[1])}: ${r[2]}`} />
      </>
    );
  } else if (f.booleans) {
    body = <Bars label={`${f.field}: true and false`} rows={[["true", f.booleans.true], ["false", f.booleans.false]].map(([k, c]) => ({
      key: String(k), label: <code>{String(k)}</code>, n: Number(c), extra: f.have ? pct(Number(c) / f.have) : "" }))} />;
  } else if (f.top) {
    body = <Bars label={`${f.field}: its values`} rows={f.top.map(([v, c]: [unknown, number]) => ({
      key: JSON.stringify(v), label: <code>{short(v)}</code>, n: c, extra: f.have ? pct(c / f.have) : "" }))}
      note={f.distinct > f.top.length ? `the top ${f.top.length} of ${n(f.distinct)} values` : undefined} />;
  }
  const more = [
    f.keys?.length ? <p key="k" className="small">commonest keys: {f.keys.map(([k, c]: [string, number]) => `${k} (${n(c)})`).join(", ")}</p> : null,
    f.lengths?.length ? <p key="l" className="small">lengths: {f.lengths.map(([k, c]: [number, number]) => `${k} (${n(c)})`).join(", ")}</p> : null,
  ];
  return (
    <div className="projection-field" data-field={f.field}>
      <h4>
        <code>{f.field}</code> <span className="muted small">{f.type || "any"}{f.fold && f.fold !== "replace" ? `, folded by ${f.fold}` : ""}
          {marks.length ? `, ${marks.join(", ")}` : ""}</span>
      </h4>
      {f.description && <p className="small">{f.description}</p>}
      {f.values?.length ? <p className="small muted">values: {f.values.join(", ")}</p> : null}
      {f.computed && f.from ? <p className="small muted">from <code>{f.from}</code></p> : null}
      <p className="small muted field-filled">filled in {n(f.have)} of {n(f.objects)}{f.objects ? ` (${pct(f.have / f.objects)})` : ""}</p>
      {body}
      {more}
      {f.not_its_type ? <p className="lvl-warn small">{n(f.not_its_type)} not of its type</p> : null}
    </div>
  );
}

function ProjectionFieldsFrame({ def, every, refreshKey, tools }: FrameProps) {
  const got = usePanelAnswer<any>(def.projection ? "projection-fields" : null, { projection: def.projection }, every, refreshKey);
  const d = got.data;
  const note = d ? (d.sampled < d.objects ? `the newest ${n(d.sampled)} of ${n(d.objects)} objects` : `${n(d.objects)} objects`) : undefined;
  return (
    <Framed def={def} title="Its fields" note={note} tools={tools}>
      <Answer got={got}>{(x: any) => (x.fields?.length
        ? <div className="projection-fields">{x.fields.map((f: any) => <FieldRow key={f.field} f={f} />)}</div>
        : <p className="muted">No fields: nothing is folded into its objects yet.</p>)}</Answer>
    </Framed>
  );
}

// ---- time in each state

/** A bar from 0 to the scale's end: the median solid, the 90th percentile lighter; `mark`: a value marked on it. */
function StayBar({ p50, p90, top, mark, says }: { p50?: number; p90?: number; top: number; mark?: number; says: string }) {
  const at = (x: number) => `${Math.min(100, (100 * x) / top)}%`;
  return (
    <span className="stay-bar" title={says} aria-label={says}>
      {p90 != null && <span className="stay-p90" style={{ width: at(p90) }} />}
      {p50 != null && <span className="stay-p50" style={{ width: at(p50) }} />}
      {mark != null && <span className="stay-mark" style={{ left: at(mark) }} />}
    </span>
  );
}

// ---- one item among its peers

/** Where a value stands, in words: "4.2: above 92% of them (the median 3.1)". */
export function placedWords(x: any): string {
  if (x.as === "number") {
    const above = x.above_share;
    const where = above >= 0.5 ? `above ${pct(above)} of them` : `below ${pct((x.peers - x.below - x.same) / x.peers)} of them`;
    return `${fmt(x.value)}: ${where} (the median ${fmt(x.median)}, from ${fmt(x.min)} to ${fmt(x.max)})`;
  }
  return `${x.as === "boolean" ? String(x.value) : short(x.value)}: as ${pct(x.share)} of them, the ${ord(x.rank)}commonest of ${n(x.distinct)} values`;
}

function ItemCompareFrame({ def, every, refreshKey, tools }: FrameProps) {
  const got = usePanelAnswer<any>(def.item ? "item-compare" : null, { item: def.item, ...(def.projection ? { projection: def.projection } : {}) },
    every, refreshKey);
  const d = got.data;
  if (def.quiet && (!d || (!d.states?.length && !d.fields?.length))) return null;
  return (
    <Framed def={def} title="How it compares" tools={tools}
      note={d ? `with the ${d.projection} items: the newest ${n(Math.min(d.sampled, d.objects))} of ${n(d.objects)}` : undefined}>
      {got.error && !d ? <p className="muted">Nothing is recorded about {String(def.item)}.</p> : !d ? <Loading /> : (
        <div className="item-compare">
          {d.states?.length > 0 && (
            <table className="stays" aria-label="Its time in each state, against its peers'">
              <thead><tr><th>state</th><th /><th className="num">it</th><th className="num">p50</th><th className="num">p90</th></tr></thead>
              <tbody>
                {d.states.map((r: any) => {
                  const top = Math.max(1, r.took, r.p90 ?? 0) * 1.1;
                  const vs = r.p90 == null ? "" : r.took > r.p90 ? ", longer than 9 in 10" : r.took > r.p50 ? ", longer than most" : ", within most";
                  const says = `${r.state}: ${dur(r.took)}${r.now ? " so far" : ""}${r.p50 != null ? ` (p50 ${dur(r.p50)}, p90 ${dur(r.p90)}, over ${n(r.count)} stays)` : ""}${vs}`;
                  return (
                    <tr key={r.state} data-state={r.state} className={r.p90 != null && r.took > r.p90 ? "lvl-warn" : undefined}>
                      <th scope="row">{r.state}{r.now ? <span className="muted small"> now</span> : null}</th>
                      <td className="stays-bar"><StayBar p50={r.p50} p90={r.p90} top={top} mark={r.took} says={says} /></td>
                      <td className="num">{dur(r.took)}</td>
                      <td className="num muted">{r.p50 != null ? dur(r.p50) : "–"}</td><td className="num muted">{r.p90 != null ? dur(r.p90) : "–"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          {d.fields?.length > 0 && (
            <ul className="item-compare-fields" aria-label="Its fields among its peers'">
              {d.fields.map((x: any) => <li key={x.field} data-field={x.field}><code>{x.field}</code> {placedWords(x)}</li>)}
            </ul>
          )}
          {!d.states?.length && !d.fields?.length && <p className="muted">Nothing of it stands out from its peers yet.</p>}
        </div>
      )}
    </Framed>
  );
}

export const STATS: Record<string, PanelKind> = {
  "projection-fields": { label: "A projection's fields: what its objects hold", needs: "projection", Frame: ProjectionFieldsFrame },
  "item-compare": { label: "An item: how it compares with its peers", needs: "item", Frame: ItemCompareFrame },
};
