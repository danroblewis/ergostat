import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { apiSend } from "../../../lib/api";
import { dur, fmt, nowS, stamp } from "../../../lib/format";
import { agentHref, goalHref, itemHref, materializationHref, scopeHref } from "../../../lib/hrefs";
import { useAddress } from "../../../state/dashboards";
import { useStatus } from "../../../state/status";
import { drawOf, entries, expand, presetOf, usePresets, type Preset } from "../../../lib/presets";
import { bucketed, coarsened, seriesOf, type Drawn, type Span, type TSeries } from "../../../lib/timechart";
import type { Panel, Result } from "../../../lib/query";
import { docDraw } from "../../../lib/layout/facts";
import { useTime } from "../../../state/time";
import { chosenSaid, expandScope, named, RowScope, useHovered, useOffer, useScope, varsFor, wordsOf } from "../../../state/variables";
import { PanelFrame } from "../../charts/PanelView";
import { type Fit, PanelWidth, usePanelFit } from "../../charts/panelSize";
import { Spark } from "../../charts/Spark";
import { usePanelResults } from "../../charts/QueryPanel";
import { Decisions, entryOf, type Entry } from "../../Decisions";
import { useDetail } from "../../Detail";
import { EventsTable, type RecordEvent } from "../../events";
import { ItemHistory, type LogEntry } from "../../itemParts";
import { useDialog } from "../../dialogContext";
import { aboutOf, SendBox, Transcript, usePending, type Correction, type TranscriptAnswer, type TranscriptOptions, type Waiting } from "../../Transcript";
import { ADDRESS } from "../normalize";
import { usePanelApi } from "../usePanelApi";
import { useSays } from "../useSays";
import { fill } from "../../../lib/says";
import { Datasheet, type SheetColumn, type SheetHead } from "../../Datasheet";
import { SlicePicture } from "../../SlicePicture";
import { BarsView, coverOf, DocumentView, filledIn, graphOf, GraphView, headWord, type Crumb, rowsOf, SpansView, statHref, StatTiles, TableView, TimeChartView, type Band, type ColumnDef, type Mark,
  type Pick, type Row } from "../../general";
import { FinishedNote, PAGE_SIZES, Pager } from "../../controls";
import { Button, Loading, Select } from "../../ui";
import type { PanelBodyProps, PanelDef, PanelKind } from "../types";
import { asQueryPanel } from "./core";
import { AddressedEventLog } from "./eventsFilter";
import { FAMILY, mismatch, withDefaults } from "../../../lib/forms";
import { barsOf, familyOf, isSeries, isTable, pointsOf, reduced, seriesRows, spreadOf, statOf, timeSeriesOf } from "../../../lib/pivot";
import { BUILDS, FormView, merged, parseUnit } from "../../charts/forms";


/* The Design Bible's general components as panel kinds (spec/dashboards.py DRAW): each a query (`query:` SQL or PromQL
   text, or a preset of ergostat/web/presets.yaml with the page's words, bound as parameters) and how it is drawn
   (`draw:`, its options over its preset's). The panel asks /api/query and hands the answer to the component
   (components/general.tsx, components/Decisions.tsx); none fetches its own. Each query is sent the dashboard's
   variables it names (state/variables.tsx: bound by the server, never written in), and a table's sort, search and
   page (B8: :sort, :q, :n, :offset). What a click does is the panel's `on:` (B1 link, B2 set a variable, B3 beside);
   `live: true` asks again every few seconds (B11); `repeat: row` draws the component once per row (B9). */

type FrameProps = PanelBodyProps & { tools?: ReactNode };

/** Whether a component says what it assumed of a table answer (the pivot rule, lib/pivot.ts): on in the panel
 *  editor's preview, where its kind and options are chosen; a dashboard's panels draw by the same defaults, unsaid. */
export const SayAssumed = createContext(false);

/** One quiet line under a component: what it assumed ("category: source; measures: events, last minute"). */
function Assumed({ words }: { words?: string }) {
  const on = useContext(SayAssumed);
  return on && words ? <p className="small muted panel-assumed" data-assumed>{words}</p> : null;
}
const LIVE_EVERY = 2000;                          // a live tail's pace (B11)

/** A component's query asked (its presets written out, the variables each names sent with it, `words` the page's
 *  words a table's controls bind), its answers by query id, and its options. */
function useComponent(def: PanelDef, every?: number | null, refreshKey?: unknown, words?: Record<string, unknown>) {
  const presets = usePresets();
  const { bound, steps } = useScope();
  const exp = useMemo(() => (presets ? expand(def.query, presets) : null), [presets, JSON.stringify(def.query)]); // eslint-disable-line react-hooks/exhaustive-deps
  // a chart family's component (C13 to C17) asks as its family asks (a candlestick for ohlc: lib/forms.ts `ask`)
  const form = familyOf(def.panel, def.draw || {}) || "component";
  const panels = useMemo<Panel[]>(() => (exp && !exp.error && exp.queries.length
    ? [{ id: def.id || "component", title: "", form, options: def.draw || {}, queries: exp.queries.map((q0) => {
        const q = q0.source === "model" && typeof q0.text === "string" ? { ...q0, text: expandScope(q0.text, steps) } : q0;
        const vars = varsFor(q.text, q.source, bound);
        return { ...q, ...(vars ? { vars } : {}), ...(words ? { params: { ...(q.params || {}), ...words } } : {}) };
      }) }] : []), [exp, def.id, bound, steps, JSON.stringify(words), form, JSON.stringify(def.draw)]); // eslint-disable-line react-hooks/exhaustive-deps
  const { byPanel, error, loading } = usePanelResults(panels, { every: def.live ? LIVE_EVERY : every, refreshKey, live: !!setsMoment(def),
    ...(def.panel === "time-chart" && Number(def.draw?.steps) >= 2 ? { points: Math.min(1000, Number(def.draw.steps)) } : {}) });   // (a Time chart's steps: how many the window is asked in)
  // none until its first answer comes (split gives [] before it): loading, never an answer of no shape drawn as wrong
  const got = panels.length ? byPanel.get(panels[0].id) : undefined;
  const results = got && !got.length && panels[0].queries?.some((q) => !q.hidden) ? undefined : got;
  const by = new Map((results || []).map((r) => [String(r.id), r]));
  // (the answer's own drawing, when it carries one (an ER diagram's: modelquery/associations.py), the defaults under its
  // preset's and the panel's own options, as a document's answer carries its format)
  const answered = (results || []).find((r) => r && !r.error && (r as { draw?: unknown }).draw && typeof (r as { draw?: unknown }).draw === "object");
  const draw: Record<string, any> = { ...((answered as { draw?: Record<string, any> } | undefined)?.draw || {}),
    ...(presets ? drawOf(def.query, presets) : {}), ...(def.draw || {}) };
  // (an empty panel says why: what the page's choices it reads narrowed it to, "nothing for part X from 11:00 to 14:30")
  const scope = useScope();
  const read = [...new Set((panels[0]?.queries || []).flatMap((q) => named(q.text, Object.keys(scope.declared), q.source)))];
  const why = chosenSaid(scope, read).map((x) => (x.key === "range" ? `from ${x.words}` : `for ${x.words}`));
  if (why.length) draw.empty = `Nothing ${why.join(" ")}.`;
  return { preset: presetOf(def.query, presets), draw, results, by, error, loading, problem: exp?.error, ready: !!presets };
}

/** The columns a component's query answers, by name (each of its queries'): what the panel editor offers an option
 *  that names a column (the Bible 5.4 step 4). */
export function useAnswerColumns(def: PanelDef): string[] {
  const { results } = useComponent(def, null);
  return useMemo(() => [...new Set((results || []).flatMap((r) => (r.columns || []).map((c) => String(c.name))))], [results]);
}

/** A component's answers, asked as the panel asks them (its presets written out, the variables each names sent with
 *  it): what the panel editor shows beneath each query, its shape and first rows. */
export function useComponentAnswers(def: PanelDef) {
  const { results, by, error, loading, problem } = useComponent(def, null);
  return { results, by, error, loading, problem };
}

/** The page a row's link goes to (B1): its `kind` (item, materialization, agent, goal; none: item) and its `id`, built by
 *  lib/hrefs.ts, never written. */
function hrefOf(r: Row): string | null {
  const id = r.id ?? Object.values(r)[0];
  if (id == null || id === "") return null;
  const k = String(r.kind || "item");
  return k === "materialization" ? materializationHref(String(id)) : k === "agent" ? agentHref(String(id))
    : k === "goal" ? goalHref(String(id)) : itemHref(String(id));
}

/** What a click on one of its rows does, as the panel's `on: {click: ...}` says (undefined: nothing of its own). A
 *  variable it sets (B2) is set to the row's `from` column, and let go by a second click; the row it holds now is the
 *  chosen one (its first, while the variable takes `latest`). */
/** B4's $at: a click that sets the page's moment (`on: {click: {set: at, from: COLUMN}}`, a spans panel's): its
 *  column, a time. Such a panel is asked as of now whatever the moment, so it keeps the whole span to step through. */
function setsMoment(def: PanelDef): string | null {
  const click = def.on?.click as { set?: unknown; from?: unknown } | undefined;
  return click && typeof click === "object" && click.set === "at" && typeof click.from === "string" ? click.from : null;
}

/** The moments a panel that sets the page's moment steps through (its rows' times, each once, in order), and the
 *  earlier and later of them than the moment shown: ‹ and › step to them, Now lets it go. */
function useMomentSteps(def: PanelDef, rows: Row[]) {
  const from = setsMoment(def);
  const { at, setAt } = useTime();
  if (!from) return null;
  const times = [...new Set(rows.map((r) => Number(r[from])).filter((t) => Number.isFinite(t) && t > 0).map((t) => Math.round(t)))]
    .sort((a, b) => a - b);
  const earlier = at == null ? times[times.length - 1] : [...times].reverse().find((t) => t < at);
  const later = at == null ? undefined : times.find((t) => t > at);
  return { at, times, earlier, later, go: (t: number | null | undefined) => { if (t !== undefined) setAt(t); } };
}

function MomentSteps({ steps }: { steps: NonNullable<ReturnType<typeof useMomentSteps>> }) {
  const { at, times, earlier, later, go } = steps;
  if (!times.length) return null;
  const n = at == null ? null : times.filter((t) => t <= at).length;
  return (
    <p className="small muted moment-steps" data-moment-steps>
      {at == null ? "Now" : `At ${stamp(at)}, event ${n} of ${times.length}`}
      {" · "}<button type="button" className="name moment-step" disabled={earlier === undefined} onClick={() => go(earlier)}
        title="The page as it was at the item's event before this">‹ earlier</button>
      {" · "}<button type="button" className="name moment-step" disabled={later === undefined} onClick={() => go(later)}
        title="The page as it was at the item's event after this">later ›</button>
      {at != null && <>{" · "}<button type="button" className="name moment-step" onClick={() => go(null)} title="Back to now">now</button></>}
    </p>
  );
}

function usePick(def: PanelDef, rows: Row[]): Pick | undefined {
  const click = def.on?.click;
  const scope = useScope();
  const time = useTime();
  const moment = setsMoment(def);
  const detail = useDetail();
  const navigate = useNavigate();
  const dialog = useDialog();
  const beside = click && typeof click === "object" && typeof (click as { beside?: unknown }).beside === "string"
    ? String((click as { beside: string }).beside) : null;
  const set = click && typeof click === "object" && !beside && !moment ? click as { set: string; from: string } : null;
  useOffer(set?.set, set && rows.length ? rows[0][set.from] : null);
  if (moment) {             // B4's $at: the page as it was at the row's time; a second click lets it go (live again)
    const t = (r: Row) => (Number.isFinite(Number(r[moment])) && r[moment] != null ? Math.round(Number(r[moment])) : null);
    return {
      label: "Show the page as it was at this moment (click again for now)",
      picked: (r) => time.at != null && t(r) === time.at,
      pick: (r) => { const x = t(r); if (x != null) time.setAt(time.at === x ? null : x); },
    };
  }
  if (beside) {             // B3 with a panel: the row's page's panel BESIDE, beside this page (the dialog)
    const to = (r: Row) => { const h = hrefOf(r); return h ? `${h.split("#")[0]}#${beside}` : null; };
    return {
      label: "Open it beside the page", picked: (r) => dialog.value === to(r),
      pick: (r) => { const t = to(r); if (t) dialog.open(t, { opener: document.activeElement }); },
    };
  }
  if (set) {
    const now = scope.bound[set.set]?.values;
    const value = (r: Row) => (r[set.from] == null ? null : String(r[set.from]));
    return {
      label: `Show this ${set.from} in the panels that read $${set.set} (click again to let it go)`,
      picked: (r) => now?.length === 1 && now[0] === value(r),
      pick: (r) => scope.set(set.set, scope.chosen(set.set) === value(r) ? null : value(r)),
    };
  }
  if (click === "link") return {
    label: "Open its page", picked: () => false,
    pick: (r) => { const to = hrefOf(r); if (to) navigate(to); },
  };
  if (click === "beside") {
    const keyOf = (r: Row) => `row:${def.id}:${JSON.stringify(r)}`;
    return {
      label: "Open it beside the page", picked: (r) => detail.key === keyOf(r),
      pick: (r) => (detail.key === keyOf(r) ? detail.close()
        : detail.open(keyOf(r), <Datasheet columns={Object.keys(r).map((name) => ({ name }))} rows={[r]} draw={{ arrange: "list" }} />)),
    };
  }
  return undefined;
}

/** B4 on a time axis: `drag: window` sets the page's window; `drag: {set: [FROM, TO]}` (story 20, a prototype) sets two
 *  of the dashboard's variables to the range's start and end (seconds), which the other panels read, and the range
 *  stays drawn here until it is let go (a click on it, or the × in a head that reads it). */
function useBrush(def: PanelDef): { onBrush?: (a: number, b: number) => void; selected?: [number, number]; clear?: () => void } {
  const { setRange } = useTime();
  const scope = useScope();
  const drag = def.on?.drag;
  if (drag === "window") return { onBrush: setRange };
  const two = drag && typeof drag === "object" && Array.isArray((drag as { set?: unknown }).set) ? (drag as { set: string[] }).set : null;
  if (!two || two.length !== 2) return {};
  const [f, t] = two;
  const a = Number(scope.chosen(f)), b = Number(scope.chosen(t));
  return {
    onBrush: (x, y) => scope.setMany({ [f]: String(Math.floor(x)), [t]: String(Math.ceil(y)) }),
    selected: scope.chosen(f) != null && scope.chosen(t) != null && Number.isFinite(a) && Number.isFinite(b) ? [a, b] : undefined,
    clear: () => scope.setMany({ [f]: null, [t]: null }),
  };
}

/** Framed as every panel is, under its own title or its preset's; with what went wrong said, or loading. */
function Framed({ def, preset, tools, children, state, controls }: {
  def: PanelDef; preset?: Preset; tools?: ReactNode; children: (fit: Fit) => ReactNode; controls?: ReactNode;
  state: { results?: Result[]; error?: Error | null; problem?: string; ready: boolean };
}) {
  const errors = (state.results || []).filter((r) => r.error);
  const says = useSays(def, state.results, def.draw?.rows != null ? String(def.draw.rows) : undefined);
  const body = state.problem ? <p className="note lvl-error">{state.problem}</p>
    : !state.ready || !state.results ? (state.error ? <p className="note lvl-error">{state.error.message}</p> : <Loading />)
    : errors.length ? <>{errors.map((r) => <p key={r.id} className="note lvl-error" role="alert">{r.error}</p>)}</>
    : <Fitted adapt={def.draw?.adapt} draw={children} />;
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title ?? preset?.title ?? "", note: def.note ?? preset?.note }} tools={tools}
      className={`panel-kind-${def.panel}`} says={says}>
      {controls}
      {def.fit ? body : <div className="panel-table">{body}</div>}
    </PanelFrame>
  );
}

/** What a component draws, inside its frame: told the panel's fit, its measured width's rendering (panelSize.ts). */
function Fitted({ adapt, draw }: { adapt?: unknown; draw: (fit: Fit) => ReactNode }) {
  const fit = usePanelFit(adapt);
  return <>{draw(fit)}</>;
}

/** The component drawn once for all its rows, or once per row (`repeat: row`, B9). */
const perRow = (def: PanelDef, rows: Row[], draw: (rows: Row[]) => ReactNode): ReactNode =>
  (def.repeat === "row" ? <>{rows.map((r, i) => <div key={i} className="panel-repeat-row" data-repeat-row>{draw([r])}</div>)}</> : draw(rows));

/** The answer its rows are from: `draw.rows`'s query, else the first. */
const rowsResult = (c: ReturnType<typeof useComponent>) => (c.draw.rows ? c.by.get(String(c.draw.rows)) : c.results?.[0]);

/** A table's own controls (B8): its sort, its search and its page, each a word its query is asked with; and, with
 *  `finished: hide`, its finished items left out until shown (:finished hide). With `address: true` each is kept in the
 *  page's address (sort=, q=, page=, finished=show), so a link or a reload keeps them; else its own. */
function useListWords(draw: Record<string, any>) {
  const [params, setParams] = useSearchParams();
  const bound = draw.address === true;
  const [own, setOwn] = useState<{ sort: string | null; q: string; offset: number; shown: boolean; size: number | null }>(
    { sort: null, q: "", offset: 0, shown: false, size: null });
  const first = Number(draw.page) > 0 ? Number(draw.page) : null;
  // (sizes: the viewer's choice of rows a page, one of PAGE_SIZES, the page's own first)
  const sizes = first && draw.sizes ? [...new Set([first, ...PAGE_SIZES])].sort((a, b) => a - b) : null;
  const chosen = bound ? Number(params.get("size")) : own.size;
  const n = first && sizes && chosen && sizes.includes(chosen) ? chosen : first;
  const at = bound ? {
    sort: params.get("sort") || null, q: params.get("q") || "",
    offset: n ? Math.max(0, (parseInt(params.get("page") || "1", 10) || 1) - 1) * n : 0, shown: params.get("finished") === "show",
    size: chosen || null,
  } : own;
  const put = (c: Partial<typeof own>) => {
    if (!bound) { setOwn((o) => ({ ...o, ...c })); return; }
    setParams((p) => {
      const x = new URLSearchParams(p);
      const one = (k: string, v: string | null) => { if (v) x.set(k, v); else x.delete(k); };
      if ("sort" in c) one("sort", c.sort || null);
      if ("q" in c) one("q", c.q || null);
      if ("offset" in c) one("page", n && c.offset ? String(Math.floor(c.offset / n) + 1) : null);
      if ("shown" in c) one("finished", c.shown ? "show" : null);
      if ("size" in c) one("size", c.size && c.size !== first ? String(c.size) : null);
      return x;
    }, { replace: true });
  };
  const hide = draw.finished === "hide" && !at.shown;
  const words: Record<string, unknown> = {
    ...(draw.sortable && at.sort ? { sort: at.sort } : {}), ...(draw.search && at.q ? { q: at.q } : {}),
    ...(n ? { n, offset: at.offset } : {}), ...(hide ? { finished: "hide" } : {}),
  };
  return { sort: at.sort, q: at.q, n, offset: at.offset, words: Object.keys(words).length ? words : undefined, sizes,
    setSize: (s: number) => put({ size: s, offset: 0 }),
    onSort: draw.sortable ? (c: string) => put({ sort: at.sort === c ? `-${c}` : at.sort === `-${c}` ? null : c, offset: 0 }) : undefined,
    setQ: (v: string) => put({ q: v, offset: 0 }), setOffset: (o: number) => put({ offset: o }),
    show: draw.finished === "hide" ? () => put({ shown: true, offset: 0 }) : undefined };
}

/** A table's columns with `...` in their place: the answer's other columns, in its order (each column not named, and
 *  not said already in another's `text`: an id's cell saying its `{name}`), for a query whose columns are not known
 *  when it is written (a materialization's `its fields`). */
function restOf(cols: ColumnDef[], answered: string[]): ColumnDef[] {
  if (!cols.some((x) => x.name === "...")) return cols;
  const said = new Set(cols.flatMap((x) => [x.name, ...(Array.isArray(x.text) ? x.text : x.text != null ? [x.text] : [])
    .flatMap((t) => [...String(t).matchAll(/\{([^{}|]+)(\|[^{}]*)?\}/g)].map((m) => m[1].trim()))]));
  return cols.flatMap((x) => (x.name === "..." ? answered.filter((n) => !said.has(n)).map((n) => ({ name: n })) : [x]));
}

/** Rows sorted by a column (`-COLUMN` descending): numbers as numbers, words as words, the empty last either way. */
export function sortedBy(rows: Row[], sort: string): Row[] {
  const down = sort.startsWith("-"), k = down ? sort.slice(1) : sort;
  const empty = (v: unknown) => v == null || v === "";
  return [...rows].sort((a, b) => {
    const x = a[k], y = b[k];
    if (empty(x) || empty(y)) return empty(x) === empty(y) ? 0 : empty(x) ? 1 : -1;
    const n = typeof x === "number" && typeof y === "number" ? x - y
      : Number.isFinite(Number(x)) && Number.isFinite(Number(y)) ? Number(x) - Number(y)
      : String(x).localeCompare(String(y), undefined, { numeric: true });
    return down ? -n : n;
  });
}

const STATE_KEYS = ["state", "status", "health", "outcome"];   // (layout/vocabulary.py STATE_KEYS)
// (what a row's measure is held to, a goal's setpoint: kept beside the measure, which alone says no gap; REFERENCE_KEYS)
const REFERENCE_KEYS = ["setpoint", "keeps"];

/** A narrow table's key columns (Design Bible §5.7): its `draw.keys` when given, else its first column, the links,
 *  its rows' state (STATE_KEYS) and its first measure (a number, a bar or a sparkline), at most four, in their order;
 *  and what that measure is held to (REFERENCE_KEYS), beside it. */
export function keyColumns(cols: ColumnDef[], typed: Map<string, string | undefined>, keys?: unknown, rows?: Row[]): ColumnDef[] {
  const named = Array.isArray(keys) ? keys.map(String) : typeof keys === "string" ? keys.split(",").map((x) => x.trim()) : null;
  if (named) return cols.filter((x) => named.includes(x.name));
  const shown = cols.filter((x) => x.title !== "" || x.format === "link");    // (a column with no title is an aside)
  // (the column that names the row, when it has one, else its first: a narrow parts table drew "kind" alone, "block"
  // ten times, its names "when wider"; lib/vocabulary keyCols)
  // (a name two rows share names neither: the scopes table's two "routed-ticket", a process and a lifecycle; the
  // catalogue's unique, layout/catalogue.py table_columns)
  const unique = (n: string) => !rows || new Set(rows.map((r) => String(r[n]))).size === rows.length;
  const first = shown.find((x) => (x.name === "name" || x.name === "title") && unique(x.name)) ?? shown[0];
  const links = shown.filter((x) => x !== first && x.format === "link");
  const measure = shown.find((x) => x !== first && !links.includes(x) && (typed.get(x.name) === "number"
    || ["number", "bar", "sparkline", "duration", "ago"].includes(String(x.format || ""))));
  // (and its rows' state, the word a row is off or fine by: a phone's goals table showed the goal and never "stuck")
  const state = shown.find((x) => x !== first && STATE_KEYS.includes(x.name));
  const ref = measure ? shown.find((x) => x !== first && REFERENCE_KEYS.includes(x.name)) : undefined;
  const keep = new Set([first, ...links.slice(0, 1), state, measure, ref].filter(Boolean));
  return cols.filter((x) => keep.has(x));
}

function TableFrame({ def, every, refreshKey, tools }: FrameProps) {
  const own = (def.draw || {}) as Record<string, any>;
  const list = useListWords(own);
  const [answered, setAnswered] = useState(0);         // a row's button answered: its query asked again
  const c = useComponent(def, every, answered ? `${String(refreshKey ?? "")}|${answered}` : refreshKey, list.words);
  const main = rowsResult(c);
  const head = (c.results || []).find((r) => r !== main);
  // values over time: a row a series, its last, least and most (the pivot rule)
  const { columns, rows: fromAnswer } = isSeries(main) ? seriesRows(main!) : rowsOf(main);
  // (sortable, not paged: its rows sorted here too, so a heading's click sorts an answer whose source does not read
  // :sort, SQL's or PromQL's; a paged one is the source's to sort, page by page)
  const rows = c.draw.sortable && list.sort && !list.n ? sortedBy(fromAnswer, list.sort) : fromAnswer;
  const pick = usePick(def, rows);
  if (def.quiet && c.results && !rows.length && !list.q && !list.offset) return null;
  const controls = (c.draw.search || list.n) ? (
    <div className="table-controls small">
      {c.draw.search && <input type="search" aria-label="Search its rows" placeholder="Search" value={list.q}
        onChange={(e) => list.setQ(e.target.value)} />}
      {list.n && <span className="table-pages">
        <Button variant="ghost" disabled={!list.offset} onClick={() => list.setOffset(Math.max(0, list.offset - list.n!))}>Earlier</Button>
        <span className="muted">{rows.length ? `${list.offset + 1} to ${list.offset + rows.length}${typeof main?.total === "number" && main.total > list.offset + rows.length ? ` of ${main.total}` : ""}` : "none"}</span>
        <Button variant="ghost" disabled={rows.length < list.n} onClick={() => list.setOffset(list.offset + list.n!)}>Later</Button>
        {list.sizes && <Select aria-label="Rows a page" value={String(list.n)} onChange={(e) => list.setSize(+e.target.value)}
          options={list.sizes.map((x) => ({ value: String(x), label: `${x} a page` }))} />}
      </span>}
    </div>
  ) : null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c} controls={controls}>
      {(fit) => {
        const typed = new Map(((main?.columns || []) as { name: string; type?: string }[]).map((x) => [x.name, x.type]));
        // (tiny: the table as its count, a stat tile; a row's own words are a wider panel's)
        if (fit === "tiny" && rows.length > 1 && !def.repeat) {
          return <div data-fit="tiny" title={`${rows.length} rows: wider, the panel draws them`}>
            <StatTiles rows={[{ value: rows.length, label: String(c.draw.noun || "rows") }]} value="value" label="label" /></div>;
        }
        const all: ColumnDef[] = (Array.isArray(c.draw.columns) && c.draw.columns.length
          ? restOf(c.draw.columns.map((x: any) => (typeof x === "string" ? { name: x } : x)), columns) : columns.map((n) => ({ name: n })))
          .map((x: ColumnDef) => (x.format ? x : typed.get(x.name) === "series" ? { ...x, format: "sparkline" }   // (a series cell)
            : typed.get(x.name) === "time" ? { ...x, format: "time" } : x));                       // (a moment: a time, not 1,796,039,255)
        const cols = fit === "whole" ? all : keyColumns(all, typed, c.draw.keys, rows);
        const dropped = all.length - cols.length;
        const h: Row = rowsOf(head).rows[0] || {};
        const key = c.draw.key ? h[c.draw.key] : undefined;
        const keyList = typeof key === "string" ? (() => { try { return JSON.parse(key); } catch { return [key]; } })() : key;
        const by = Array.isArray(c.draw.group) ? c.draw.group.map(String) : typeof c.draw.group === "string" ? c.draw.group.split(",").map((x: string) => x.trim()) : [];
        const grouping = by.length ? { by, head: c.draw.group_head, folded: c.draw.folded === true, totals: c.draw.totals === true ? true
          : Array.isArray(c.draw.totals) ? c.draw.totals.map(String) : typeof c.draw.totals === "string" ? c.draw.totals.split(",").map((x: string) => x.trim()) : undefined } : undefined;
        return (
          <>
            {c.draw.key && head && (
              <p className="table-key" data-key>
                <span className="table-key-name">key</span>{" "}
                {Array.isArray(keyList) && keyList.length ? keyList.map((k: string) => <code key={k} className="table-key-field">{k}</code>)
                  : <span>each event's own item</span>}
              </p>
            )}
            {c.draw.caption && head && (() => {             // said only when its row has every {column}: never a template
              const t = fill(String(c.draw.caption), h);
              return t ? <p className="table-caption muted" data-caption>{t}</p> : null;
            })()}
            {perRow(def, rows, (rs) => (
              <TableView columns={cols} rows={rs} emphasis={c.draw.emphasis} caption={def.title || c.preset?.title || "a table"}
                cut={cutOf(c.draw.cut, h)}
                empty={c.draw.empty} pick={pick} sort={list.sort} onSort={list.onSort} flex={c.draw.flex} group={grouping}
                ctx={{ answers: c.by, join: c.draw.join, answer: c.draw.answer, answered: () => setAnswered((n) => n + 1) }} />
            ))}
            {dropped > 0 && <p className="small muted table-narrow" data-fit="narrow"
              title={all.filter((x) => !cols.includes(x)).map((x) => x.title || x.name).join(", ")}>
              {dropped} more column{dropped === 1 ? "" : "s"} when wider</p>}
            {list.show && main?.hidden?.n > 0 && <FinishedNote n={main!.hidden.n} states={main!.hidden.states || []} onShow={list.show} />}
          </>
        );
      }}
    </Framed>
  );
}

/** C2's tiles from series answers (S1, each series' last): a tile a series of every query that answers series, in
 *  order, its label the entry's `name` (a query of one series) or the series' own, its value the last it read, its
 *  unit the series'. None: no query answers series (its tiles are the rows of `draw.rows`' query, or the first's). */
function seriesTiles(def: PanelDef, results: Result[] | undefined, reduce?: string): Row[] | null {
  const asked = (results || []).filter((r) => Array.isArray(r.series));
  if (!asked.length) return null;
  const drawnBy: Drawn[] = entries(def.query).map((e, i) => ({ id: String(e.id ?? i), kind: e.kind, role: e.role, unit: e.unit, name: e.name }));
  return seriesOf(asked, drawnBy, new Set()).map((s) => {
    const read = s.values.filter((v): v is number => v != null && Number.isFinite(v));
    const value = reduced(read, reduce);             // its last, or (reduce) its avg, min, max or sum over the window
    return { label: s.name, value, unit: s.unit || undefined, spark: s.values };      // (its values: a spark's)
  });
}

/** One series asked in PromQL, which no model names (its name the expression or its labels): its legend drawn, so the
 *  chart says what its line is (a model query's one series is the part its title names). */
function oneUnnamed(series: unknown[], results: Result[] | undefined): boolean {
  return series.length === 1 && (results || []).some((r: any) => r?.meta?.source === "promql");
}

/** Whether a query's tile is its count of rows (`count`: true, every query; or a list of query ids). */
const isCounted = (count: unknown, id: string) => count === true || (Array.isArray(count) && count.map(String).includes(id));

/** C2's tiles from table answers, each normalized to `value`, `label`, `href` and `group` (its own columns kept for
 *  `of`, `cap` and `segments`): with `rows`, that query's rows alone; else every query's in order, a query counted
 *  (`count`) one tile, its number how many rows it answers, its words the entry's `name`, its link the entry's `href`;
 *  a query's `group` heads its tiles. */
function tableTiles(def: PanelDef, c: ReturnType<typeof useComponent>): Row[] {
  const d = c.draw;
  // `label`: a column, or a list of them, the first with words (a materialization's title, else its name)
  const labelled = (row: Row, label?: string) => {
    const ls: string[] = Array.isArray(d.label) ? d.label.map(String) : d.label ? [String(d.label)] : label ? [label] : [];
    return ls.length ? ls.map((l) => row[l]).find((v) => v != null && v !== "") : undefined;
  };
  const one = (row: Row, cols: string[], e: Record<string, any>, label?: string): Row => ({
    ...row, value: row[d.value || cols[cols.length - 1]], label: labelled(row, label),
    href: d.href ? row[d.href] : e.href, group: (d.group ? row[d.group] : undefined) ?? e.group,
  });
  if (d.rows) { const { columns, rows } = rowsOf(c.by.get(String(d.rows))); return rows.map((r) => one(r, columns, {})); }
  return entries(def.query).flatMap((e, i) => {
    const id = String(e.id ?? i), r = c.by.get(id);
    if (!r) return [];
    if (isCounted(d.count, id)) return [{ label: String(e.name ?? id), value: Array.isArray(r.rows) ? r.rows.length : null, href: e.href, group: e.group }];
    const { columns, rows } = rowsOf(r);
    const own = isTable(r) ? statOf(r, d) : null;           // (the pivot rule: its words the first text column)
    return rows.map((row) => one(row, columns, e, own?.label));
  });
}

function StatFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const { scope } = useAddress();
  const series = c.draw.rows || c.draw.count ? null : seriesTiles(def, c.results, c.draw.reduce);
  const rows = series || (c.results ? tableTiles(def, c) : []);
  const first = !series && !c.draw.count ? rowsResult(c) : undefined;
  const assumed = first && isTable(first) ? statOf(first, c.draw) : null;
  const pick = usePick(def, rows);
  const left = c.draw.hide_zero ? rows.filter((r) => r.value != null && r.value !== "" && Number(r.value) !== 0) : rows;
  if (def.quiet && c.results && !left.length) return null;              // (quiet: nothing to say, not drawn)
  // (a counted query's href is an address, or a dashboard's name at the page's system)
  const to = statHref(c.draw.to || (c.draw.count ? "dashboard" : undefined), scope, scopeHref);
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {(fit) => {
        if (!rows.length) return <p className="muted">{c.draw.empty || "Nothing to show."}</p>;
        // (tiny: a tile its number and words alone, no sparkline under it)
        return <>{perRow(def, rows, (rs) => <StatTiles rows={rs} value="value" label={series || c.draw.label || c.draw.count || assumed?.label ? "label" : undefined}
          unit={c.draw.unit} format={c.draw.format} href="href" to={to} pick={pick} of={c.draw.of}
          group={rows.some((r) => r.group != null) ? "group" : undefined} hideZero={!!c.draw.hide_zero}
          cap={c.draw.cap} segments={c.draw.segments} empty={c.draw.empty}
          spark={c.draw.spark == null || c.draw.spark === false || fit === "tiny" ? undefined : series ? "spark" : String(c.draw.spark)} />)}<Assumed words={assumed?.assumed} /></>;
      }}
    </Framed>
  );
}

function BarsFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const main = rowsResult(c);
  const range = Array.isArray(c.draw.range) && c.draw.range.length === 2 ? c.draw.range as [string, string] : undefined;
  // the pivot rule: its category the first text column, its length the first number, the other numbers beside it
  const b = main && !main.error && (isTable(main) || isSeries(main)) ? barsOf(main, range ? { ...c.draw, value: range[0] } : c.draw)
    : { rows: rowsOf(main).rows, category: c.draw.category || rowsOf(main).columns[0], value: c.draw.value, beside: undefined, assumed: "" };
  const sort = c.draw.sort === "value-desc" ? -1 : c.draw.sort === "value-asc" ? 1 : 0;
  const by = range ? range[0] : b.value;
  const rows = sort && by ? [...b.rows].sort((x, y) => sort * ((Number(x[by]) || 0) - (Number(y[by]) || 0))) : b.rows;
  const pick = usePick(def, rows);
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {(fit) => {
        if (!rows.length) return <p className="muted">{c.draw.empty || "Nothing to show."}</p>;
        // (narrow: each bar its length alone, the numbers beside it a wider panel's)
        return <>{perRow(def, rows, (rs) => <BarsView rows={rs} category={b.category} value={range ? c.draw.value : b.value} format={c.draw.format}
          range={range} mark={typeof c.draw.mark === "string" ? c.draw.mark : undefined}
          columns={fit !== "whole" ? undefined : c.draw.columns ?? (b.beside?.length ? [b.value!, ...b.beside] : undefined)} hover={c.draw.hover} pick={pick} />)}
          <Assumed words={range ? undefined : b.assumed} /></>;
      }}
    </Framed>
  );
}

const STRIP = 80;          // a spans panel this tall or less (draw: {height: PX}) is a strip: its lanes one row of ticks

function SpansFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const { rows } = rowsOf(rowsResult(c));
  const pick = usePick(def, rows);
  const brush = useBrush(def);
  const window = useWindow();
  const shared = def.axis === "share";
  const hover = useHovered();
  const me = `spans:${def.id}`;
  const steps = useMomentSteps(def, rows);
  const d = c.draw;
  const lane = d.lane && typeof d.lane === "object" ? d.lane : d.lane != null ? { column: String(d.lane) } : null;
  const lanes: string[] | undefined = Array.isArray(d.lanes) ? d.lanes.map(String) : typeof d.lanes === "string" ? d.lanes.split(",").map((x: string) => x.trim()) : undefined;
  if (def.quiet && c.results && !rows.length) return null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => <>{(rows.length || (lane && lanes?.length) ? perRow(def, rows, (rs) => <SpansView rows={rs} start={d.start || "start"} end={d.end || "end"} label={d.label ?? (rows[0] && "label" in rows[0] ? "label" : undefined)}
        strip={Number(d.height) > 0 && Number(d.height) < STRIP ? Number(d.height) : undefined}
        lane={lane?.column} laneLink={!!lane?.link} lanes={lanes} stillOpen={d.still_open} showNow={!!d.now} labelAt={d.label_at}
        emphasis={d.emphasis} hover={d.hover} now={nowS()} pick={pick}
        range={d.range === "window" || (shared && d.range !== "spans") ? window : undefined} shared={shared}
        onBrush={brush.onBrush} selected={brush.selected} onClear={brush.clear}
        hovered={shared && hover.t != null ? hover.t : steps?.at ?? undefined} onHover={shared ? (t) => hover.set(t, me) : undefined} />)
        : <p className="muted">{d.empty || "Nothing to show."}</p>)}
      {steps && rows.length > 0 && <MomentSteps steps={steps} />}</>}
    </Framed>
  );
}

/** The page's window as times: from `seconds` before the moment shown (or now) to it. */
function useWindow(): [number, number] {
  const { seconds, at, first } = useTime();
  const until = at ?? Math.floor(nowS());
  return [first != null && first < until ? first : until - seconds, until];
}

/** A table answer's first row (a band's, an empty's head), or a series answer's last value as `value`. */
function firstRow(r: Result | undefined): Row | null {
  if (!r || r.error) return null;
  if (Array.isArray(r.series)) {
    const s: any = r.series[0];
    const vs = (s?.values || []).filter((v: unknown) => v != null);
    return s ? { value: vs.length ? Number(vs[vs.length - 1]) : null, ...(s.band ? { lo: s.band.lo, hi: s.band.hi } : {}) } : null;
  }
  return rowsOf(r).rows[0] || null;
}

const num = (v: unknown): number | null => (v == null || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));

/** C3: the Time chart over its queries' series (each entry's `kind`, `role`, `unit` and `name` how it is drawn), the
 *  queries its `band`, `marks`, `u.effort`, `exclude` and `empty` name read as their rows, not drawn as lines. */
function TimeChartFrame({ def: declared, every, refreshKey, tools }: FrameProps) {
  const def = declared.fit == null ? { ...declared, fit: true } : declared;      // as tall as its panes, unless told
  const c = useComponent(def, every, refreshKey);
  const window = useWindow();
  const brush = useBrush(def);
  const hover = useHovered();
  const shared = def.axis === "share";
  const me = `time-chart:${def.id}`;
  const navigate = useNavigate();
  const { bound } = useScope();
  const d = c.draw;
  const drawnBy: Drawn[] = entries(def.query).map((e, i) => ({ id: String(e.id ?? i), kind: e.kind, role: e.role, unit: e.unit, name: e.name }));
  const asQuery = (v: unknown) => (v != null && typeof v === "object" ? (v as any).query : undefined);
  const empty = d.empty && typeof d.empty === "object" ? d.empty : d.empty != null ? { say: String(d.empty) } : null;
  // (marks: one query or several, each's rows marked; range: {query}, the times one's rows cover)
  const markIds: string[] = d.marks?.query == null ? [] : (Array.isArray(d.marks.query) ? d.marks.query : [d.marks.query]).map(String);
  const used = new Set([asQuery(d.band), ...markIds, d.u?.effort, asQuery(d.exclude), empty?.head, asQuery(d.range)].filter(Boolean).map(String));
  // the pivot rule: a table with a time column drawn as series (X its time, a series each number, or each value of a
  // text column); a setpoint's one row (an entry with a role) read as seriesOf reads it
  const roled = new Set(drawnBy.filter((x) => x.role).map((x) => x.id));
  const pivots = (c.results || []).map((r) => (isTable(r) && !used.has(String(r.id)) && !roled.has(String(r.id)) ? timeSeriesOf(r) : null));
  const results = (c.results || []).map((r, i) => pivots[i]?.result ?? r);
  const assumed = pivots.map((x) => x?.assumed).filter(Boolean).join(" · ");
  const asked = bucketed(seriesOf(results, drawnBy, used, window), Number(d.bucket) || 0);
  const coarse = Number(d.coarsen) > 0 ? coarsened(asked, Number(d.coarsen)) : { series: asked, k: 1 };
  const series = coarse.series;
  const stepOf = (s: { times: number[] }) => (s.times.length > 1 ? s.times[1] - s.times[0] : 0);
  const picks = usePick(def, []);
  // (quiet: nothing to say, not drawn; a response says nothing while its y has no reading: r and u alone are flat)
  const said = d.mode === "response" && series.some((s) => s.role === "y") ? series.filter((s) => s.role === "y") : series;
  if (def.quiet && c.results && !said.some((s) => s.values.some((v) => v != null))) return null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {(fit) => {
        if (!series.some((s) => s.values.some((v) => v != null))) {          // not measurable yet: said, never failing
          const head = empty?.head ? firstRow(c.by.get(String(empty.head))) || {} : {};
          const row = bound.row?.values?.[0];
          const words = empty?.say ? filledIn(empty.say, { ...(row != null ? { row } : {}), ...head }, (_k, v) => String(v ?? "")) : "";
          // (else the answer's own words for why it has none: a materialization's states undeclared, none in the window)
          const own = !words ? String((c.results || []).map((r: any) => r?.empty).find((x) => typeof x === "string" && x) || "") : "";
          return (
            // (no reading in the window: said in one line under its title, never an empty axis or a box of words)
            <div className="tc-empty" data-empty>
              <p className="small muted">{own ? `${own[0].toUpperCase()}${own.slice(1)}${/[.!?]$/.test(own) ? "" : "."}`
                : !words ? "Not measurable yet: no reading in this window."
                : /^not measurable yet/i.test(words) ? words : `Not measurable yet: ${words}`}</p>
            </div>
          );
        }
        // (narrow: a sparkline a series beside its last value, as Tufte's; a response's y, r and u each its own line)
        if (fit !== "whole") return <SparkRows series={said} />;
        let band: Band | null = null;
        if (d.band && typeof d.band === "object") {
          const b = d.band;
          const row = b.query != null ? firstRow(c.by.get(String(b.query))) : null;
          const two = Array.isArray(b.values) && b.values.length === 2 ? b.values.map(num) : null;
          band = { value: num(b.value) ?? (row ? num(row.value ?? row.setpoint ?? Object.values(row).find((v) => num(v) != null)) : null),
            lo: two ? two[0] : row ? num(row.lo) : null, hi: two ? two[1] : row ? num(row.hi) : null, pane: b.on != null ? String(b.on) : b.query != null ? undefined : undefined,
            ...(b.label != null ? { label: String(b.label) } : {}) };
          if (two) band.value = null;
        }
        const markRows = markIds.flatMap((id) => rowsOf(c.by.get(id)).rows);
        const labels: string[] = Array.isArray(d.marks?.label) ? d.marks.label.map(String) : [String(d.marks?.label || "label")];
        const markWords = (r: Row) => { const k = labels.find((x) => r[x] != null && r[x] !== ""); return k != null ? String(r[k]) : undefined; };
        const lit = (r: Row) => !!d.marks?.emphasis && !!r[d.marks.emphasis] && r[d.marks.emphasis] !== "0" && r[d.marks.emphasis] !== "false";
        const marks: Mark[] = markRows.filter((r) => num(r.time ?? r.start) != null).map((r) => ({ time: Number(r.time ?? r.start), label: markWords(r), row: r, lit: lit(r) }))
          .sort((a, b) => Number(!!b.lit) - Number(!!a.lit));    // (a bad event's words first: never crowded out by the moves')
        // (range: {query: ID}: the times that query's rows cover, as a Spans panel of them draws its own: range: spans)
        const covered = asQuery(d.range) != null ? coverOf(rowsOf(c.by.get(String(asQuery(d.range)))).rows, nowS()) : null;
        const effort: Span[] | undefined = d.u?.effort != null ? rowsOf(c.by.get(String(d.u.effort))).rows
          .map((r) => ({ start: Number(r.start ?? r.started), end: num(r.end ?? r.ended) })).filter((s) => Number.isFinite(s.start)) : undefined;
        const ex = d.exclude && typeof d.exclude === "object" ? {
          first: num(d.exclude.first) ?? undefined, say: d.exclude.say,
          at: d.exclude.query != null ? rowsOf(c.by.get(String(d.exclude.query))).rows.map((r) => num(r.time)).filter((t): t is number => t != null) : undefined,
        } : undefined;
        const click = def.on?.click;
        const merged = coarse.k > 1 && series[0] ? (
          <p className="small muted tc-coarse" data-coarsened={coarse.k}>
            each point {dur(stepOf(series[0]))}: {coarse.k} of the query's steps merged, at most {Number(d.coarsen)} drawn
          </p>) : null;
        return (<>
          <TimeChartView series={series} window={covered || window} mode={d.mode} split={d.split} style={d.style} range={covered ? undefined : d.range} styles={d.series}
            stack={d.stack} nulls={d.nulls} points={d.points} width={typeof d.width === "number" ? d.width : undefined}
            legend={d.legend ?? (oneUnnamed(series, c.results) ? "below" : undefined)} y={d.y} band={band} marks={marks} delta={!!d.marks?.delta} limits={d.limits} exclude={ex}
            effort={effort} label={def.title || c.preset?.title || "Time chart"} now={nowS()} shared={shared}
            hovered={shared ? hover.t : undefined} onHover={shared ? (t) => hover.set(t, me) : undefined}
            onBrush={brush.onBrush} selected={brush.selected} onClear={brush.clear}
            onMark={click === "link" ? (m) => { const id = m.row.id; if (id) navigate(itemHref(String(id))); } : undefined}
            pick={click && typeof click === "object" ? picks : undefined} />
          {merged}
          <Assumed words={assumed} />
        </>);
      }}
    </Framed>
  );
}

const SPARKS = 8;                                  // a narrow time chart's lines, at most (then "and N more")

/** C3 narrow (Design Bible §5.7): each series a row of its name, its sparkline over the window (its goal's band shaded,
 *  when it has one) and its last value with its unit; ink only, no axis. */
function SparkRows({ series }: { series: TSeries[] }) {
  const w = useContext(PanelWidth) ?? 300;
  const shown = series.filter((s) => s.values.some((v) => v != null)).slice(0, SPARKS);
  const more = series.length - shown.length;
  const sw = Math.max(48, Math.min(220, w - 170));
  return (
    <div className="spark-rows" data-fit="narrow">
      {shown.map((s, i) => {
        const pts = s.times.map((t, j) => [t, s.values[j]] as [number, number | null]).filter((p): p is [number, number] => p[1] != null);
        const last = pts.length ? pts[pts.length - 1][1] : null;
        return (
          <div key={`${s.query}:${s.at}:${i}`} className="spark-row">
            <span className="spark-name" title={s.how || s.name}>{s.name}</span>
            {pts.length > 1 ? <Spark points={pts} w={sw} h={22} allowed={s.band ? { lo: s.band.lo, hi: s.band.hi } : undefined} />
              : <span className="muted small">one reading</span>}
            <span className="spark-last">{last == null ? "–" : fmt(last)}{s.unit ? <span className="muted"> {s.unit}</span> : null}</span>
          </div>
        );
      })}
      {more > 0 && <p className="small muted">and {more} more when wider</p>}
    </div>
  );
}

/** C8: a text its query answers, or with `draw: {text}` the panel's own words (a note: asks nothing). */
function DocumentFrame(p: FrameProps) {
  const { bound } = useScope();
  const text = (p.def.draw as any)?.text;
  if (typeof text === "string") return <DocumentWritten {...p} text={text} />;
  // (as a Log and a Transcript: while a variable its model query names has none chosen, it asks nothing and waits,
  //  saying its empty words: a run's log before a run is chosen)
  const q = p.def.query && typeof p.def.query === "object" && !Array.isArray(p.def.query) ? p.def.query as Record<string, any> : {};
  const waiting = typeof q.model === "string" ? named(q.model, Object.keys(bound), "model").filter((n) => !bound[n]?.values.length) : [];
  if (!waiting.length) return <DocumentAsked {...p} />;
  if (p.def.quiet) return null;
  return (
    <PanelFrame panel={{ ...asQueryPanel(p.def), title: p.def.title ?? "", note: p.def.note }} tools={p.tools} className="panel-kind-document">
      <p className="muted">{(p.def.draw as any)?.empty || `Nothing chosen yet: ${waiting.map((n) => `$${n}`).join(", ")}.`}</p>
    </PanelFrame>
  );
}

function DocumentWritten({ def, tools, text }: FrameProps & { text: string }) {
  const d: Record<string, any> = def.draw || {};
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title ?? "", note: def.note }} tools={tools} className="panel-kind-document">
      <DocumentView text={text} format={d.format || "markdown"} fold={d.fold} lines={typeof d.lines === "number" ? d.lines : undefined} />
    </PanelFrame>
  );
}

function DocumentAsked({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const diff = c.draw.diff && typeof c.draw.diff === "object" ? c.draw.diff : null;
  if (def.quiet && c.results && !rowsOf(rowsResult(c)).rows.length) return null;   // (quiet: nothing to say, not drawn)
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => {
        const { columns, rows } = rowsOf(rowsResult(c));
        if (!rows.length) return <p className="muted">{c.draw.empty || "Nothing to show."}</p>;
        const col = c.draw.column || columns[0];
        // diff: {against}: a second query's text (by its id), else a field of the same row; nothing there: all added
        const otherOf = (r: Row) => {
          if (!diff?.against) return undefined;
          const other = c.by.get(String(diff.against));
          if (other && other !== rowsResult(c)) { const o = rowsOf(other); return o.rows.length ? o.rows[0][c.draw.column || o.columns[0]] ?? "" : ""; }
          return r[String(diff.against)] ?? "";
        };
        // (its format: the one its draw names, else its answer's own: a definition is YAML, drawn as its part's page draws it)
        const format = String(docDraw(c.draw, rowsResult(c) as Result | undefined).format || "markdown");
        // (an answer of a row's fields, `as document` on rows: a datasheet's to draw, C19, a name and its value a line)
        if (format === "fields") return perRow(def, def.repeat === "row" ? rows : rows.slice(0, 1),
          (rs) => <Datasheet columns={(rowsResult(c)?.columns || []) as SheetColumn[]} rows={rs} draw={{ ...c.draw, arrange: "list" }} />);
        return perRow(def, def.repeat === "row" ? rows : rows.slice(0, 1),
          (rs) => <DocumentView text={rs[0][col]} format={format} fold={c.draw.fold}
            against={otherOf(rs[0])} context={diff?.context} lines={typeof c.draw.lines === "number" ? c.draw.lines : undefined} />);
      }}
    </Framed>
  );
}

/** C19, the Datasheet: one thing (or each of several, per item) drawn by its attributes, its answer's columns carrying
 *  their facts; a page's head with `crumbs` or `heading`; a materialization's schema a few words a field. */
function DatasheetFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const crumbs = useCrumbs();
  const answer = rowsResult(c) as (Result & { heads?: SheetHead[]; of?: string; total?: number; shape?: string }) | undefined;
  const { rows } = rowsOf(answer);
  const pick = usePick(def, rows);
  if (def.quiet && c.results && !rows.length) return null;   // (quiet: nothing to say, not drawn)
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => {
        const fieldCols = Array.isArray(c.draw.columns)
          ? c.draw.columns.map((x: any) => (typeof x === "string" ? { name: x } : x)) as ColumnDef[] : undefined;
        const head = (c.draw.crumbs || c.draw.heading) && rows.length
          ? { crumbs: c.draw.crumbs ? crumbs(headWord(c.draw.kind, rows[0], "kind"), headWord(c.draw.name, rows[0], "name")) : [],
              kind: c.draw.kind, name: c.draw.name, trail: !!c.draw.trail,
              level: typeof c.draw.heading === "number" ? c.draw.heading : undefined,
              columns: fieldCols, under: typeof c.draw.under === "string" ? c.draw.under : undefined } : undefined;
        const of = answer?.shape === "schema" ? "fields" : answer?.of;
        const cols = (answer?.columns || []) as SheetColumn[];
        // (a schema: every field; several things, per item: each its own, one under another; else the first row's thing,
        //  or with repeat: row each row's)
        if (of === "fields" || (answer?.heads?.length ?? 0) > 1)
          return <Datasheet columns={cols} rows={rows} heads={answer?.heads} of={of} total={answer?.total} draw={c.draw} pick={pick} />;
        return perRow(def, def.repeat === "row" ? rows : rows.slice(0, 1),
          (rs) => <Datasheet columns={cols} rows={rs} heads={def.repeat === "row" ? undefined : answer?.heads} of={of}
            draw={c.draw} head={head && { ...head, crumbs: head.crumbs }} pick={pick} />);
      }}
    </Framed>
  );
}

/** A page head's breadcrumbs from the page's address (system path / kind / name: the owner's rule, the same on every
 *  page): each system from the top level down to the one the address is in, then the kind word (its list's page where
 *  it has one) and the name. */
function useCrumbs(): (kind: string, name: string) => Crumb[] {
  const { at, scope, table } = useAddress();
  const { status } = useStatus();
  return (kind, name) => {
    const chain: string[] = [];
    for (let s: string | null = scope; s != null && table?.scopes[s] && !chain.includes(s); s = table.scopes[s].within) chain.unshift(s);
    if (!chain.length || chain[0] !== "") chain.unshift("");
    const out: Crumb[] = chain.map((s) => ({ text: s ? table?.scopes[s]?.name || s : status?.name || "everything", to: scopeHref(s, "overview") }));
    const kindTo = !at ? undefined : at.kind === "item" ? materializationHref(at.name, "", scope)
      : at.kind === "agent" ? scopeHref(scope, "agents") : at.kind === "goal" ? scopeHref(scope, "goals") : undefined;
    if (kind) out.push({ text: kind, to: kindTo });
    if (name) out.push({ text: name });
    return out;
  };
}

/** C7's filter bar (B8): what its `filter` names, each a word the query is asked again with: the query box (the events
 *  language, its words added to the query's; a model query's: a `where` step), unexplained only, the scope's words (the
 *  variables and words the query is asked with, said), and show runs (alike events in a row folded, or each shown). */
function useLogFilter(draw: Record<string, any>) {
  const has = new Set<string>(Array.isArray(draw.filter) ? draw.filter.map(String) : []);
  const [typed, setTyped] = useState("");
  const [text, setText] = useState("");
  const [unexplained, setUnexplained] = useState(false);
  const [runs, setRuns] = useState<boolean>(!!draw.fold);
  return { has, typed, setTyped, text, apply: () => setText(typed.trim()), unexplained, setUnexplained, runs, setRuns };
}

function LogFilterBar({ f, scope, model }: { f: ReturnType<typeof useLogFilter>; scope: string[]; model: boolean }) {
  if (!f.has.size) return null;
  return (
    <form className="log-filter small" data-filter onSubmit={(e) => { e.preventDefault(); f.apply(); }}>
      {f.has.has("query") && (
        <input type="search" className="mono" aria-label={model ? "Filter its events: a where of the model query" : "Filter its events: the event query"}
          placeholder={model ? "where type = …" : "and data.state == 'running'"} value={f.typed}
          onChange={(e) => f.setTyped(e.target.value)} onBlur={f.apply} data-filter-query />
      )}
      {f.has.has("unexplained") && (
        <label><input type="checkbox" checked={f.unexplained} onChange={(e) => f.setUnexplained(e.target.checked)} data-filter-unexplained />
          {" "}unexplained only</label>
      )}
      {f.has.has("runs") && (
        <label><input type="checkbox" checked={f.runs} onChange={(e) => f.setRuns(e.target.checked)} data-filter-runs />
          {" "}show runs</label>
      )}
      {f.has.has("scope") && <span className="muted" data-filter-scope>{scope.length ? `scope: ${scope.join(" · ")}` : "scope: everything recorded"}</span>}
    </form>
  );
}

/** A model query's text with a log's filter's steps added before its `| as log` (or at its end). */
const withSteps = (text: string, steps: string[]) => {
  if (!steps.length) return text;
  const m = /\|\s*as\s+log\s*$/.exec(text);
  const add = steps.map((s) => ` | ${s}`).join("");
  return m ? `${text.slice(0, m.index).trimEnd()}${add} ${text.slice(m.index)}` : `${text}${add}`;
};

/** C7: the record's events, newest first, as its query finds them: an event query (`{events: QUERY}`, the third
 *  source, the record itself: the Design Bible D3) asked of GET /api/events by the panel, or a model query's `as log`
 *  (`… | items | where id = $item | events`) asked of /api/query; either handed to the log. The dashboard's variables
 *  its query names are sent with it (`vars`: each `$NAME` a value of the query's parse, never text written in); while
 *  one has no value it asks nothing. `filter`: the filter bar; `changes`: each event with the move and the field
 *  changes it made (an item's history: a model query of one item's events carries them); `live: true`: asked again
 *  every few seconds (B11). */
function LogFrame(p: FrameProps) {
  const q = p.def.query && typeof p.def.query === "object" && !Array.isArray(p.def.query) ? p.def.query : {};
  return q.model ? <ModelLogFrame {...p} />
    : (p.def.draw as any)?.address && typeof q.events === "string" ? <AddressedEventLog {...p} /> : <EventLogFrame {...p} />;
}

/** The scope's words a log's query is asked with: each variable it names with its value, and its own words. */
function scopeWords(text: unknown, source: string, bound: Record<string, { values: string[] }>, q: Record<string, any>): string[] {
  const out = named(text, Object.keys(bound), source).map((n) => `${n} ${bound[n]?.values.join(", ") || "none"}`);
  for (const k of ["item", "system", "match"]) if (q[k] != null) out.push(`${k} ${q[k]}`);
  return out;
}

/** C7's `page` (B8): `n` events a page, past the newest `offset`, each a word its query is asked again with (an event
 *  query's `n` and `offset`; a model query's page words `n` and `offset`). */
function useLogPage(draw: Record<string, any>) {
  const n = Number(draw.page) > 0 ? Math.min(500, Math.floor(Number(draw.page))) : null;
  const [offset, setOffset] = useState(0);
  return { n, offset, setOffset, words: n ? { n, offset } : undefined };
}

function LogPager({ page, total, shown }: { page: ReturnType<typeof useLogPage>; total?: number; shown: number }) {
  if (!page.n || total == null || (total <= page.n && !page.offset)) return null;
  return <div data-log-pager><Pager total={total} offset={page.offset} shown={shown} size={page.n} what="events, newest first"
    onPage={(p) => page.setOffset(Math.max(0, (p - 1) * page.n!))} /></div>;
}

function LogBody({ def, evs, total, f, changes, empty, page, head }: {
  def: PanelDef; evs: RecordEvent[] | undefined; total?: number; f: ReturnType<typeof useLogFilter>; changes: boolean; empty?: string;
  page: ReturnType<typeof useLogPage>; head?: { transcript_events?: number; rollup?: unknown };
}) {
  const draw: Record<string, any> = def.draw || {};
  if (!evs) return <Loading />;
  if (!evs.length && !page.offset) return <p className="muted">{empty || draw.empty || "No events found."}</p>;
  const fold = f.has.has("runs") ? f.runs : !!draw.fold;
  const shown = page.n ? <LogPager page={page} total={total} shown={evs.length} />
    : total != null && total > evs.length ? <p className="small muted" data-log-total>{evs.length} of {total} shown</p> : null;
  const work = evs.some((e: any) => e.row);          // a work log (several items' events, a session and a run a row each)
  // (`changes` is one item's history: several items' events, which a history would draw as one item's, stay a table)
  const one = new Set(evs.map((e) => e.item)).size <= 1;
  if (changes && (work || (one && evs.some((e: any) => "changes" in e || "move" in e)))) {
    const log: LogEntry[] = [...evs].sort((a, b) => b.time - a.time || (b.seq ?? 0) - (a.seq ?? 0))
      .map((e: any) => ({ event: e, move: e.move || undefined, changes: e.changes || [], refused: e.refused }));
    const id = (evs.find((e: any) => e.item && (!work || e.via === "itself")) || evs.find((e) => e.item))?.item;
    const open: Record<string, string> = draw.open && typeof draw.open === "object" ? draw.open : {};
    const opened = Object.keys(open).length ? (e: any) => <Opened e={e} how={open[e.row]} /> : undefined;
    return <div data-changes data-work={work ? "" : undefined}>
      <ItemHistory d={{ id, materialization: id ? String(id).split("/")[0] : undefined, ...(head || {}) }} log={log}
        pager={shown} opened={opened} order={draw.order === "oldest" ? "oldest" : "newest"} via={work} /></div>;
  }
  return <>{shown}<EventsTable events={evs} fold={fold} compact={!!draw.compact} caption={def.title || "Events, the latest recorded first"} /></>;
}

/** C7's `open` (docs/stories/04-item-work-log.md gap 5): a work log's session row opened in place to its conversation,
 *  drawn by the Transcript's own code (C18), and a run's row to its log's end (C8's log-tail), each asked by the panel as
 *  a model query of that one row (`$row` bound to its id), never fetched by the component that draws it. */
function Opened({ e, how }: { e: any; how?: string }) {
  if (!how) return <p className="muted small">Nothing opens here: its page has it (<Link to={itemHref(String(e.item))}>open it</Link>).</p>;
  return <RowScope row={String(e.item)}>{how === "transcript" ? <OpenedTranscript id={String(e.item)} />
    : <OpenedLog id={String(e.item)} />}</RowScope>;
}

const OPENED_TRANSCRIPT = "all | sessions | where id = $row | events | as log";
const OPENED_LOG = "all | item $row | items | show log | as document";

function OpenedTranscript({ id }: { id: string }) {
  const def = useMemo<PanelDef>(() => ({ panel: "transcript", id: `opened-${id}`, query: { model: OPENED_TRANSCRIPT },
    draw: { fold: { tools: "line", thinking: "folded" }, cut: 6, controls: ["expand", "thinking"] } }), [id]);
  const c = useComponent(def, null);
  const got = rowsResult(c) as unknown as TranscriptAnswer | undefined;
  return <div data-opened-transcript>
    {c.error && !got ? <p className="note lvl-error">{c.error.message}</p>
      : (got as any)?.error ? <p className="note lvl-error">{(got as any).error}</p>
      : !got ? <Loading /> : <Transcript answer={got} options={def.draw as any} />}
    <p className="small"><Link to={itemHref(id)}>Open the session's page</Link></p>
  </div>;
}

function OpenedLog({ id }: { id: string }) {
  const def = useMemo<PanelDef>(() => ({ panel: "document", id: `opened-${id}`, query: { model: OPENED_LOG } }), [id]);
  const c = useComponent(def, null);
  const got = rowsResult(c) as any;
  const text = got?.value?.log;
  return <div data-opened-log>
    {c.error && !got ? <p className="note lvl-error">{c.error.message}</p>
      : got?.error ? <p className="note lvl-error">{got.error}</p>
      : !got ? <Loading /> : text ? <DocumentView text={text} format="log-tail" lines={15} />
      : <p className="muted small">No log kept for this run, and it said nothing.</p>}
    <p className="small"><Link to={itemHref(id)}>Open the run's page</Link></p>
  </div>;
}

function EventLogFrame({ def, every, refreshKey, tools }: FrameProps) {
  const { bound } = useScope();
  const draw: Record<string, any> = def.draw || {};
  const f = useLogFilter(draw);
  const page = useLogPage(draw);
  const q = def.query && typeof def.query === "object" && !Array.isArray(def.query) ? def.query : {};
  // (events: "": no query of its own, the record's newest events, the agents' runs and AI sessions' lines left out)
  const text = typeof q.events === "string" ? [...(q.events.trim() ? [`(${q.events})`] : []), ...(f.unexplained ? ["unexplained()"] : []),
    ...(f.text ? [`(${f.text})`] : [])].join(" and ") : q.events;
  const names = named(text, Object.keys(bound), "events");
  // the page's words its text names (`$agent`: normalize.ts modelWords), each a constant of its parse as a variable is
  const words = Object.fromEntries(Object.entries(q.params && typeof q.params === "object" ? q.params : {})
    .filter(([k, v]) => typeof v === "string" && !(k in bound)).map(([k, v]) => [k, [v as string]]));
  const vars = { ...words, ...(varsFor(text, "events", bound) || {}) };
  const waiting = names.filter((n) => !bound[n]?.values.length);
  const asked: Record<string, unknown> = { query: text, n: page.n ?? q.n ?? 80, ...(page.offset ? { offset: page.offset } : {}),
    ...(Object.keys(vars).length ? { vars: JSON.stringify(vars) } : {}) };
  for (const k of ["item", "system", "match"]) if (q[k] != null && !String(q[k]).startsWith("$")) asked[k] = q[k];
  const got = usePanelApi<RecordEvent[] | { events: RecordEvent[] }>(typeof q.events === "string" && !waiting.length ? "events" : null, asked,
    def.live ? LIVE_EVERY : every, refreshKey);
  const evs = got.data && !Array.isArray(got.data) ? got.data.events : got.data;
  const total = got.data && !Array.isArray(got.data) ? (got.data as { total?: number }).total : undefined;
  if (def.quiet && !f.text && !f.unexplained && (waiting.length || (got.data && !evs?.length))) return null;
  const body = typeof q.events !== "string" ? <p className="note lvl-error">A log's query is {"{events: QUERY}"}, the event query, or a model query ending in | events.</p>
    : waiting.length ? <p className="muted">{draw.empty || `Nothing chosen yet: ${waiting.map((n) => `$${n}`).join(", ")}.`}</p>
    : got.error && !got.data ? <p className="note lvl-error">{got.error.message}</p>
    : <LogBody def={def} evs={evs} total={page.n ? total : undefined} f={f} changes={!!draw.changes} page={page} />;
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title ?? "", note: def.note }} tools={tools} className="panel-kind-log">
      <LogFilterBar f={f} scope={scopeWords(q.events, "events", bound, q)} model={false} />
      {def.fit ? body : <div className="panel-table panel-events">{body}</div>}
    </PanelFrame>
  );
}

function ModelLogFrame(p: FrameProps) {
  const { bound } = useScope();
  const q = p.def.query as Record<string, any>;
  const waiting = named(q.model, Object.keys(bound), "model").filter((n) => !bound[n]?.values.length);
  if (!waiting.length) return <ModelLogAsked {...p} />;
  if (p.def.quiet) return null;
  return (
    <PanelFrame panel={{ ...asQueryPanel(p.def), title: p.def.title ?? "", note: p.def.note }} tools={p.tools} className="panel-kind-log">
      <p className="muted">{(p.def.draw as any)?.empty || `Nothing chosen yet: ${waiting.map((n) => `$${n}`).join(", ")}.`}</p>
    </PanelFrame>
  );
}

function ModelLogAsked({ def, every, refreshKey, tools }: FrameProps) {
  const { bound } = useScope();
  const draw: Record<string, any> = def.draw || {};
  const f = useLogFilter(draw);
  const q = def.query as Record<string, any>;
  const steps = [...(f.unexplained ? ["where unexplained"] : []), ...(f.text ? [`where ${f.text.replace(/^where\s+/, "")}`] : [])];
  const page = useLogPage(draw);
  const asked = useMemo(() => ({ ...def, query: { ...q, model: withSteps(String(q.model), steps) } }), [JSON.stringify(def), steps.join("|")]); // eslint-disable-line react-hooks/exhaustive-deps
  const c = useComponent(asked, every, refreshKey, page.words);
  const got = rowsResult(c) as any;
  if (def.quiet && !steps.length && got && !got.events?.length) return null;
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title ?? "", note: def.note }} tools={tools} className="panel-kind-log">
      <LogFilterBar f={f} scope={scopeWords(q.model, "model", bound, {})} model />
      <div className={def.fit ? undefined : "panel-table panel-events"}>
        {c.problem ? <p className="note lvl-error">{c.problem}</p>
          : got?.error ? <p className="note lvl-error" role="alert">{got.error}</p>
          : c.error && !got ? <p className="note lvl-error">{c.error.message}</p>
          : got && got.shape !== "log" ? <p className="note lvl-error">A log draws the record's events: its model query ends in | events (| as log).</p>
          : <LogBody def={def} evs={got?.events} total={got?.total ?? undefined} f={f} changes={!!draw.changes} page={page}
            head={got ? { transcript_events: got.transcript_events, rollup: got.rollup } : undefined} />}
      </div>
    </PanelFrame>
  );
}

/** C18: an AI session's conversation (the Design Bible D8), its query's log in the *transcript* profile (a model query:
 *  `all | sessions | where id = $session | events | as log`). While a dashboard variable its query names has no value
 *  it asks nothing and says so; `live: true` asks again every few seconds while the session runs (B11). */
function TranscriptFrame(p: FrameProps) {
  const { bound } = useScope();
  const q = p.def.query && typeof p.def.query === "object" && !Array.isArray(p.def.query) ? p.def.query : {};
  const waiting = named(q.model ?? q.sql, Object.keys(bound), q.sql ? "sql" : "model").filter((n) => !bound[n]?.values.length);
  if (!waiting.length) return <TranscriptAsked {...p} />;
  if (p.def.quiet) return null;
  return (
    <PanelFrame panel={{ ...asQueryPanel(p.def), title: p.def.title ?? "", note: p.def.note }} tools={p.tools} className="panel-kind-transcript">
      <p className="muted">{(p.def.draw as any)?.empty || `Nothing chosen yet: ${waiting.map((n) => `$${n}`).join(", ")}.`}</p>
    </PanelFrame>
  );
}

function TranscriptAsked({ def, every, refreshKey, tools }: FrameProps) {
  const [running, setRunning] = useState(false);
  const [sent, setSent] = useState(0);                     // (a message sent: asked again at once, then live)
  // (what the owner sent from here: drawn at once, followed until answered; live meanwhile)
  const { pending, post, busy: awaiting } = usePending(() => setSent((n) => n + 1));
  const c = useComponent({ ...def, live: !!def.live && (running || awaiting) }, every, sent ? `${String(refreshKey ?? "")}|sent${sent}` : refreshKey);
  const got = rowsResult(c) as unknown as TranscriptAnswer | undefined;
  const now = !!got?.session?.running;
  useEffect(() => { setRunning(now); }, [now]);
  const { bound } = useScope();
  const send = c.draw.send as TranscriptOptions["send"] | undefined;
  // its page's words: those its query reads (filled into its params), else a dashboard variable's one value
  // (a chat's two queries, transcript and queue: the words each is sent with, its first's first)
  const qs = (Array.isArray(def.query) ? [...def.query].reverse() : [def.query]).filter((e) => e && typeof e === "object") as Record<string, any>[];
  const q = Object.assign({}, ...qs, { params: Object.assign({}, ...qs.map((e) => e.params || {})) }) as Record<string, any>;
  const words: Record<string, string> = { ...wordsOf(bound),
    ...Object.fromEntries(ADDRESS.filter((w) => typeof q[w] === "string").map((w) => [w, q[w]])), ...(q.params || {}) };
  const about = send ? aboutOf(send.about, words[send.about]) : null;
  // (its `reachable` query: rows when the box reaches something with no conversation yet, a resident that never ran:
  // the chat drawn, empty, with its box, never hidden as quiet)
  const reach = send ? c.by.get("reachable") : undefined;
  const reachable = !!got?.session?.resident || (!!reach && rowsOf(reach).rows.length > 0);
  if (def.quiet && got && !got.events?.length && !reachable && !pending.length) return null;
  // with send:, a chat (the Bible proposal dialogs.md 6): oldest first in a box of a fixed height, what waits (its
  // `queue` query: the owner's messages its next turn takes) grey at its bottom, the box pinned under it
  const queue = send ? c.by.get("queue") : undefined;
  const waiting: Waiting[] = [];
  if (queue) {
    const { rows } = rowsOf(queue);
    rows.forEach((r, i) => { if (r.kind === "message" && r.text != null) waiting.push({ id: String(r.id ?? i), text: String(r.text), ahead: i }); });
  }
  // (the action set correct, notes: {correct: true}: the owner's word on a link, recorded, then the transcript asked again)
  const correct = async (x: Correction) => { await apiSend("textlink/correct", x); setSent((n) => n + 1); };
  // (a session ergostat only watched: no message from here reaches it, so no box)
  const box = send && !got?.session?.observed && <SendBox about={about} placeholder={send.placeholder?.replace(/\{(\w+)\}/g, (_, w) => words[w] ?? "")}
    running={now} when={send.when} post={post} reachable={reachable} />;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => ((got as any)?.shape === "log" ? <div className={send ? "transcript-with-send" : undefined}>
        <Transcript answer={got!} options={c.draw} live={!!def.live} correct={correct}
          chat={send ? { height: Number(c.draw.height) || undefined, waiting, pending } : undefined} />
        {box}
      </div>
        : <p className="note lvl-error">A transcript draws a session's events: its query is a model query ending in | events | as log.</p>)}
    </Framed>
  );
}

/** C6: the graph its query answers (S5: a model query's `as graph`, a materialization's states and moves by `materialization P |
 *  moves | as graph`; or SQL `nodes` and `edges`), laid out in layers. `select: {set, from}` (B2): a node's click sets
 *  the dashboard's variable to its id or label, and the panels reading it ask again (a second click lets it go); else
 *  a node follows its link (a state's list, a part's page). */
function GraphFrame({ def: declared, every, refreshKey, tools }: FrameProps) {
  const def = declared.fit == null ? { ...declared, fit: true } : declared;
  const c = useComponent(def, every, refreshKey);
  const scope = useScope();
  const d = c.draw;
  const g = c.results ? graphOf(c.results) : null;
  const sel = d.select && typeof d.select === "object" ? d.select as { set: string; from?: string } : null;
  const valueOf = (id: string) => (sel?.from === "label" && g ? g.labels[g.ids.indexOf(id)] ?? id : id);
  const now = sel ? scope.bound[sel.set]?.values : undefined;
  const picked = sel && g && now?.length === 1 ? g.ids.find((id) => valueOf(id) === now[0]) ?? null : null;
  if (def.quiet && c.results && !g?.ids.length) return null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => (g ? <GraphView g={g} o={d} picked={picked}
        says={sel ? `show it in the panels that read $${sel.set} (click again to let it go)` : undefined}
        pick={sel ? (id) => scope.set(sel.set, id == null ? null : valueOf(id)) : undefined} />
        : <p className="note lvl-error">A graph draws nodes and edges: a model query ending in | as graph (materialization P | moves | as graph), or SQL queries with the ids nodes and edges.</p>)}
    </Framed>
  );
}

/** A decision a row of its query: the row's `fields` (an ergostat.inbox item's, as JSON) its entry. */
function entriesOf(rows: Row[], draw: { why?: string; link?: string } = {}): Entry[] {
  const now = nowS();
  return rows.map((r) => {
    let fields: any = r.fields;
    if (typeof fields === "string") { try { fields = JSON.parse(fields); } catch { fields = {}; } }
    const e = entryOf({ id: r.id, fields: fields || {}, first: r.asked ?? r.first }, now);
    // (C12 `why`: a line of why it is asked, from its row; `link: entry`: its title opens the entry's own page)
    return { ...e, ...(draw.why && r[draw.why] ? { root: String(r[draw.why]) } : {}),
      ...(draw.link === "entry" ? { page: itemHref(String(r.id)) } : {}) };
  });
}

/** C12: what waits on the owner, an entry a row (`repeat: row`, D2): the Decisions component lays out each row's entry
 *  itself, so an entry answered stays in place while it is held (Decisions.tsx useHeld). An entry answered here stays
 *  where it was, saying its answer, until the page is left: the record ends it as the answer is written, so a query
 *  asked again while the answer was on its way (every 5 s) took the card away, and its answer was never said in place
 *  (a quiet panel went with it). */
function DecisionsFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every ?? 5000, refreshKey);
  const [answered, setAnswered] = useState<{ e: Entry; at: number }[]>([]);   // answered here, where each was
  const now = c.results ? entriesOf(rowsOf(rowsResult(c)).rows, c.draw) : [];
  const shown = [...now];
  for (const { e, at } of answered) if (!now.some((x) => x.id === e.id)) shown.splice(Math.min(at, shown.length), 0, e);
  if (def.quiet && c.results && !shown.length) return null;   // (quiet: an entry answered elsewhere asks nothing)
  const answering = (e: Entry) => setAnswered((a) => (a.some((x) => x.e.id === e.id) ? a
    : [...a, { e, at: Math.max(0, shown.findIndex((x) => x.id === e.id)) }]));
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => <Decisions entries={shown} empty={c.draw.empty} onAnswering={answering} />}
    </Framed>
  );
}

/** A component's flags (true, false) as its family's words for them (on, off: charts/forms/ reads those). */
const onOff = (o: Record<string, any>) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, v === true ? "on" : v === false ? "off" : v]));

/** C13 to C17: the chart families restored from 2026-11-22 (charts/forms/), each a component of its own (D9): its
 *  family its `draw.form` (xy: scatter, phase or line; frequency: bode, nyquist or pole-zero; distribution: histogram
 *  or box), its options the family's. A table answer is drawn by the pivot rule (lib/pivot.ts: X the first number, Y
 *  the next; the values of the first number), what it assumed said in the editor's preview; any other answer the
 *  family does not take says what it needs and how to ask for it. */
function FamilyFrame({ def, every, refreshKey, tools }: FrameProps) {   // (the grid's height: its canvas follows its box)
  const c = useComponent(def, every, refreshKey);
  const fam = familyOf(def.panel, c.draw)!;
  const family = FAMILY[fam];
  const queries = entries(def.query).map((e, i) => ({ id: String(e.id ?? i), source: "", label: e.name, hidden: e.hidden }));
  const fine = (c.results || []).filter((r) => !r.error);
  const shown = queries.filter((q) => !q.hidden);
  // (an answer with its own X and series, a generator's, the family draws as it is: a table by the pivot rule)
  const conv = fine.map((r) => (!isTable(r) || (r.x?.type && Array.isArray(r.series)) ? null : fam === "histogram" || fam === "box" ? spreadOf(r, c.draw, fam === "box")
    : ["scatter", "phase", "line", "heatmap"].includes(fam) ? pointsOf(r, c.draw, fam === "phase") : null));
  const results = fine.map((r, i) => conv[i]?.result ?? r);
  const plain = results.filter((_, i) => !conv[i]);
  const why = plain.length ? mismatch(family, plain) : null;
  const drawn = useMemo(() => (results.length && BUILDS[fam] ? merged(results, shown as any, fam) : null), [JSON.stringify(results), fam]); // eslint-disable-line react-hooks/exhaustive-deps
  const check = !why && results.length && family?.check ? family.check(!drawn ? results[0] : (drawn as any)) : "";
  const assumed = conv.map((x) => x?.assumed).filter(Boolean).join(" · ");
  const unit = c.draw.unit ?? results.find((r) => r.unit)?.unit ?? "";
  const any = !!drawn && (drawn.series.some((x: any) => (x.close || x.values || []).some((v: any) => v != null)) || !!drawn.frequency?.hz?.length
    || !!(drawn.poles?.length || drawn.zeros?.length) || !!drawn.over_time || !!drawn.matrix);
  if (def.quiet && c.results && !any) return null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => (why || check ? <p className="note panel-mismatch" data-testid="panel-mismatch">{why || check}</p>
        : !drawn || !any ? <p className="muted">{c.draw.empty || "Nothing recorded in this window."}</p>
        : <>
          <Assumed words={assumed} />
          <FormView form={fam} label={`${family?.label || fam}: ${def.title || c.preset?.title || "Untitled"}`} build={BUILDS[fam]} result={drawn}
            opts={{ options: withDefaults(family, onOff(c.draw)), unit: parseUnit(String(unit)), config: { display: {}, queries: shown as any } }} />
        </>)}
    </Framed>
  );
}

/** The slice picture (proposed: docs/bible/proposals/slice-picture.md): what a query of the new language with no `as`
 *  holds (its answer's shape `slice`). A name clicked appends its step to the query, and a step of the trail asks that
 *  prefix: on the Query page, in its address (the box shows it and it is asked); elsewhere, on the Query page. */
function SlicePictureFrame({ def: declared, every, refreshKey, tools }: FrameProps) {
  const def = declared.fit == null ? { ...declared, fit: true } : declared;
  const c = useComponent(def, every ?? null, refreshKey);
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const data: any = (c.results || []).find((r) => (r as any).shape === "slice");
  const ask = (q: string) => {
    if (typeof window !== "undefined" && /(^|\/)query$/.test(window.location.pathname)) {
      const n = new URLSearchParams(params);
      n.set("q", q);
      n.delete("kind");
      n.delete("draw");
      setParams(n);
    } else navigate(scopeHref("", "query", new URLSearchParams({ source: "model", q }).toString()));
  };
  const step = (s: string) => ask(`${String(data?.query || "").trim()} | ${s}`);
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => (data ? <SlicePicture data={data} onStep={step} onQuery={ask} empty={typeof c.draw.empty === "string" ? c.draw.empty : undefined} />
        : <p className="note">A slice picture draws what a query of the model holds, with no <code>as</code> (all | materializations NAME).</p>)}
    </Framed>
  );
}

export const GENERAL: Record<string, PanelKind> = {
  "slice-picture": { label: "Slice picture (proposed)", needs: "query", Frame: SlicePictureFrame },
  table: { label: "Table", needs: "query", Frame: TableFrame },
  stat: { label: "Stat tiles", needs: "query", Frame: StatFrame },
  bars: { label: "Bars", needs: "query", Frame: BarsFrame },
  "time-chart": { label: "Time chart", needs: "query", Frame: TimeChartFrame },
  spans: { label: "Spans over time", needs: "query", Frame: SpansFrame },
  log: { label: "Log of the record's events", needs: "query", Frame: LogFrame },
  graph: { label: "Graph", needs: "query", Frame: GraphFrame },
  document: { label: "Document", needs: "query", Frame: DocumentFrame },
  datasheet: { label: "Datasheet", needs: "query", Frame: DatasheetFrame },
  decisions: { label: "Decisions", needs: "query", Frame: DecisionsFrame },
  transcript: { label: "Transcript of an AI session", needs: "query", Frame: TranscriptFrame },
  xy: { label: "XY: a scatter, a phase portrait, a line over a number", needs: "query", Frame: FamilyFrame },
  frequency: { label: "Frequency response: Bode, Nyquist, pole-zero", needs: "query", Frame: FamilyFrame },
  distribution: { label: "Distribution: a histogram, a box plot", needs: "query", Frame: FamilyFrame },
  heatmap: { label: "Heatmap", needs: "query", Frame: FamilyFrame },
  candlestick: { label: "Candlestick", needs: "query", Frame: FamilyFrame },
};

/** C1 `cut` (`{after: N or a column of the head query's row, label}`): where its rule goes, the column's first number
 *  (r "≤ 1": 1), and its words filled from the head row; none when it has no number to say (a goal not read yet). */
function cutOf(cut: any, head: Row): { after: number; label: string } | null {
  if (!cut || typeof cut !== "object") return null;
  const v = typeof cut.after === "number" ? cut.after : head[String(cut.after)];
  const m = typeof v === "number" ? [String(v)] : /-?\d+(?:\.\d+)?/.exec(String(v ?? ""));
  const n = m ? Math.floor(Number(m[0])) : NaN;
  if (!Number.isFinite(n) || n < 0) return null;
  return { after: n, label: cut.label ? fill(String(cut.label), head) || "" : "" };
}
