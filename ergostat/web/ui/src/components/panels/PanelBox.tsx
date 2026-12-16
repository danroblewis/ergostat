import { useEffect, useMemo, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { stamp } from "../../lib/format";
import { scopeHref } from "../../lib/hrefs";
import { expand, PARAMS, usePresets } from "../../lib/presets";
import type { Panel } from "../../lib/query";
import { chosenSaid, exceptedOf, named, RowScope, useScope, varsFor, wordsOf } from "../../state/variables";
import { AppLink, Button } from "../ui";
import { PanelChosen, PanelFrame } from "../charts/PanelView";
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
  return useCopiesAnswered(rep, opts).copies;
}

/** The copies, and whether they are known yet: the query that makes them has answered (a busy answer is not an answer:
 *  the page asks it again), so that no copy yet is never taken for none. */
export function useCopiesAnswered(rep: unknown, opts: { every?: number | null; refreshKey?: unknown } = {}): { copies: Copy[]; answered: boolean } {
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
  const answered = !!name || (!!got && (got as { error_kind?: string }).error_kind !== "busy");
  const copies = useMemo(() => {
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
  return { copies, answered };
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

/** A chosen value as the head says it: a moment (seconds since 1970, as a brushed range's ends are) as a time. */
const said = (v: string | null) => (v != null && /^\d{9,11}$/.test(v) ? stamp(Number(v)) : v);

/** A variable set only by a panel's click (values: none), said in the head of each panel whose query reads it while a
 *  value is chosen ("state stopped ×"), with a way to let it go: what filters this panel, beside it. */
function useChosenSaid(def: PanelDef): ReactNode {
  const s = useScope();
  const names = Object.keys(s.declared).filter((n) => !s.declared[n].values);
  const read = [...new Set(texts(def).flatMap(([src, t]) => named(t, names, src)))];
  const said = chosenSaid(s, read);
  if (!said.length) return null;
  return (
    <>
      {said.map((x) => (
        // (each value it reads, in ink, with ×; hovered, the panel that chose it is outlined: the trace)
        <span key={x.key} className="panel-chosen small" data-chosen={x.key}
          onMouseEnter={() => s.links.setSource(x.key === "range" ? "from" : x.key)} onMouseLeave={() => s.links.setSource(null)}>
          {x.words}{" "}
          <Button variant="ghost" title="Let it go" aria-label={`Let ${x.words} go`} onClick={x.go}>×</Button>
        </span>
      ))}
    </>
  );
}

/** The names a panel's gestures set: a click's `{set: NAME}`, a drag's `{set: [FROM, TO]}`. */
function setsOf(def: PanelDef): string[] {
  const on = (def.on || {}) as Record<string, unknown>;
  return Object.values(on).flatMap((d) => {
    const v = d && typeof d === "object" ? (d as { set?: unknown }).set : undefined;
    return (Array.isArray(v) ? v : [v]).filter((x): x is string => typeof x === "string");
  });
}

/** The feedforward hairline and the trace (design round 3): hovering (or dragging on) a panel that sets names marks in
 *  the accent every panel whose query reads one of them; hovering a value in a reader's head outlines the panel that
 *  set it. Marked on the panel's frame by its id. */
function useLinks(def: PanelDef) {
  const s = useScope();
  const id = def.id || "";
  const sets = setsOf(def);
  const names = Object.keys(s.declared);
  const reads = [...new Set(texts(def).flatMap(([src, t]) => named(t, names, src)))].filter((n) => !sets.includes(n));
  const key = `${sets.join()}|${reads.join()}`;
  useEffect(() => {
    if (!id) return;
    let el: HTMLElement | null = null;
    const enter = () => s.links.setWriting(sets);
    const leave = () => s.links.setWriting([]);
    const mark = () => {
      if (!el) return;
      el.classList.toggle("panel-will-change", reads.some((n) => s.links.writing.includes(n)));
      el.classList.toggle("panel-source", !!s.links.source && sets.includes(s.links.source));
    };
    const find = () => {
      el = document.querySelector<HTMLElement>(`article[data-panel="${CSS.escape(id)}"]`);
      if (el && sets.length) { el.addEventListener("mouseenter", enter); el.addEventListener("mouseleave", leave); }
      mark();
      return !!el;
    };
    const t = find() ? null : window.setInterval(() => { if (find() && t) window.clearInterval(t); }, 300);
    const off = s.links.subscribe(mark);
    return () => { off(); if (t) window.clearInterval(t); el?.removeEventListener("mouseenter", enter); el?.removeEventListener("mouseleave", leave); };
  }, [id, key, s.links]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** Where "Open in Query" goes for a panel: its first query (its source and text), its kind and its options, on the
 *  Query page of its system, with the words it reads (`vars`: the page's own, `$slice` its address, which the Query page
 *  writes out as the query it is; a dashboard's variables and a repeated copy's `$row`, each its one value). None for a
 *  panel with no query of its own (a diagram of the page's address, a document of its own words). */
export function queryHref(def: PanelDef, words: Record<string, string>): string | null {
  const es = [def.query, def.queries].flatMap((q) => (Array.isArray(q) ? q : q ? [q] : []))
    .filter((e: any) => e && typeof e === "object");
  for (const e of es as Record<string, unknown>[]) {
    const source = (["model", "sql", "promql", "events"] as const).find((k) => typeof e[k] === "string");
    if (!source) continue;
    const text = String(e[source]);
    const page = Object.fromEntries((PARAMS as readonly string[]).filter((k) => typeof e[k] === "string" && !String(e[k]).startsWith("$"))
      .map((k) => [k, String(e[k])]));
    const read = named(text, Object.keys(words), source);
    const vars: Record<string, string> = { ...Object.fromEntries(read.map((n) => [n, words[n]])), ...page };
    const system = vars.system ?? "";
    delete vars.system;
    const q = new URLSearchParams({ source, q: text });
    if (def.panel && def.panel !== "row") q.set("kind", def.panel);
    if (def.draw && typeof def.draw === "object" && Object.keys(def.draw).length) q.set("draw", JSON.stringify(def.draw));
    if (Object.keys(vars).length) q.set("vars", JSON.stringify(vars));
    return scopeHref(system, "query", q.toString());
  }
  return null;
}

/** "Open in Query": a small link in a panel's head, beside its tools, to its query on the Query page (queryHref). */
function OpenInQuery({ def, words }: { def: PanelDef; words: Record<string, string> }) {
  const { pathname } = useLocation();
  const to = queryHref(def, words);
  if (!to || /(^|\/)query$/.test(pathname)) return null;      // (on the Query page itself: it is there already)
  const t = def.title || "this panel";
  return <AppLink to={to} className="panel-open-query small" data-testid="open-in-query"
    title="Its query on the Query page, with this page's words, to explore and change there"
    aria-label={`Open in Query: ${t}`}>Open in Query</AppLink>;
}

function One({ def: declared, every, refreshKey, tools: given }: Props) {
  const { bound } = useScope();
  useLinks(declared);
  const words = wordsOf(bound);
  const def = useMemo(() => (Object.keys(words).length ? withWords(declared, words) : declared),
    [declared, JSON.stringify(words)]); // eslint-disable-line react-hooks/exhaustive-deps
  // (what filters it, said in its caption line; Open in Query and the page's own tools over its corner)
  const chosen = useChosenSaid(declared);
  const open = <OpenInQuery def={declared} words={words} />;
  const tools = given ? <>{open}{given}</> : open;
  const kind = KINDS[def.panel];
  const body = kind?.Frame ? <kind.Frame def={def} every={every} refreshKey={refreshKey} tools={tools} />
    : <PanelFrame panel={asQueryPanel(def)} tools={tools} className={`panel-kind-${def.panel}`}>
      {kind?.Body ? <kind.Body def={def} every={every} refreshKey={refreshKey} />
        : <p className="note lvl-error">Not a kind of panel: {String(def.panel)} (known: {Object.keys(KINDS).join(", ")}).</p>}
    </PanelFrame>;
  // (a panel drawn inside another's frame, a document's own panels, takes no caption of the outer one's)
  return <PanelChosen.Provider value={chosen}>{body}</PanelChosen.Provider>;
}
