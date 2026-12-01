import { useMemo, type ReactNode } from "react";
import { expand, usePresets } from "../../lib/presets";
import type { Panel } from "../../lib/query";
import { named, RowScope, useScope, varsFor, wordsOf } from "../../state/variables";
import { Button } from "../ui";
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
  if (isRepeat(r)) return <Repeated {...props} />;
  return <One {...props} />;
}

/** Whether a `repeat:` is one the page draws copies of (`$VARIABLE`, `{by: QUERY}`; `row` is a component's own). */
export const isRepeat = (r: unknown): boolean =>
  (typeof r === "string" && r.startsWith("$")) || (!!r && typeof r === "object" && (r as { by?: unknown }).by != null);

/** One copy of what is repeated: its `$row`, the words its scope binds (its row's columns, or the variable's value),
 *  and its title's words (a model query's part: its name). */
export interface Copy { row: string; words: Record<string, string>; title: string }

/** What a model query's part is called (`block.ec2-feed`: ec2-feed), a copy's title; its id stays its `$row`. */
const partName = (id: string) => (/^[a-z]+\.[^.]/.test(id) ? id.slice(id.indexOf(".") + 1) : id);
const WORD = /^[A-Za-z_][A-Za-z0-9_]*$/;

/** The copies a `repeat:` makes (B9), a panel's or a row's (the same binding): one per value of `$VARIABLE` (each
 *  copy binding `$row` and the variable to it), or per row of `{by: QUERY}`'s answer (its first column `$row`, each
 *  other column whose name is a word bound by its name, unless the dashboard has that word already). A model query's
 *  parts lead with their id (`kind.name`): a copy also binds `name` (the part's name, its title) and its kind's word
 *  (`goal: events-explained`). At most 24. */
export function useCopies(rep: unknown, opts: { every?: number | null; refreshKey?: unknown } = {}): Copy[] {
  const presets = usePresets();
  const { bound } = useScope();
  const name = typeof rep === "string" && rep.startsWith("$") ? rep.slice(1) : null;
  const by = !name && rep && typeof rep === "object" ? (rep as { by?: unknown }).by : undefined;
  const panels = useMemo<Panel[]>(() => {
    const exp = by != null && presets ? expand(by, presets) : null;
    if (!exp || exp.error || exp.queries.length !== 1) return [];
    const q = exp.queries[0];
    return [{ id: "by", title: "", form: "component", queries: [{ ...q, vars: varsFor(q.text, q.source, bound) }] }];
  }, [presets, JSON.stringify(by), bound]); // eslint-disable-line react-hooks/exhaustive-deps
  const { byPanel } = usePanelResults(panels, { every: opts.every, refreshKey: opts.refreshKey });
  const got = byPanel.get("by")?.[0];
  return useMemo(() => {
    if (name) return (bound[name]?.values || []).slice(0, MOST).map((v) => ({ row: v, words: { [name]: v }, title: v }));
    const { columns, rows } = rowsOf(got);
    // (a model query's parts lead with their id, kind.name: each copy is titled by the part's name, as the model names it)
    const parts = panels[0]?.queries?.[0]?.source === "model" && (got as { of?: string } | undefined)?.of === "parts";
    const seen = new Set<string>();
    const out: Copy[] = [];
    for (const r of rows) {
      const row = String(r[columns[0]] ?? "");
      if (!row || seen.has(row)) continue;
      seen.add(row);
      const words: Record<string, string> = {};
      for (const c of columns.slice(1)) {
        if (WORD.test(c) && !(c in bound) && r[c] != null && typeof r[c] !== "object") words[c] = String(r[c]);
      }
      if (parts && /^[a-z]+\.[^.]/.test(row)) {
        const kind = row.slice(0, row.indexOf("."));
        if (!("name" in words) && !("name" in bound)) words.name = partName(row);
        if (!(kind in words) && !(kind in bound)) words[kind] = partName(row);
      }
      // (rows that name a part by its id beside its name, as counted's do: titled by the name too)
      const named = !parts && words.name != null && partName(row) === words.name;
      out.push({ row, words, title: parts || named ? partName(row) : row });
      if (out.length >= MOST) break;
    }
    return out;
  }, [name, bound, got, panels]);
}

/** A panel drawn once per copy, each in its copy's scope, titled `TITLE: its words`. */
function Repeated(props: Props) {
  const { def } = props;
  const copies = useCopies(def.repeat, props);
  return (
    <>
      {copies.map((c) => (
        <RowScope key={c.row} row={c.row} words={c.words}>
          <One {...props} def={{ ...def, id: `${def.id || "panel"}:${c.row}`,
            title: `${def.title || ""}${def.title ? ": " : ""}${c.title}` }} />
        </RowScope>
      ))}
    </>
  );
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

/** The query texts of a panel (each entry's model, SQL, PromQL or events text), with the source each is in. */
function texts(def: PanelDef): [string, string][] {
  const all = [def.query, def.queries].flatMap((q) => (Array.isArray(q) ? q : q ? [q] : []));
  return all.flatMap((e: any) => (e && typeof e === "object"
    ? (["model", "sql", "promql", "events"] as const).filter((s) => typeof e[s] === "string").map((s) => [s, e[s] as string] as [string, string])
      .concat(typeof e.text === "string" ? [[String(e.source || "model"), e.text]] : [])
    : []));
}

/** A variable set only by a panel's click (values: none), said in the head of each panel whose query reads it while a
 *  value is chosen ("state stopped ×"), with a way to let it go: what filters this panel, beside it. */
function ChosenSaid({ def }: { def: PanelDef }) {
  const s = useScope();
  const set = Object.entries(s.declared).filter(([n, v]) => !v.values && s.chosen(n) != null).map(([n]) => n);
  if (!set.length) return null;
  const read = new Set(texts(def).flatMap(([src, t]) => named(t, set, src)));
  if (!read.size) return null;
  return (
    <>
      {[...read].map((n) => {
        const t = s.declared[n].title || n;
        return (
          <span key={n} className="panel-chosen small" data-chosen={n}>
            <span className="muted">{t}</span> {s.chosen(n)}{" "}
            <Button variant="ghost" title={`Let it go: every ${t}`} aria-label={`Let ${t} go`} onClick={() => s.set(n, null)}>×</Button>
          </span>
        );
      })}
    </>
  );
}

function One({ def: declared, every, refreshKey, tools: given }: Props) {
  const { bound } = useScope();
  const words = wordsOf(bound);
  const def = useMemo(() => (Object.keys(words).length ? withWords(declared, words) : declared),
    [declared, JSON.stringify(words)]); // eslint-disable-line react-hooks/exhaustive-deps
  const chosen = <ChosenSaid def={declared} />;
  const tools = given ? <>{chosen}{given}</> : chosen;
  const kind = KINDS[def.panel];
  if (kind?.Frame) return <kind.Frame def={def} every={every} refreshKey={refreshKey} tools={tools} />;
  return (
    <PanelFrame panel={asQueryPanel(def)} tools={tools} className={`panel-kind-${def.panel}`}>
      {kind?.Body ? <kind.Body def={def} every={every} refreshKey={refreshKey} />
        : <p className="note lvl-error">Not a kind of panel: {String(def.panel)} (known: {Object.keys(KINDS).join(", ")}).</p>}
    </PanelFrame>
  );
}
