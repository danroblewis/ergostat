import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { stamp } from "../lib/format";
import { eventsHref } from "../lib/hrefs";
import { FieldValue } from "./items";
import { Empty, Note } from "./ui";

/* An item's history (pages.js pageItem): each event, newest first, with what it changed; the Item page and any
   dashboard draw it alike (the log panel's `changes`). An item's summary, why and fields are documents of the model
   query's readings now (item I | items | show notes, ...; item I | items | fields): the item-summary, item-why and
   item-fields kinds, deleted. */

// ---- its history: each event, newest first, with what it changed

/** An event's name on an item's page: the projection's kind of event that took it, else its type (less the
 *  projection's name, when the type begins with it: `ergostat.modelling-request.proposed` is `proposed`). */
export function eventName(e: any, projection?: string | null): string {
  if (e?.kind) return String(e.kind);
  const t = String(e?.type || "event");
  return projection && t.startsWith(projection + ".") ? t.slice(projection.length + 1) : t;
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
  const nothing = (x: Entry) => !x.move && !x.changes.length && !x.refused;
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

/** Its history, a page of it (`log`, newest first; the server pages it, `pager` its pages): each event, when, its kind,
 *  who wrote it, the move it made (from → to) and each field it changed (old → new); one that changed nothing says so;
 *  the event itself, whole, when opened. `d`: the answer's head (id, projection, how many, its transcript's, its
 *  roll-up). */
export function ItemHistory({ d, log, pager }: { d: any; log: LogEntry[]; pager?: ReactNode }) {
  const all = historyOf(log);
  const nothing = (x: Entry) => !x.move && !x.changes.length && !x.refused;
  return (
    <>
      {d.transcript_events > 0 && (
        <Note>{d.transcript_events} more events are its transcript's lines (claude.*), folded into its fields;{" "}
          <Link to={eventsHref(`item=${encodeURIComponent(d.id)}`)}>all of them on the Query page</Link>.</Note>
      )}
      {pager}
      {all.length ? (
        <ol className="item-history" aria-label="Its history, newest first">
          {all.map((x) => {
            const e = x.e, n = x.evs.length;
            return (
              <li key={e.id} id={`event-${e.id}`} className={`history-entry${nothing(x) ? " quiet" : ""}`} data-event={e.id}>
                <div className="history-head">
                  <span className="history-when nowrap">{n > 1 ? `${stamp(x.evs[n - 1].time)} to ${stamp(e.time)}` : stamp(e.time)}</span>{" "}
                  <b className="history-kind" title={e.type}>{eventName(e, d.projection)}</b>
                  {n > 1 && <span className="muted"> ×{n}</span>}
                  {e.source && <span className="muted history-by"> by {e.source}</span>}
                  {x.move && <span className="history-move" data-from={x.move.from || ""} data-to={x.move.to}>{" "}
                    <span className="stbox">{x.move.from || "arrived"}</span> → <span className="stbox on">{x.move.to}</span></span>}
                  {nothing(x) && <span className="muted small"> changed nothing</span>}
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

