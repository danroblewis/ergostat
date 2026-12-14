import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { useApi } from "../../../hooks/useApi";
import { stamp } from "../../../lib/format";
import { agentHref } from "../../../lib/hrefs";
import { useScope, varsFor } from "../../../state/variables";
import { PanelFrame } from "../../charts/PanelView";
import { EventsTable, type RecordEvent } from "../../events";
import { QueryEditor } from "../../query";
import { NothingRecorded, RemoteEvents } from "../../recordEvents";
import { AppLink, Button, Check, Filters, Loading } from "../../ui";
import type { PanelBodyProps, PanelDef } from "../types";
import { usePanelApi } from "../usePanelApi";
import { asQueryPanel } from "./core";

/* A log's filter kept in the page's address (C7, an event query's, `draw: {filter: [...], address: true}`; it replaced
   the events kind in round 7): the event query's box (the workbench's, eventquery.py: plain words a full-text search
   for them as one phrase, else an expression of the event; "Unexplained only" puts unexplained() in it), the scope's
   words, the remotes' links (a remote's events, read there, in the log's place) and "Show runs" (the agents' runs'
   events), drawn in the panel above its events; `filter:` names which. What is chosen is kept in the page's address
   (q=, runs=1, and the scope: match=, about=, item=, machine=, remote=, from=, to=, window=1), so a link opens the same
   view; the log's own query (`{events: QUERY, item, system, match}`) is what it shows while the address names none,
   the box's words added to it. `read: true` says how the query was read above the events. Two such logs on one
   dashboard share the address's filter. */

const SCOPE = ["about", "from", "to", "machine", "item", "remote"] as const;
const WORD = /^[^\s'"()[\]=!<>+*,]+$/;
const KEYWORDS = new Set(["and", "or", "not", "in", "is", "if", "else"]);
const UNEXPLAINED = /\bunexplained\(\s*\)/;

/** The box's text as the event query reads it (eventquery.as_query): plain words a full-text search for them as one
 *  phrase; a phrase in double quotes beside them a phrase of its own, all of them in the event. */
export function asQuery(text: string): string {
  const terms = [...text.matchAll(/"([^"]*)"|(\S+)/g)].map((m) => ({ phrase: m[1], word: m[2] }));
  const ok = (t: { phrase?: string; word?: string }) => t.phrase != null
    ? !!t.phrase.trim() : WORD.test(t.word!) && !KEYWORDS.has(t.word!.toLowerCase()) && !t.word!.startsWith("$");
  if (terms.length && terms.every(ok)) {
    const phrases: string[] = [];
    let run: string[] = [];                          // the plain words in a row: one phrase
    for (const t of terms) {
      if (t.phrase == null) { run.push(t.word!); continue; }
      if (run.length) { phrases.push(run.join(" ")); run = []; }
      phrases.push(t.phrase.trim().split(/\s+/).join(" "));
    }
    if (run.length) phrases.push(run.join(" "));
    return phrases.map((x) => `has('${x.replace(/\\/g, "\\\\").replace(/'/g, "\\'")}')`).join(" and ");
  }
  return text.trim();
}

/** The query with unexplained() in it (on) or taken out (off): "Unexplained only". */
export function withUnexplained(text: string, on: boolean): string {
  const t = text.trim();
  if (on) {
    if (UNEXPLAINED.test(t)) return t;
    if (!t) return "unexplained()";
    const q = asQuery(t);
    return `unexplained() and ${/\bor\b/.test(q) ? `(${q})` : q}`;
  }
  return t.replace(/^unexplained\(\s*\)\s+and\s+/, "").replace(/\s+and\s+unexplained\(\s*\)/, "")
    .replace(/^unexplained\(\s*\)$/, "").trim();
}

const time = (v: unknown) => (v != null && v !== "" && Number.isFinite(+(v as number)) ? +(v as number) : undefined);

/** The panel's declaration with the address's filter over it: what its events are asked with. */
export function filteredDef(def: PanelDef, q: URLSearchParams): PanelDef {
  const out: PanelDef = { ...def };
  const match = q.get("match") || q.get("filter") || q.get("type");
  if (match) out.match = match;
  if (q.has("q")) out.query = q.get("q") || undefined;
  if (q.has("runs")) out.runs = q.get("runs") === "1";
  if (q.get("window") === "1") out.window = true;
  for (const k of SCOPE) {
    const v = q.get(k);
    if (!v) continue;
    out[k] = k === "from" || k === "to" ? time(v) : v;
  }
  if (out.remote) out.system = undefined;          // a remote's events are read there, of no system here
  return out;
}

/** The filter bar, over the panel's events: `def` is the panel as filtered (filteredDef), `own` as declared. */
export function EventsFilter({ def, own, has }: { def: PanelDef; own: PanelDef; has?: Set<string> }) {
  const shows = (what: string) => !has || has.has(what);
  const [, setQ] = useSearchParams();
  const { pathname } = useLocation();
  const query = String(def.query || "");
  const [typed, setTyped] = useState(query);
  useEffect(() => setTyped(query), [query]);
  const remotes = useApi<any>(shows("remotes") ? "items" : null, { n: 1 }, { window: false });

  const set = (changes: Record<string, string>) =>
    setQ((p) => {
      const n = new URLSearchParams(p);
      n.delete("filter");
      n.delete("type");
      for (const [k, v] of Object.entries(changes)) {
        if (v) n.set(k, v);
        else n.delete(k);
      }
      return n;
    }, { replace: true });
  const apply = (v = typed) => set({ q: v.trim() });
  const here = (rest: string) => `${pathname}${rest ? `?${rest}` : ""}`;

  const match = String(def.match || "");
  const scoped = !!def.window || !!match || SCOPE.some((k) => def[k] != null && def[k] !== "");
  const words: ReactNode[] = [
    match && `matching ${match}`,
    def.item && `about ${def.item}`,
    def.about && `of goal ${def.about}`,
    def.machine && <>from <AppLink className="agent-link" to={agentHref(String(def.machine))}>{String(def.machine)}</AppLink></>,
    def.remote && `of remote ${def.remote}`,
    def.window && "in the window",
    time(def.from) != null && `from ${stamp(time(def.from)!)}`,
    time(def.to) != null && `to ${stamp(time(def.to)!)}`,
  ].filter(Boolean);

  return (
    <Filters>
      {shows("query") && <>
        <div className="events-query">
          <QueryEditor source="expression" value={typed} onChange={setTyped} onSubmit={(v) => apply(v)}
            label="Filter the events: words, or an expression of the event"
            placeholder={`words, as one phrase · "a phrase" "another" · or source == 'ec2-feed' and data.detail.state == 'running' · unexplained()`} />
        </div>
        <Button onClick={() => apply()}>Filter</Button>
      </>}
      {shows("unexplained") && <Check
        label="Unexplained only"
        checked={UNEXPLAINED.test(query)}
        onChange={(ev) => { const v = withUnexplained(typed || query, ev.target.checked); setTyped(v); apply(v); }}
      />}
      {scoped && shows("scope") && (
        <span className="muted">
          {words.map((x, i) => <Fragment key={i}>{i ? ", " : ""}{x}</Fragment>)}{" "}
          <AppLink to={here(query ? "q=" + encodeURIComponent(query) : "")}>Show all</AppLink>
        </span>
      )}
      {shows("remotes") && <span className="remote-links">
        {(remotes.data?.remotes || []).map((r: any) => (
          <AppLink key={r.name} className={r.name === def.remote ? "on" : ""} to={here(`remote=${encodeURIComponent(r.name)}`)}
            title={`${r.url}: its events, read there`}>
            {`remote ${r.name}`}
          </AppLink>
        ))}
      </span>}
      {shows("runs") && <Check
        label={<>Show runs <span className="muted">(agent.started, agent.ran)</span></>}
        checked={!!def.runs}
        onChange={(ev) => set({ runs: ev.target.checked ? "1" : own.runs ? "0" : "" })}
      />}
    </Filters>
  );
}

/** A query's answer (GET /api/events?query=): its events, and how many matched and how they were read. */
interface Queried { events: RecordEvent[]; total: number; shown: number; scanned?: boolean; exact?: boolean; capped?: boolean;
  candidates?: number; walked?: number; unexplained?: string; dropped?: number; took_ms?: number }

/** The line saying how the query was read: matched, shown, through the index or scanned, capped, dropped, its time. */
function QuerySays({ a }: { a: Queried }) {
  const again = deliveredAgain(a.events);
  const how = a.scanned ? `the newest ${a.walked ?? ""} events scanned: no part of the query is indexed`
    : a.exact ? "from the index" : `${a.candidates ?? 0} candidates from the index, each evaluated`;
  return (
    <>
      {a.unexplained && <p className="note" data-testid="events-unexplained-note">{a.unexplained}</p>}
      <p className="muted small" data-testid="events-query-count">
        {a.unexplained && !a.total ? "Unexplained events: not counted"
          : `${a.total} event${a.total === 1 ? "" : "s"} match`}{a.shown < a.total ? `, the newest ${a.shown} shown` : ""}
        {again ? ` (each delivery counted: ${again} of the ${a.events.length} shown delivered more than once)` : ""}
        {` · ${how}${a.capped ? " (cut at the most it reads)" : ""}`}
        {a.dropped ? ` · ${a.dropped} a materialization now takes left out` : ""}
        {a.took_ms != null ? `, ${Math.round(a.took_ms)} ms` : ""}
      </p>
    </>
  );
}

/** How many of these events repeat an earlier one's delivery: the same type, source and data whole (an upstream's own
 *  event id in it, as EventBridge's data.id), recorded again under another id. */
export function deliveredAgain(evs: RecordEvent[]): number {
  const seen = new Set<string>();
  let again = 0;
  for (const e of evs) {
    if (!e.data || !Object.keys(e.data).length) continue;
    const sig = JSON.stringify([e.type, e.source, e.data]);
    if (seen.has(sig)) again += 1;
    else seen.add(sig);
  }
  return again;
}

const LIVE_EVERY = 2000;                          // a live tail's pace (B11)

/** C7 with `address: true`: an event query's log, the page's address's filter over the log's own query. */
export function AddressedEventLog({ def, every, refreshKey, tools }: PanelBodyProps & { tools?: ReactNode }) {
  const [qs] = useSearchParams();
  const { bound } = useScope();
  const draw: Record<string, any> = def.draw || {};
  const q: Record<string, any> = def.query && typeof def.query === "object" && !Array.isArray(def.query) ? def.query : {};
  const listed = JSON.stringify(draw.filter ?? null);
  const has = useMemo(() => new Set<string>(Array.isArray(draw.filter) ? draw.filter.map(String) : []), [listed]); // eslint-disable-line react-hooks/exhaustive-deps
  const asWritten = JSON.stringify(q);
  const own = useMemo<PanelDef>(() => ({ panel: "log", ...Object.fromEntries(["item", "system", "match"]   // (a $WORD not filled: none)
    .filter((k) => q[k] != null && q[k] !== "" && !String(q[k]).startsWith("$")).map((k) => [k, q[k]])) }), [asWritten]); // eslint-disable-line react-hooks/exhaustive-deps
  const key = qs.toString();
  const f = useMemo(() => filteredDef(own, qs), [own, key]); // eslint-disable-line react-hooks/exhaustive-deps
  const base = String(q.events || "").trim();
  const typed = String(f.query || "").trim();
  const text = base && typed ? `(${base}) and (${asQuery(typed)})` : base || typed;
  const words = Object.fromEntries(Object.entries(q.params && typeof q.params === "object" ? q.params : {})
    .filter(([k, v]) => typeof v === "string" && !(k in bound)).map(([k, v]) => [k, [v as string]]));
  const vars = { ...words, ...(varsFor(text, "events", bound) || {}) };
  const n = typeof q.n === "number" ? q.n : 80;
  const remote = typeof f.remote === "string" && f.remote ? f.remote : null;
  const asked: Record<string, unknown> = remote ? { remote, match: f.match, n } : {
    n, ...(text ? { query: text } : {}), ...(text && Object.keys(vars).length ? { vars: JSON.stringify(vars) } : {}),
    match: f.match, item: f.item, about: f.about, machine: f.machine, runs: !!f.runs, window: !!f.window,
    from: f.from, to: f.to, system: f.system,
  };
  const got = usePanelApi<any>("events", asked, def.live ? LIVE_EVERY : every, refreshKey);
  const queried: Queried | null = !remote && got.data && !Array.isArray(got.data) ? got.data : null;
  const evs: RecordEvent[] | undefined = queried ? queried.events : got.data;
  const match = typed || (typeof f.match === "string" ? f.match : "");
  const body = remote ? <RemoteEvents remote={remote} got={got} match={typeof f.match === "string" ? f.match : undefined} />
    : got.error ? <p className="muted" data-testid="events-query-error">{got.error.message}</p>   // (never the last answer's events under it)
    : !evs ? <Loading />
    : <>
      {draw.read && queried && <QuerySays a={queried} />}
      {evs.length ? <EventsTable events={evs} fold={!!draw.fold} compact={!!draw.compact} caption={def.title || "Events, the latest recorded first"} />
        : match ? <NothingRecorded match={match} scope={asked} /> : <p className="muted">{draw.empty || "Nothing recorded yet."}</p>}
    </>;
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title ?? "", note: def.note }} tools={tools} className="panel-kind-log">
      {has.size > 0 && <EventsFilter def={f} own={own} has={has} />}
      <div className={def.fit ? "panel-events" : "panel-table panel-events"}>{body}</div>
    </PanelFrame>
  );
}
