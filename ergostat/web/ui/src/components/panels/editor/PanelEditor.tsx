import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { parse, stringify } from "yaml";
import { wordsOf } from "../../diagram/DiagramPanel";
import { notADiagram, viewOfQuery } from "../../diagram/model";
import { useModelAnswer } from "../../diagram/useModelAnswer";
import { answeredOf, ModelNotes, QueryEditor } from "../../query";
import { useDraft, type Drafted } from "../../../lib/draft";
import { cannot } from "../../../lib/pivot";
import { entries, expand, PARAMS, presetOf, usePresets, type Entry, type Preset, type Presets } from "../../../lib/presets";
import type { Result } from "../../../lib/query";
import { useScope } from "../../../state/variables";
import { useApi } from "../../../hooks/useApi";
import { diagramHref, diagramOf, queryingGuide } from "../../../lib/hrefs";
import { Button, Check, ErrorNote, Select } from "../../ui";
import { rowsOf } from "../../general";
import { dur, stamp } from "../../../lib/format";
import { SayAssumed, useAnswerColumns, useComponentAnswers } from "../kinds/general";
import { KINDS } from "../kinds/index";
import { filled } from "../normalize";
import { PanelBox } from "../PanelBox";
import { Previewing } from "../../Transcript";
import { ESCAPE, useEscape } from "../../../lib/escape";
import type { PanelDef } from "../types";
import { isPlan, ONE_RENDERING, SliceView } from "../../../pages/query/SliceView";

export const SIZES: [string, string][] = [["s", "Small (a third)"], ["m", "Medium (half)"], ["l", "Large (two thirds)"], ["full", "Full width"]];

/** The editor's frame: a dialog over the page, its heading, then what it edits. Drawn on the document's body (a
 *  portal), so no ancestor of the panel moves it (a translated box, like a dashboard's cell, holds what is fixed inside
 *  it); laid out from the viewport's top and scrolling within itself, so its head is always in view (a column centred
 *  in a box shorter than it starts above the box's top, out of reach: the cut-off editor of 2026-11-29). */
export function EditorFrame({ heading, onCancel, children }: { heading: string; onCancel: () => void; children: ReactNode }) {
  useEscape(ESCAPE.modal, onCancel);                    // (a modal: over the dialog and the side panel, lib/escape.ts)
  return createPortal(
    <div className="pe-overlay pe-frame" role="dialog" aria-modal="true" aria-label="Edit panel">
      <div className="dash-editor">
        <h2 style={{ margin: 0 }}>{heading}</h2>
        {children}
      </div>
    </div>,
    document.body,
  );
}

/* A panel's settings, whatever its kind (SPEC §4f, *Editing in place*). Every kind's editor says what it is: its
   kind's name, a select of every kind to change it, one sentence on what that kind shows and how, then a form of its
   own options, each drawn from the kind's declared schema (GET /api/panel-kinds, from spec/dashboards.py KINDS, ABOUT
   and OPTIONS; tests/test_panel_kinds_schema.py checks every kind has both): text, a number, a flag, a duration, a
   name (`$system`, `$materialization`, `$item`, `$agent` or `$goal` take it from the page's address), a list
   (comma-separated, as the address writes it) or one of its words. Under the form, the panel drawn from that same
   declaration, as the page draws it (its `$WORD`s filled from the page's address): what is seen here is what is
   saved. Its YAML, as the model will hold it, is the advanced view, editable too. The kind select lists every kind;
   a component that cannot draw the query's answer is greyed with what it needs (the Bible's 5.4; lib/pivot.ts: a
   general one draws any table by its defaults, said in a quiet line under the preview). A kind drawn by a component
   (and a diagram) has its `draw:` options
   last, "How it is drawn" (the Design Bible 5.4 step 4), each from its declaration (`draw` in GET /api/panel-kinds):
   a select of its words, a box for a flag, a number, the answer's columns by name for one that names a column, and
   YAML for one that is a map; a diagram's only those of the view its model query draws. */

type Option = { type: "text" | "number" | "flag" | "list" | "choice" | "duration" | "name" | "data"; about: string; words?: string[]; many?: boolean };
type DrawOption = { type: Option["type"]; about: string; words?: string[]; many?: boolean; column?: boolean; views?: string[];
  by_view?: Record<string, string[]>;
  /** a chart family's options: the forms it is drawn in (none: every form) */
  forms?: string[] };
export type KindSchema = { about: string; needs: string | null; instead?: string | null; params: Record<string, Option>; shared: Record<string, Option>;
  draw?: Record<string, DrawOption> };
export type Kinds = Record<string, KindSchema>;

const VIEWS: [string, string][] = [["dynamics", "Dynamics (stocks and flows)"], ["blocks", "Blocks (the control system)"], ["process", "Process (how items moved)"]];
const SHARED_WORDS: Record<string, string> = { title: "Title", note: "Note", size: "Size", fit: "As tall as what it shows", quiet: "Not drawn while it has nothing to say" };
/** What a kind starts with when it is chosen: what it cannot do without, where there is a plain first choice. */
const STARTS: Record<string, Partial<PanelDef>> = { diagram: { query: { model: "$system | as dynamics" } } };
const asText = (v: unknown) => (v == null ? "" : Array.isArray(v) ? v.join(", ") : String(v));

/** A kind drawn by a Design Bible component from its query (not the diagram: its own model query's view). */
export const isComponent = (k: string) => KINDS[k]?.needs === "query" && k !== "diagram";

/** The kind select's headings, each over its kinds in this order: the general components, the diagram, the chart
 *  families, the others; then any kind not named here under "Old kinds, being replaced" (the owner's to-do list:
 *  each deletion took one from it; every old kind is deleted since round 7, so it is empty and not drawn). */
export const KIND_GROUPS: [string, string[]][] = [
  ["General", ["table", "stat", "bars", "time-chart", "spans", "graph", "log", "document", "datasheet"]],
  ["Diagrams", ["diagram"]],
  ["Charts", ["xy", "frequency", "distribution", "heatmap", "candlestick"]],
  ["Others", ["decisions", "transcript", "page-query"]],
];
export const OLD_KINDS = "Old kinds, being replaced";

/** Every kind under its heading (KIND_GROUPS), the kinds not named there under OLD_KINDS, in their own order. */
export function kindGroups(known: string[]): [string, string[]][] {
  const named = new Set(KIND_GROUPS.flatMap(([, ks]) => ks));
  const groups = KIND_GROUPS.map(([g, ks]) => [g, ks.filter((k) => known.includes(k))] as [string, string[]]);
  return [...groups, [OLD_KINDS, known.filter((k) => !named.has(k))] as [string, string[]]].filter(([, ks]) => ks.length);
}

/** A diagram draws one model query whose answer is a diagram's view (dynamics, control or process): the answer's own
 *  shape when `results` carry it, else its `as` (none said: the parts, drawn as dynamics). */
function diagramFits(query: unknown, results?: Result[]): boolean {
  const qs: any[] = Array.isArray(query) ? query : query && typeof query === "object" ? [query] : [];
  return qs.length === 1 && qs[0].model != null && !notADiagram(query, results);
}

/** Why kind `k` cannot draw this answer (one sentence), or null when it can, or when that is not known yet. */
export function whyNot(k: string, results: Result[] | undefined, draw: Record<string, unknown> | undefined, query: unknown): string | null {
  if (k === "diagram") return diagramFits(query, results) ? null : (notADiagram(query, results) || "A diagram needs one model query drawn as dynamics, control or process.");
  if (!results || !isComponent(k)) return null;
  return cannot(k, KINDS[k]?.label || k, results, draw || {});
}

/** The kind to draw `results` with (the owner, 2026-11-30): `kind` itself while it can, else the next kind in the
 *  select's order (wrapping round, the diagram among them) that draws them; `kind` when none does. */
export function fittingKind(kind: string, results: Result[] | undefined, draw: Record<string, unknown> | undefined, query: unknown): string {
  if (!results || !whyNot(kind, results, draw, query)) return kind;
  const order = kindGroups(Object.keys(KINDS)).flatMap(([, ks]) => ks);
  const at = order.indexOf(kind);
  for (let i = 1; i < order.length; i++) {
    const k = order[(at + i) % order.length];
    if ((k === "diagram" || isComponent(k)) && !whyNot(k, results, {}, query)) return k;
  }
  return kind;
}

/** The kind of panel a model query named after its `as` (`as stat`: Stat tiles, its answer a table), when the answer
 *  carries one and that kind draws it; null otherwise. The kind follows it once a query (`once`: the text it last
 *  followed), so a kind chosen after is kept. */
export function namedKind(results: Result[] | undefined, query: unknown): string | null {
  const k = results?.length === 1 && !results[0].error && typeof results[0].panel === "string" ? results[0].panel : null;
  return k && KINDS[k] && !whyNot(k, results, {}, query) ? k : null;
}

/** The kinds that draw this answer, by label (the answer line's "Drawn by"). */
export function drawnBy(results: Result[] | undefined, query: unknown): string[] {
  if (!results) return [];
  return kindGroups(Object.keys(KINDS)).flatMap(([, ks]) => ks)
    .filter((k) => (k === "diagram" || isComponent(k)) && !whyNot(k, results, {}, query)).map((k) => KINDS[k].label);
}

/** The kind's head: its name, a select of every kind (each by its label, under its heading), and what it shows. A
 *  component that cannot draw the query's answer (`results`) is greyed, with what it needs said beside it and in full
 *  on hover (the Bible's 5.4). */
export function KindHead({ kind, schema, onKind, results, draw, query }: { kind: string; schema?: KindSchema; onKind: (k: string) => void;
  results?: Result[]; draw?: Record<string, unknown>; query?: unknown }) {
  const known = Object.keys(KINDS);
  const why = (k: string) => (k === "diagram" || results ? whyNot(k, results, k === kind ? draw : {}, query) : null);
  const needs = (w: string) => /needs (.*?);/.exec(w)?.[1] || "another answer";
  const one = (k: string) => {
    const w = why(k);
    // the kind chosen stays choosable, said plainly when it cannot draw this answer
    return { value: k, label: w ? `${KINDS[k].label} (needs ${needs(w)})` : KINDS[k].label, disabled: !!w && k !== kind, title: w || undefined };
  };
  return (
    <div className="pe-kind" data-kind={kind}>
      <label>Kind of panel<br />
        <Select aria-label="Kind of panel" value={kind} onChange={(e) => onKind(e.target.value)}
          options={[...(known.includes(kind) ? [] : [{ value: kind, label: `${kind} (not a kind this page draws)` }]),
            ...kindGroups(known).map(([group, ks]) => ({ group, options: ks.map(one) }))]} />
      </label>
      <p className="pe-kind-about"><code className="pe-kind-name">{kind}</code>{" "}
        <span>{schema?.about || KINDS[kind]?.label || "Not a kind of panel this page knows."}</span></p>
    </div>
  );
}

/** The page's words a model query may name as variables, beside the dashboard's own (and a repeated copy's `$row`). */
const MODEL_WORDS = ["system", "item", "agent", "goal", "materialization", "session", "row"];

/** A diagram's model query: the query box (components/query), and beneath it its answer's shape and size and what it
 *  compiled (ModelNotes), asked as the panel asks it. */
function DiagramQuery({ d, words, about, set, bind, onCopy }: {
  d: PanelDef; words: ReactNode; about: string; set: (k: string, v: unknown) => void; bind?: Record<string, string>;
  onCopy?: (d: PanelDef) => void;
}) {
  const q = d.query && typeof d.query === "object" ? d.query : {};
  const text = String(q.model || "");
  const asked = useModelAnswer(`${d.id || "panel"}-editor`, text.trim() ? text : "", wordsOf(filled(d, bind)), {}, null);
  const declared = Object.keys(useScope().declared);
  return (
    <div className="pe-model" title={about}>
      <span>{words} (a model query)</span>
      <QueryEditor source="model" panel value={text} label="Model query" placeholder="$system | drop where internal | as dynamics"
        variables={[...new Set([...declared, ...MODEL_WORDS])]} values={bind} onChange={(t) => set("query", { ...q, model: t })} />
      <ModelNotes result={asked.data?.meta?.query === text ? asked.data : undefined} onCopy={onCopy} />
      <span className="pe-help muted small">{about}</span>
    </div>
  );
}

/** The four sources a component's query is written in (NOTES.md *Four sources*), the model query first. */
export type Src = "model" | "sql" | "promql" | "events";
export const SOURCES: [Src, string][] = [["model", "Model query"], ["sql", "SQL"], ["promql", "PromQL"], ["events", "Events"]];
export const EDITOR: Record<Src, "model" | "sql" | "promql" | "expression"> = { model: "model", sql: "sql", promql: "promql", events: "expression" };
/** Each source's placeholder: events per source, the first panel most people want (docs/DESIGNING-PAGES.md, example
 *  11), in each language that says it. */
export const PLACEHOLDER: Record<Src, string> = { model: "$system | drop where internal | where kind = block | show name, recorded | as table",
  sql: "select source, sum(n) as n from events where at > :since group by source order by n desc",
  promql: "sum by (source) (increase(ergostat_events_total[$window]))",
  events: "source == 'ec2-feed' and type == 'aws.eventbridge'" };

/* (what each component draws, and what it needs when it cannot: lib/pivot.ts `cannot`, the pivot rule) */
/** The source an entry is written in: one of the four, a preset, or something only its YAML says. */
function sourceOf(e: Entry): Src | "preset" | "other" {
  if (e.preset != null) return "preset";
  const s = (["model", "sql", "promql", "events"] as Src[]).find((k) => e[k] != null);
  if (s) return s;
  if (e.source == null) return "model";
  return ["model", "sql", "promql", "events"].includes(e.source) ? e.source : "other";
}
const textOf = (e: Entry) => {
  const s = sourceOf(e);
  return String((s !== "preset" && s !== "other" ? e[s] : undefined) ?? e.text ?? "");
};

/** An entry in source `s` with `text`: its other keys kept (a model query takes no page words beside it: its text's
 *  $WORDs read them). Events text is `events:` on a log, else `{source: events, text}` (query/presets.py). */
function written(e: Entry, s: Src, text: string, log: boolean): Entry {
  if (e.preset != null) {                 // a preset written anew: its words kept, never the preset's name
    const { preset: _n, ...own } = e;
    e = own;
  }
  const { model: _m, sql: _s, promql: _p, events: _e, source: _o, text: _t, ...rest } = e;
  const kept = s === "model"
    ? Object.fromEntries(Object.entries(rest).filter(([k]) => k !== "params" && !(PARAMS as readonly string[]).includes(k))) : rest;
  return s === "events" && !log ? { ...kept, source: "events", text } : { ...kept, [s]: text };
}

/** A preset's query in source `s` written out (its text, to edit as any other), when it asks one query in that source;
 *  else none, and the source starts empty. */
function presetText(e: Entry, s: Src, presets: Presets | null): string {
  if (e.preset == null || !presets) return "";
  const qs = expand([e], presets).queries;
  return qs.length === 1 && qs[0].source === s ? String(qs[0].text ?? "") : "";
}

/** The Source select's value of a preset to start from (the Bible's 5.4 step 2). */
const START_FROM = "start-from:";

/** A panel started from a preset (the Bible's 5.4 step 2, D5): its kind, its words where the panel has none of its
 *  own, its `draw:` options, and its queries written out in their sources (each page word it takes as `$WORD`, read
 *  from the page's address), so nothing stays linked to the preset. */
export function startedFrom(d: PanelDef, p: Preset): PanelDef {
  const qs: Entry[] = p.query.map((q) => ({ ...(p.query.length > 1 ? { id: q.id } : {}), [q.source]: q.text,
    ...(q.source === "model" ? {} : Object.fromEntries(p.params.map((w) => [w, `$${w}`]))) }));
  const { query: _q, draw: _d, ...rest } = d;
  return { ...rest, panel: p.panel || d.panel, ...(d.title ? {} : p.title ? { title: p.title } : {}),
    ...(d.note || !p.note ? {} : { note: p.note }), query: qs.length === 1 ? qs[0] : qs,
    ...(p.draw && Object.keys(p.draw).length ? { draw: { ...p.draw } } : {}) } as PanelDef;
}

/** A first row's cell as a table on the page says it: a time column's number a time (never 1796064305.00989), a
 *  duration's a duration, the rest as it is. */
const cell = (v: unknown, type?: string) => (v == null ? "" : typeof v === "number" && type === "time" ? stamp(v)
  : typeof v === "number" && type === "duration" ? dur(v) : typeof v === "object" ? JSON.stringify(v) : String(v));
/** Each column's type, as the answer says it (its columns', else its dimensions' and measures'). */
const typesOf = (r: Result): Record<string, string | undefined> => Object.fromEntries(
  [...(r.measures || []), ...(r.dims || []), ...(r.columns || [])].filter((c: any) => c.type != null)     // (the columns' last: they win)
    .map((c: any) => [String(c.name), String(c.type)]));

/** The answer's shape and size, and its first rows (a model query's also what it compiled: ModelNotes). */
function AnswerNotes({ src, result, onCopy }: { src: string; result?: Result; onCopy?: (d: PanelDef) => void }) {
  if (!result) return null;
  return (
    <div className="pe-answer">
      <AnswerLine src={src} result={result} onCopy={onCopy} />
      <AnswerRows result={result} />
    </div>
  );
}

/** The answer's shape and size in one line (a model query's: ModelNotes, also what it compiled), or its error. */
export function AnswerLine({ src, result, onCopy }: { src: string; result?: Result; onCopy?: (d: PanelDef) => void }) {
  if (!result) return null;
  if (result.error) return <p className="note lvl-error small qe-flush" data-testid="pe-answer-error">{String(result.error).replace(/^model: /, "")}</p>;
  const many = Array.isArray(result.rows) ? Number(result.total ?? result.rows.length) : null;
  const series = Array.isArray(result.series) ? result.series.length : null;
  return src === "model" ? <ModelNotes result={result} onCopy={onCopy} />
    : <p className="mq-meta small" data-testid="mq-meta"><strong>{[result.shape, many != null ? `${many} ${many === 1 ? "row" : "rows"}`
      : series != null ? `${series} series` : null].filter(Boolean).join(" · ")}</strong>
      {series ? <span data-testid="pe-series-names">{": "}{(result.series as any[]).slice(0, 6).map((s) => String(s.name ?? s.key ?? "")).join(", ")}
        {series > 6 ? ` and ${series - 6} more` : ""}</span>
        : series === 0 ? <span>: no series matched in this window</span> : null}</p>;
}

/** The answer's first `n` rows, each cell as a table on the page says it, and how many more. */
export function AnswerRows({ result, n = 3 }: { result?: Result; n?: number }) {
  if (!result || result.error) return null;
  const { columns, rows } = rowsOf(result);
  const types = typesOf(result);
  if (!rows.length) return null;
  return (
    <div className="pe-rows-wrap">
      <table className="pe-rows small" aria-label={n > 3 ? "Its rows" : "Its first rows"}>
        <thead><tr>{columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>{rows.slice(0, n).map((r, i) => <tr key={i}>{columns.map((c) => <td key={c}>{cell(r[c], types[c])}</td>)}</tr>)}</tbody>
      </table>
      {rows.length > n && <span className="muted small">and {rows.length - n} more</span>}
    </div>
  );
}

/** A component's `query:`, as the diagram's model query is edited: each entry its source (the model query first) and
 *  its text in that source's editor, the page's words its variables, and beneath it its answer's shape and first rows,
 *  asked as the panel asks it; several (a list, each with an id) each with add and remove, as its YAML holds them. A
 *  preset or a shortcut stays as written (its words in the YAML). Under them, when an answer is not a shape the kind
 *  draws, what it needs and how to ask for it. */
function ComponentQuery({ d, words, about, set, bind, onCopy, onResults, onPreset, onDrafted }: {
  d: PanelDef; words: ReactNode; about: string; set: (k: string, v: unknown) => void; bind?: Record<string, string>;
  onCopy?: (d: PanelDef) => void;
  /** a `# ... !!make` line drafted by the query drafter (lib/draft.ts): entry `i`'s query, the kind and its options */
  onDrafted?: (i: number, got: Drafted) => void;
  /** a preset chosen to start from (the Bible's 5.4 step 2): the panel filled from it, nothing kept linked */
  onPreset?: (name: string) => void;
  /** told each answer, so the kind select greys the components that cannot draw it */
  onResults?: (r: Result[] | undefined) => void;
}) {
  const log = d.panel === "log";
  const list = Array.isArray(d.query);
  const got: Entry[] = entries(d.query);
  const shown: Entry[] = got.length ? got : [{ model: "" }];
  const several = list || shown.length > 1;
  const declared = Object.keys(useScope().declared);
  const presets = usePresets();
  // asked as the panel asks it (a log's `events:` as the events source's text), each by its id
  const asked = shown.map((e, i) => ({ ...(e.events != null ? written(e, "events", String(e.events), false) : e), id: String(e.id ?? i) }))
    .filter((e) => e.preset != null || sourceOf(e) === "other" || textOf(e).trim());
  const answers = useComponentAnswers({ ...filled({ ...d, query: asked }, bind), id: `${d.id || "panel"}-editor` });
  useEffect(() => { onResults?.(answers.results); }, [answers.results]); // eslint-disable-line react-hooks/exhaustive-deps
  // the four sources, each the server lists as unavailable said so, disabled with its reason (the old editor's)
  const fields = useApi<{ datasources?: { name: string; available: boolean; reason?: string }[] }>("query/fields", {}, { window: false });
  const listed = fields.data?.datasources || [];
  const put = (next: Entry[]) => set("query", next.length > 1 || list ? next : next[0]);
  const change = (i: number, e: Entry) => put(shown.map((x, n) => (n === i ? e : x)));
  const add = () => {
    const ids = new Set(shown.map((e, i) => String(e.id ?? (i === 0 ? "a" : i))));
    const id = "abcdefghijklmnopqrstuvwxyz".split("").find((x) => !ids.has(x)) || String(shown.length);
    set("query", [...shown.map((e, i) => (e.id == null ? { id: i === 0 ? "a" : String(i), ...e } : e)), { id, model: "" }]);
  };
  const remove = (i: number) => {
    const next = shown.filter((_, n) => n !== i);
    set("query", next.length > 1 ? next : next[0]);
  };
  const vars = [...new Set([...declared, ...MODEL_WORDS])];
  // the query drafter, one for the panel: the entry whose `!!make` line it drafts says what it did
  const drafting = useRef(0);
  const drafted = shown[drafting.current];
  const draftSrc = drafted ? sourceOf(drafted) : "model";
  const drafter = useDraft({ source: draftSrc === "preset" || draftSrc === "other" ? "model" : draftSrc, kind: d.panel,
    system: bind?.system }, (got) => onDrafted?.(drafting.current, got));
  const draftOf = (i: number) => ({ ...drafter, ...(i === drafting.current ? {} : { busy: false, said: null, session: null }),
    start: (t: string) => { if (drafter.busy) return true; drafting.current = i; return drafter.start(t); } });
  const needs = answers.results ? cannot(d.panel, KINDS[d.panel]?.label || d.panel, answers.results, d.draw || {}) : null;
  return (
    <fieldset className="pe-query" title={about} data-testid="pe-query">
      <legend>{words}</legend>
      {shown.map((e, i) => {
        const src = sourceOf(e);
        const id = String(e.id ?? i);
        const result = answers.by.get(id);
        const named = several ? `Query ${e.id ?? i + 1}` : "Query";
        return (
          <div key={i} className="pe-query-entry" data-entry={id}>
            <div className="pe-query-head">
              {several && <label>Id<br />
                <input aria-label={`${named} id`} size={6} value={String(e.id ?? "")} onChange={(x) => change(i, { ...e, id: x.target.value || undefined })} />
              </label>}
              <label>Source<br />
                <Select aria-label={`${named} source`} value={src}
                  onChange={(x) => {
                    if (x.target.value.startsWith(START_FROM)) { onPreset?.(x.target.value.slice(START_FROM.length)); return; }
                    const to = x.target.value as Src;
                    const own = src === "preset" && presets?.[String(e.preset)]?.draw;   // (a preset written out keeps how it drew)
                    change(i, written(e, to, src === "preset" ? presetText(e, to, presets) : src === "other" ? "" : textOf(e), log));
                    if (own && Object.keys(own).length) set("draw", { ...own, ...(d.draw && typeof d.draw === "object" ? d.draw : {}) });
                  }}
                  options={[...SOURCES.map(([value, label]) => {
                    const ds = listed.find((x) => x.name === value);
                    return ds && !ds.available ? { value, label: `${label}: unavailable`, disabled: value !== src, title: ds.reason } : { value, label };
                  }),
                    ...(src === "preset" ? [{ value: "preset", label: `Preset ${e.preset}` }]
                      : src === "other" ? [{ value: "other", label: `${e.source} (in its YAML)` }] : []),
                    ...(onPreset && presets && Object.keys(presets).length ? [{ group: "Start from a preset", options:
                      Object.entries(presets).map(([name, p]) => ({ value: START_FROM + name, label: `${p.title || name} (${name})`,
                        title: p.about })) }] : [])]} />
              </label>
              {several && <Button variant="ghost" aria-label={`Remove ${named}`} onClick={() => remove(i)}>Remove</Button>}
            </div>
            {src === "preset" || src === "other"
              ? <p className="muted small qe-flush">{src === "preset" ? `The preset ${e.preset}, with its words` : `A ${e.source} query`}: change it in
                  the YAML below, or choose a source to write it anew{src === "preset" ? " (its own writes its query out)" : ""}.</p>
              : <QueryEditor key={src} source={EDITOR[src]} panel={src === "model"} value={textOf(e)} label={named} placeholder={PLACEHOLDER[src]}
                  variables={src === "model" ? vars : undefined} values={bind} answered={src === "model" ? answeredOf(textOf(e), result) : null}
                  problems={result?.error && src === "model" && Array.isArray(result.error_span)
                    ? [{ at: result.error_span, message: String(result.error).replace(/^model: /, "") }] : undefined}
                  onChange={(t) => change(i, written(e, src, t, log))} draft={onDrafted ? draftOf(i) : undefined} draftButton />}
            <AnswerNotes src={src} result={result} onCopy={onCopy} />
          </div>
        );
      })}
      <div><Button variant="ghost" onClick={add}>Add a query</Button></div>
      <ErrorNote error={answers.error} />
      {answers.problem && <p className="note lvl-error small qe-flush">{answers.problem}</p>}
      {needs && <p className="note pe-form-needs" role="status" data-testid="pe-kind-needs">{needs}</p>}
      <span className="pe-help muted small">{about}{" "}
        <a href={queryingGuide(shown.length === 1 ? sourceOf(shown[0]) : undefined)} target="_blank" rel="noreferrer"
          data-testid="pe-query-guide">How to write a query</a></span>
    </fieldset>
  );
}

/** A panel's own form, from its kind's schema: its shared options (title, note, size...) and its own. */
function KindForm({ d, schema, set, bind, onCopy, onResults, onPreset, onDrafted }: { d: PanelDef; schema: KindSchema; set: (k: string, v: unknown) => void;
  bind?: Record<string, string>; onCopy?: (d: PanelDef) => void; onResults?: (r: Result[] | undefined) => void; onPreset?: (name: string) => void;
  onDrafted?: (i: number, got: Drafted) => void }) {
  const typed = (k: string, o: Option, raw: string): unknown => {
    if (raw.trim() === "") return undefined;
    if (o.type === "number") return Number.isFinite(+raw) ? +raw : raw;
    if (o.type === "list" || (o.type === "choice" && o.many)) return raw.includes(",") || Array.isArray(d[k]) ? raw.split(",").map((x) => x.trim()).filter(Boolean) : raw;
    return raw;
  };
  const field = (k: string, o: Option, label: string) => {
    const words = <>{label}{k === schema.needs ? (schema.instead ? ` (needed, or ${schema.instead})` : " (needed)") : ""}</>;
    if (o.type === "flag") {
      return (
        <span key={k} className="pe-flag">
          <Check label={words} title={o.about} aria-label={label} checked={d[k] === true} onChange={(e) => set(k, e.target.checked || undefined)} />
          {k in SHARED_WORDS ? null : <span className="pe-help muted small">{o.about}</span>}
        </span>
      );
    }
    if (k === "size") {
      return <label key={k} title={o.about}>{words}<br /><Select aria-label={label} value={d.size || "m"} onChange={(e) => set("size", e.target.value)}
        options={SIZES.map(([value, l]) => ({ value, label: l }))} /></label>;
    }
    if (o.type === "choice" && o.many && (o.words || []).length <= 6) {     // a few words, any of them: a box each
      const on = new Set(Array.isArray(d[k]) ? d[k] : d[k] ? String(d[k]).split(",").map((x) => x.trim()) : []);
      return (
        <fieldset key={k} className="pe-many" title={o.about}>
          <legend>{words}</legend>
          {(o.words || []).map((w) => (
            <Check key={w} label={w} checked={on.has(w)} onChange={(e) => {
              const next = (o.words || []).filter((x) => (x === w ? e.target.checked : on.has(x)));
              set(k, next.length ? next : undefined);
            }} />
          ))}
          <span className="pe-help muted small">{o.about}</span>
        </fieldset>
      );
    }
    if (o.type === "choice" && !o.many) {
      return <label key={k} title={o.about}>{words}<br /><Select aria-label={label} value={asText(d[k])} onChange={(e) => set(k, e.target.value || undefined)}
        options={[{ value: "", label: "(as the panel chooses)" }, ...(o.words || [])]} /></label>;
    }
    if (k === "query" && d.panel === "diagram") {   // a diagram's model query, as text (its words beside it kept)
      return <DiagramQuery key={k} d={d} words={words} about={o.about} set={set} bind={bind} onCopy={onCopy} />;
    }
    if (k === "query" && isComponent(d.panel)) {    // a component's query: its source, its text, its answer beneath
      return <ComponentQuery key={k} d={d} words={words} about={o.about} set={set} bind={bind} onCopy={onCopy} onResults={onResults} onPreset={onPreset} onDrafted={onDrafted} />;
    }
    return (
      <label key={k} title={o.about}>{words}<br />
        <input aria-label={label} value={asText(d[k])} type={o.type === "number" ? "number" : "text"}
          placeholder={o.type === "choice" ? (o.words || []).join(", ") : o.type === "list" ? "names, comma-separated"
            : o.type === "duration" ? "like 24h or 7d" : o.type === "name" ? `$${k}: the page's` : ""}
          onChange={(e) => set(k, typed(k, o, e.target.value))} />
        <span className="pe-help muted small">{o.about}</span>
      </label>
    );
  };
  const own = Object.entries(schema.params).filter(([k, o]) => o.type !== "data" || (k === "query" && (d.panel === "diagram" || isComponent(d.panel))))
    .sort(([a], [b]) => Number(b === "query") - Number(a === "query"));      // (the query first: it decides what can draw it)
  return (
    <>
      <div className="pe-fields">{Object.entries(schema.shared).filter(([, o]) => o.type !== "data")   /* (on:, repeat: in its YAML) */
        .map(([k, o]) => field(k, o, SHARED_WORDS[k] || k))}</div>
      {own.length > 0 && <h3 className="pe-sub">Its options</h3>}
      {own.length > 0 && <div className="pe-fields pe-own">{own.map(([k, o]) => field(k, o, k))}</div>}
      {!own.length && <p className="muted small">This kind takes no options of its own: only those above.</p>}
    </>
  );
}

/** A `draw:` option that is a map (or a list of maps), written as YAML: kept as typed until it reads. */
function DrawData({ k, value, about, onChange }: { k: string; value: unknown; about: string; onChange: (v: unknown) => void }) {
  const [text, setText] = useState(() => (value == null ? "" : stringify(value).trim()));
  const [bad, setBad] = useState<string | null>(null);
  return (
    <label title={about}>{k}<br />
      <textarea aria-label={k} rows={Math.min(6, text.split("\n").length + 1)} value={text} spellCheck={false}
        placeholder="YAML" onChange={(e) => {
          setText(e.target.value);
          if (!e.target.value.trim()) { setBad(null); onChange(undefined); return; }
          try { onChange(parse(e.target.value)); setBad(null); } catch (err) { setBad(String((err as Error).message || err)); }
        }} />
      {bad && <span className="note lvl-error small">{bad}</span>}
      <span className="pe-help muted small">{about}</span>
    </label>
  );
}

/** How it is drawn: a form of the kind's declared `draw:` options (those of `view` alone, on a diagram), `columns`
 *  the answer's, offered by name to an option that names one. */
export function DrawForm({ d, options, set, columns = [], view }: { d: PanelDef; options: Record<string, DrawOption>;
  set: (k: string, v: unknown) => void; columns?: string[]; view?: string }) {
  const draw: Record<string, any> = d.draw && typeof d.draw === "object" && !Array.isArray(d.draw) ? d.draw : {};
  const put = (k: string, v: unknown) => {
    const next = { ...draw, [k]: v };
    if (v === undefined || v === "" || (Array.isArray(v) && !v.length)) delete next[k];
    set("draw", Object.keys(next).length ? next : undefined);
  };
  // (a chart family's: only the chosen form's options, its first when none is chosen, as a diagram's only its view's)
  const forms = options.form?.words || [];
  const form = forms.includes(String(draw.form)) ? String(draw.form) : forms[0];
  const shown = Object.entries(options).filter(([, o]) => (!view || !o.views || o.views.includes(view))
    && (!form || !o.forms?.length || o.forms.includes(form)));
  const field = (k: string, o: DrawOption) => {
    const v = draw[k];
    const words = (view && o.by_view?.[view]) || o.words || (o.column ? columns : undefined);
    const help = <span className="pe-help muted small">{o.about}</span>;
    if (o.type === "flag") {
      return <span key={k} className="pe-flag" data-draw={k}>
        <Check label={k} title={o.about} aria-label={k} checked={v === true} onChange={(e) => put(k, e.target.checked || undefined)} />{help}
      </span>;
    }
    if (o.type === "number") {
      return <label key={k} title={o.about} data-draw={k}>{k}<br />
        <input aria-label={k} type="number" value={v ?? ""} onChange={(e) => put(k, e.target.value === "" ? undefined : Number(e.target.value))} />{help}
      </label>;
    }
    if (o.type === "data") return <span key={k} data-draw={k}><DrawData k={k} value={v} about={o.about} onChange={(x) => put(k, x)} /></span>;
    if (o.type === "list" && words?.length) {               // any of them: a box each, in its order
      const on = new Set<string>(Array.isArray(v) ? v.map(String) : v ? String(v).split(",").map((x) => x.trim()) : []);
      return <fieldset key={k} className="pe-many" title={o.about} data-draw={k}>
        <legend>{k}</legend>
        {[...words, ...[...on].filter((x) => !words.includes(x))].map((w) => (
          <Check key={w} label={w} checked={on.has(w)} onChange={(e) => {
            const all = [...words, ...[...on].filter((x) => !words.includes(x))];
            put(k, all.filter((x) => (x === w ? e.target.checked : on.has(x))));
          }} />))}
        {help}
      </fieldset>;
    }
    if (words?.length) {                                    // one of them: a select (what it is now kept, if not one)
      const now = v == null ? "" : String(v);
      return <label key={k} title={o.about} data-draw={k}>{k}<br />
        <Select aria-label={k} value={now} onChange={(e) => put(k, e.target.value || undefined)}
          options={[{ value: "", label: "(as it draws by default)" }, ...(now && !words.includes(now) ? [now] : []), ...words]} />{help}
      </label>;
    }
    return <label key={k} title={o.about} data-draw={k}>{k}<br />
      <input aria-label={k} value={asText(v)} placeholder={o.type === "list" ? "names, comma-separated" : o.column ? "a column of the answer" : ""}
        onChange={(e) => put(k, e.target.value.trim() === "" ? undefined
          : o.type === "list" ? e.target.value.split(",").map((x) => x.trim()).filter(Boolean) : e.target.value)} />{help}
    </label>;
  };
  return (
    <section className="pe-draw" aria-label="How it is drawn">
      <h3 className="pe-sub">How it is drawn</h3>
      {shown.length ? <div className="pe-fields pe-own">{shown.map(([k, o]) => field(k, o))}</div>
        : <p className="muted small">Nothing of how it is drawn is chosen here{view ? ` for the ${view} view` : ""}.</p>}
    </section>
  );
}

/** A component's `draw:` form, its column options offered the columns its query answers. */
export function ComponentDrawForm({ d, bind, ...rest }: { d: PanelDef; options: Record<string, DrawOption>; set: (k: string, v: unknown) => void;
  bind?: Record<string, string> }) {
  const columns = useAnswerColumns({ ...filled(d, bind), id: `${d.id || "panel"}-columns` });
  return <DrawForm d={d} columns={columns} {...rest} />;
}

/** Its declaration as YAML, as the model will hold it: the advanced view, edited in place. */
function YamlView({ d, onChange }: { d: PanelDef; onChange: (d: PanelDef) => void }) {
  const plain = Object.fromEntries(Object.entries(d).filter(([k, v]) => k !== "id" && k !== "inRow" && v !== undefined));
  const [text, setText] = useState(() => stringify(plain));
  const [bad, setBad] = useState<string | null>(null);
  return (
    <details className="pe-yaml">
      <summary>As YAML (advanced)</summary>
      <textarea aria-label="The panel as YAML" rows={Math.min(16, text.split("\n").length + 1)} value={text} spellCheck={false}
        onChange={(e) => {
          setText(e.target.value);
          try {
            const x = parse(e.target.value);
            if (!x || typeof x !== "object" || typeof x.panel !== "string") throw new Error("a map, with panel: KIND");
            setBad(null);
            onChange({ ...x, id: d.id });
          } catch (err) { setBad(String((err as Error).message || err)); }
        }} />
      {bad && <p className="note lvl-error small">{bad}</p>}
    </details>
  );
}

/** What is held while the kind changes: the options and `draw:` options a kind did not take, given back on a change
 *  to one that does. */
export type Held = { top: Record<string, unknown>; draw: Record<string, unknown> };

/** The panel `d` as kind `k` (the editor's kind select, and the Query page's): a new kind keeps the panel's words and
 *  place, its system when that kind takes one, its query (a diagram's only a model query), and each `draw:` option it
 *  declares under the same name; what it drops is held, so changing back gives it back. */
export function kindChanged(d: PanelDef, k: string, kinds: Kinds | undefined, held: Held): { d: PanelDef; held: Held } {
  const next = kinds?.[k];
  const takes = new Set(["id", "title", "note", "size", "tall", "fit", "quiet", "none_is_answer", ...Object.keys(next?.params || {}), ...Object.keys(next?.shared || {})]);
  const drawn = new Set(Object.keys(next?.draw || {}));
  const all = { ...held.top, ...d } as Record<string, unknown>;
  // (a query the kind only started with, untouched, gives way to one held)
  if (held.top.query != null && JSON.stringify(d.query) === JSON.stringify(STARTS[d.panel]?.query)) all.query = held.top.query;
  const draws: Record<string, unknown> = { ...held.draw, ...(d.draw && typeof d.draw === "object" && !Array.isArray(d.draw) ? d.draw : {}) };
  const qs = entries(all.query);
  const queryKept = all.query != null && (k === "diagram" ? qs.length === 1 && qs[0].model != null : isComponent(k));
  const keepTop = Object.keys(all).filter((x) => x !== "panel" && x !== "draw" && all[x] !== undefined
    && (x === "query" ? queryKept : takes.has(x)) && (x !== "system" || !!next?.params.system));
  const keepDraw = Object.keys(draws).filter((x) => drawn.has(x));
  const draw = Object.fromEntries(keepDraw.map((x) => [x, draws[x]]));
  return {
    held: { top: Object.fromEntries(Object.keys(all).filter((x) => x !== "panel" && x !== "draw" && x !== "id" && !keepTop.includes(x)).map((x) => [x, all[x]])),
      draw: Object.fromEntries(Object.keys(draws).filter((x) => !drawn.has(x)).map((x) => [x, draws[x]])) },
    d: { ...STARTS[k], ...Object.fromEntries([["panel", k], ...keepTop.map((x) => [x, all[x]])]), ...(keepDraw.length ? { draw } : {}) } as PanelDef,
  };
}

export function PanelEditor({ def, adding, bind, onSave, onCancel, onCopy }: {
  def: PanelDef; adding?: boolean; bind?: Record<string, string>; onSave: (d: PanelDef) => void; onCancel: () => void;
  /** a model query's compiled query started as a panel of its own on the dashboard ("Copy as a custom panel") */
  onCopy?: (d: PanelDef) => void;
}) {
  const kinds = useApi<Kinds>("panel-kinds", {}, { window: false });
  const [d, setD] = useState<PanelDef>(() => ({ ...def }));
  // a panel whose query names a preset keeps the title it draws (the preset's, when it has none of its own)
  const presets = usePresets();
  useEffect(() => {
    const named = presetOf(d.query, presets);
    if (named?.title && !d.title) setD((x) => (x.title ? x : { ...x, title: named.title }));
  }, [presets]); // eslint-disable-line react-hooks/exhaustive-deps
  const [yamlKey, setYamlKey] = useState(0);
  const schema = kinds.data?.[d.panel];
  // what a change of kind dropped (its options and `draw:` options the new kind does not take), held until Save, so
  // changing back gives them back
  const [held, setHeld] = useState<Held>({ top: {}, draw: {} });
  const onKind = (k: string) => {
    const next = kindChanged(d, k, kinds.data, held);
    setHeld(next.held);
    setD(next.d);
    setYamlKey((n) => n + 1);
  };
  const [results, setResults] = useState<Result[] | undefined>(undefined);
  const followed = useRef<string | null>(null);
  // the kind a query named (as stat), once a query; an answer of a shape the kind cannot draw: the next kind in the
  // list that can (fittingKind)
  useEffect(() => {
    const named = namedKind(results, d.query);
    const asked = JSON.stringify(d.query ?? null);
    if (named && followed.current !== asked) {
      followed.current = asked;
      if (named !== d.panel) { onKind(named); return; }
    }
    const k = fittingKind(d.panel, results, d.draw as Record<string, unknown> | undefined, d.query);
    if (k !== d.panel) onKind(k);
  }, [results]); // eslint-disable-line react-hooks/exhaustive-deps
  const head = <KindHead kind={d.panel} schema={schema} onKind={onKind} results={results} draw={d.draw}
    query={d.query} />;
  const notDiagram = d.panel === "diagram" ? notADiagram(d.query) : null;
  // a preset to start from (the Bible's 5.4 step 2): the panel filled from it, its kind its own (D5: nothing linked)
  const onPreset = (name: string) => {
    const p = presets?.[name];
    if (!p) return;
    setD((x) => startedFrom(x, p));
    setYamlKey((n) => n + 1);
  };
  // the query drafter's draft (a `# ... !!make` line in a query): that entry's query, the panel's kind and its options
  const onDrafted = (i: number, got: Drafted) => {
    setD((x) => {
      const qs = entries(x.query);
      const e = { ...written(qs[i] || {}, got.source, got.text, got.kind === "log"),
        ...(got.kind === "log" && got.source === "events" ? { system: "$system" } : {}) };
      const query = qs.length > 1 || Array.isArray(x.query) ? qs.map((q, n) => (n === i ? e : q)) : e;
      const { draw: _d, ...rest } = x;
      return { ...rest, panel: got.kind, query, ...(got.draw && Object.keys(got.draw).length ? { draw: got.draw } : {}) } as PanelDef;
    });
    setHeld({ top: {}, draw: {} });
    setYamlKey((n) => n + 1);
  };
  const set = (k: string, v: unknown) => {
    setD((x) => {
      const n = { ...x, [k]: v };
      if (v === undefined || v === "") delete n[k];
      return n;
    });
    setYamlKey((n) => n + 1);
  };
  const needs = schema?.needs;
  // (a component's query: empty while none of its entries says anything)
  const empty = (k?: string | null) => !k || d[k] == null || d[k] === ""
    || (k === "query" && isComponent(d.panel) && !entries(d[k]).some((e) => e.preset != null || sourceOf(e) === "other" || textOf(e).trim()));
  // (a document of its own words, draw: {text}, asks no query: what a note was)
  const ownWords = d.panel === "document" && typeof d.draw?.text === "string" && !!d.draw.text.trim();
  const missing = !!needs && empty(needs) && empty(schema?.instead) && !ownWords;
  // a model query that ends in a slice with no `as` (or in a fork): previewed as the Query page draws it, the whole
  // slice section by section (story 11, the model algebra's 12.5); Save needs the `as`, so a section's heading sets it
  const one = entries(d.query);
  const modelText = one.length === 1 && typeof one[0].model === "string" ? String(one[0].model) : "";
  const planned = useComponentAnswers({ ...filled({ panel: "table", query: modelText.trim()
    ? [{ source: "model", text: modelText, bare: "plan", id: "plan", ...Object.fromEntries(Object.entries(one[0] || {})
      .filter(([k]) => !["model", "id", "draft"].includes(k))) }] : [] } as PanelDef, bind), id: `${d.id || "panel"}-plan` });
  const gotPlan = planned.by.get("plan");
  const plan = modelText.trim() && isPlan(gotPlan) ? gotPlan : null;
  const setModel = (t: string) => {
    setD((x) => (Array.isArray(x.query) ? { ...x, query: [{ ...x.query[0], model: t }] } : { ...x, query: { ...(x.query as object), model: t } }));
    setYamlKey((n) => n + 1);
  };
  return (
    <EditorFrame heading={adding ? "Add panel" : "Edit panel"} onCancel={onCancel}>
      {head}
      <ErrorNote error={kinds.error} />
      {schema ? <KindForm d={d} schema={schema} set={set} bind={bind} onCopy={onCopy} onResults={setResults} onPreset={onPreset} onDrafted={onDrafted} />
        : !kinds.error && <p className="muted">Reading the kinds of panel…</p>}
      {/* the panel as the chosen kind draws it, right under its query (whose first rows are the data it draws) */}
      <section className="qe-preview pe-kind-preview" aria-label="The panel as it will draw">
        <Previewing.Provider value={true}>{plan
          ? <div className="query-page pe-slice"><SliceView plan={plan} text={modelText} bind={bind || {}} onRun={setModel} /></div>
          : notDiagram
          ? <p className="note pe-form-needs" role="status" data-testid="pe-kind-needs">{notDiagram}</p>
          // (a quiet panel previewed even with nothing to say: what it says then, never an empty preview)
          : <SayAssumed.Provider value={true}><PanelBox def={{ ...filled(d, bind), quiet: undefined, id: `${d.id || "panel"}-preview` }} /></SayAssumed.Provider>}</Previewing.Provider>
      </section>
      {schema?.draw && (d.panel === "diagram"
        ? <DrawForm d={d} options={schema.draw} set={set} view={viewOfQuery(String((d.query as any)?.model || "$system | as dynamics"))} />
        : <ComponentDrawForm d={d} options={schema.draw} set={set} bind={bind} />)}
      <YamlView key={yamlKey} d={d} onChange={setD} />
      <div style={{ display: "flex", gap: "var(--sp-2)", justifyContent: "flex-end" }}>
        <Button onClick={onCancel}>Cancel</Button>
        <Button className="primary" disabled={missing || !!plan} title={plan ? ONE_RENDERING : missing ? `A ${d.panel} panel needs ${needs}${schema?.instead ? ` or ${schema.instead}` : ""}` : undefined}
          onClick={() => onSave(d)}>Save panel</Button>
      </div>
    </EditorFrame>
  );
}
