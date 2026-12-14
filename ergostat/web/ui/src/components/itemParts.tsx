import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { dur, stamp, usd } from "../lib/format";
import { eventsHref, itemHref } from "../lib/hrefs";
import { FieldValue } from "./items";
import { Empty, Note } from "./ui";

/* An item's history (pages.js pageItem): each event, newest first, with what it changed; the Item page and any
   dashboard draw it alike (the log panel's `changes`). An item's summary, why and fields are documents of the model
   query's readings now (item I | items | show notes, ...; item I | items | fields): the item-summary, item-why and
   item-fields kinds, deleted. */

// ---- its history: each event, newest first, with what it changed

/** An event's name on an item's page: the materialization's kind of event that took it, else its type (less the
 *  materialization's name, when the type begins with it: `ergostat.modelling-request.proposed` is `proposed`). */
export function eventName(e: any, materialization?: string | null): string {
  if (e?.kind) return String(e.kind);
  const t = String(e?.type || "event");
  return materialization && t.startsWith(materialization + ".") ? t.slice(materialization.length + 1) : t;
}

export interface Change { field: string; path: string; op: string; before: unknown; after: unknown }
/** An event of its history as the server answers it (GET /api/items/ID?log=N): the event, the move it made, each field
 *  change it made, why it was refused. */
export interface LogEntry { event: any; move?: any; changes: Change[]; refused?: string | null }
export interface Entry { e: any; evs: any[]; move?: any; changes: Change[]; refused?: string }

/** Its history's entries, newest first, as drawn: a run of events in a row of one kind that changed nothing, one
 *  entry. */
export function historyOf(log: LogEntry[]): Entry[] {
  const out: Entry[] = [];
  const nothing = (x: Entry) => !x.move && !x.changes.length && !x.refused && !folded(x.e);
  for (const l of log) {
    const e = l.event;
    const entry: Entry = { e, evs: [e], move: l.move || undefined, changes: l.changes || [], refused: l.refused || undefined };
    const last = out[out.length - 1];
    if (last && nothing(last) && nothing(entry) && last.e.type === e.type && (last.e.kind || "") === (e.kind || "")
      && (last.e.source || "") === (e.source || "")) last.evs.push(e);
    else out.push(entry);
  }
  return out;
}

/** A value in a change, shortly: a map or a list said by its size, the rest as a field's value is in a cell. */
/** A list's or a map's values in words, as a person reads them (a review: "verdict revise · summary two findings ·
 *  findings: time: fold by the event's time; key: ..."): its words first (says, summary, why...), never its keys alone. */
const WORDS = ["says", "summary", "why", "reason", "text", "title", "name"];
export function saidOf(v: unknown, depth = 0): string {
  if (v == null) return "";
  if (Array.isArray(v)) return v.map((x) => saidOf(x, depth + 1)).filter(Boolean).join("; ");
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    const ks = Object.keys(o);
    if (depth > 0) {             // an element of a list: its label, then its words
      const words = WORDS.find((k) => typeof o[k] === "string");
      const label = ks.find((k) => k !== words && typeof o[k] === "string");
      if (words) return label ? `${o[label]}: ${o[words]}` : String(o[words]);
    }
    return ks.map((k) => {
      const x = o[k];
      return Array.isArray(x) ? `${k}: ${saidOf(x, depth + 1)}` : x && typeof x === "object" ? `${k}: ${saidOf(x, depth + 1)}` : `${k} ${x}`;
    }).join(" · ");
  }
  return String(v);
}

function Brief({ name, v }: { name: string; v: unknown }) {
  if (Array.isArray(v) && !v.length) return <span className="muted">an empty list</span>;
  if (v && typeof v === "object" && !Array.isArray(v) && !Object.keys(v).length) return <span className="muted">an empty map</span>;
  if (v && typeof v === "object") {
    const said = saidOf(v);
    return <span title={said}>{said.length > 240 ? `${said.slice(0, 239)}…` : said}</span>;
  }
  return <FieldValue name={name} value={v} cell />;
}

function ChangeLine({ c }: { c: Change }) {
  const where = c.path.replace(/^\//, "").split("/").map((s) => s.replace(/~1/g, "/").replace(/~0/g, "~")).join(" · ") || c.field;
  const was = c.before !== undefined && c.before !== null;
  const is = c.after !== undefined && c.after !== null && c.op !== "remove";
  return (
    <li className="history-change" data-field={c.field}>
      <span className="history-field">{where}</span>{" "}
      {is && was ? <><s className="history-before"><Brief name={c.field} v={c.before} /></s> → <Brief name={c.field} v={c.after} /></>
        : is ? <>set to <Brief name={c.field} v={c.after} /></>
        : was ? <>removed <span className="muted">(was <Brief name={c.field} v={c.before} />)</span></> : <span className="muted">{c.op}</span>}
    </li>
  );
}

/** A work log's row that stands for a whole item (docs/stories/04-item-work-log.md): a session folded into one row, a
 *  run one row; opened in place (`opened`), never grouped with its neighbours. */
const folded = (e: any): "session" | "run" | null => (e?.row === "session" || e?.row === "run" ? e.row : null);

const kTokens = (n: number) => (n >= 1000 ? `${Math.round(n / 1000)}k` : String(n));
const RUNG_WORDS: Record<string, string> = { person: "person", ai: "AI", "narrow-ai": "narrow AI", decision: "decision",
  program: "program", rule: "rule" };

/** A session's or a run's row, in words: "AI session s3 · dev · 14 turns · 38k tokens · 1.20 USD · 22m · ran". */
function foldedWords(e: any): { name: ReactNode; said: string } {
  const d = e.data || {};
  const id = String(e.item || "");
  if (e.row === "session") {
    const tokens = (Number(d.tokens_in) || 0) + (Number(d.tokens_out) || 0);
    const bits = [d.role || null, d.turns != null ? `${d.turns} turn${Number(d.turns) === 1 ? "" : "s"}` : null,
      tokens ? `${kTokens(tokens)} tokens` : null, d.cost_usd != null ? usd(Number(d.cost_usd)) : null,
      d.seconds != null ? dur(Number(d.seconds)) : null, d.running ? "running" : d.state || null];
    return { name: <>AI session <Link to={itemHref(id)}>{id.split("/").slice(1).join("/") || id}</Link></>,
      said: bits.filter(Boolean).join(" · ") };
  }
  const bits = [d.rung ? `${RUNG_WORDS[String(d.rung)] || d.rung} block` : null,
    d.running ? "running" : d.error ? `${d.outcome}: ${d.error}` : d.outcome,
    d.seconds != null ? dur(Number(d.seconds)) : null, d.cost_usd != null ? usd(Number(d.cost_usd)) : null,
    d.said ? `"${d.said}"` : null];
  return { name: <>run of <Link to={itemHref(id)}>{d.block || id}</Link></>, said: bits.filter(Boolean).join(" · ") };
}

/** A session's or a run's row: its words, and opened in place what `opened` draws for it (its transcript, its log). */
function FoldedEntry({ e, via, opened }: { e: any; via?: string; opened?: (e: any) => ReactNode }) {
  const [open, setOpen] = useState(false);
  const w = foldedWords(e);
  const what = e.row === "session" ? "its conversation" : "its log";
  return (
    <li id={`event-${e.id}`} className={`history-entry history-folded${open ? " open" : ""}`} data-event={e.id} data-row={e.row}
      data-item={e.item}>
      <div className="history-head">
        <span className="history-when nowrap">{stamp(e.time)}</span>{" "}
        {opened ? <button type="button" className="history-toggle" aria-expanded={open} data-open={e.row}
          title={open ? `Fold ${what}` : `Open ${what} here`} onClick={() => setOpen(!open)}>{open ? "▾" : "▸"}</button> : null}
        <b className="history-kind">{w.name}</b>
        <span className="muted">{w.said}</span>
        {via && <span className="history-via small muted" data-via={via}>{via}</span>}
      </div>
      {open && opened ? <div className="history-opened" data-opened={e.row}>{opened(e)}</div> : null}
    </li>
  );
}

/** Its history, a page of it (`log`, newest first; the server pages it, `pager` its pages): each event, when, its kind,
 *  who wrote it, the move it made (from → to) and each field it changed (old → new); one that changed nothing says so;
 *  the event itself, whole, when opened. `d`: the answer's head (id, materialization, how many, its transcript's, its
 *  roll-up). */
export function ItemHistory({ d, log, pager, opened, order, via }: { d: any; log: LogEntry[]; pager?: ReactNode;
  /** a work log's session or run row opened in place: what draws it (C7 `open`) */
  opened?: (e: any) => ReactNode;
  /** newest first (the default), or oldest first, as a diary reads (C7 `order`) */
  order?: "newest" | "oldest";
  /** a work log: each row says the relation it came by (its own events say nothing) */
  via?: boolean }) {
  const newest = historyOf(log);
  const all = order === "oldest" ? [...newest].reverse() : newest;
  const nothing = (x: Entry) => !x.move && !x.changes.length && !x.refused && !folded(x.e);
  return (
    <>
      {d.transcript_events > 0 && (
        <Note>{d.transcript_events} more events are its transcript's lines (claude.*), folded into its fields;{" "}
          <Link to={eventsHref(`item=${encodeURIComponent(d.id)}`)}>all of them on the Query page</Link>.</Note>
      )}
      {pager}
      {all.length ? (
        <ol className="item-history" aria-label={`Its ${via ? "work log" : "history"}, ${order === "oldest" ? "oldest" : "newest"} first`}>
          {all.map((x) => {
            const e = x.e, n = x.evs.length;
            if (folded(e)) return <FoldedEntry key={e.id} e={e} via={via ? e.via : undefined} opened={opened} />;
            return (
              <li key={e.id} id={`event-${e.id}`} className={`history-entry${nothing(x) ? " quiet" : ""}`} data-event={e.id}>
                <div className="history-head">
                  <span className="history-when nowrap">{n > 1 ? `${stamp(x.evs[n - 1].time)} to ${stamp(e.time)}` : stamp(e.time)}</span>{" "}
                  <b className="history-kind" title={e.type}>{eventName(e, d.materialization)}</b>
                  {n > 1 && <span className="muted"> ×{n}</span>}
                  {e.source && <span className="muted history-by"> by {e.source}</span>}
                  {x.move && <span className="history-move" data-from={x.move.from || ""} data-to={x.move.to}>{" "}
                    <span className="stbox">{x.move.from || "arrived"}</span> → <span className="stbox on">{x.move.to}</span></span>}
                  {nothing(x) && <span className="muted small"> changed nothing</span>}
                  {via && e.via && e.via !== "itself" && <span className="history-via small muted" data-via={e.via}>{e.via}</span>}
                </div>
                {x.changes.length > 0 && <ul className="history-changes">{x.changes.map((c, i) => <ChangeLine key={`${c.path}|${i}`} c={c} />)}</ul>}
                {x.refused && <p className="small lvl-warn history-refused">refused: {x.refused}</p>}
                <details className="history-raw">
                  <summary className="small muted">{n > 1 ? `the ${n} events` : "the event"}</summary>
                  {x.evs.map((y) => <pre key={y.id} className="small">{JSON.stringify(y, null, 2)}</pre>)}
                </details>
              </li>
            );
          })}
        </ol>
      ) : <Empty>No events.</Empty>}
      {d.rollup && (
        <Note>Its {d.rollup.archived?.events} oldest events, up to {stamp(d.rollup.last)}, are rolled up into one snapshot and archived.</Note>
      )}
    </>
  );
}

