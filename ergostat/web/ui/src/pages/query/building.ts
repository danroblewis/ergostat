import { createContext, useContext, type PointerEvent as ReactPointerEvent } from "react";
import { sizeOfKind } from "../../components/panels/EditableDashboard";
import { kindOfQuery } from "../../components/panels/normalize";
import type { PanelDef } from "../../components/panels/types";

/* Building a dashboard on the Query page (docs/stories/12-building-a-dashboard-on-the-query-page.md): what the page,
   its keep line and its canvas share. The canvas is a dashboard of this system drawn below the box in edit mode
   (Canvas.tsx, the dashboard editor's useEditing); the panel being built is named on the keep line (KeepLine.tsx) and
   dragged onto it, or put at its end; a bare slice's sections (story 11) are dragged on one by one, or all at once. */

/** What the canvas offers the page, while it is open. */
export interface CanvasApi {
  /** the pointer followed from `e`, the panels `make` gives put where it is let go over the canvas */
  dragIn: (make: () => PanelDef[], e: ReactPointerEvent<HTMLElement>) => void;
  /** panels put at the canvas's end */
  putIn: (defs: PanelDef[]) => void;
  /** a canvas panel changed in its place (Into the box's Run) */
  replace: (id: string, f: (d: PanelDef) => PanelDef) => void;
}

/** A bare slice's section dragged or put (story 11's sections, story 12 row 6): a hook for the answer's section
 *  headings, which story 11 draws. `drag` follows the pointer from a handle's pointerdown; `put` puts the panels at the
 *  canvas's end, opening one when none is open. */
export interface CanvasDrag {
  drag: (make: () => PanelDef[], e: ReactPointerEvent<HTMLElement>) => void;
  put: (defs: PanelDef[]) => void;
}

export const CanvasDragContext = createContext<CanvasDrag | null>(null);
/** The page's drag and put, for a section heading's handle (none outside the Query page). */
export const useCanvasDrag = () => useContext(CanvasDragContext);

/** Which dashboard the canvas edits, as the address keeps it (`canvas=`): a system's page drawn from its design
 *  (`page:overview`, `page:goals`, `page:agents`), a dashboard the model declares (`dashboard:NAME`), or a new one. */
export type CanvasChoice = { kind: "page"; page: "overview" | "goals" | "agents" } | { kind: "dashboard"; name: string } | { kind: "new" };

export const PAGES = ["overview", "goals", "agents"] as const;

export function choiceOf(raw: string | null): CanvasChoice | null {
  if (!raw) return null;
  if (raw === "new") return { kind: "new" };
  const [k, ...rest] = raw.split(":");
  const v = rest.join(":");
  if (k === "page" && (PAGES as readonly string[]).includes(v)) return { kind: "page", page: v as "overview" };
  if (k === "dashboard" && v) return { kind: "dashboard", name: v };
  return null;
}

export const choiceText = (c: CanvasChoice): string =>
  c.kind === "new" ? "new" : c.kind === "page" ? `page:${c.page}` : `dashboard:${c.name}`;

/** A page's slice as the server makes it of its address (modelquery/slices.py slice_of): a system's overview its
 *  system, its goals `S | goals`, its agents `S | blocks`, a dashboard of its own the system. None for a new one. */
export function sliceOfChoice(c: CanvasChoice, system: string): string | null {
  const s = system || "$system";
  if (c.kind === "new") return null;
  if (c.kind === "page") return c.page === "goals" ? `${s} | goals` : c.page === "agents" ? `${s} | blocks` : s;
  return s;
}

const squeeze = (t: string) => t.replace(/\s+/g, " ").trim();

/** A model query written from its page's slice (12.8): one that starts with the slice's text (the system named, or
 *  `$system`, alike) is `$slice | …`, so it moves with the page; any other as it is. */
export function fromSlice(text: string, slice: string | null, system: string): string {
  if (!slice) return text;
  const t = squeeze(text);
  const starts = new Set([squeeze(slice)]);
  if (system) {
    const s = squeeze(slice);
    if (s === system || s.startsWith(`${system} |`)) starts.add(`$system${s.slice(system.length)}`);
    if (s === "$system" || s.startsWith("$system |")) starts.add(`${system}${s.slice("$system".length)}`);
  }
  for (const st of starts) {
    if (t === st) return "$slice";
    if (t.startsWith(`${st} |`)) return `$slice${t.slice(st.length)}`;
  }
  return text;
}

/** A panel as dropped on a canvas with `slice`: its model query from `$slice` where it starts there. */
export function asDropped(d: PanelDef, slice: string | null, system: string): PanelDef {
  const q = d.query as Record<string, unknown> | undefined;
  if (!q || typeof q.model !== "string") return d;
  const model = fromSlice(q.model, slice, system);
  return model === q.model ? d : { ...d, query: { ...q, model } };
}

const STEP_WORDS = ["runs", "events", "items", "crossings", "steps", "parts", "readings", "goals", "blocks", "stocks", "flows",
  "projections", "states", "sessions", "agents", "loops"];
const SHAPE_WORDS: Record<string, string> = { control: "its loop", dynamics: "its stocks and flows", process: "its process",
  series: "its readings", log: "its events", table: "its parts", stat: "in a number", document: "what it is", graph: "its graph",
  bars: "its parts compared", spans: "its spans", distribution: "how it is spread", pivot: "its parts, pivoted" };
const SECTION_WORDS: Record<string, string> = { parts: "its parts", dynamics: "its stocks and flows", control: "its loop",
  process: "its process", readings: "its readings", events: "its events", runs: "its runs", items: "its items" };

/** What a model query is about: the last thing it names (`goal X`: X), else what it starts from. */
function focusOf(text: string, system: string): string {
  const plain = text.replace(/'[^']*'|"[^"]*"/g, "''").replace(/#[^\n]*/g, "");
  const ones = [...plain.matchAll(/(?:^|\|)\s*(?:goal|block|projection|item|agent|stock|flow)\s+([^\s|()]+)/g)];   // (a step, | goal X)
  if (ones.length) return ones[ones.length - 1][1].replace(/^\$/, "");
  const start = plain.split("|")[0].trim();
  if (!start || start === "all") return system || "Everything";
  if (start === "$system" || start === "$slice") return system || "This page";
  return start.replace(/^\$/, "");
}

/** A name for the panel being built, guessed from its query (its focus and what it shows: "structure-searched: its
 *  loop"), for the keep line's field (selected, so typing replaces it). */
export function guessName(source: string, text: string, kind: string, system: string): string {
  if (source !== "model") return `${system ? `${system}: ` : ""}${source === "sql" ? "SQL" : source === "promql" ? "PromQL" : "events"}, as ${kind}`;
  const plain = text.replace(/'[^']*'|"[^"]*"/g, "''").replace(/#[^\n]*/g, "");
  const steps = plain.split("|").slice(1).map((x) => x.trim().split(/\s+/)[0]);
  const step = [...steps].reverse().find((w) => STEP_WORDS.includes(w));
  const as = /\|\s*as\s+([a-z-]+)\s*$/.exec(plain)?.[1];
  const only = /\bwhere\s+kind\s*=\s*([a-z]+)\b/.exec(plain)?.[1];  // (the parts of one kind: its goals)
  const what = step ? `its ${step}` : only && as !== "control" && as !== "dynamics" && as !== "process" ? `its ${only}s`
    : (as && SHAPE_WORDS[as]) || `as ${kind}`;
  return `${focusOf(text, system)}: ${what}`.slice(0, 80);
}

/** A bare slice's section (story 11: `{section, query, projection?}`) as a panel: its query as the section asked it,
 *  its kind from its `as`, its kind's size, named for its slice and what it shows. */
export function sectionPanel(x: { section?: unknown; query?: unknown; projection?: unknown }, slice: string, system: string): PanelDef | null {
  if (typeof x.query !== "string" || !x.query.trim()) return null;
  const model = x.query.replace(/\s*\n\s*\|/g, " |").trim();
  const kind = kindOfQuery({ model }) || "table";
  const what = x.section === "items" && typeof x.projection === "string" ? `its ${x.projection} items`
    : SECTION_WORDS[String(x.section)] || String(x.section || "a part of it");
  return { panel: kind, title: `${focusOf(slice, system)}: ${what}`, query: { model }, size: sizeOfKind(kind) };
}

/** A whole bare slice (story 11's answer: `{shape: "slice", sections}`) as one panel a section, in its order (Q7). */
export function slicePanels(answer: unknown, slice: string, system: string): PanelDef[] {
  const secs = answer && typeof answer === "object" ? (answer as { sections?: unknown }).sections : undefined;
  return Array.isArray(secs) ? secs.map((x) => sectionPanel(x, slice, system)).filter((d): d is PanelDef => !!d) : [];
}
