import { Fragment, useEffect, useState, type ReactNode } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { useApi } from "../../../hooks/useApi";
import { stamp } from "../../../lib/format";
import { agentHref } from "../../../lib/hrefs";
import { QueryEditor } from "../../query";
import { AppLink, Button, Check, Filters } from "../../ui";
import type { PanelDef } from "../types";

/* An events panel's own filter (`filter: true`): the event query's box (the workbench's, eventquery.py: plain words a
   full-text search, `aws` has('aws'), else an expression of the event; "Unexplained only" puts unexplained() in it),
   the scope's words, the remotes' links and "Show runs", drawn in the panel above its events. Like the
   projection page's chosen state, what is chosen is kept in the page's address (q=, runs=1, and the scope:
   match=, about=, item=, machine=, remote=, from=, to=, window=1), so a link opens the same view; the panel's own
   `query:`, `runs:` and scope are what it shows while the address names none (what a dashboard saves). Two filtering
   events panels on one dashboard share the address's filter. */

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
export function EventsFilter({ def, own }: { def: PanelDef; own: PanelDef }) {
  const [, setQ] = useSearchParams();
  const { pathname } = useLocation();
  const query = String(def.query || "");
  const [typed, setTyped] = useState(query);
  useEffect(() => setTyped(query), [query]);
  const remotes = useApi<any>("items", { n: 1 }, { window: false });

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
      <div className="events-query">
        <QueryEditor source="expression" value={typed} onChange={setTyped} onSubmit={(v) => apply(v)}
          label="Filter the events: words, or an expression of the event"
          placeholder={`words, as one phrase · "a phrase" "another" · or source == 'ec2-feed' and data.detail.state == 'running' · unexplained()`} />
      </div>
      <Button onClick={() => apply()}>Filter</Button>
      <Check
        label="Unexplained only"
        checked={UNEXPLAINED.test(query)}
        onChange={(ev) => { const v = withUnexplained(typed || query, ev.target.checked); setTyped(v); apply(v); }}
      />
      {scoped && (
        <span className="muted">
          {words.map((x, i) => <Fragment key={i}>{i ? ", " : ""}{x}</Fragment>)}{" "}
          <AppLink to={here(query ? "q=" + encodeURIComponent(query) : "")}>Show all</AppLink>
        </span>
      )}
      <span className="remote-links">
        {(remotes.data?.remotes || []).map((r: any) => (
          <AppLink key={r.name} className={r.name === def.remote ? "on" : ""} to={here(`remote=${encodeURIComponent(r.name)}`)}
            title={`${r.url}: its events, read there`}>
            {`remote ${r.name}`}
          </AppLink>
        ))}
      </span>
      <Check
        label={<>Show runs <span className="muted">(agent.started, agent.ran)</span></>}
        checked={!!def.runs}
        onChange={(ev) => set({ runs: ev.target.checked ? "1" : own.runs ? "0" : "" })}
      />
    </Filters>
  );
}
