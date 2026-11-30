/* A diagram's model query (docs/bible/proposals/model-query.md; the server's ergostat/modelquery): the view it is
   drawn in (its `as`), a step put in before its `as`, and the page's own Diagrams address read as the steps it is
   (section 7: ?view=, around=, item=, projection=, open=), as modelquery.from_address reads it. Plain functions. */
import type { ViewKey } from "./useLayout";

const AS = /\|\s*as\s+([a-z]+)\s*$/;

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
  else if (view !== "process" && q.get("projection")) steps.push(`projection ${word(q.get("projection")!)}`);
  if (view === "process") for (const k of (q.get("projections") || "").split(",").filter(Boolean).slice(0, 1)) steps.push(`projection ${word(k)}`);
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
