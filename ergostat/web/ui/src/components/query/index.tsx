import { lazy, Suspense, useEffect, useState } from "react";
import { useApi } from "../../hooks/useApi";
import { apiGet } from "../../lib/api";
import type { Vocabulary } from "./modelQuery";
import type { QueryEditorProps } from "./types";
import "../../styles/query-editor.css";

export { LivePreview, ModelNotes } from "./LivePreview";
export type { QueryEditorProps } from "./types";

/* A query in its source's own language: <QueryEditor source="sql" | "promql" value onChange />. The editor
   (CodeEditor.tsx, CodeMirror) is its own chunk, loaded the first time one is drawn; until then a plain text box
   holds the text. For SQL it completes the views /api/query/fields lists under the sql source, with their columns; for an
   expression of the event, the paths and values of the events it is given and of the record's newest (/api/events/shape);
   for a model query, the model's words /api/query/fields lists under the model source, and it is checked as it is
   typed (/api/query/check, a moment after the typing stops): what is wrong underlined where it is, and said under the
   box. A problem the caller was told (the answer's error_span) is drawn the same way. */
const CodeEditor = lazy(() => import("./CodeEditor"));
export const CHECK_WAIT = 250;   // ms after the last change

interface Listed { datasources?: { name: string; views?: Record<string, string[]>; vocabulary?: Vocabulary }[] }
type Problem = NonNullable<QueryEditorProps["problems"]>[number];

/** What the model query's check says of ``text``, a moment after it last changed. */
function useModelCheck(text: string, on: boolean): { checked: string; problem: Problem | null } {
  const [got, setGot] = useState<{ checked: string; problem: Problem | null }>({ checked: "", problem: null });
  useEffect(() => {
    if (!on) return;
    if (!text.trim()) { setGot({ checked: text, problem: null }); return; }
    let live = true;
    const t = setTimeout(() => {
      apiGet<{ error?: string; error_span?: number[] }>("query/check", { source: "model", text })
        .then((r) => { if (live) setGot({ checked: text, problem: r.error ? { at: r.error_span, message: r.error } : null }); })
        .catch(() => { if (live) setGot({ checked: text, problem: null }); });   // (no check: nothing said, never an error)
    }, CHECK_WAIT);
    return () => { live = false; clearTimeout(t); };
  }, [text, on]);
  return got;
}

export function QueryEditor(props: QueryEditorProps) {
  const model = props.source === "model";
  const fields = useApi<Listed>(props.source === "sql" || model ? "query/fields" : null, {}, { window: false });
  const listed = fields.data?.datasources;
  const views = listed?.find((d) => d.name === "sql")?.views;
  const vocabulary = listed?.find((d) => d.name === "model")?.vocabulary;
  // an expression completes the paths of the newest events on the record too, beside the events it is given
  const shape = useApi<{ paths?: { path: string; examples?: unknown[] }[] }>(props.source === "expression" ? "events/shape" : null,
    { limit: 2000 }, { window: false });
  const check = useModelCheck(props.value, model);
  // the check's word first, while it is of the text as it is; else what the caller was told (the answer's)
  const own = model && check.checked === props.value && check.problem ? [check.problem] : [];
  const problems = model ? (own.length ? own : props.problems || []) : props.problems;
  return (
    <div className="qe">
      <Suspense fallback={
        <textarea className="qe-fallback" value={props.value} spellCheck={false} rows={4} aria-label={props.label || `${props.source} query`}
          placeholder={props.placeholder} onChange={(e) => props.onChange(e.target.value)} />
      }>
        <CodeEditor key={props.source} {...props} problems={problems} views={views} shape={shape.data?.paths} vocabulary={vocabulary} />
      </Suspense>
      {model && problems && problems.length > 0 && (
        <p className="qe-msg small" data-testid="qe-problem">Error: {problems[0].message}</p>
      )}
    </div>
  );
}
