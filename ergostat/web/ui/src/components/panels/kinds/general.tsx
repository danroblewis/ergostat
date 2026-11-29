import { useMemo, type ReactNode } from "react";
import { nowS } from "../../../lib/format";
import { drawOf, expand, presetOf, usePresets, type Preset } from "../../../lib/presets";
import type { Panel, Result } from "../../../lib/query";
import { PanelFrame } from "../../charts/PanelView";
import { usePanelResults } from "../../charts/QueryPanel";
import { Decisions, entryOf, type Entry } from "../../Decisions";
import { EventsTable, type RecordEvent } from "../../events";
import { usePanelApi } from "../usePanelApi";
import { BarsView, DocumentView, filledIn, rowsOf, SpansView, StatTiles, TableView, type ColumnDef, type Row } from "../../general";
import { Loading } from "../../ui";
import type { PanelBodyProps, PanelDef, PanelKind } from "../types";
import { asQueryPanel } from "./core";

/* The Design Bible's general components as panel kinds (spec/dashboards.py DRAW): each a query (`query:` SQL or PromQL
   text, or a preset of ergostat/web/presets.yaml with the page's words, bound as parameters) and how it is drawn
   (`draw:`, its options over its preset's). The panel asks /api/query and hands the answer to the component
   (components/general.tsx, components/Decisions.tsx); none fetches its own. */

type FrameProps = PanelBodyProps & { tools?: ReactNode };

/** A component's query asked (its presets written out), its answers by query id, and its options. */
function useComponent(def: PanelDef, every?: number | null, refreshKey?: unknown) {
  const presets = usePresets();
  const exp = useMemo(() => (presets ? expand(def.query, presets) : null), [presets, JSON.stringify(def.query)]); // eslint-disable-line react-hooks/exhaustive-deps
  const panels = useMemo<Panel[]>(() => (exp && !exp.error && exp.queries.length
    ? [{ id: def.id || "component", title: "", form: "component", queries: exp.queries }] : []), [exp, def.id]);
  const { byPanel, error, loading } = usePanelResults(panels, { every, refreshKey });
  const results = panels.length ? byPanel.get(panels[0].id) : undefined;
  const by = new Map((results || []).map((r) => [String(r.id), r]));
  const draw: Record<string, any> = { ...(presets ? drawOf(def.query, presets) : {}), ...(def.draw || {}) };
  return { preset: presetOf(def.query, presets), draw, results, by, error, loading, problem: exp?.error, ready: !!presets };
}

/** Framed as every panel is, under its own title or its preset's; with what went wrong said, or loading. */
function Framed({ def, preset, tools, children, state }: {
  def: PanelDef; preset?: Preset; tools?: ReactNode; children: () => ReactNode;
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
      {def.fit ? body : <div className="panel-table">{body}</div>}
    </PanelFrame>
  );
}

/** The answer its rows are from: `draw.rows`'s query, else the first. */
const rowsResult = (c: ReturnType<typeof useComponent>) => (c.draw.rows ? c.by.get(String(c.draw.rows)) : c.results?.[0]);

function TableFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const main = rowsResult(c);
  const head = (c.results || []).find((r) => r !== main);
  if (def.quiet && c.results && !rowsOf(main).rows.length) return null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => {
        const { columns, rows } = rowsOf(main);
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
            <TableView columns={cols} rows={rows} emphasis={c.draw.emphasis} caption={def.title || c.preset?.title || "a table"} empty={c.draw.empty} />
          </>
        );
      }}
    </Framed>
  );
}

function StatFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => {
        const { columns, rows } = rowsOf(rowsResult(c));
        if (!rows.length) return <p className="muted">{c.draw.empty || "Nothing to show."}</p>;
        return <StatTiles rows={rows} value={c.draw.value || columns[columns.length - 1]} label={c.draw.label} unit={c.draw.unit}
          format={c.draw.format} href={c.draw.href} />;
      }}
    </Framed>
  );
}

function BarsFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => {
        const { columns, rows } = rowsOf(rowsResult(c));
        if (!rows.length) return <p className="muted">{c.draw.empty || "Nothing to show."}</p>;
        return <BarsView rows={rows} category={c.draw.category || columns[0]} value={c.draw.value} format={c.draw.format}
          range={Array.isArray(c.draw.range) && c.draw.range.length === 2 ? c.draw.range as [string, string] : undefined}
          columns={c.draw.columns} hover={c.draw.hover} />;
      }}
    </Framed>
  );
}

function SpansFrame({ def, every, refreshKey, tools }: FrameProps) {
  const c = useComponent(def, every, refreshKey);
  const { rows } = rowsOf(rowsResult(c));
  if (def.quiet && c.results && !rows.length) return null;
  return (
    <Framed def={def} preset={c.preset} tools={tools} state={c}>
      {() => (rows.length ? <SpansView rows={rows} start={c.draw.start || "start"} end={c.draw.end || "end"} label={c.draw.label}
        lane={c.draw.lane} colour={c.draw.colour} hover={c.draw.hover} now={nowS()} /> : <p className="muted">{c.draw.empty || "Nothing to show."}</p>)}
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
        return <DocumentView text={rows[0][col]} row={rows[0]} format={c.draw.format || "markdown"} fold={c.draw.fold} />;
      }}
    </Framed>
  );
}

/** C7: the record's events, newest first, as its event query finds them (the third source, the record itself: the
 *  Design Bible D3), asked of GET /api/events by the panel and handed to the log. */
function LogFrame({ def, every, refreshKey, tools }: FrameProps) {
  const q = def.query && typeof def.query === "object" && !Array.isArray(def.query) ? def.query : {};
  const asked: Record<string, unknown> = { query: q.events, n: q.n ?? 80 };
  for (const k of ["item", "system", "match"]) if (q[k] != null && !String(q[k]).startsWith("$")) asked[k] = q[k];
  const got = usePanelApi<RecordEvent[] | { events: RecordEvent[] }>(q.events ? "events" : null, asked, every, refreshKey);
  const evs = got.data && !Array.isArray(got.data) ? got.data.events : got.data;
  const draw: Record<string, any> = def.draw || {};
  if (def.quiet && got.data && !evs?.length) return null;
  const body = !q.events ? <p className="note lvl-error">A log's query is {"{events: QUERY}"}, the event query.</p>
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

/** A decision a row of its query (repeat: row): the row's `fields` (an ergostat.inbox item's, as JSON) its entry. */
function entriesOf(rows: Row[]): Entry[] {
  const now = nowS();
  return rows.map((r) => {
    let fields: any = r.fields;
    if (typeof fields === "string") { try { fields = JSON.parse(fields); } catch { fields = {}; } }
    return entryOf({ id: r.id, fields: fields || {}, first: r.asked ?? r.first }, now);
  });
}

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
};
