import type { Answered, Follows } from "./follows";
import type { Drafter } from "../../lib/draft";
import type { Vocabulary } from "./modelQuery";

/** What the query editor is given: the source the text is asked of (promql, sql, the events language as
    `expression`, the model query as `model`; a materialization's definition as `yaml`), the text, and what it says when the
    text changes. */
export interface QueryEditorProps {
  source: "sql" | "promql" | "yaml" | "expression" | "model";
  value: string;
  onChange: (text: string) => void;
  label?: string;
  placeholder?: string;
  /** what check says of the text, each on its line (1-based; none: the first), or at its characters (`at`: the first
      and the one after the last, from 0: a model query's span), drawn in the editor */
  problems?: { line?: number | null; at?: [number, number] | number[] | null; message: string;
    /** the analyser's severity (modelquery/analyse.py): an error stops it; a warning it answers, and the reader should
        know (widened by with); info, a better spelling. None: an error */
    severity?: "error" | "warning" | "info" }[];
  /** a model query's: written in a dashboard's panel, which draws one rendering (D6): the check says a missing as */
  panel?: boolean;
  /** an expression's: events the record holds (the query's sample), whose paths and values it completes */
  events?: { type?: unknown; item?: unknown; source?: unknown; data?: unknown }[];
  /** Enter (with no completion open) says the text is done: a one-line box (the Events dashboard's query) */
  onSubmit?: (text: string) => void;
  /** a model query's: the variables a `$` may name (the dashboard's, and the page's words) */
  variables?: string[];
  /** a model query's: the values its variables have here (the page's words: system...), so what follows is counted */
  values?: Record<string, string>;
  /** a model query's: what the page already answered (its text, its rows or parts), reused for the same prefix */
  answered?: Answered | null;
  /** the query drafter of this box (lib/draft.ts useDraft): a `# ... !!make` line, ⌘↵, drafts the query with AI */
  draft?: Drafter;
  /** a Draft button beside the drafter's words (a box with no Run of its own) */
  draftButton?: boolean;
}

/** The editor itself (CodeEditor.tsx, loaded lazily): also the SQL source's views and their columns, to complete. */
export interface CodeEditorProps extends QueryEditorProps {
  views?: Record<string, string[]>;
  /** an expression's: GET /api/events/shape's paths, completed as well as the events' */
  shape?: { path: string; examples?: unknown[] }[];
  /** a model query's: the model's words (GET /api/query/fields, the model source's vocabulary) */
  vocabulary?: Vocabulary;
  /** a model query's: what may follow the text before the step being written (GET /api/query/follows) */
  follows?: (prefix: string) => Promise<Follows | null>;
  /** a model query's: what may be written at the cursor, typed from the text before it (GET /api/query/complete) */
  complete?: (before: string) => Promise<Suggested | null>;
}

/** What GET /api/query/complete offers at the cursor (modelquery/complete.py `suggest`): where the word being typed
    begins, each option with a few words, and the type the text holds there (slice, rows:KIND ...). */
export interface Suggested { from: number; held: string | null;
  options: { label: string; detail?: string; section?: string; type?: string }[] }
