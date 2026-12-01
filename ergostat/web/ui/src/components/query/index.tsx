import { lazy, Suspense, useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useApi } from "../../hooks/useApi";
import { apiGet } from "../../lib/api";
import { makes } from "../../lib/draft";
import { itemHref } from "../../lib/hrefs";
import { AppLink, Button } from "../ui";
import { withAnswered, type Follows } from "./follows";
import type { Vocabulary } from "./modelQuery";
import type { QueryEditorProps } from "./types";
import "../../styles/query-editor.css";

export { ModelNotes } from "./LivePreview";
export { answeredOf } from "./follows";
export type { QueryEditorProps } from "./types";

/* A query in its source's own language: <QueryEditor source="sql" | "promql" value onChange />. The editor
   (CodeEditor.tsx, CodeMirror) is its own chunk, loaded the first time one is drawn; until then a plain text box
   holds the text. For SQL it completes the views /api/query/fields lists under the sql source, with their columns; for an
   expression of the event, the paths and values of the events it is given and of the record's newest (/api/events/shape);
   for a model query, the model's words /api/query/fields lists under the model source, and it is checked as it is
   typed (/api/query/check, a moment after the typing stops): what is wrong underlined where it is, and said under the
   box. A problem the caller was told (the answer's error_span) is drawn the same way. After `|` and `as` it offers
   only what takes the rows the text so far gives (/api/query/follows, asked once a prefix and its values; the page's
   own answer to the same prefix, ``answered``, counts what the model alone cannot).

   Given a drafter (lib/draft.ts `useDraft`), a `# ... !!make` line in the box makes ⌘↵ draft the query with AI instead
   of running it (the query drafter, an AI agent: ergostat/query/drafter.py); the box says so while the line is there,
   then what the drafter did, its rung and a link to its session. With `draftButton`, a Draft button beside those words
   (a box with no Run of its own: the panel editor). */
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

/** What may follow a model query's prefix, asked once a prefix and the variables' values (never on every key). */
function useFollows(on: boolean, values: Record<string, string> | undefined, answered: QueryEditorProps["answered"]) {
  const asked = useRef(new Map<string, Promise<Follows | null>>());
  const page = useRef(answered);
  page.current = answered;
  const key = JSON.stringify(values || {});
  useEffect(() => { asked.current.clear(); }, [key]);
  return useCallback((prefix: string): Promise<Follows | null> => {
    if (!on) return Promise.resolve(null);
    let got = asked.current.get(prefix);
    if (!got) {
      if (asked.current.size > 200) asked.current.clear();      // (a long session's prefixes: kept bounded)
      got = apiGet<{ follows?: Follows | null }>("query/follows", { source: "model", text: prefix, values: key })
        .then((r) => r.follows || null).catch(() => null);
      asked.current.set(prefix, got);
    }
    return got.then((f) => (f ? withAnswered(f, prefix, page.current || null) : null));
  }, [on, key]);
}

export function QueryEditor(props: QueryEditorProps) {
  const model = props.source === "model";
  const follows = useFollows(model, props.values, props.answered);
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
  const draft = props.draft;
  const making = !!draft && makes(props.value);
  const keys = (e: KeyboardEvent) => {
    if (making && e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      e.stopPropagation();
      draft!.start(props.value);
    }
  };
  return (
    <div className="qe" onKeyDownCapture={draft ? keys : undefined}>
      <Suspense fallback={
        <textarea className="qe-fallback" value={props.value} spellCheck={false} rows={4} aria-label={props.label || `${props.source} query`}
          placeholder={props.placeholder} onChange={(e) => props.onChange(e.target.value)} />
      }>
        <CodeEditor key={props.source} {...props} draft={undefined} draftButton={undefined} problems={problems} views={views} shape={shape.data?.paths} vocabulary={vocabulary}
          follows={model ? follows : undefined} />
      </Suspense>
      {model && problems && problems.length > 0 && (
        <p className="qe-msg small" data-testid="qe-problem">Error: {problems[0].message}</p>
      )}
      {draft && ((making && props.draftButton) || draft.busy || draft.said) && (
        <p className="qe-draft small" role="status" data-testid="qe-draft">
          {draft.busy ? <span>Drafting with AI: the query drafter (AI agent, rung 1) tries queries and tests its draft…</span>
            : draft.said ? <span className={draft.failed ? undefined : "muted"}>{draft.said}</span>
            : <span className="muted">⌘↵ drafts a query with AI (the query drafter, AI agent, rung 1): the line ending !!make
                says what to draft.</span>}
          {!draft.busy && draft.session && <> <AppLink to={itemHref(draft.session)}>Its session</AppLink>
            {draft.rung && <span className="muted"> ({draft.rung})</span>}.</>}
          {props.draftButton && making && !draft.busy && <> <Button onClick={() => draft.start(props.value)}>Draft with AI</Button></>}
        </p>
      )}
    </div>
  );
}
