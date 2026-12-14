import { useEffect, useRef } from "react";
import { EditorState, Compartment, type Extension } from "@codemirror/state";
import { EditorView, keymap, drawSelection, placeholder as placeholderText } from "@codemirror/view";
import { defaultKeymap, history, historyKeymap, insertNewlineAndIndent } from "@codemirror/commands";
import { autocompletion, completionKeymap, closeBrackets, closeBracketsKeymap, acceptCompletion, type CompletionContext,
  type CompletionResult } from "@codemirror/autocomplete";
import { bracketMatching, syntaxHighlighting } from "@codemirror/language";
import { classHighlighter, tagHighlighter, tags } from "@lezer/highlight";
import { sql, SQLite } from "@codemirror/lang-sql";
import { yaml } from "@codemirror/lang-yaml";
import { lintGutter, setDiagnostics } from "@codemirror/lint";
import { PromQLExtension } from "@prometheus-io/codemirror-promql";
import { suggestClient } from "./promqlClient";
import { addEvents, addShape, emptyShape, expressionCompletion, expressionLanguage, type Shape } from "./expression";
import type { Follows } from "./follows";
import { emptyVocabulary, modelQueryLanguage, type Vocabulary } from "./modelQuery";
import type { CodeEditorProps, Suggested } from "./types";

/* A query's text in CodeMirror 6: highlighted (lezer's tokens, drawn as tok-* classes by query-editor.css from the
   page's tokens) and completed at the cursor, a popup the keyboard moves through (arrows, Enter or Tab to take one,
   Escape to close it). SQL completes the views the SQL source reads and their columns (/api/query/fields lists them;
   the columns of the views the text reads, `from V`, without their name)
   and SQL's keywords; PromQL is the Prometheus project's own language package, its metric names, label names and
   label values asked of the source (/api/query/suggest), its functions and keywords its own. An expression of the
   event (expression.ts) completes the paths and values of the events it is given and the record's shape. The model
   query (modelQuery.ts) completes the model's words, and what is wrong with it is underlined where it is (``problems``
   with ``at``). Loaded lazily (index.tsx), so the rest of the page does not carry it. */

interface Known { shape: () => Shape; vocabulary: () => Vocabulary; variables: () => string[];
  follows?: (prefix: string) => Promise<Follows | null>; complete?: (before: string) => Promise<Suggested | null> }

/** SQL's columns without their view's name: those of the views the text reads (`from V`, `join V`), first in the list. */
export function namedColumns(views: Record<string, string[]>) {
  return (ctx: CompletionContext): CompletionResult | null => {
    const word = ctx.matchBefore(/[A-Za-z_][\w]*$/);
    if (ctx.state.sliceDoc(Math.max(0, (word?.from ?? ctx.pos) - 1), word?.from ?? ctx.pos) === ".") return null;  // (V.col: the view's own)
    if (!word && !ctx.explicit) return null;
    const text = ctx.state.doc.toString();
    const read = [...text.matchAll(/\b(?:from|join)\s+([A-Za-z_][\w]*)/gi)].map((m) => m[1]).filter((v) => views[v]);
    if (!read.length) return null;
    const options = [...new Set(read)].flatMap((v) => views[v].map((c) => ({ label: c, detail: `a column of ${v}`, type: "property", boost: 1 })));
    return { from: word ? word.from : ctx.pos, options, validFor: /^\w*$/ };
  };
}

function language(source: CodeEditorProps["source"], views: Record<string, string[]> | undefined, k: Known): Extension {
  if (source === "sql") {
    const lang = sql({ dialect: SQLite, schema: views || {}, upperCaseKeywords: false });
    return [lang, lang.language.data.of({ autocomplete: namedColumns(views || {}) })];
  }
  if (source === "yaml") return [yaml(), lintGutter()];       // a materialization's definition (its check errors on their lines)
  if (source === "model") return modelQueryLanguage(k.vocabulary, k.variables, k.follows, k.complete);
  if (source === "expression") {                              // an expression of the event (a materialization's query)
    return [expressionLanguage, expressionLanguage.data.of({ autocomplete: expressionCompletion(k.shape) })];
  }
  return new PromQLExtension().setComplete({ remote: suggestClient(source) }).asExtension();
}

// a function's name (PromQL's rate, sum...) a class of its own: classHighlighter calls it a variable
const functions = tagHighlighter([{ tag: tags.function(tags.variableName), class: "tok-function" }]);

export default function CodeEditor({ source, value, onChange, views, label, placeholder, problems, events, shape, onSubmit,
  vocabulary, variables, follows, complete }: CodeEditorProps) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const lang = useRef(new Compartment());
  const changed = useRef(onChange);
  changed.current = onChange;
  const submitted = useRef(onSubmit);
  submitted.current = onSubmit;
  // a text set from outside is not said back: said back, it would undo an edit made from outside in the same moment
  const outside = useRef(false);
  const known = useRef<Shape>(emptyShape());          // what an expression completes, as it is now
  useEffect(() => {
    const sh = emptyShape();
    if (events) addEvents(sh, events);
    if (shape) addShape(sh, shape);
    known.current = sh;
  }, [events, shape]);
  const words = useRef<Vocabulary>(emptyVocabulary());   // what a model query completes, as it is now
  words.current = vocabulary || words.current;
  const vars = useRef<string[]>([]);
  vars.current = variables || [];
  const after = useRef(follows);                      // what may follow the text so far, as the page asks it now
  after.current = follows;
  const typed = useRef(complete);                     // what may be written at the cursor, as the page asks it now
  typed.current = complete;

  useEffect(() => {
    const v = new EditorView({
      parent: host.current!,
      state: EditorState.create({
        doc: value,
        extensions: [
          history(), drawSelection(), bracketMatching(), closeBrackets(),
          autocompletion({ activateOnTyping: true, icons: false }),
          keymap.of([{ key: "Tab", run: acceptCompletion }, ...closeBracketsKeymap, ...completionKeymap,
            // a one-line box: Enter (a completion's popup closed: completionKeymap takes it first) says it is done
            { key: "Enter", run: (v) => { const s = submitted.current; if (!s) return false; s(v.state.doc.toString()); return true; },
              shift: (v) => (submitted.current ? insertNewlineAndIndent(v) : false) },   // Shift-Enter: a new line
            ...historyKeymap, ...defaultKeymap]),
          syntaxHighlighting(functions), syntaxHighlighting(classHighlighter),
          lang.current.of(language(source, views, { shape: () => known.current, vocabulary: () => words.current, variables: () => vars.current,
            follows: (prefix) => after.current ? after.current(prefix) : Promise.resolve(null),
            complete: (before) => typed.current ? typed.current(before) : Promise.resolve(null) })),          EditorView.lineWrapping,
          EditorView.contentAttributes.of({ "aria-label": label || `${source} query`, spellcheck: "false" }),
          placeholder ? placeholderText(placeholder) : [],
          EditorView.updateListener.of((u) => { if (u.docChanged && !outside.current) changed.current(u.state.doc.toString()); }),
        ],
      }),
    });
    view.current = v;
    return () => { v.destroy(); view.current = null; };
    // the editor is made once a source (index.tsx keys it by source); its text and views follow below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {                                   // the views arrive after the editor is made
    if (source === "sql") view.current?.dispatch({ effects: lang.current.reconfigure(language(source, views, { shape: emptyShape, vocabulary: emptyVocabulary, variables: () => [] })) });
  }, [source, views]);

  useEffect(() => {                                   // a text set from outside (a shortcut chosen, a source changed)
    const v = view.current;
    if (v && v.state.doc.toString() !== value) {
      outside.current = true;
      try { v.dispatch({ changes: { from: 0, to: v.state.doc.length, insert: value } }); } finally { outside.current = false; }
    }
  }, [value]);

  useEffect(() => {                                   // what check says of the text, on its lines
    const v = view.current;
    if (!v || !problems) return;
    const doc = v.state.doc;
    v.dispatch(setDiagnostics(v.state, problems.map((p) => {
      if (p.at) {                                     // where it is, by character (a model query's span)
        const from = Math.min(Math.max(0, p.at[0]), doc.length);
        const to = Math.min(Math.max(from, p.at[1]), doc.length);
        return { from: to > from ? from : Math.max(0, from - 1), to: to > from ? to : Math.max(from, Math.min(doc.length, from + 1)),
          severity: p.severity || "error", message: p.message };
      }
      const line = doc.line(Math.min(Math.max(1, p.line || 1), doc.lines));
      return { from: line.from, to: line.to, severity: p.severity || "error", message: p.message };
    })));
  }, [problems]);

  return (
    <div className="qe-box" ref={host} data-language={source}
      onKeyDown={(e) => { if (e.key === "Escape" && e.defaultPrevented) e.stopPropagation(); }} />  // Escape closed the popup, not the dialog
  );
}
