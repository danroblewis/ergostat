/* The layout as a data structure: what the solver is given (a Page: an unordered set of panels with their facts, the
   width, the first screen, the last layout seen) and what it returns (a LayoutDescription: the order, the rows, each
   panel's place, span, form and contribution, the query hierarchy's links, the gaps). The page draws a description;
   the reader-model terms read one; nothing else is kept. */

import type { AnswerFacts, Contribution, Fit, Form } from "./contract";

export type Band = "wide" | "medium" | "narrow";

/** A gesture a panel can make that writes a name (its selection), and the dimension the name is a value of. */
export interface Emit { dim: string; gesture: "drag" | "click"; column?: string; distinct: number }

/** How a panel can be narrowed by a dimension: where the narrowing step goes in its query, and its columns. */
export interface Accept { dim: string; at: "time" | "parts" | "rows"; columns: string[] }

export interface PanelFacts extends AnswerFacts {
  id: string;
  title: string;
  kind: string;
  /** the titled row it is in (its id), none: in no row */
  group: string | null;
  /** its row is repeated: its panels never write a name (each copy would) */
  repeated: boolean;
  folded: boolean;
  /** its place in the YAML: only to break ties */
  yaml: number;
  /** given: the page's YAML wrote it; candidate: one of the views the page's query offers (its bare plan's sections),
   *  which the solver may add */
  origin: "given" | "candidate";
  /** the question it answers, as the bare plan names its sections (dynamics, control, process, parts, items,
   *  readings, events, runs), when it answers one of them */
  view?: string;
  /** its answer at load had nothing to draw (not quiet: it would say "nothing"): never on the page's grid (the owner,
   *  2026-12-06: "nothing to draw", "not measurable yet", "has no states" are "the opposite of information") */
  empty: boolean;
  /** its answer is none, and its empty words say so as the answer to its question (the panel's `none_is_answer`: the
   *  Inbox's "Nothing waits for you."): information, on the page like any answer, never left off as empty */
  none?: boolean;
  /** its query reads a name a panel of the page sets (the YAML's gesture): its answer waits on that choice, so an
   *  empty answer at load is not "nothing to draw" (DashboardView sets it with the YAML's links) */
  waits?: boolean;
  /** how much its answer says, 0 to 1 (facts.ts `informationOf`): 1 every cell filled, every series moving, every
   *  part of a drawing wired; a flat line, a table of blanks, parts wired to nothing say less. Scales its importance. */
  info?: number;
  /** its content share, 0 to 1: how much of what it shows is what the item says rather than how ergostat ran it
   *  (facts.ts contentShareOf; docs/solver/proposals/content-emphasis.md); none: not known */
  content?: number;
  /** what lowered its information, in words (none: nothing) */
  infoSaid?: string;
  /** a document of prose (sentences, no numbers or fields): words without a figure go unread (the owner, 2026-12-06,
   *  of the Modelling note: "a lack of context to make me read that part") */
  prose?: boolean;
  /** its siblings: the panels of its titled row whose queries differ only in what they show (the costs' spend, cpu
   *  and memory): one figure in parts, shown or folded together (the owner loves the three side by side) */
  family?: string;
  /** what the page is for (a system's work done, its purpose question): the first thing read, top left, after the
   *  head (a hard rule; the owner, 2026-12-06: "by the end I didn't know what the point of it was") */
  lead?: boolean;
  /** the page's head (a Document with crumbs): first, alone, the full width (a hard rule) */
  head?: boolean;
  /** the page's query bar (kind page-query): of the page's heads, the first, above any other (a hard rule: the
   *  page's query is first on every page, the owner's standing decision, lib/pageQuery.ts) */
  query?: boolean;
  /** quiet and empty at load: drawn as nothing */
  silent: boolean;
  /** what its answer looks like to the element predictor (lib/layout/elements/chars.ts) */
  echars?: import("./elements/chars").ElementChars;
  /** its answer's cells drawn red (a column's `off:` field true) and amber at load (facts.ts offWords) */
  off?: number;
  warn?: number;
  /** the dimensions its answer varies on, each with its distinct count */
  splits: { dim: string; distinct: number }[];
  emits: Emit[];
  accepts: Accept[];
  /** PLACEHOLDER: a rule of thumb by what it is, until the page says its questions */
  importance: number;
  why: string;
  /** its query's text as given (two panels of one text show the same thing unless narrowed differently) */
  sig: string;
  /** every model query it asks (a stat of several groups asks one each): what it is about, read by M8 */
  queries?: string[];
  /** the model's elements a drawing draws (its nodes' ids, sorted): what a diagram or a part of one is about (M8) */
  elements?: string[];
  /** what the YAML wrote for its size, read as a preference (12ths) */
  prefer?: number;
  /** the vocabulary's description of it and its answer's shape (table, stat, time chart, spans: lib/vocabulary) */
  cfg?: import("../vocabulary").PanelCfg;
  stats?: import("../vocabulary").Stats;
  /** the part of the model it is about (modelquery/scopes.py; docs/proposals/model-shaped-pages.md): a scope of the
   *  page's scope graph, its view (dynamics, control, process, model, loop, lifecycle), its element set (model part
   *  ids) and the truly separable parts it falls in. None: the whole slice, or not known. A fact, read by the proposed
   *  terms (terms.ts PROPOSED) and the proposed link rule; the default rule set does not read it. */
  scope?: Scope;
}

export interface Scope { id: string; view: string; elements: string[]; parts: string[];
  /** the share of its view's parts it is about (0 to 1): a part's panel answers that share of the whole's question */
  share?: number }

/** One edge of the query hierarchy: a writer's gesture writes names its readers' queries read. */
export interface Link {
  dim: string;
  names: string[];
  writer: string;
  gesture: "drag" | "click";
  column?: string;
  readers: string[];
  reach: "group" | "page";
  /** what each reader's query gains, by reader id */
  steps: Record<string, { at: Accept["at"]; text: string }>;
}

export interface Placed {
  id: string; row: number; col: number; span: number; px: number; fit: Fit; height: number; y: number;
  form: Form; contribution: Contribution; reason: string;
  /** the section it is drawn in when the solver made one (a filter's group: `by:WRITER`) */
  section?: string | null;
}

export interface RowPlacement { ids: string[]; spans: number[]; y: number; height: number; gapAbove: number; section: string | null }

export interface Gap { column: number; row: number; group: number }

/** A band's narrowest width: a layout chosen for a band holds at every width in it, so it is judged there. */
export const BAND_MIN: Record<Band, number> = { wide: 1150, medium: 610, narrow: 320 };
// (a group's gap at least twice the gaps inside it, so space alone tells a filter and its readers from the rest:
// critic.py's gap ratio, ARCHITECTURE M3's ρ ≈ 2)
export const GAPS: Record<Band, Gap> = { wide: { column: 24, row: 16, group: 48 }, medium: { column: 16, row: 12, group: 32 }, narrow: { column: 0, row: 12, group: 28 } };

export interface LayoutDescription {
  band: Band;
  width: number;
  fold: number;
  order: string[];
  rows: RowPlacement[];
  placed: Record<string, Placed>;
  links: Link[];
  gap: Gap;
  /** its height */
  height: number;
  /** given panels moved into the folded row at the page's end ("More on this page": one gesture away) */
  folded: string[];
  /** given panels left out */
  dropped: string[];
  /** candidate panels put in */
  added: string[];
}

export interface Remembered { band?: Band; shown?: string[]; folded?: string[]; order: string[]; row: Record<string, number>; span: Record<string, number>; fit: Record<string, Fit>; links: string[];
  /** enough to draw it again before the answers come (the first paint of a page seen before): each panel's height,
   *  the links whole (their narrowing steps), the gaps, the candidates' panels, and the answers' bucketed shape */
  height?: Record<string, string>; full?: Link[]; gap?: Gap; cands?: unknown[]; key?: string; section?: Record<string, string>;
  /** the ids of the panels the page gave when it was laid out (its YAML's, before any is cut into parts): drawn again
   *  only for the same panels */
  given?: string[] }

export interface Page {
  panels: PanelFacts[];
  width: number;
  fold: number;
  last?: Remembered | null;
  /** each panel's sightings by this viewer, in visits ago (1: the last visit): the location trace (ARCHITECTURE §4.1
   *  item 4, memory.md S-1), a materialization folded from panel.seen / panel.used events once they exist; none: only the
   *  remembered layout is known */
  trace?: Record<string, number[]>;
  /** the YAML's own gestures that set a name other panels read (not the solver's to choose): writers before readers */
  fixed?: { writer: string; names: string[]; readers: string[] }[];
}

export const linkKey = (l: Link) => `${l.dim}:${l.writer}>${[...l.readers].sort().join(",")}`;
