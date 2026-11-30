import { useEffect, useMemo, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Button, ErrorNote, Select } from "../../ui";
import { useApi } from "../../../hooks/useApi";
import { allowed, FAMILY, needsOf, withDefaults, type FormOption } from "../../../lib/forms";
import { normalizeForm, type Panel, type Query, type Result } from "../../../lib/query";
import { charted, usePresets } from "../../../lib/presets";
import { LivePreview, ModelNotes, QueryEditor } from "../../query";
import { useScope } from "../../../state/variables";
import type { PanelDef } from "../types";

/** The page's words a model query may name as variables, beside the dashboard's own (and a repeated copy's `$row`). */
const WORDS = ["system", "item", "agent", "goal", "projection", "session", "row"];

/* The panel editor's form for a chart of queries (panel-editor.js, in part; PanelEditor.tsx chooses it, its kind's
   head over it): a panel's title, note, form and size, and its queries. ergostat has two
   data sources, promql (every metric) and sql (all item data), and /api/query/fields lists exactly those two under
   datasources, each saying whether it can be asked now and, when not, why: an unavailable one is shown, disabled, with
   that reason (four, NOTES.md *Four sources*: promql, sql, events and the model query). A query is written in its source's language, or made from one of the shortcuts that write it (item
   fields, moves, items per state and events write SQL; a metric series writes PromQL); a shortcut's answer says what
   it asked (``compiled``), shown under the preview, so it is plainly just SQL or PromQL. The preview is always drawn,
   asked again a moment after each change (components/query, LivePreview). A diagram is a kind of its own (PanelEditor). */

/* Each shortcut, the source it writes its query for, and its words. */
const SHORTCUTS: [string, string, string][] = [["items", "sql", "Item fields"], ["moves", "sql", "Item moves"],
  ["counts", "sql", "Items per state"], ["events", "sql", "Events"], ["series", "promql", "Metric series"]];
/** The events language's own query (written as text), not the "Events" shortcut (which writes SQL). */
const eventsText = (q: Query) => q.source === "events" && typeof q.text === "string";
const isShortcut = (q: Query) => SHORTCUTS.some(([k]) => k === q.source) && !eventsText(q);
const sourceOf = (q: Query): string => (eventsText(q) ? "events"
  : SHORTCUTS.find(([k]) => k === q.source)?.[1] ?? (q.source === "ergostat" ? "promql" : q.source));
const AGGS = ["count", "sum", "avg", "min", "max", "last", "p50", "p90", "p95", "p99"];
const TRANSFORMS: [string, string][] = [["none", "None"], ["rate", "Rate"], ["delta", "Change per step"], ["cumulative", "Running total"], ["moving_avg", "Moving average"]];
const MEASURES: [string, string][] = [["entries", "Entries"], ["exits", "Exits"], ["time_in_state", "Time in state"]];

interface DataSource { name: string; type: string; language: string; available: boolean; reason?: string }

export const SIZES: [string, string][] = [["s", "Small (a third)"], ["m", "Medium (half)"], ["l", "Large (two thirds)"], ["full", "Full width"]];

/** The editor's frame: a dialog over the page, its heading, then what it edits. Drawn on the document's body (a
 *  portal), so no ancestor of the panel moves it (a translated box, like a dashboard's cell, holds what is fixed inside
 *  it); laid out from the viewport's top and scrolling within itself, so its head is always in view (a column centred
 *  in a box shorter than it starts above the box's top, out of reach: the cut-off editor of 2026-11-29). */
export function EditorFrame({ heading, onCancel, children }: { heading: string; onCancel: () => void; children: ReactNode }) {
  return createPortal(
    <div className="pe-overlay pe-frame" role="dialog" aria-modal="true" aria-label="Edit panel"
      onKeyDown={(e) => { if (e.key === "Escape") onCancel(); }}>
      <div className="dash-editor">
        <h2 style={{ margin: 0 }}>{heading}</h2>
        {children}
      </div>
    </div>,
    document.body,
  );
}

export function Editor({ panel, adding, kindPicker, after, onSave, onCancel, onCopy, bind }: {
  panel: Panel; adding?: boolean; kindPicker?: ReactNode; after?: ReactNode; onSave: (p: Panel) => void; onCancel: () => void;
  /** the page's words (its projection, item, system...), its preview asked with those its queries read, as the page asks */
  bind?: Record<string, string>;
  /** a model query's compiled query started as a panel of its own, beside this one (the dashboard's) */
  onCopy?: (d: PanelDef) => void;
}) {
  const [p, setP] = useState<Panel>(() => { const x = JSON.parse(JSON.stringify(panel)); const n = normalizeForm(x); return { ...x, form: n.form, options: n.options }; });
  const [results, setResults] = useState<Result[] | undefined>(undefined);
  // a query naming a preset opens as the query it is (its expansion, written out and editable as any other)
  const presets = usePresets();
  useEffect(() => {
    if (presets && p.queries.some((q) => q.preset != null)) setP((x) => {
      const named = x.queries.map((q) => (q.preset != null ? presets[q.preset] : undefined)).find(Boolean);   // its words kept
      return { ...x, title: x.title || named?.title || "", note: x.note || named?.note, queries: charted(x.queries, presets) };
    });
  }, [presets]); // eslint-disable-line react-hooks/exhaustive-deps
  const fields = useApi<any>("query/fields", {}, { window: false });
  const listed: DataSource[] | undefined = fields.data?.datasources;

  const set = (patch: Partial<Panel>) => setP((x) => ({ ...x, ...patch }));
  const setQuery = (i: number, q: Query) => set({ queries: p.queries.map((x, n) => (n === i ? q : x)) });
  const addQuery = () => {
    const id = "abcdefghijkl"[p.queries.length] || `q${p.queries.length}`;
    const first = listed?.find((d) => d.available);
    set({ queries: [...p.queries, first ? { id, source: first.name, text: "" } : { id, source: "series", agg: "last", transform: "none" }] });
  };

  // exactly the two sources the server lists, an unavailable one disabled with its reason
  const sourceOptions = useMemo(() => (listed || []).map((d) => ({
    value: d.name, label: d.available ? `${d.name} (${d.language})` : `${d.name} (${d.language}): unavailable`,
    disabled: !d.available, title: d.reason,
  })), [listed]);
  const unavailable = (listed || []).filter((d) => !d.available);

  return (
    <EditorFrame heading={adding ? "Add panel" : "Edit panel"} onCancel={onCancel}>
        {kindPicker}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(14rem, 1fr))", gap: "var(--sp-2) var(--sp-3)" }}>
          <label>Title<br /><input value={p.title} onChange={(e) => set({ title: e.target.value })} style={{ width: "100%" }} autoFocus /></label>
          <label>Note<br /><input value={p.note || ""} onChange={(e) => set({ note: e.target.value })} style={{ width: "100%" }} /></label>
          <label>Chart<br /><Select value={p.form} aria-label="Chart" onChange={(e) => set({ form: e.target.value })} options={allowed(results || []).map(({ family, ok, why }) => ({
            value: family.name, label: ok ? family.label : `${family.label}: needs ${needsOf(family)}`, title: why || undefined }))} /></label>
          <label>Size<br /><Select value={p.size || "m"} onChange={(e) => set({ size: e.target.value as Panel["size"] })} options={SIZES.map(([value, label]) => ({ value, label }))} /></label>
          <label>Unit<br /><input value={p.display?.unit ?? ""} onChange={(e) => set({ display: { ...(p.display || {}), unit: e.target.value } })} placeholder="from the answer" /></label>
        </div>
        <FormNote form={p.form} results={results} />
        <FormOptions form={p.form} options={p.options || {}} onChange={(options) => set({ options })} />
        <ErrorNote error={fields.error} />
        {unavailable.map((d) => (
          <p key={d.name} className="note" role="status">
            <strong>{d.name} ({d.language}) is unavailable here.</strong> {d.reason}
          </p>
        ))}
        <h3 style={{ margin: 0 }}>Queries</h3>
        {p.queries.map((q, i) => (
          <QueryRow key={i} q={q} fields={fields.data} sources={sourceOptions} listed={listed || []}
            result={results?.find((r) => r.id === (q.id ?? String(i)))} onCopy={onCopy}
            onChange={(x) => setQuery(i, x)} onRemove={() => set({ queries: p.queries.filter((_, n) => n !== i) })} />
        ))}
        <div><Button onClick={addQuery} disabled={p.queries.length >= 12}>Add query</Button></div>
        <LivePreview panel={p} onResults={setResults} bind={bind} />
        {after}
        <div style={{ display: "flex", gap: "var(--sp-2)", justifyContent: "flex-end" }}>
          <Button onClick={onCancel}>Cancel</Button>
          <Button className="primary" onClick={() => onSave(saved(p))} disabled={!p.queries.length}>Save panel</Button>
        </div>
    </EditorFrame>
  );
}

/** What the chosen rendering needs, when the answer is not of a shape it draws (the Design Bible's matrix, lib/forms.ts):
 *  every family is offered, each the shape it needs said beside it, and here how to ask for it. */
function FormNote({ form, results }: { form: string; results: Result[] | undefined }) {
  const got = allowed(results || []).find((x) => x.family.name === form);
  if (!got || got.ok) return null;
  return <p className="note pe-form-needs" role="status" data-testid="pe-form-needs">{got.why}</p>;
}

/** The chosen family's own options (lib/forms.ts), each a select of its choices or a number; a field's name as text. */
function FormOptions({ form, options, onChange }: { form: string; options: Record<string, any>; onChange: (o: Record<string, any>) => void }) {
  const family = FAMILY[form];
  if (!family?.options.length) return null;
  const o = withDefaults(family, options);
  const shown = family.options.filter((x) => !x.when || x.when(o));
  const put = (x: FormOption, v: unknown) => onChange({ ...options, [x.key]: v });
  return (
    <fieldset className="pe-form-options" data-form={form} style={{ border: "var(--hair) solid var(--line)", borderRadius: "var(--radius)", padding: "var(--sp-2)", display: "flex", flexWrap: "wrap", gap: "var(--sp-2)" }}>
      <legend>{family.label} options</legend>
      {shown.map((x) => (
        <label key={x.key}>{x.label}<br />
          {x.type === "choice" ? <Select aria-label={x.label} value={String(o[x.key])} onChange={(e) => put(x, e.target.value)} options={x.choices || []} />
            : <input aria-label={x.label} value={o[x.key] ?? ""} size={8} onChange={(e) => {
              const v = e.target.value;
              put(x, x.type === "number" && v !== "" && v !== "auto" && Number.isFinite(+v) ? +v : v);
            }} />}
        </label>
      ))}
    </fieldset>
  );
}

/** A panel as saved: titled, and only what a chart of queries reads. */
function saved(p: Panel): Panel {
  const { diagram: _d, ...rest } = p;
  return { ...rest, title: p.title.trim() || "Untitled" };
}

function QueryRow({ q, fields, sources, listed, result, onCopy, onChange, onRemove }: {
  q: Query; fields: any; sources: { value: string; label: string; disabled?: boolean; title?: string }[]; listed: DataSource[];
  result?: Result; onCopy?: (d: PanelDef) => void; onChange: (q: Query) => void; onRemove: () => void;
}) {
  const src = sourceOf(q);
  const shortcut = isShortcut(q);
  const own = src === "model" || src === "events";   // a language of its own: the text alone, no form controls
  const ds = shortcut ? undefined : listed.find((d) => d.name === src);   // written in the source's own language
  const set = (patch: Record<string, any>) => onChange({ ...q, ...patch });
  const named = fields?.sources?.[q.source]?.projections || fields?.sources?.items?.projections || {};
  const projections: string[] = Array.isArray(named) ? named : Object.keys(named);   // counts names them in a list
  const projection = fields?.sources?.items?.projections?.[q.projection] || fields?.sources?.[q.source]?.projections?.[q.projection];
  const states: string[] = projection?.states || [];
  const known = sources.some((s) => s.value === src);
  // (said only once the server has listed its sources: never while they are still being asked for)
  const opts = known || !src ? sources : [...sources, { value: src, label: sources.length ? `${src} (not offered by this server)` : src }];
  const shortcuts = [{ value: "", label: src ? `Written in ${listed.find((d) => d.name === src)?.language ?? src}` : "Choose a source" },
    ...SHORTCUTS.filter(([k, s]) => s === src && fields?.sources?.[k]).map(([k, , label]) => ({ value: k, label }))];
  return (
    <fieldset className="pe-query" style={{ border: "var(--hair) solid var(--line)", borderRadius: "var(--radius)", padding: "var(--sp-2)", display: "grid", gap: "var(--sp-2)" }}>
      <legend>Query {q.id}</legend>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--sp-2)", alignItems: "end" }}>
        <label>Source<br />
          <Select value={src} aria-label="Source" options={opts} onChange={(e) => {
            onChange({ id: q.id, label: q.label, source: e.target.value, text: q.text ?? "" });
          }} />
        </label>
        {!own && <label>Query<br />
          <Select value={ds ? "" : q.source} aria-label="Query" options={shortcuts} onChange={(e) => {
            const k = e.target.value;
            onChange(!k ? { id: q.id, label: q.label, source: src, text: q.text ?? "" } : { id: q.id, label: q.label, source: k, agg: k === "series" ? "last" : "count", transform: "none", ...(k === "moves" ? { measure: "entries" } : {}) });   // (its select shows entries: so it is set)
          }} />
        </label>}
        {!own && <label>Label<br /><input value={q.label || ""} onChange={(e) => set({ label: e.target.value || undefined })} /></label>}
        {!ds && ["items", "moves", "counts"].includes(q.source) && (
          <label>Projection<br /><Select value={q.projection || ""} onChange={(e) => set({ projection: e.target.value, state: undefined, field: undefined })}
            options={[{ value: "", label: "Choose…" }, ...projections.map((k) => ({ value: k, label: k }))]} /></label>
        )}
        {q.source === "items" && (
          <label>Field<br /><Select value={q.field || ""} onChange={(e) => set({ field: e.target.value })}
            options={[{ value: "", label: "Choose…" }, ...(projection?.fields || []).map((f: any) => ({ value: f.name, label: f.name }))]} /></label>
        )}
        {q.source === "moves" && (
          <label>Measure<br /><Select value={q.measure || "entries"} onChange={(e) => set({ measure: e.target.value })} options={MEASURES.map(([value, label]) => ({ value, label }))} /></label>
        )}
        {(q.source === "moves" || q.source === "counts") && states.length > 0 && (
          <label>States<br />
            <select multiple size={Math.min(5, states.length)} value={q.state || []} onChange={(e) => set({ state: [...e.target.selectedOptions].map((o) => o.value) })}>
              {states.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
        )}
        {q.source === "series" && (
          <label>Series<br /><Select value={q.series || ""} onChange={(e) => set({ series: e.target.value })}
            options={[{ value: "", label: "Choose…" }, ...(fields?.sources?.series?.series || []).map((s: any) => ({ value: s.name, label: s.name }))]} /></label>
        )}
        {q.source === "events" && (
          <label>Event type<br /><Select value={q.type || ""} onChange={(e) => set({ type: e.target.value })}
            options={[{ value: "", label: "Any" }, ...(fields?.sources?.events?.types || []).map((t: string) => ({ value: t, label: t }))]} /></label>
        )}
        {!ds && (
          <>
            <label>Aggregate<br /><Select value={q.agg || "count"} onChange={(e) => set({ agg: e.target.value })} options={AGGS} /></label>
            <label>Transform<br /><Select value={q.transform || "none"} onChange={(e) => set({ transform: e.target.value, ...(e.target.value === "rate" ? { rate_per: q.rate_per || "hour" } : {}) })}
              options={TRANSFORMS.map(([value, label]) => ({ value, label }))} /></label>
          </>
        )}
        <Button variant="ghost" onClick={onRemove}>Remove query</Button>
      </div>
      {ds && <TextQuery source={ds} text={q.text || ""} result={result} onCopy={onCopy} onChange={(text) => set({ text })} />}
    </fieldset>
  );
}

const PLACEHOLDERS: Record<string, string> = {
  promql: 'rate(http_requests_total[5m])   ·   {__name__=~".+"} lists every metric',
  sql: "select state, count(*) as n from item_list group by state",
  expression: "type == 'valve.opened'",
  model: "$system | drop where internal | as dynamics",
};

/* A query in its source's own language, highlighted and completed as it is typed (components/query); a model query's
   answer's shape and size and what it compiled beneath it (ModelNotes). */
function TextQuery({ source, text, result, onCopy, onChange }: {
  source: DataSource; text: string; result?: Result; onCopy?: (d: PanelDef) => void; onChange: (t: string) => void;
}) {
  const lang = /promql/i.test(source.language) ? "promql" : source.name === "model" ? "model" : source.name === "events" ? "expression" : "sql";
  const declared = Object.keys(useScope().declared);
  // the answer's own word on the text it answered (a property a kind does not hold): underlined where it is
  const answered = result?.error && result.meta?.query === text && Array.isArray(result.error_span)
    ? [{ at: result.error_span, message: String(result.error).replace(/^model: /, "") }] : undefined;
  return (
    <div className="pe-text">
      <span>{source.language} <span className="muted small">({source.name})</span></span>
      <QueryEditor source={lang} value={text} onChange={onChange} label={lang === "model" ? "Model query" : `${source.language} query`}
        placeholder={PLACEHOLDERS[lang]} problems={answered} variables={lang === "model" ? [...new Set([...declared, ...WORDS])] : undefined} />
      {lang === "model" && <ModelNotes result={result?.meta?.query === text ? result : undefined} onCopy={onCopy} />}
    </div>
  );
}
