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
  /** its answer at load had nothing to draw (not quiet: it would say "nothing") */
  empty: boolean;
  /** the page's head (a Document with crumbs): first, alone, the full width (a hard rule) */
  head?: boolean;
  /** quiet and empty at load: drawn as nothing */
  silent: boolean;
  /** the dimensions its answer varies on, each with its distinct count */
  splits: { dim: string; distinct: number }[];
  emits: Emit[];
  accepts: Accept[];
  /** PLACEHOLDER: a rule of thumb by what it is, until the page says its questions */
  importance: number;
  why: string;
  /** its query's text as given (two panels of one text show the same thing unless narrowed differently) */
  sig: string;
  /** what the YAML wrote for its size, read as a preference (12ths) */
  prefer?: number;
  /** the vocabulary's description of it and its answer's shape (table, stat, time chart, spans: lib/vocabulary) */
  cfg?: import("../vocabulary").PanelCfg;
  stats?: import("../vocabulary").Stats;
}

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
  height?: Record<string, string>; full?: Link[]; gap?: Gap; cands?: unknown[]; key?: string; section?: Record<string, string> }

export interface Page {
  panels: PanelFacts[];
  width: number;
  fold: number;
  last?: Remembered | null;
  /** the YAML's own gestures that set a name other panels read (not the solver's to choose): writers before readers */
  fixed?: { writer: string; names: string[]; readers: string[] }[];
}

export const linkKey = (l: Link) => `${l.dim}:${l.writer}>${[...l.readers].sort().join(",")}`;
