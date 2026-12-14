import { StreamLanguage, syntaxHighlighting, type StringStream } from "@codemirror/language";
import { startCompletion, type Completion, type CompletionContext, type CompletionResult } from "@codemirror/autocomplete";
import type { Extension } from "@codemirror/state";
import type { EditorView } from "@codemirror/view";
import type { Follows } from "./follows";
import type { Suggested } from "./types";
import { Tag, tagHighlighter } from "@lezer/highlight";

/* The model query (docs/bible/proposals/model-query.md 5.8; ergostat/modelquery): drawn by a small StreamLanguage in
   greyscale weights and the page's ink tones (query-editor.css, the mq-* classes): the steps heavier, a part's kind
   lighter than its name, properties in italic, variables underlined, the pipes and comments light. Completed at the
   cursor from the model's words (GET /api/query/fields, the model source's `vocabulary`: modelquery/complete.py):
   at the start the systems; after `|` the steps, grouped as the grammar groups them (select, expand, shape, as);
   after a part's kind and `.` the model's parts of that kind; after `where` the properties, then their values;
   after `as` the data shapes; after `$` the dashboard's variables and the page's words. After `|` and after `as`, only
   what takes the rows the text so far gives (GET /api/query/follows: the kind of rows, from the steps; `as document`
   only for one row, counted on the model's graph or reused from the page's own answer, else offered as the step that
   narrows them, `where name = … | as document`). What is wrong is the
   server's to say (GET /api/query/check, and the answer's error_span), underlined where it is. */

export interface Vocabulary {
  systems: string[];
  steps: { select: string[]; expand: string[]; shape: string[]; as: string[] };
  shapes: string[];
  /** a kind of panel's name `as` takes, and the shape it means (as stat: a table) */
  panels?: Record<string, string>;
  edges: string[];
  kinds: string[];
  props: Record<string, string[]>;
  parts: Record<string, { name: string; detail?: string }[]>;
}

export const emptyVocabulary = (): Vocabulary => ({ systems: [], steps: { select: [], expand: [], shape: [], as: ["as"] },
  shapes: [], edges: [], kinds: [], props: {}, parts: {} });

// the grammar's own words beside the steps (parse.py): drawn in the lighter ink
const WORDS = new Set(["within", "along", "to", "where", "edges", "and", "or", "not", "in", "all", "through", "by", "per"]);
// the model algebra's words (docs/proposals/model-algebra.md 20.1): the plural nouns and the singulars, steps of their own
const NOUNS = new Set(["goals", "blocks", "stocks", "flows", "sensors", "valves", "controllers", "auxiliaries", "parameters",
  "materializations", "systems", "budgets", "daemons"]);
const STEP_WORDS = new Set([...NOUNS, "goal", "materialization", "block", "item", "loop", "budget", "system", "keep", "around",
  "connecting", "path", "about", "drop", "fold", "open", "loops", "in", "where", "show", "sort", "first", "during", "since",
  "between", "unexplained", "shared", "against", "overlap", "feedback", "as",
  // section 21: the aggregations, say, has and lacks, moved
  "count", "rate", "sum", "mean", "min", "max", "p50", "p90", "say", "has", "lacks", "moved"]);
// the time words (section 11, 9.9): `as of`, `during`, `since start`, `between ... and`, `against 1d ago`
const TIME_WORDS = new Set(["during", "since", "between", "against", "of", "ago", "start"]);
const PART_STEPS = new Set(["connecting", "path", "around", "keep"]);
const NAMED_STEPS: Record<string, string> = { goal: "goal", materialization: "materialization", budget: "budget" };

const T = { step: Tag.define(), time: Tag.define(), word: Tag.define(), pipe: Tag.define(), kind: Tag.define(), name: Tag.define(),
  prop: Tag.define(), variable: Tag.define(), comment: Tag.define(), value: Tag.define() };

interface St { first: boolean; atStep: boolean; step: string; wantProp: boolean; inPart: boolean; kinds: Set<string>; steps: Set<string>;
  /** after a ( or ; that opens a member (a group's, a fork's, a sub-query's): a start or a step comes next */
  open: boolean; noun: boolean; cond: boolean }

function modelLanguage(get: () => Vocabulary) {
  return StreamLanguage.define<St>({
    name: "model-query",
    startState: () => ({ first: true, atStep: false, step: "", wantProp: false, inPart: false, kinds: new Set(), steps: new Set(),
      open: false, noun: false, cond: false }),
    copyState: (s) => ({ ...s }),
    token(stream: StringStream, st: St): string | null {
      if (stream.eatSpace()) return null;
      const v = get();
      if (stream.peek() === "#") { stream.skipToEnd(); return "comment"; }
      if (stream.eat("|")) { st.atStep = true; st.step = ""; st.wantProp = false; st.open = false; st.noun = false; st.cond = false; return "pipe"; }
      if (stream.eat(";")) { st.open = true; st.wantProp = false; st.noun = false; return "pipe"; }
      if (stream.match(/^\$[A-Za-z0-9_-]*/)) { st.first = false; st.wantProp = false; return "variable"; }
      const q = stream.peek();
      if (q === "'" || q === '"') {
        stream.next();
        while (!stream.eol() && stream.next() !== q) { /* to its close */ }
        st.wantProp = false;
        return "value";
      }
      if (st.inPart) {                                       // a part's name, after its kind and the dot
        st.inPart = false;
        if (stream.match(/^[A-Za-z0-9_][A-Za-z0-9_.\-/:@*?[\]]*/)) return "name";
      }
      const kinds = v.kinds.length ? v.kinds : ["stock", "flow", "auxiliary", "parameter", "sensor", "controller", "valve", "block", "goal", "materialization", "budget"];
      const kind = stream.match(new RegExp(`^(?:${kinds.join("|")})\\.`), false);
      if (kind && !st.atStep && !st.first) {
        stream.match(/^[a-z]+\./);
        st.inPart = true;
        return "kind";
      }
      if (stream.match(/^[A-Za-z0-9_][A-Za-z0-9_.\-/:@*?[\]]*/)) {
        const w = stream.current();
        if (st.first) { st.first = false; return "name"; }
        if (st.open) {                                     // a member's first word: a step, else its start (a system)
          st.open = false;
          if (STEP_WORDS.has(w)) { st.step = w; st.noun = NOUNS.has(w); st.wantProp = st.cond = w === "where"; return TIME_WORDS.has(w) ? "time" : "step"; }
          return "name";
        }
        if (st.atStep) {
          st.atStep = false;
          st.step = w;
          st.noun = NOUNS.has(w);
          st.wantProp = w === "where";
          st.cond = w === "where";
          return TIME_WORDS.has(w) ? "time" : "step";
        }
        if (st.step === "as" && w === "of") { st.step = "as of"; return "time"; }
        if ((st.step === "against" && w === "ago") || (st.step === "since" && w === "start")) return "time";
        if (st.step === "loops" && w === "through") return "step";
        if (st.noun && !WORDS.has(w)) return "prop";       // a noun's words: goals stuck, blocks ai failing
        if (w === "where") { st.wantProp = true; st.cond = true; return "word"; }
        if (w === "and" || w === "or" || w === "not") { st.wantProp = true; return "word"; }
        if (st.wantProp) { st.wantProp = false; return "prop"; }
        if (WORDS.has(w)) return "word";
        return /^\d+$/.test(w) ? "value" : "name";
      }
      const c = stream.next();
      if (c === "(") {
        st.wantProp = st.cond;                       // (a condition's bracket: where (a or b))
        // (a group after a pipe, at the start, a fork's, or a sub-query after in, drop, through, against: a member opens)
        st.open = !st.wantProp;
        if (st.atStep) st.atStep = false;
      }
      return "pipe";
    },
    tokenTable: { step: T.step, time: T.time, word: T.word, pipe: T.pipe, kind: T.kind, name: T.name, prop: T.prop, variable: T.variable,
      comment: T.comment, value: T.value },
    languageData: { commentTokens: { line: "#" }, closeBrackets: { brackets: ["(", "'", '"'] } },
  });
}

const highlight = tagHighlighter([
  { tag: T.step, class: "mq-step" }, { tag: T.time, class: "mq-time" }, { tag: T.word, class: "mq-word" }, { tag: T.pipe, class: "mq-pipe" },
  { tag: T.kind, class: "mq-kind" }, { tag: T.name, class: "mq-name" }, { tag: T.prop, class: "mq-prop" },
  { tag: T.variable, class: "mq-var" }, { tag: T.comment, class: "mq-comment" }, { tag: T.value, class: "mq-value" },
]);

// ---- completing at the cursor

const TOKEN = /#[^\n]*|\$[A-Za-z0-9_-]*|'[^']*'?|"[^"]*"?|!=|<=|>=|[|,()=~<>-]|[A-Za-z0-9_][A-Za-z0-9_.\-/:@*?[\]]*/g;

/** The text before the cursor as the words and symbols it is made of (comments left out). */
export function tokensOf(text: string): string[] {
  return [...text.matchAll(TOKEN)].map((m) => m[0]).filter((t) => !t.startsWith("#"));
}

const starts = (name: string, typed: string) => name.toLowerCase().startsWith(typed.toLowerCase());
const opt = (label: string, detail: string, section?: string, extra: Partial<Completion> = {}): Completion =>
  ({ label, detail, type: "keyword", ...(section ? { section } : {}), ...extra });
// a part's kind with its dot, then the parts of that kind offered at once
const kindOpt = (k: string): Completion => ({ label: `${k}.`, detail: "a part's kind", type: "type",
  apply: (view, _c, from, to) => { view.dispatch({ changes: { from, to, insert: `${k}.` }, selection: { anchor: from + k.length + 1 } }); startCompletion(view); } });

/** The text before the last `|` of ``before`` (outside quotes and comments): the query whose next step is being written. */
export function beforeLastPipe(before: string): string {
  let at = -1;
  for (const m of before.matchAll(TOKEN)) if (m[0] === "|") at = m.index ?? at;
  return at < 0 ? before : before.slice(0, at);
}

/** `where name = | as document` written at the cursor (``narrow``: the server's `| where name = '…'`), the cursor after
    the `=`, its values offered at once. */
const narrowTo = (narrow: string) => (view: EditorView, _c: Completion, from: number, to: number) => {
  const head = `${narrow.replace(/^\| /, "").replace(/'…'$/, "").trimEnd()} `;
  view.dispatch({ changes: { from, to, insert: `${head} | as document` }, selection: { anchor: from + head.length } });
  startCompletion(view);
};

/** What may be written at the cursor: ``get()`` the model's words then, ``variables()`` the names a `$` may take,
    ``follows(prefix)`` what may follow the text before the step being written (none: everything the grammar takes). */
export function modelCompletion(get: () => Vocabulary, variables: () => string[],
  follows?: (prefix: string) => Promise<Follows | null>, complete?: (before: string) => Promise<Suggested | null>) {
  const local = localCompletion(get, variables, follows);
  if (!complete) return local;
  // typed at the cursor (GET /api/query/complete): what may come next for the type the text holds there, and the
  // names of the slice the steps before it left; this page's own words when the server has nothing to say
  return (ctx: CompletionContext): CompletionResult | null | Promise<CompletionResult | null> => {
    const before = ctx.state.doc.sliceString(0, ctx.pos);
    const line = before.slice(before.lastIndexOf("\n") + 1);
    if (/#/.test(line.replace(/'[^']*'|"[^"]*"/g, ""))) return null;          // in a comment
    return Promise.all([complete(before), Promise.resolve(local(ctx))]).then(([got, mine]) => {
      if (!got || !got.options.length) return mine;
      const typed = before.slice(got.from);
      const options = got.options.filter((o) => starts(o.label, typed) && o.label !== typed)
        .map((o) => opt(o.label, o.detail || "", o.section, { type: o.type || "keyword" }));
      // (and this page's own steps that write more than a word: `where name = … | as document`, narrowed)
      const more = (mine?.from === got.from ? mine.options : []).filter((o) => o.section === "as" && typeof o.apply === "function"
        && !options.some((x) => x.label === o.label));
      if (!options.length && !more.length && !ctx.explicit) return null;
      return { from: got.from, options: [...options, ...more], filter: false };
    });
  };
}

function localCompletion(get: () => Vocabulary, variables: () => string[],
  follows?: (prefix: string) => Promise<Follows | null>) {
  const known = (prefix: string): Promise<Follows | null> => (follows ? follows(prefix).catch(() => null) : Promise.resolve(null));
  return (ctx: CompletionContext): CompletionResult | null | Promise<CompletionResult | null> => {
    const before = ctx.state.doc.sliceString(0, ctx.pos);
    const line = before.slice(before.lastIndexOf("\n") + 1);
    if (/#/.test(line.replace(/'[^']*'|"[^"]*"/g, ""))) return null;          // in a comment
    const v = get();
    const typed = (/[$A-Za-z0-9_.\-/:@*?[\]]*$/.exec(before) || [""])[0];
    const all = tokensOf(before.slice(0, before.length - typed.length));
    const from = ctx.pos - typed.length;
    const vars = (): Completion[] => variables().map((n) => opt(`$${n}`, "a variable", undefined, { type: "variable" }));
    const list = (opts: Completion[], at = from, text = typed): CompletionResult | null => {
      const got = opts.filter((o) => starts(o.label, text) && o.label !== text);
      return got.length || ctx.explicit ? { from: at, options: got, filter: false } : null;
    };
    if (typed.startsWith("$")) return list(vars());
    const dot = /^([a-z]+)\.(.*)$/.exec(typed);
    if (dot && (v.parts[dot[1]] || v.kinds.includes(dot[1]))) {               // stock.|  the model's stocks
      const kind = dot[1];
      return list((v.parts[kind] || []).map((p) => opt(p.name, p.detail || kind, undefined, { type: "variable" })),
        from + kind.length + 1, dot[2]);
    }
    if (!all.length) return list([...v.systems.map((s) => opt(s, "a system")), opt("all", "every system"), ...vars()]);
    const pipe = all.lastIndexOf("|");
    if (pipe < 0) return null;                                                 // (the start is written)
    const seg = all.slice(pipe + 1);
    const last = seg[seg.length - 1];
    if (!seg.length) {                                                          // | ...  the steps that take its rows
      const g = v.steps;
      const steps = (f: Follows | null): Completion[] => {
        const ok = (s: string) => !f || f.steps.includes(s);
        const doc = f?.shapes.find((s) => s.name === "document");
        // as document where there are many: the step that narrows them to one, then the shape
        const narrowed = doc && doc.ok === false && /= /.test(f!.narrow) ? [opt(`${f!.narrow.replace(/^\| /, "").replace(/'…'$/, "…")} | as document`,
          doc.hint || "one row: narrow it first", "as", { type: "keyword", apply: narrowTo(f!.narrow) })] : [];
        return [...g.select.filter(ok).map((s) => opt(s, "select", "select")), ...g.expand.filter(ok).map((s) => opt(s, "expand", "expand")),
          ...g.shape.filter(ok).map((s) => opt(s, "shape", "shape")), ...g.as.map((s) => opt(s, "the answer's shape", "as")), ...narrowed];
      };
      if (!follows) return list(steps(null));
      return known(beforeLastPipe(before)).then((f) => list(steps(f)));
    }
    const step = seg[0];
    const props = () => Object.keys(v.props).map((p) => opt(p, "a property", undefined, { type: "property" }));
    const values = (prop: string) => (prop === "name" || prop === "id"
      ? Object.entries(v.parts).flatMap(([k, ps]) => ps.map((p) => opt(prop === "id" ? `${k}.${p.name}` : p.name, k)))
      : (v.props[prop] || []).map((x) => opt(x, prop)));
    if (step === "as") {                                                       // as ...  the shapes that draw its rows
      if (seg.length !== 1) return null;
      const panels = v.panels || {};
      const shapes = (f: Follows | null): Completion[] => !f
        ? [...v.shapes.map((s) => opt(s, "a data shape")), ...Object.entries(panels).map(([p, s]) => opt(p, `a kind of panel: as ${s}`))]
        : f.shapes.filter((s) => s.ok !== false && (v.shapes.includes(s.name) || s.name in panels))
          .map((s) => opt(s.name, s.name in panels ? `a kind of panel: as ${panels[s.name]}` : s.hint || "a data shape"));
      if (!follows) return list(shapes(null));
      return known(beforeLastPipe(before)).then((f) => list(shapes(f)));
    }
    if (step === "where" || (step === "drop" && seg[1] === "where")) {
      if (["where", "and", "or", "not", "("].includes(last)) return list(props());
      if (["=", "!=", "~"].includes(last)) return list(values(seg[seg.length - 2]));
      if (["<", ">", "<=", ">="].includes(last)) return null;           // (a number or a duration: 5, 30s, 2h)
      if (last === "in" && seg[seg.length - 2] === "in") return list(values("in"));
      if (last === "in") return list(v.systems.map((s) => opt(s, "a system")));
      if (last === "(" || last === ",") {
        const open = seg.lastIndexOf("(");
        if (open > 1 && seg[open - 1] === "in") return list(values(seg[open - 2]));
      }
      return list([opt("and", ""), opt("or", "")]);
    }
    if (step === "drop" && seg.length === 1) return list([opt("where", "remove the parts that match"), opt("edges", "remove edges of these kinds")]);
    if (last === "along" || last === "edges" || (last === "," && (seg.includes("along") || seg.includes("edges")))) {
      return list(v.edges.map((e) => opt(e, "an edge kind")));
    }
    if (PART_STEPS.has(step)) {
      if (last === step || last === "," || last === "to") return list([...v.kinds.map(kindOpt), ...vars()]);
      if (last === "within") return null;
      const more = step === "around" ? [opt("within", "stocks away"), opt("along", "edge kinds")]
        : step === "path" ? [opt(seg.includes("to") ? "along" : "to", "")] : step === "connecting" ? [opt("along", "edge kinds")] : [];
      return list(more);
    }
    if (NAMED_STEPS[step] && seg.length === 1) {
      return list([...(v.parts[NAMED_STEPS[step]] || []).map((p) => opt(p.name, p.detail || step)), ...vars()]);
    }
    if ((step === "fold" || step === "open") && (seg.length === 1 || last === ",")) {
      return list([...(seg.length === 1 ? [opt("all", "every system")] : []), ...v.systems.map((s) => opt(s, "a system"))]);
    }
    if (step === "item" && seg.length === 1) return list(vars());
    return null;
  };
}

/** The model query's language: its highlighting, and its completion from ``get()`` and ``variables()``. */
export function modelQueryLanguage(get: () => Vocabulary, variables: () => string[],
  follows?: (prefix: string) => Promise<Follows | null>, complete?: (before: string) => Promise<Suggested | null>): Extension {
  const lang = modelLanguage(get);
  return [lang, syntaxHighlighting(highlight), lang.data.of({ autocomplete: modelCompletion(get, variables, follows, complete) })];
}
