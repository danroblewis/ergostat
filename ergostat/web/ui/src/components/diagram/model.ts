/* A diagram's model query (docs/bible/proposals/model-query.md; the server's ergostat/modelquery): the view it is
   drawn in (its `as`), a step put in before its `as`, and the page's own Diagrams address read as the steps it is
   (section 7: ?view=, around=, item=, materialization=, open=), as modelquery.from_address reads it. Plain functions. */
import type { ViewKey } from "./useLayout";

const AS = /\|\s*as\s+([a-z-]+)\s*$/;

/** Why a diagram cannot draw this query, when it cannot (none when it can): a diagram draws one model query as a
 *  view (dynamics, blocks or process: its answer's shape, given ``results``, else its `as`), never another shape (`as series` drew "Loading…" for ever: usersim3). A query
 *  that is not one model query is started afresh when the kind changes, so only a model query of another shape is
 *  said. */
export function notADiagram(query: unknown, results?: { shape?: unknown; error?: unknown }[]): string | null {
  const qs: any[] = Array.isArray(query) ? query : query && typeof query === "object" ? [query] : [];
  if (qs.length !== 1 || qs[0].model == null) return null;
  // the answer's own shape when it is known (a query with no `as` may answer as a table: all | where kind = goal | sort
  // name), else the shape its `as` names (none: the parts, drawn as dynamics)
  const said = results?.length === 1 && !results[0].error && typeof results[0].shape === "string" ? results[0].shape : null;
  const as = said || AS.exec(String(qs[0].model).trim())?.[1];
  return as && !DIAGRAM_AS.includes(as)
    ? `A diagram needs a model query as dynamics, control or process; this one answers as ${as}: end it with | as dynamics (stocks and flows), | as control (blocks) or | as process.`
    : null;
}
const DIAGRAM_AS = ["dynamics", "control", "process"];

/** The view a query draws (its `as`: dynamics, control or process; none: dynamics). */
export function viewOfQuery(text: string): ViewKey {
  const m = AS.exec(text.trim());
  return m?.[1] === "control" ? "blocks" : m?.[1] === "process" ? "process" : "dynamics";
}

/** The query with a step put in before its `as` (or at its end). */
export function withStep(text: string, step: string): string {
  const t = text.trim();
  const m = AS.exec(t);
  return m ? `${t.slice(0, m.index).trimEnd()} | ${step} ${m[0].trim()}` : `${t} | ${step}`;
}

const word = (v: string) => (/^[A-Za-z0-9_][A-Za-z0-9_.\-/:@]*$/.test(v) ? v : JSON.stringify(v));

/** The Diagrams address's choices as the model query they are, `$system` the system drawn; the part `around=` names
 *  and the item `item=` names are variables (`$around`, `$item`), never written into the text. */
export function modelFromAddress(view: ViewKey, q: URLSearchParams): { text: string; vars: Record<string, string[]> } {
  const steps = ["$system"];
  const vars: Record<string, string[]> = {};
  const around = q.get("around") || "";
  if (around) {
    const at = around.lastIndexOf("/");
    const kind = at >= 0 ? around.slice(0, at) : "", name = at >= 0 ? around.slice(at + 1) : around;
    const depth = Math.max(0, Math.min(20, Math.round(Number(q.get("depth") || 1) || 1)));
    if (kind === "loop") steps.push(`goal ${word(name)}`);
    else if (kind === "feedback") steps.push(`loop ${word(name)}`);   // a feedback loop, by its name or its tag (R1)
    else { vars.around = [name]; steps.push(`around $around within ${depth}`); }
  }
  if (view !== "process" && q.get("item")) { vars.item = [q.get("item")!]; steps.push("item $item"); }
  else if (view !== "process" && q.get("materialization")) steps.push(`materialization ${word(q.get("materialization")!)}`);
  if (view === "process") for (const k of (q.get("materializations") || "").split(",").filter(Boolean).slice(0, 1)) steps.push(`materialization ${word(k)}`);
  const open = q.get("open");
  if (open != null && view !== "process") steps.push(openStep(open));
  steps.push(`as ${view === "blocks" ? "control" : view}`);
  return { text: steps.join(" | "), vars };
}

/** The systems open (the address's open=: names, * every one, - none) as a step. */
export function openStep(open: string): string {
  const names = open.split(",").filter((x) => x && x !== "-");
  return names.includes("*") ? "open all" : names.length ? `open ${names.map(word).join(", ")}` : "fold all";
}
