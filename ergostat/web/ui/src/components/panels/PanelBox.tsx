import { useMemo, type ReactNode } from "react";
import { expand, usePresets } from "../../lib/presets";
import type { Panel } from "../../lib/query";
import { RowScope, useScope, varsFor, wordsOf } from "../../state/variables";
import { PanelFrame } from "../charts/PanelView";
import { usePanelResults } from "../charts/QueryPanel";
import { rowsOf } from "../general";
import { asQueryPanel, KINDS } from "./kinds/index";
import type { PanelDef } from "./types";

/* One panel of any kind, framed: what a dashboard, or any page, draws for a declaration. A kind it does not know is
   said, never dropped. Its `$NAME` words take its dashboard's variables (state/variables.tsx); one repeated (B9:
   `repeat: $VARIABLE`, each value chosen, or `repeat: {by: QUERY}`, each row of that query) is drawn once per value,
   each copy's `$row` that value. (`repeat: row`, once per row of its own answer, is its component's: kinds/general.tsx.) */

const MOST = 24;                                   // copies drawn, at most (spec/dashboards.py MOST_REPEATS)

type Props = { def: PanelDef; every?: number | null; refreshKey?: unknown; tools?: ReactNode };

export function PanelBox(props: Props) {
  const r = props.def.repeat;
  if (typeof r === "string" && r.startsWith("$")) return <ByVariable {...props} name={r.slice(1)} />;
  if (r && typeof r === "object" && r.by != null) return <ByQuery {...props} />;
  return <One {...props} />;
}

/** One copy a value (its `$row`), titled by its words: `titles[value]` when given, else the value. */
function Copies({ values, props, titles = {} }: { values: string[]; props: Props; titles?: Record<string, string> }) {
  const { def } = props;
  if (!values.length) return null;
  return (
    <>
      {values.slice(0, MOST).map((v) => (
        <RowScope key={v} row={v}>
          <One {...props} def={{ ...def, id: `${def.id || "panel"}:${v}`,
            title: `${def.title || ""}${def.title ? ": " : ""}${titles[v] ?? v}` }} />
        </RowScope>
      ))}
    </>
  );
}

/** What a model query's part is called (`block.ec2-feed`: ec2-feed), a copy's title; its id stays its `$row`. */
const partName = (id: string) => (/^[a-z]+\.[^.]/.test(id) ? id.slice(id.indexOf(".") + 1) : id);

function ByVariable({ name, ...props }: Props & { name: string }) {
  const b = useScope().bound[name];
  return <Copies values={b?.values || []} props={props} />;
}

function ByQuery(props: Props) {
  const presets = usePresets();
  const { bound } = useScope();
  const panels = useMemo<Panel[]>(() => {
    const exp = presets ? expand(props.def.repeat.by, presets) : null;
    if (!exp || exp.error || exp.queries.length !== 1) return [];
    const q = exp.queries[0];
    return [{ id: "by", title: "", form: "component", queries: [{ ...q, vars: varsFor(q.text, q.source, bound) }] }];
  }, [presets, JSON.stringify(props.def.repeat), bound]); // eslint-disable-line react-hooks/exhaustive-deps
  const { byPanel } = usePanelResults(panels, { every: props.every, refreshKey: props.refreshKey });
  const got = byPanel.get("by")?.[0];
  const { columns, rows } = rowsOf(got);
  const values = [...new Set(rows.map((r) => String(r[columns[0]] ?? "")).filter(Boolean))];
  // (a model query's parts lead with their id, kind.name: each copy is titled by the part's name, as the model names it)
  const parts = panels[0]?.queries?.[0]?.source === "model" && (got as { of?: string } | undefined)?.of === "parts";
  const titles = parts ? Object.fromEntries(values.map((v) => [v, partName(v)])) : undefined;
  return <Copies values={values} props={props} titles={titles} />;
}

/** A query's own text (SQL, PromQL, the event query) is never filled: a variable there is bound by the server. */
const TEXTS = new Set(["sql", "promql", "events", "text"]);

/** A panel's words (`item: $session`, `$row`) with its variables' values, its queries' texts as written. */
function withWords(def: PanelDef, words: Record<string, string>): PanelDef {
  const fill = (v: unknown) => (typeof v === "string" && v.startsWith("$") && words[v.slice(1)] != null ? words[v.slice(1)] : v);
  const entry = (e: unknown) => (e && typeof e === "object" && !Array.isArray(e)
    ? Object.fromEntries(Object.entries(e).map(([k, v]) => [k, TEXTS.has(k) ? v : fill(v)])) : e);
  const query = (v: unknown) => (Array.isArray(v) ? v.map(entry) : entry(v));
  const repeat = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) && "by" in v   // (its query's words too)
    ? { ...v, by: query((v as { by: unknown }).by) } : v);
  const says = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) && "query" in v   // (its own query's words)
    ? { ...v, query: query((v as { query: unknown }).query) } : v);
  return Object.fromEntries(Object.entries(def).map(([k, v]) => [k, k === "on" || k === "text" ? v
    : k === "repeat" ? repeat(v) : k === "says" ? says(v) : k === "query" || k === "queries" ? query(v) : fill(v)])) as PanelDef;
}

function One({ def: declared, every, refreshKey, tools }: Props) {
  const { bound } = useScope();
  const words = wordsOf(bound);
  const def = useMemo(() => (Object.keys(words).length ? withWords(declared, words) : declared),
    [declared, JSON.stringify(words)]); // eslint-disable-line react-hooks/exhaustive-deps
  const kind = KINDS[def.panel];
  if (kind?.Frame) return <kind.Frame def={def} every={every} refreshKey={refreshKey} tools={tools} />;
  return (
    <PanelFrame panel={asQueryPanel(def)} tools={tools} className={`panel-kind-${def.panel}`}>
      {kind?.Body ? <kind.Body def={def} every={every} refreshKey={refreshKey} />
        : <p className="note lvl-error">Not a kind of panel: {String(def.panel)} (known: {Object.keys(KINDS).join(", ")}).</p>}
    </PanelFrame>
  );
}
