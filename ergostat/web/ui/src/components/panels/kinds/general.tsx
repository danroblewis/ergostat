import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { nowS } from "../../../lib/format";
import { agentHref, goalHref, itemHref, projectionHref } from "../../../lib/hrefs";
import { drawOf, expand, presetOf, usePresets, type Preset } from "../../../lib/presets";
import type { Panel, Result } from "../../../lib/query";
import { useTime } from "../../../state/time";
import { named, useHovered, useOffer, useScope, varsFor } from "../../../state/variables";
import { PanelFrame } from "../../charts/PanelView";
import { usePanelResults } from "../../charts/QueryPanel";
import { Decisions, entryOf, type Entry } from "../../Decisions";
import { useDetail } from "../../Detail";
import { EventsTable, type RecordEvent } from "../../events";
import { Transcript, type TranscriptAnswer } from "../../Transcript";
import { usePanelApi } from "../usePanelApi";
import { BarsView, DocumentView, filledIn, rowsOf, SpansView, StatTiles, TableView, type ColumnDef, type Pick, type Row } from "../../general";
import { Button, Loading } from "../../ui";
import type { PanelBodyProps, PanelDef, PanelKind } from "../types";
import { asQueryPanel } from "./core";

/* The Design Bible's general components as panel kinds (spec/dashboards.py DRAW): each a query (`query:` SQL or PromQL
   text, or a preset of ergostat/web/presets.yaml with the page's words, bound as parameters) and how it is drawn
   (`draw:`, its options over its preset's). The panel asks /api/query and hands the answer to the component
   (components/general.tsx, components/Decisions.tsx); none fetches its own. Each query is sent the dashboard's
   variables it names (state/variables.tsx: bound by the server, never written in), and a table's sort, search and
   page (B8: :sort, :q, :n, :offset). What a click does is the panel's `on:` (B1 link, B2 set a variable, B3 beside);
   `live: true` asks again every few seconds (B11); `repeat: row` draws the component once per row (B9). */

type FrameProps = PanelBodyProps & { tools?: ReactNode };
const LIVE_EVERY = 2000;                          // a live tail's pace (B11)

/** A component's query asked (its presets written out, the variables each names sent with it, `words` the page's
 *  words a table's controls bind), its answers by query id, and its options. */
function useComponent(def: PanelDef, every?: number | null, refreshKey?: unknown, words?: Record<string, unknown>) {
  const presets = usePresets();
  const { bound } = useScope();
  const exp = useMemo(() => (presets ? expand(def.query, presets) : null), [presets, JSON.stringify(def.query)]); // eslint-disable-line react-hooks/exhaustive-deps
  const panels = useMemo<Panel[]>(() => (exp && !exp.error && exp.queries.length
    ? [{ id: def.id || "component", title: "", form: "component", queries: exp.queries.map((q) => {
        const vars = varsFor(q.text, q.source, bound);
        return { ...q, ...(vars ? { vars } : {}), ...(words ? { params: { ...(q.params || {}), ...words } } : {}) };
      }) }] : []), [exp, def.id, bound, JSON.stringify(words)]); // eslint-disable-line react-hooks/exhaustive-deps
  const { byPanel, error, loading } = usePanelResults(panels, { every: def.live ? LIVE_EVERY : every, refreshKey });
  const results = panels.length ? byPanel.get(panels[0].id) : undefined;
  const by = new Map((results || []).map((r) => [String(r.id), r]));
  const draw: Record<string, any> = { ...(presets ? drawOf(def.query, presets) : {}), ...(def.draw || {}) };
  return { preset: presetOf(def.query, presets), draw, results, by, error, loading, problem: exp?.error, ready: !!presets };
}

/** The page a row's link goes to (B1): its `kind` (item, projection, agent, goal; none: item) and its `id`, built by
 *  lib/hrefs.ts, never written. */
function hrefOf(r: Row): string | null {
  const id = r.id ?? Object.values(r)[0];
  if (id == null || id === "") return null;
  const k = String(r.kind || "item");
  return k === "projection" ? projectionHref(String(id)) : k === "agent" ? agentHref(String(id))
    : k === "goal" ? goalHref(String(id)) : itemHref(String(id));
}

/** What a click on one of its rows does, as the panel's `on: {click: ...}` says (undefined: nothing of its own). A
 *  variable it sets (B2) is set to the row's `from` column, and let go by a second click; the row it holds now is the
 *  chosen one (its first, while the variable takes `latest`). */
function usePick(def: PanelDef, rows: Row[]): Pick | undefined {
  const click = def.on?.click;
  const scope = useScope();
  const detail = useDetail();
  const navigate = useNavigate();
  const set = click && typeof click === "object" ? click as { set: string; from: string } : null;
  useOffer(set?.set, set && rows.length ? rows[0][set.from] : null);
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
        : detail.open(keyOf(r), <DocumentView format="fields" row={r} />)),
    };
  }
  return undefined;
}

/** Framed as every panel is, under its own title or its preset's; with what went wrong said, or loading. */
function Framed({ def, preset, tools, children, state, controls }: {
  def: PanelDef; preset?: Preset; tools?: ReactNode; children: () => ReactNode; controls?: ReactNode;
  state: { results?: Result[]; error?: Error | null; problem?: string; ready: boolean };
}) {
  const errors = (state.results || []).filter((r) => r.error);
  const body = state.problem ? <p className="note lvl-error">{state.problem}</p>
    : !state.ready || !state.results ? (state.error ? <p className="note lvl-error">{state.error.message}</p> : <Loading />)
    : errors.length ? <>{errors.map((r) => <p key={r.id} className="note lvl-error" role="alert">{r.error}</p>)}</>
    : children();
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title ?? preset?.title ?? "", note: def.note ?? preset?.note }} tools={tools}
      className={`panel-kind-${def.panel}`}>
      {controls}
      {def.fit ? body : <div className="panel-table">{body}</div>}
    </PanelFrame>
  );
}

/** The component drawn once for all its rows, or once per row (`repeat: row`, B9). */
const perRow = (def: PanelDef, rows: Row[], draw: (rows: Row[]) => ReactNode): ReactNode =>
  (def.repeat === "row" ? <>{rows.map((r, i) => <div key={i} className="panel-repeat-row" data-repeat-row>{draw([r])}</div>)}</> : draw(rows));

/** The answer its rows are from: `draw.rows`'s query, else the first. */
const rowsResult = (c: ReturnType<typeof useComponent>) => (c.draw.rows ? c.by.get(String(c.draw.rows)) : c.results?.[0]);

/** A table's own controls (B8): its sort, its search and its page, each a word its query is asked with. */
function useListWords(draw: Record<string, any>) {
  const [sort, setSort] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const n = Number(draw.page) > 0 ? Number(draw.page) : null;
  const words: Record<string, unknown> = {
    ...(draw.sortable && sort ? { sort } : {}), ...(draw.search && q ? { q } : {}), ...(n ? { n, offset } : {}),
  };
  return { sort, q, n, offset, words: Object.keys(words).length ? words : undefined,
    onSort: draw.sortable ? (c: string) => { setSort(sort === c ? `-${c}` : sort === `-${c}` ? null : c); setOffset(0); } : undefined,
    setQ: (v: string) => { setQ(v); setOffset(0); }, setOffset };
}

function TableFrame({ def, every, refreshKey, tools }: FrameProps) {
  const own = (def.draw || {}) as Record<string, any>;
  const list = useListWords(own);
  const c = useComponent(def, every, refreshKey, list.words);
  const main = rowsResult(c);
  const head = (c.results || []).find((r) => r !== main);
  const { columns, rows } = rowsOf(main);
  const pick = usePick(def, rows);
  if (def.quiet && c.results && !rows.length && !list.q && !list.offset) return null;
  const controls = (c.draw.search || list.n) ? (
    <div className="table-controls small">
      {c.draw.search && <input type="search" aria-label="Search its rows" placeholder="Search" value={list.q}
        onChange={(e) => list.setQ(e.target.value)} />}
      {list.n && <span className="table-pages">
        <Button variant="ghost" disabled={!list.offset} onClick={() => list.setOffset(Math.max(0, list.offset - list.n!))}>Earlier</Button>
        <span className="muted">{rows.length ? `${list.offset + 1} to ${list.offset + rows.length}` : "none"}</span>
        <Button variant="ghost" disabled={rows.length < list.n} onClick={() => list.setOffset(list.offset + list.n!)}>Later</Button>
      </span>}
    </div>
  ) : null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c} controls={controls}>
      {() => {
        const cols: ColumnDef[] = Array.isArray(c.draw.columns) && c.draw.columns.length
          ? c.draw.columns.map((x: any) => (typeof x === "string" ? { name: x } : x)) : columns.map((n) => ({ name: n }));
        const h: Row = rowsOf(head).rows[0] || {};
        const key = c.draw.key ? h[c.draw.key] : undefined;
        const keyList = typeof key === "string" ? (() => { try { return JSON.parse(key); } catch { return [key]; } })() : key;
        return (
          <>
            {c.draw.key && head && (
              <p className="table-key" data-key>
                <span className="table-key-name">key</span>{" "}
                {Array.isArray(keyList) && keyList.length ? keyList.map((k: string) => <code key={k} className="table-key-field">{k}</code>)
                  : <span>each event's own item</span>}
              </p>
            )}
            {c.draw.caption && head && <p className="table-caption muted" data-caption>{filledIn(String(c.draw.caption), h)}</p>}
            {perRow(def, rows, (rs) => (
              <TableView columns={cols} rows={rs} emphasis={c.draw.emphasis} caption={def.title || c.preset?.title || "a table"}
                empty={c.draw.empty} pick={pick} sort={list.sort} onSort={list.onSort} />
            ))}
          </>
        );
      }}
    </Framed>
  );
}

function StatFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const { columns, rows } = rowsOf(rowsResult(c));
  const pick = usePick(def, rows);
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => {
        if (!rows.length) return <p className="muted">{c.draw.empty || "Nothing to show."}</p>;
        return perRow(def, rows, (rs) => <StatTiles rows={rs} value={c.draw.value || columns[columns.length - 1]} label={c.draw.label}
          unit={c.draw.unit} format={c.draw.format} href={c.draw.href} pick={pick} />);
      }}
    </Framed>
  );
}

function BarsFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const { columns, rows } = rowsOf(rowsResult(c));
  const pick = usePick(def, rows);
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => {
        if (!rows.length) return <p className="muted">{c.draw.empty || "Nothing to show."}</p>;
        return perRow(def, rows, (rs) => <BarsView rows={rs} category={c.draw.category || columns[0]} value={c.draw.value} format={c.draw.format}
          range={Array.isArray(c.draw.range) && c.draw.range.length === 2 ? c.draw.range as [string, string] : undefined}
          columns={c.draw.columns} hover={c.draw.hover} pick={pick} />);
      }}
    </Framed>
  );
}

function SpansFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const { rows } = rowsOf(rowsResult(c));
  const pick = usePick(def, rows);
  const { setRange } = useTime();
  const shared = def.axis === "share";
  const hover = useHovered();
  const me = `spans:${def.id}`;
  if (def.quiet && c.results && !rows.length) return null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => (rows.length ? perRow(def, rows, (rs) => <SpansView rows={rs} start={c.draw.start || "start"} end={c.draw.end || "end"} label={c.draw.label}
        lane={c.draw.lane} colour={c.draw.colour} hover={c.draw.hover} now={nowS()} pick={pick}
        onBrush={def.on?.drag === "window" ? setRange : undefined}
        hovered={shared ? hover.t : undefined} onHover={shared ? (t) => hover.set(t, me) : undefined} />)
        : <p className="muted">{c.draw.empty || "Nothing to show."}</p>)}
    </Framed>
  );
}

function DocumentFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => {
        const { columns, rows } = rowsOf(rowsResult(c));
        if (!rows.length) return <p className="muted">{c.draw.empty || "Nothing to show."}</p>;
        const col = c.draw.column || columns[0];
        return perRow(def, def.repeat === "row" ? rows : rows.slice(0, 1),
          (rs) => <DocumentView text={rs[0][col]} row={rs[0]} format={c.draw.format || "markdown"} fold={c.draw.fold} />);
      }}
    </Framed>
  );
}

/** C7: the record's events, newest first, as its event query finds them (the third source, the record itself: the
 *  Design Bible D3), asked of GET /api/events by the panel and handed to the log. The dashboard's variables its query
 *  names are sent with it (`vars`: each `$NAME` a value of the query's parse, never text written in); while one has
 *  no value it asks nothing. `live: true`: asked again every few seconds (B11). */
function LogFrame({ def, every, refreshKey, tools }: FrameProps) {
  const { bound } = useScope();
  const q = def.query && typeof def.query === "object" && !Array.isArray(def.query) ? def.query : {};
  const names = named(q.events, Object.keys(bound), "events");
  const vars = varsFor(q.events, "events", bound);
  const waiting = names.filter((n) => !bound[n]?.values.length);
  const asked: Record<string, unknown> = { query: q.events, n: q.n ?? 80, ...(vars ? { vars: JSON.stringify(vars) } : {}) };
  for (const k of ["item", "system", "match"]) if (q[k] != null && !String(q[k]).startsWith("$")) asked[k] = q[k];
  const got = usePanelApi<RecordEvent[] | { events: RecordEvent[] }>(q.events && !waiting.length ? "events" : null, asked,
    def.live ? LIVE_EVERY : every, refreshKey);
  const evs = got.data && !Array.isArray(got.data) ? got.data.events : got.data;
  const draw: Record<string, any> = def.draw || {};
  if (def.quiet && (waiting.length || (got.data && !evs?.length))) return null;
  const body = !q.events ? <p className="note lvl-error">A log's query is {"{events: QUERY}"}, the event query.</p>
    : waiting.length ? <p className="muted">{draw.empty || `Nothing chosen yet: ${waiting.map((n) => `$${n}`).join(", ")}.`}</p>
    : got.error && !got.data ? <p className="note lvl-error">{got.error.message}</p>
    : !evs ? <Loading />
    : evs.length ? <EventsTable events={evs} fold={!!draw.fold} compact={!!draw.compact} caption={def.title || "Events, newest first"} />
    : <p className="muted">{draw.empty || "No events found."}</p>;
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title ?? "", note: def.note }} tools={tools} className="panel-kind-log">
      {def.fit ? body : <div className="panel-table panel-events">{body}</div>}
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
  const c = useComponent({ ...def, live: !!def.live && running }, every, refreshKey);
  const got = rowsResult(c) as unknown as TranscriptAnswer | undefined;
  const now = !!got?.session?.running;
  useEffect(() => { setRunning(now); }, [now]);
  if (def.quiet && got && !got.events?.length) return null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => ((got as any)?.shape === "log" ? <Transcript answer={got!} options={c.draw} live={!!def.live} />
        : <p className="note lvl-error">A transcript draws a session's events: its query is a model query ending in | events | as log.</p>)}
    </Framed>
  );
}

/** A decision a row of its query: the row's `fields` (an ergostat.inbox item's, as JSON) its entry. */
function entriesOf(rows: Row[]): Entry[] {
  const now = nowS();
  return rows.map((r) => {
    let fields: any = r.fields;
    if (typeof fields === "string") { try { fields = JSON.parse(fields); } catch { fields = {}; } }
    return entryOf({ id: r.id, fields: fields || {}, first: r.asked ?? r.first }, now);
  });
}

/** C12: what waits on the owner, an entry a row (`repeat: row`, D2): the Decisions component lays out each row's entry
 *  itself, so an entry answered stays in place while it is held (Decisions.tsx useHeld). */
function DecisionsFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every ?? 5000, refreshKey);
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => <Decisions entries={entriesOf(rowsOf(rowsResult(c)).rows)} empty={c.draw.empty} />}
    </Framed>
  );
}

export const GENERAL: Record<string, PanelKind> = {
  table: { label: "Table (the Design Bible's C1)", needs: "query", Frame: TableFrame },
  stat: { label: "Stat tiles (C2)", needs: "query", Frame: StatFrame },
  bars: { label: "Bars (C4)", needs: "query", Frame: BarsFrame },
  spans: { label: "Spans over time (C5)", needs: "query", Frame: SpansFrame },
  log: { label: "Log of the record's events (C7)", needs: "query", Frame: LogFrame },
  document: { label: "Document (C8)", needs: "query", Frame: DocumentFrame },
  decisions: { label: "Decisions (C12)", needs: "query", Frame: DecisionsFrame },
  transcript: { label: "Transcript of an AI session (C18)", needs: "query", Frame: TranscriptFrame },
};
