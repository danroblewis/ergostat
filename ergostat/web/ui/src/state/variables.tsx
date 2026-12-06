import { createContext, useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useApi } from "../hooks/useApi";
import { encodeQuery, type Answer } from "../lib/query";
import { clock, stamp } from "../lib/format";

/** A moment as a head says it: its clock time today, else its date and time. */
const clockOf = (t: number) => (new Date(t * 1000).toDateString() === new Date().toDateString() ? clock(t) : stamp(t));
import { useTime } from "./time";

/* A dashboard's variables and what its panels share while they are used (the component sheets' behaviours, approved
   2026-11-29; spec/dashboards.py `variables:`): each variable's value chosen in the dashboard's top row or set by a
   panel's click (B2), kept in the address (var-NAME=VALUE) so a link opens the same view; its values asked of its
   `values:` query, or written out as a list (`values: [itself, sessions, runs]`); a value no one chose its default (all, latest: the first its values or a panel offers, none, or a
   value). And the time hovered on a panel whose axis is shared (B5), held outside React's state so a hover redraws
   only what draws it. A query reads a variable as a value, never as text: SQL as `:NAME`, PromQL `$NAME`, the event
   query `$NAME` (the server binds each). */

export interface Variable { values: { sql?: string; promql?: string } | string[] | null; default: string; title?: string }
export type Variables = Record<string, Variable>;

/** What a query is sent of each variable it names: the values chosen (none: null in SQL), and whether that is all. */
export interface Bound { values: string[]; all: boolean }

/** A page's scope (the design panel's parent query, a prototype: scratchpad p-pqdesign/synthesis.md): named narrowing
 *  steps, `{item: "item $item", range: "between $from and $to"}`, that a panel's model query continues by starting
 *  with the word `scope` (`scope except range | through | as spans`). */
export type ScopeSteps = Record<string, string>;

/** A panel's model query with its leading `scope` (or `scope except A, B`) written out as the page's steps: `all |`
 *  and each step not excepted, in order. A text that does not start with `scope`, or a page with none, is as written. */
export function expandScope(text: string, steps: ScopeSteps | undefined): string {
  if (!steps || !Object.keys(steps).length) return text;
  const m = /^\s*scope(?:\s+except\s+([\w-]+(?:\s*,\s*[\w-]+)*))?\s*(?=\||$)/.exec(text);
  if (!m) return text;
  const left = new Set((m[1] || "").split(",").map((x) => x.trim()).filter(Boolean));
  const kept = Object.entries(steps).filter(([k]) => !left.has(k)).map(([, v]) => v);
  return ["all", ...kept].join(" | ") + text.slice(m[0].length).replace(/^\s*/, " ");
}

/** The steps a panel's query leaves out of the page's scope (`scope except range`): what it says it differs by. */
export function exceptedOf(text: unknown): string[] {
  const m = typeof text === "string" ? /^\s*scope\s+except\s+([\w-]+(?:\s*,\s*[\w-]+)*)/.exec(text) : null;
  return m ? m[1].split(",").map((x) => x.trim()) : [];
}

interface Scope {
  declared: Variables;
  /** the page's scope: its named narrowing steps (none: a page without one) */
  steps: ScopeSteps;
  /** each variable's values now: chosen, else its default */
  bound: Record<string, Bound>;
  /** the value chosen in the address, if any */
  chosen: (name: string) => string | null;
  /** choose a value (null: let it go, its default again) */
  set: (name: string, value: string | null) => void;
  /** choose several at once (a range brushed: its start and end), in one change of the address */
  setMany: (values: Record<string, string | null>) => void;
  /** the values its `values:` query lists (undefined while asked) */
  options: (name: string) => string[] | undefined;
  /** a panel's first row, offered as `latest` for a variable it sets (B2) */
  offer: (name: string, value: string | null) => void;
  hover: HoverStore;
  links: LinkStore;
}

/** Which names a gesture is about to set (the writer's panel hovered or dragged on) and which name a reader's term is
 *  hovered (its writer outlined): the feedforward hairline and the trace (story 20's prototype; design round 3). */
export class LinkStore {
  writing: string[] = [];
  source: string | null = null;
  private listeners = new Set<() => void>();
  setWriting(ns: string[]) { if (ns.join() === this.writing.join()) return; this.writing = ns; this.listeners.forEach((f) => f()); }
  setSource(n: string | null) { if (n === this.source) return; this.source = n; this.listeners.forEach((f) => f()); }
  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
}

/** The time hovered on a shared axis (B5): who hovered, and when. */
export class HoverStore {
  t: number | null = null;
  from = "";
  private listeners = new Set<() => void>();
  set(t: number | null, from: string) {
    if (t === this.t && from === this.from) return;
    this.t = t;
    this.from = from;
    this.listeners.forEach((f) => f());
  }
  subscribe = (f: () => void) => { this.listeners.add(f); return () => { this.listeners.delete(f); }; };
}

const NONE: Scope = {
  declared: {}, steps: {}, bound: {}, chosen: () => null, set: () => undefined, setMany: () => undefined, options: () => undefined, offer: () => undefined,
  hover: new HoverStore(), links: new LinkStore(),
};
const ScopeContext = createContext<Scope>(NONE);

const key = (name: string) => `var-${name}`;

/** The values of the variables whose `values:` is SQL, in one ask; PromQL's label_values each of its own. */
function useOptions(declared: Variables): Record<string, string[] | undefined> {
  const { seconds, span, at } = useTime();
  const asked = (v: Variable) => (v.values && !Array.isArray(v.values) ? v.values : null);
  const sql = Object.entries(declared).filter(([, v]) => asked(v)?.sql);
  const q = sql.length ? encodeQuery({ since: span, until: at, points: 2,
    queries: sql.map(([n, v]) => ({ id: n, source: "sql", text: asked(v)!.sql! })) }) : null;
  const got = useApi<Answer>(q ? "query" : null, { q }, { window: false });
  const prom = Object.entries(declared).find(([, v]) => asked(v)?.promql);   // (one: a dashboard rarely has more)
  const pq = prom ? encodeQuery({ source: "promql", text: asked(prom[1])!.promql!, since: seconds, until: at }) : null;
  const listed = useApi<{ values?: string[] }>(pq ? "query/values" : null, { q: pq }, { window: false });
  return useMemo(() => {
    const out: Record<string, string[] | undefined> = {};
    for (const r of got.data?.results || []) {
      out[r.id] = r.error ? [] : (r.rows || []).map((row) => String((row as unknown[])[0] ?? "")).filter((x) => x !== "");
    }
    if (prom) out[prom[0]] = listed.data ? listed.data.values || [] : undefined;
    // (a list written out: its own words, asked of nothing)
    for (const [n, v] of Object.entries(declared)) if (Array.isArray(v.values)) out[n] = v.values.map(String);
    return out;
  }, [got.data, listed.data, prom?.[0], declared]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** A listed value that means *when I last looked at this page* (docs/stories/16: since I last looked): sent as the
 *  moment of the viewer's previous visit to this address, kept in this browser alone (a convenience, never the
 *  record); on a first visit, the last 15 minutes. */
export const LAST_LOOK = "last look";
const lookKey = (path: string) => `ergostat.looked:${path}`;

/** The moment (seconds since 1970, as text) of the viewer's previous look at this address, when a variable lists
 *  `last look`; this look is kept for the next. Read once, when the dashboard is opened. */
function useLastLook(declared: Variables): string | null {
  const { pathname } = useLocation();
  const wanted = Object.values(declared).some((v) => Array.isArray(v.values) && v.values.map(String).includes(LAST_LOOK));
  const [prev] = useState<string | null>(() => {
    if (!wanted) return null;
    let was: string | null = null;
    try {
      was = window.localStorage.getItem(lookKey(pathname));
      window.localStorage.setItem(lookKey(pathname), String(Math.floor(Date.now() / 1000)));
    } catch { /* (no storage: the first visit's words) */ }
    return was && /^\d+$/.test(was) ? was : null;
  });
  return prev;
}

/** The variables as declared, a `values: none` (the word) read as no values: set only by a panel's click. */
export function listedOnly(variables?: Variables | null): Variables {
  return Object.fromEntries(Object.entries(variables || {}).map(([n, v]) =>
    [n, v && typeof v.values !== "object" ? { ...v, values: null } : v]));
}

/** The variables a dashboard lists in its top row: those whose values a query lists. */
export const listedVariables = (variables?: Variables | null): [string, Variable][] =>
  Object.entries(listedOnly(variables)).filter(([, v]) => v.values);

export function DashboardScope({ variables, scope, read, children }: { variables?: Variables | null; scope?: ScopeSteps | null;
  /** the variables some panel of the page reads (none given: every one): choosing one is a step Back undoes (a
   *  history entry); choosing one nothing reads only marks it, and replaces the entry (the design panel, round 3) */
  read?: string[]; children: ReactNode }) {
  const readers = useMemo(() => (read ? new Set(read) : null), [JSON.stringify(read ?? null)]); // eslint-disable-line react-hooks/exhaustive-deps
  const [links] = useState(() => new LinkStore());
  useBoundedUndo();
  const steps = useMemo(() => scope || {}, [JSON.stringify(scope || {})]); // eslint-disable-line react-hooks/exhaustive-deps
  // (`values: none`, as YAML and a design write it: a variable set only by a panel's click, with no values listed)
  const declared = useMemo(() => listedOnly(variables), [JSON.stringify(variables || {})]); // eslint-disable-line react-hooks/exhaustive-deps
  const [q, setQ] = useSearchParams();
  const opts = useOptions(declared);
  const [offered, setOffered] = useState<Record<string, string | null>>({});
  const [hover] = useState(() => new HoverStore());
  const looked = useLastLook(declared);
  const chosen = useCallback((name: string) => q.get(key(name)), [q]);
  const set = useCallback((name: string, value: string | null) => setQ((p) => {
    const n = new URLSearchParams(p);
    if (value == null) n.delete(key(name)); else n.set(key(name), value);
    return n;
  }, { replace: !!readers && !readers.has(name) }), [setQ, readers]);   // (a history entry when a panel reads it: Back undoes it)
  const setMany = useCallback((values: Record<string, string | null>) => setQ((p) => {
    const n = new URLSearchParams(p);
    for (const [name, value] of Object.entries(values)) if (value == null) n.delete(key(name)); else n.set(key(name), value);
    return n;
  }, { replace: !!readers && !Object.keys(values).some((n) => readers.has(n)) }), [setQ, readers]);
  const offer = useCallback((name: string, value: string | null) =>
    setOffered((o) => (o[name] === value ? o : { ...o, [name]: value })), []);
  const bound = useMemo(() => {
    const out: Record<string, Bound> = {};
    for (const [name, v] of Object.entries(declared)) {
      const c = q.get(key(name));
      const all = opts[name] || [];
      if (c != null) out[name] = { values: [c], all: false };
      else if (v.default === "all") out[name] = { values: all, all: true };
      else if (v.default === "none") out[name] = { values: [], all: false };
      else if (v.default === "latest" || v.default === "first") {
        const first = v.values ? all[0] : offered[name];
        out[name] = { values: first != null ? [first] : [], all: false };
      } else out[name] = { values: [v.default], all: false };
      // (last look: the moment of the viewer's previous look, else the last 15 minutes)
      out[name] = { ...out[name], values: out[name].values.map((x) => (x === LAST_LOOK ? looked ?? "15m" : x)) };
    }
    return out;
  }, [declared, q, opts, offered, looked]);
  const value = useMemo<Scope>(() => ({ declared, steps, bound, chosen, set, setMany, options: (n) => opts[n], offer, hover, links }),
    [declared, steps, bound, chosen, set, setMany, opts, offer, hover, links]);
  return <ScopeContext.Provider value={value}>{children}</ScopeContext.Provider>;
}

export const useScope = () => useContext(ScopeContext);

/** Cmd-Z (Ctrl-Z) steps back through this page's choices, as Back does, and stops at the page's first state (Back goes
 *  on past it); Shift-Cmd-Z steps forward. A focused text field keeps Cmd-Z for itself. */
function useBoundedUndo() {
  const navigate = useNavigate();
  const [start] = useState<number>(() => Number((window.history.state as { idx?: number } | null)?.idx ?? 0));
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== "z") return;
      const t = e.target as HTMLElement | null;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      const idx = Number((window.history.state as { idx?: number } | null)?.idx ?? 0);
      if (e.shiftKey) { e.preventDefault(); navigate(1); return; }
      if (idx > start) { e.preventDefault(); navigate(-1); }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [navigate, start]);
}

/** The time hovered on the dashboard's shared axis (B5), and who hovered it. */
export function useHovered(): { t: number | null; from: string; set: (t: number | null, from: string) => void; store: HoverStore } {
  const { hover } = useScope();
  const t = useSyncExternalStore(hover.subscribe, () => hover.t);
  const from = useSyncExternalStore(hover.subscribe, () => hover.from);
  return { t, from, set: (x, f) => hover.set(x, f), store: hover };
}

/** The variables a text names: SQL's `:NAME`, PromQL's and the event query's `$NAME` (of those declared, and `row`). */
export function named(text: unknown, names: string[], source: string): string[] {
  if (typeof text !== "string") return [];
  return names.filter((n) => new RegExp(source === "sql" ? `:${n}\\b` : `\\$(${n}\\b|\\{${n}\\})`).test(text));
}

/** A query's `vars`: each variable it names, as its source takes it (SQL: one value or none, null; all is null too; a
 *  model query: one value, or none when all or none is chosen, and then its `where PROP = $NAME` filters nothing). */
export function varsFor(text: unknown, source: string, bound: Record<string, Bound>): Record<string, string[]> | undefined {
  const names = named(text, Object.keys(bound), source);
  if (!names.length) return undefined;
  return Object.fromEntries(names.map((n) => [n, (source === "sql" || source === "model") && bound[n].all ? [] : bound[n].values]));
}

/** A panel's `$NAME` words (`item: $session`, a repeated copy's `$row`) filled with the variable's one value; one with
 *  none, or several, is left as written (asked null). */
export function wordsOf(bound: Record<string, Bound>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [n, b] of Object.entries(bound)) if (b.values.length === 1 && !b.all) out[n] = b.values[0];
  return out;
}

/** The scope a repeated copy (a panel's, or a row's and every panel in it) is drawn in: its dashboard's, with `row`
 *  bound (B9) and each of `words` (the repeat query's row's columns, or a repeated variable's one value). */
export function RowScope({ row, words, children }: { row: string; words?: Record<string, string>; children: ReactNode }) {
  const s = useScope();
  const said = JSON.stringify(words || {});
  const value = useMemo<Scope>(() => {
    const more = Object.fromEntries(Object.entries(words || {}).map(([k, v]) => [k, { values: [v], all: false }]));
    return { ...s, bound: { ...s.bound, ...more, row: { values: [row], all: false } } };
  }, [s, row, said]); // eslint-disable-line react-hooks/exhaustive-deps
  return <ScopeContext.Provider value={value}>{children}</ScopeContext.Provider>;
}

/** Words carried in from elsewhere (a panel opened on the Query page with its page's variables, `$row` among them):
 *  each bound to its one value, as a repeated copy's words are. */
export function WordsScope({ words, children }: { words: Record<string, string>; children: ReactNode }) {
  const s = useScope();
  const said = JSON.stringify(words);
  const value = useMemo<Scope>(() => {
    const more = Object.fromEntries(Object.entries(words).map(([k, v]) => [k, { values: [v], all: false }]));
    return { ...s, bound: { ...s.bound, ...more } };
  }, [s, said]); // eslint-disable-line react-hooks/exhaustive-deps
  return <ScopeContext.Provider value={value}>{children}</ScopeContext.Provider>;
}

/** A panel's first row offered as the `latest` of the variable it sets, while it has rows. */
export function useOffer(name: string | undefined, value: unknown) {
  const { offer } = useScope();
  const v = value == null ? null : String(value);
  useEffect(() => { if (name) offer(name, v); }, [name, v, offer]);
}

/** The click-set variables (values: none) chosen now among `names`, said as a line says them: a range's two ends as
 *  "from 11:00 to 14:30", another as "part valve.triage"; each with what lets it go. (The prototype's page line and an
 *  empty panel's words: scratchpad p-pqdesign/synthesis.md.) */
export function chosenSaid(s: Pick<Scope, "declared" | "chosen" | "setMany">, names?: string[]):
  { key: string; words: string; go: () => void }[] {
  const set = Object.entries(s.declared).filter(([n, v]) => !v.values && s.chosen(n) != null && (!names || names.includes(n)))
    .map(([n]) => n);
  const out: { key: string; words: string; go: () => void }[] = [];
  const t = (v: string | null) => (v != null && /^\d{9,11}$/.test(v) ? clockOf(Number(v)) : String(v));
  if (set.includes("from") || set.includes("to")) {
    const a = s.chosen("from"), b = s.chosen("to");
    out.push({ key: "range", words: a && b ? `${t(a)} to ${t(b)}` : a ? `from ${t(a)}` : `until ${t(b)}`,
      go: () => s.setMany({ from: null, to: null }) });
  }
  for (const n of set.filter((x) => x !== "from" && x !== "to")) {
    out.push({ key: n, words: `${s.declared[n].title || n} ${t(s.chosen(n))}`, go: () => s.setMany({ [n]: null }) });
  }
  return out;
}
