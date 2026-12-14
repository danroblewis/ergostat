/* The diagram the page's address names (?view=, around=, item=, materialization=, open=; the Process view's materializations=,
   by=, paths=): what the diagram panel with `controls: true` draws (AddressDiagram.tsx) and what the panels that read
   the same diagram ask (legend, feedback-loops, control-loops, diagram-materializations, with `views:`). Kept apart from
   the drawing so those panels do not bring ELK. */

export type AddressView = "dynamics" | "blocks" | "process";
export const VIEW_WORDS: AddressView[] = ["dynamics", "blocks", "process"];
export const GRAPH_EVERY = 2500;

/** The view the address names (?view=; none: Dynamics). */
export function viewOf(q: URLSearchParams): AddressView {
  const raw = q.get("view");
  return raw === "blocks" || raw === "process" ? raw : "dynamics";
}

/** What GET /api/graph is asked for `view` of `system`, the rest from the address: the same for every panel that
 *  reads the address's diagram, so one answer serves them all (panels/shared.tsx). */
export function graphParams(view: AddressView, system: string, q: URLSearchParams): Record<string, unknown> {
  const item = view !== "process" ? q.get("item") || "" : "";
  const materialization = view !== "process" && !item ? q.get("materialization") || "" : "";
  const open = q.get("open");
  return {
    view, system, around: q.get("around") || "", item, materialization,
    ...(open != null && view !== "process" ? { open } : {}),
    ...(view === "process" ? { materializations: q.get("materializations") || "", by: q.get("by") || "", paths: q.get("paths") || "" } : {}),
  };
}

/** Whether a panel that says which views it shows (`views:`) is drawn for the address's view. */
export function shownFor(views: unknown, q: URLSearchParams): boolean {
  const list = Array.isArray(views) ? views.map(String) : typeof views === "string" && views ? views.split(",").map((x) => x.trim()) : null;
  return !list || list.includes(viewOf(q));
}
