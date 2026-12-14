import { type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ago, clock, dur, fmt, nowS, stamp, timeField } from "../lib/format";
import { itemHref, materializationHref } from "../lib/hrefs";
import { StateGraph } from "./StateGraph";
import { Markdown } from "./Markdown";
import { Table } from "./Table";

/* Items, the same on every page (kinds.js, pages.js pageItems): a materialization's graph of states, a field's value, and a table of
   items (a materialization's bar is a document of its readings: the materialization-summary kind, deleted).
   A materialization's flow chart is charts/FlowChart; an item's events, events.tsx. */

/** The states a list leaves out unless shown: a materialization's finished and dead, none for one that lives on. */
export const hiddenStates = (k: any): string[] => (!k || k.lives_on ? [] : [...(k.finished || []), ...(k.dead ? ["dead"] : [])]);

/** A materialization's graph of states, the materialization-states panel's body (StateGraph: each state's count now, the moves
    made between them, its ends boxed double); one without states, its total alone. */
export function MaterializationGraph({ k, state, onState, counts = true, reached = false }: {
  k: any; state?: string | null; onState?: (st: string | null) => void; counts?: boolean; reached?: boolean;
}) {
  const total = Object.values<number>(k.counts || {}).reduce((a, b) => a + b, 0);
  return (
    <div className="materialization-states" data-materialization={k.name}
      title={k.lives_on ? "it lives on: no state finishes it" : k.finished?.length ? `finishes: ${k.finished.join(", ")}` : undefined}>
      {k.states?.length ? <StateGraph k={k} state={state} onState={onState} counts={counts} reached={reached} /> : (
        <div className="states">
          <Link to={materializationHref(k.name)} className={`stbox${total ? " some" : ""}`}
            onClick={(ev) => { if (onState) { ev.preventDefault(); onState(null); } }}>
            {counts && <span className="n">{String(total)}</span>}items
          </Link>
        </div>
      )}
    </div>
  );
}

/** A field's value, shortly: a time as a stamp, a number formatted, an object as JSON, a long text as Markdown. */
/** A number that names a thing rather than counts it (a pid, a port, a year, an id): written as it is, never "4,242". */
const ID_FIELD = /(^|_)(pid|port|year|id|code|number)$/i;

export function FieldValue({ name, value, cell }: { name: string; value: unknown; cell?: boolean }): ReactNode {
  if (value == null || value === "") return <span className="muted">–</span>;
  const t = timeField(name, value);
  if (t) return <span title={String(value)}>{t}</span>;
  if (typeof value === "number") return <>{ID_FIELD.test(name) && Number.isInteger(value) ? String(value) : fmt(value)}</>;
  if (typeof value === "boolean") return <>{String(value)}</>;
  if (typeof value === "string") {
    if (/^https?:\/\//.test(value)) return <a href={value} target="_blank" rel="noopener noreferrer">{cell ? short(value) : value}</a>;
    if (/^[a-z][\w.-]*\/[\w.-]+$/i.test(value) && !cell) return <>{value}</>;
    if (cell) return <>{short(value)}</>;
    return value.length > 60 || value.includes("\n") ? <Markdown source={value} /> : <>{value}</>;
  }
  if (cell && typeof value === "object" && !Array.isArray(value)) {
    // a record in a cell as its words, not its JSON (a verdict: "passed · all of its events taken · judge"), the value
    // under the field's own name first; one with nothing plain in it stays JSON
    const xs = Object.entries(value as Record<string, unknown>).filter(([, v]) => v != null && v !== "" && typeof v !== "object")
      .sort(([a], [b]) => Number(b === name) - Number(a === name)).map(([, v]) => (typeof v === "number" ? fmt(v) : String(v)));
    if (xs.length) return <>{short(xs.join(" · "))}</>;
  }
  const json = JSON.stringify(value, null, cell ? 0 : 2);
  return cell ? <span className="mono small">{short(json)}</span> : <pre>{json}</pre>;
}
const short = (s: string, n = 80) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

export const isShort = (v: unknown) =>
  v == null || v === "" || typeof v === "number" || typeof v === "boolean" || (typeof v === "string" && v.length <= 60 && !v.startsWith("file:") && !v.includes("\n"));

const isNum = (its: any[], f: string) =>
  its.some((i) => typeof i.fields?.[f] === "number") && its.every((i) => i.fields?.[f] == null || typeof i.fields[f] === "number");

/** Whether a field only says again what the item column says: its key, the item's id (or its name, or the id's last
 *  part after its materialization's prefix) in every item that has it. */
export const repeatsId = (items: any[], f: string): boolean => {
  const has = items.filter((i) => i.fields?.[f] != null && i.fields[f] !== "");
  return has.length > 0 && has.every((i) => {
    const v = String(i.fields[f]), id = String(i.id);
    return v === id || v === i.name || id.endsWith(`/${v}`);
  });
};

/** An item's state as a page says it: an agent's object with a run of it open (the answer's `running_since`, from its
 *  open run in ergostat.run) "running for 11m (since 14:03)", else its state ("for" how long it has been in it: `long`). */
export function StateSaid({ i, now = nowS(), long = false }: { i: any; now?: number; long?: boolean }) {
  if (i.running_since != null && i.running_stopped != null) {     // left open when ergostat stopped: not running now
    return <span data-running={i.running_run || ""}>was running when ergostat stopped<span className="muted">{` (${clock(i.running_stopped)}; begun ${clock(i.running_since)})`}</span></span>;
  }
  if (i.running_since != null) {
    return <span data-running={i.running_run || ""}><b>running</b>{` for ${dur(now - i.running_since)}`}<span className="muted">{` (since ${clock(i.running_since)})`}</span></span>;
  }
  if (!i.state) return <span className="muted">–</span>;
  return long ? <span><b>{i.state}</b> for {dur(now - i.entered)}</span> : <>{i.state}</>;
}

