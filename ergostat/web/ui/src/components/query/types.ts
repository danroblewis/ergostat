import type { Vocabulary } from "./modelQuery";

/** What the query editor is given: the source the text is asked of (promql, sql, the events language as
    `expression`, the model query as `model`; a projection's definition as `yaml`), the text, and what it says when the
    text changes. */
export interface QueryEditorProps {
  source: "sql" | "promql" | "yaml" | "expression" | "model";
  value: string;
  onChange: (text: string) => void;
  label?: string;
  placeholder?: string;
  /** what check says of the text, each on its line (1-based; none: the first), or at its characters (`at`: the first
      and the one after the last, from 0: a model query's span), drawn in the editor */
  problems?: { line?: number | null; at?: [number, number] | number[] | null; message: string }[];
  /** an expression's: events the record holds (the query's sample), whose paths and values it completes */
  events?: { type?: unknown; item?: unknown; source?: unknown; data?: unknown }[];
  /** Enter (with no completion open) says the text is done: a one-line box (the Events dashboard's query) */
  onSubmit?: (text: string) => void;
  /** a model query's: the variables a `$` may name (the dashboard's, and the page's words) */
  variables?: string[];
}

/** The editor itself (CodeEditor.tsx, loaded lazily): also the SQL source's views and their columns, to complete. */
export interface CodeEditorProps extends QueryEditorProps {
  views?: Record<string, string[]>;
  /** an expression's: GET /api/events/shape's paths, completed as well as the events' */
  shape?: { path: string; examples?: unknown[] }[];
  /** a model query's: the model's words (GET /api/query/fields, the model source's vocabulary) */
  vocabulary?: Vocabulary;
}
