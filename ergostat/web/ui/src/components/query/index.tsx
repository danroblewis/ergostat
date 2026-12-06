import { lazy, Suspense, useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useApi } from "../../hooks/useApi";
import { apiGet } from "../../lib/api";
import { makes } from "../../lib/draft";
import { itemHref } from "../../lib/hrefs";
import { AppLink, Button } from "../ui";
import { withAnswered, type Follows } from "./follows";
import type { Vocabulary } from "./modelQuery";
import type { QueryEditorProps, Suggested } from "./types";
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

interface Diagnostic { severity: "error" | "warning" | "info"; reason: string; at: number[]; code?: string }

/** What the model query's check says of ``text``, a moment after it last changed: its first error (the one that
    stops it), and every finding of the one analyser with its severity (modelquery/analyse.py: an error; a warning,
    such as a widening by with; info, a better spelling). */
function useModelCheck(text: string, on: boolean, panel = false): { checked: string; problem: Problem | null; said: Problem[] } {
  const [got, setGot] = useState<{ checked: string; problem: Problem | null; said: Problem[] }>({ checked: "", problem: null, said: [] });
  useEffect(() => {
    if (!on) return;
    if (!text.trim()) { setGot({ checked: text, problem: null, said: [] }); return; }
    let live = true;
    const t = setTimeout(() => {
      apiGet<{ error?: string; error_span?: number[]; diagnostics?: Diagnostic[] }>("query/check", { source: "model", text, ...(panel ? { panel: "1" } : {}) })
        .then((r) => {
          if (!live) return;
          const said = (r.diagnostics || []).map((d): Problem => ({ at: d.at, message: d.reason, severity: d.severity }));
          const first = r.error ? { at: r.error_span, message: r.error, severity: "error" as const } : null;
          // (the first error as the check says it, then every other finding, errors first)
          const rest = said.filter((d) => !first || d.message !== first.message);
          setGot({ checked: text, problem: first, said: [...(first ? [first] : []), ...rest.filter((d) => d.severity === "error"),
            ...rest.filter((d) => d.severity === "warning"), ...rest.filter((d) => d.severity === "info")] });
        })
        .catch(() => { if (live) setGot({ checked: text, problem: null, said: [] }); });   // (no check: nothing said, never an error)
    }, CHECK_WAIT);
    return () => { live = false; clearTimeout(t); };
  }, [text, on, panel]);
  return got;
}

/** What may be written at the cursor, typed from the text before it (GET /api/query/complete), asked once a prefix. */
function useComplete(on: boolean, values: Record<string, string> | undefined) {
  const asked = useRef(new Map<string, Promise<Suggested | null>>());
  const key = JSON.stringify(values || {});
  useEffect(() => { asked.current.clear(); }, [key]);
  return useCallback((before: string): Promise<Suggested | null> => {
    if (!on) return Promise.resolve(null);
    let got = asked.current.get(before);
    if (!got) {
      if (asked.current.size > 200) asked.current.clear();
      got = apiGet<Suggested>("query/complete", { text: before, values: key }).catch(() => null);
      asked.current.set(before, got);
    }
    return got;
  }, [on, key]);
}

const SAID: Record<string, string> = { error: "Error", warning: "Warning", info: "Note" };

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
  const complete = useComplete(model, props.values);
  const check = useModelCheck(props.value, model, !!props.panel);
  // the check's words first, while they are of the text as it is; else what the caller was told (the answer's)
  const current = model && check.checked === props.value;
  const own = current && check.problem ? check.said : [];
  const problems = model ? (own.length ? own : [...(props.problems || []), ...(current ? check.said : [])]) : props.problems;
  const shown = (problems || []).slice(0, 4);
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
        <textarea className="qe-fallback" value={props.value} spellCheck={false} rows={props.onSubmit ? 1 : 4} aria-label={props.label || `${props.source} query`}
          placeholder={props.placeholder} onChange={(e) => props.onChange(e.target.value)} />
      }>
        <CodeEditor key={props.source} {...props} draft={undefined} draftButton={undefined} problems={problems} views={views} shape={shape.data?.paths} vocabulary={vocabulary}
          follows={model ? follows : undefined} complete={model ? complete : undefined} />
      </Suspense>
      {model && shown.map((p, i) => (
        <p key={i} className={`qe-msg small qe-${p.severity || "error"}`} data-testid={(p.severity || "error") === "error" && i === 0 ? "qe-problem" : "qe-diagnostic"}
          data-severity={p.severity || "error"}>{SAID[p.severity || "error"]}: {p.message}</p>
      ))}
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
