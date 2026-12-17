import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { Button, ErrorNote, Menu, Muted, Page } from "../../components";
import { viewOfQuery } from "../../components/diagram/model";
import { type PanelDef } from "../../components/panels";
import { SolvedDashboard } from "../../components/panels/DashboardView";
import { KINDS } from "../../components/panels/kinds";
import { kindOfQuery } from "../../components/panels/normalize";
import { AnswerLine, ComponentDrawForm, DrawForm, EDITOR, kindChanged, PLACEHOLDER, SOURCES,
  drawnBy, fittingKind, namedKind, whyNot, type Held, type Kinds, type Src } from "../../components/panels/editor/PanelEditor";
import { useComponentAnswers } from "../../components/panels/kinds/general";
import { filled } from "../../components/panels/normalize";
import { answeredOf, QueryEditor } from "../../components/query";
import { useApi } from "../../hooks/useApi";
import { makes, useDraft } from "../../lib/draft";
import { recordRan } from "../../lib/use";
import { querySend, useDwell } from "../../lib/savedQueries";
import { queryingGuide } from "../../lib/hrefs";
import { WordsScope } from "../../state/variables";
import { PARAMS } from "../../lib/presets";
import { Canvas, type Changing } from "./Canvas";
import { CanvasDragContext, choiceOf, choiceText, sectionPanel, type CanvasApi, type CanvasChoice, type CanvasDrag } from "./building";
import { Assistant, type PageSection } from "./Assistant";
import { isPlan, SliceView, type ArrangedSection } from "./SliceView";
import { modelBackend } from "../../lib/layout/modelSolve";

/* The Query page (/query, /SYSTEM/query; docs/stories/02-query-page.md, the owner's 2026-11-30): one panel built
   without its dashboard, like an explorer. A source (the model query first, SQL, PromQL, the record's events), its
   query in that source's box (one line high, growing with its lines, as the page's query box), run with Run or ⌘↵;
   under it the answer's shape and size and how it is drawn ("Options"), then the answer drawn. No kind of panel is
   chosen here (the owner's, 2026-12-06: the solver chooses renderings; `| as SHAPE` in a model query names one), and no
   dashboard is made here: the keep line, Add to a dashboard, Copy YAML, the folds of rows, YAML and recent queries are
   gone (docs/solver/findings/template-ink.md). What is left of the actions is in one quiet menu beside Run (⋯): Copy
   link, Keep in the nav bar, Make a goal….

   Everything asked is in the address (source=, q=, kind=, draw= as JSON; the window is the header's), so a link
   reproduces it; each Run is a step Back can return to, an option changed replaces the step. A kind that cannot draw
   the answer moves to one that can (the editor's kindChanged keeps the options the new kind takes). The events source drawn as a
   log is what the Events page was: the latest first, its filter in the address (q=, match=, item=, about=, from=,
   to=, runs=1...: the log's own, draw.address), its rows linking to their items, asked again every 3 s. */

const KINDS_FIRST: Record<Src, string> = { model: "table", sql: "table", promql: "time-chart", events: "log" };
/** The query the page opens with when its address has none: the system in scope, answered at once (the owner's,
 *  2026-12-05: "it should start with $system and it should run immediately"). A query in the address wins. */
export const BASE_QUERY = "$system";
/** The events source drawn as a log: the Events page's log, its filter in the address (the page's box is its query). */
const LOG_DRAW = { fold: true, filter: ["unexplained", "scope", "remotes", "runs"], address: true, read: true };
const EVERY_EVENTS = 3000;           // ms: the record is asked again this often, as the Events page did
const EVERY = 30000;
/** A diagram on this page, unless its Options say otherwise: values live, loop state marked and noted (the owner's,
 *  2026-12-03: "I want to see the blocks that are failing or stuck in the result"). */
export const QUERY_DIAGRAM = { values: "live", mark: { stops: "off" }, notes: "stuck" };
const isSrc = (v: unknown): v is Src => typeof v === "string" && (SOURCES as [string, string][]).some(([s]) => s === v);

/** What the page asks, as the address says it. */
export type Asked = { source: Src; text: string; kind: string; draw: Record<string, unknown>; system: string;
  /** the panel as it would be saved: `{panel, query, draw}` */
  panel: PanelDef };

/** The query in source `s` as a component's `query:` entry (the events source drawn as a log: the log's `events:`). */
function entryOf(s: Src, text: string, log: boolean): Record<string, unknown> {
  if (s === "events") return log ? { events: text, system: "$system" } : { source: "events", text };
  // (a model query here is asked with `engine: auto`: a text the new language reads is answered by the new engine,
  //  ergostat/slicequery; any other, by the model query engine as before: the text decides)
  return s === "model" ? { model: text, engine: "auto" } : { [s]: text };
}

/** The panel as it would be saved (a kept query's page, SavedQueryPage): its kind, its query, how it is drawn. */
export function panelOf(s: Src, text: string, kind: string, draw: Record<string, unknown>): PanelDef {
  return { panel: kind, query: entryOf(s, text, kind === "log"), ...(Object.keys(draw).length ? { draw } : {}) } as PanelDef;
}

/** The address's vars=: the words a panel opened here brought (Open in Query), each a short text; else none. */
function wordsParam(raw: string | null): Record<string, string> {
  if (!raw) return {};
  try {
    const v = JSON.parse(raw);
    if (!v || typeof v !== "object" || Array.isArray(v)) return {};
    return Object.fromEntries(Object.entries(v).filter(([k, x]) => /^[A-Za-z_][A-Za-z0-9_-]*$/.test(k) && typeof x === "string")
      .map(([k, x]) => [k, String(x)]));
  } catch {
    return {};
  }
}

/** The address's draw=, as the options it says (none, or not a map: none). */
function drawOf(raw: string | null): Record<string, unknown> {
  if (!raw) return {};
  try {
    const v = JSON.parse(raw);
    return v && typeof v === "object" && !Array.isArray(v) ? v : {};
  } catch {
    return {};
  }
}

const copy = (text: string) => navigator.clipboard?.writeText(text).catch(() => undefined);

/** The Query page, in the scope of the words a panel opened here brought that are not the page's own (its `$row`, its
 *  dashboard's variables: vars=), each its one value, so its queries read them as the panel did. */
export default function QueryPage(props: { system?: string; goalAction?: (asked: Asked, done: () => void) => ReactNode }) {
  const [params] = useSearchParams();
  const raw = params.get("vars");
  const other = useMemo(() => Object.fromEntries(Object.entries(wordsParam(raw))
    .filter(([k]) => !(PARAMS as readonly string[]).includes(k))), [raw]);
  return <WordsScope words={other}><QueryPageIn {...props} /></WordsScope>;
}

function QueryPageIn({ system = "", goalAction }: { system?: string;
  /** "Make a goal…" (in the ⋯ menu): its form for the query asked, closed by `done` (none: not offered) */
  goalAction?: (asked: Asked, done: () => void) => ReactNode }) {
  const [params, setParams] = useSearchParams();
  const source: Src = isSrc(params.get("source")) ? (params.get("source") as Src) : "model";
  // (opened with no query: the base query, put into the address as if run, so the answer is drawn with no click;
  //  once there, the box is the owner's: cleared and run, it stays empty)
  const opened = useRef(!params.has("q") && source === "model");
  if (params.has("q")) opened.current = false;
  const text = params.get("q") || (opened.current ? BASE_QUERY : "");
  const kind = params.get("kind") || KINDS_FIRST[source];
  const drawRaw = params.get("draw");
  const draw = useMemo(() => drawOf(drawRaw), [drawRaw]);
  const log = source === "events" && kind === "log";
  // a canvas panel taken into the box (story 12, Into the box): its page's `$slice` is the box's too while it is there
  const [changing, setChanging] = useState<(Changing & { loaded: string }) | null>(null);
  // the words a panel opened here brought (Open in Query: its page's own, its $slice's address, its $row and its
  // dashboard's variables), the page's bound as the page binds them, the rest each its one value (WordsScope)
  const carriedRaw = params.get("vars");
  const carried = useMemo(() => wordsParam(carriedRaw), [carriedRaw]);
  const pageWords = useMemo(() => Object.fromEntries(Object.entries(carried).filter(([k]) => (PARAMS as readonly string[]).includes(k))), [carried]);
  const bind = useMemo(() => ({ ...pageWords, system, ...(changing?.slice ? { slice: changing.slice } : {}) }), [pageWords, system, changing?.slice]);
  const kinds = useApi<Kinds>("panel-kinds", {}, { window: false });
  const schema = kinds.data?.[kind];

  // the box's text, run into the address by Run; each source's last text, given back when it is chosen again
  const [typed, setTyped] = useState(text);
  useEffect(() => setTyped(text), [text]);
  const [bySource, setBySource] = useState<Partial<Record<Src, string>>>({});
  const [held, setHeld] = useState<Held>({ top: {}, draw: {} });
  const [said, setSaid] = useState("");
  const [goaling, setGoaling] = useState(false);
  const [assistantOn, setAssistantOn] = useState(false);
  // the canvas (story 12): a dashboard of this system below, in edit mode, chosen in the address (canvas=)
  const choice = choiceOf(params.get("canvas"));
  const canvasApi = useRef<CanvasApi | null>(null);
  const [queued, setQueued] = useState<PanelDef[]>([]);
  const openCanvas = (c: CanvasChoice) => setParams((p) => { const n = new URLSearchParams(p); n.set("canvas", choiceText(c)); return n; }, { replace: true });
  const closeCanvas = () => {
    setChanging(null);
    setParams((p) => { const n = new URLSearchParams(p); n.delete("canvas"); return n; }, { replace: true });
  };
  const drag: CanvasDrag = {
    drag: (make, e) => canvasApi.current?.dragIn(make, e),
    put: (defs) => { if (canvasApi.current) canvasApi.current.putIn(defs); else { setQueued((q) => [...q, ...defs]); openCanvas({ kind: "page", page: "overview" }); } },
  };

  const panel = useMemo(() => panelOf(source, text, kind, draw), [source, text, kind, draw]);
  const asked: Asked = { source, text, kind, draw, system, panel };
  const drawn: PanelDef = useMemo(() => filled({
    ...(log ? { ...panel, query: { events: "", system: "$system" }, draw: { ...LOG_DRAW, ...draw }, fit: true }
      // (a control diagram here starts with its values live, a loop row's too: the owner's, 2026-12-03; the viewer's
      //  Values turns them off. Drawn so only: the panel's YAML keeps its own options)
      //  and loop state shown, a goal page's way: each loop's step marked, its stop in red with its word, a note under it)
      : kind === "diagram" ? { ...panel, draw: { ...QUERY_DIAGRAM, ...draw } } : panel),
    id: "query", size: "full", title: "" } as PanelDef, bind), [log, panel, draw, bind]);
  // the answer's shape and size (the editor's line), asked as the panel asks it, by an id of its own
  // (a model query asked for its plan: a bare slice's or a fork's sections, drawn by the slice view, story 11; any
  //  other query is answered as it always is)
  const answers = useComponentAnswers({ ...filled({ panel: kind, query: text.trim() && !log
    ? [{ ...entryOf(source, text, false), id: "q", ...(source === "model" ? { bare: modelBackend() && !/\|\s*as\s*\(/.test(text) ? "plan-general" : "plan" } : {}) }] : [] } as PanelDef,
    bind), id: "query-answer" });
  const result = answers.by.get("q");
  // a panel opened here that reads $slice (Open in Query): its page's address said as the query it is (the answer's
  // `slice`), written in $slice's place, so the box holds a query that reads the same anywhere
  useEffect(() => {
    const said = (result as { slice?: unknown } | undefined)?.slice;
    if (source !== "model" || !carried.slice || typeof said !== "string" || !/\$slice\b/.test(text)) return;
    const t = text.replace(/\$slice\b/g, said);
    const { slice: _s, ...rest } = carried;
    setTyped(t);
    change({ q: t, vars: Object.keys(rest).length ? JSON.stringify(rest) : null }, false);
  }, [result]); // eslint-disable-line react-hooks/exhaustive-deps
  const slice = source === "model" && isPlan(result) ? result : null;

  const change = (set: Record<string, string | null>, push: boolean) => setParams((p) => {
    const n = new URLSearchParams(p);
    for (const [k, v] of Object.entries(set)) { if (v == null || v === "") n.delete(k); else n.set(k, v); }
    return n;
  }, { replace: !push });
  // a `# ... !!make` line: Run drafts the query with AI (lib/draft.ts), and the draft is put into the address and run
  const drafter = useDraft({ source, kind, system }, (got) => {
    setTyped(got.text);
    setHeld({ top: {}, draw: {} });
    change({ source: got.source, q: got.text, kind: got.kind === KINDS_FIRST[got.source] ? null : got.kind,
      draw: got.draw && Object.keys(got.draw).length ? JSON.stringify(got.draw) : null }, true);
  });
  // a query the owner ran, recorded once its answer comes (with record-use: true; lib/use.ts): only Run, never a link
  // opened or the page asking again
  const ranNow = useRef<{ source: Src; text: string; before: unknown } | null>(null);
  useEffect(() => {
    const r = ranNow.current;
    if (r && r.source === source && r.text === text && result && result !== r.before && !answers.loading) {
      ranNow.current = null;
      recordRan(source, text, result);
    }
  }, [result, answers.loading, source, text]);
  useEffect(() => {
    if (opened.current) change({ q: BASE_QUERY }, false);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const run = (t = typed) => {
    if (drafter.start(t)) return;
    if (t.trim()) {
      if (t === text && result && !log) recordRan(source, t, result);   // the same query again: its answer is here
      else if (!log) ranNow.current = { source, text: t, before: result };
      else recordRan(source, t);                                        // (the events log asks its own answer)
    }
    change({ q: t.trim() ? t : null }, true);
  };
  const onSource = (s: Src) => {
    if (s === source) return;
    setBySource((m) => ({ ...m, [source]: typed }));
    setHeld({ top: {}, draw: {} });
    change({ source: s, q: bySource[s] || null, kind: null, draw: null }, true);
  };
  const onKind = (k: string) => {
    const next = kindChanged(panel, k, kinds.data, held);
    setHeld(next.held);
    const d = next.d.draw && typeof next.d.draw === "object" ? next.d.draw as Record<string, unknown> : {};
    change({ kind: k === KINDS_FIRST[source] ? null : k, draw: Object.keys(d).length ? JSON.stringify(d) : null }, false);
  };
  // an answer of a shape the kind cannot draw: the next kind in the list that can (fittingKind)
  // (the kind a model query names after its `as`, as stat: followed once a text, so a kind chosen after it is kept)
  const followed = useRef<string | null>(null);
  useEffect(() => {
    // (the answers to the query before, while this one's are asked, are not followed: else `as stat` then `as table`
    //  stays stat, the stat's answer read for the table's query; with no kind chosen here, `as` is the one way)
    if (slice || answers.loading) return;             // (a whole slice: no one kind draws it)
    // (else the kind its `as` names, D16: `as table` from a diagram is the Table, never the next kind in the list)
    const inferred = source === "model" && answers.results && !answers.results[0]?.error ? kindOfQuery({ model: text }) : undefined;
    const named = namedKind(answers.results, panel.query)
      ?? (inferred && !whyNot(inferred, answers.results, {}, panel.query) ? inferred : null);
    if (named && followed.current !== text) {
      followed.current = text;
      if (named !== kind) { onKind(named); return; }
    }
    const k = fittingKind(kind, answers.results, draw, panel.query);
    if (k !== kind) onKind(k);
  }, [answers.results, answers.loading]); // eslint-disable-line react-hooks/exhaustive-deps
  const setDraw = (k: string, v: unknown) => {
    if (k !== "draw") return;
    const d = v && typeof v === "object" ? v as Record<string, unknown> : {};
    change({ draw: Object.keys(d).length ? JSON.stringify(d) : null }, false);
  };
  const named = source === "model" ? kindOfQuery({ model: text }) : undefined;
  const asWord = source === "model" ? /\|\s*as\s+([a-z-]+)\s*$/.exec(text.replace(/#[^\n]*/g, "").trim())?.[1] : undefined;
  const kindWords = `drawn by ${(KINDS[kind]?.label || kind).replace(/\s*\(.*\)$/, "")}${named === kind && asWord ? `, from as ${asWord}` : source === "model" ? "" : `, its kind: ${kind}`}`;
  // a bare slice's sections as the slice view arranges them (its order and each one's place): what is kept of it
  const [arranged, setArranged] = useState<ArrangedSection[]>([]);
  // (beside the editor: where the slice view puts its counts and its sections' index)
  const [beside, setBeside] = useState<HTMLDivElement | null>(null);
  // Into the box: a canvas panel's query, kind and options in the box; Run (and a kind or an option changed) redraws it
  // in its place on the canvas, unsaved; Done lets it go
  const intoBox = (d: PanelDef, c: Changing) => {
    const q = (d.query || {}) as Record<string, unknown>;
    const s: Src = q.source === "events" ? "events" : (["model", "sql", "promql", "events"] as Src[]).find((x) => typeof q[x] === "string") || "model";
    const t = String(q.source === "events" ? q.text : q[s] ?? "");
    const dr = d.draw && typeof d.draw === "object" ? JSON.stringify(d.draw) : null;
    setChanging({ ...c, loaded: `${s}\u0000${t}\u0000${d.panel}\u0000${dr ?? ""}` });
    setTyped(t);
    followed.current = t;                            // (its kind is the panel's: not followed from its as again)
    change({ source: s, q: t, kind: d.panel === KINDS_FIRST[s] ? null : d.panel, draw: dr }, true);
  };
  // (once its answer is here and is not an error: a query that cannot be answered leaves the panel as it was)
  useEffect(() => {
    if (!changing || !canvasApi.current || !text.trim() || (!log && (!result || result.error || answers.loading))) return;
    const now = `${source}\u0000${text}\u0000${kind}\u0000${drawRaw ?? ""}`;
    if (now === changing.loaded) return;
    const k = (source === "model" && kindOfQuery({ model: text })) || kind;
    canvasApi.current.replace(changing.id, (d) => ({ ...d, panel: k, query: entryOf(source, text, k === "log"),
      ...(Object.keys(draw).length ? { draw } : { draw: undefined }) }));
  }, [source, text, kind, drawRaw, result, answers.loading]); // eslint-disable-line react-hooks/exhaustive-deps
  const keys = (e: KeyboardEvent) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      e.stopPropagation();
      run();
    }
  };
  // its answer on screen 20 s or more: a look at the query, recorded (lib/savedQueries.ts; the nav bar's best five)
  useDwell(!log && text.trim() && !result?.error ? { source, text, kind, draw, system } : null);
  // what this answer is drawn by, and why the kind chosen cannot draw it (said where it would be drawn)
  const by = drawnBy(answers.results, panel.query);
  const cant = log ? null : whyNot(kind, answers.results, draw, panel.query);
  const empty = !text.trim() && !log;
  // the page as the assistant is told it: each section the slice view arranged (its query and its place), else the one
  // answer drawn
  const pageSections: PageSection[] = useMemo(() => (slice
    ? arranged.map(({ s, cell }) => ({ section: s.section, heading: s.section + (s.materialization ? ` of ${s.materialization}` : ""),
      query: s.query, size: cell.size }))
    : text.trim() ? [{ section: "answer", heading: `the answer, ${kindWords}`, query: text, source }] : []),
  [slice, arranged, text, source, kindWords]);
  // a heading's or a narrowing step's query (the slice view): put in the box and run, as typed and ⌘↵
  const runText = (t: string) => { setTyped(t); run(t); };

  return (
    <CanvasDragContext.Provider value={drag}>
    <Page className={`query-page${choice ? " has-canvas" : ""}`} title={<>Query{system && <Muted>{` · ${system}`}</Muted>}</>}>
      <div className="query-halves">
      <div className="query-top">
      {changing && (
        <p className="query-changing" role="status" data-testid="query-changing">
          Changing {changing.title}, on {changing.on}{" "}
          <Button onClick={() => setChanging(null)} title="Let it go: the box is an ordinary query again (the change stays on the dashboard, unsaved)">Done</Button>
        </p>
      )}
      {Object.keys(carried).length > 0 && (
        <p className="muted small query-carried" data-testid="query-carried">
          With the words of the page it came from:{" "}
          {Object.entries(carried).map(([k, v], i) => <span key={k}>{i ? ", " : ""}<code>${k}</code> {v}</span>)}
        </p>
      )}
      {/* (the editor, and beside it what the answer is: its source's words, its counts, its sections' index; under it
          only where there is no room, so the answer starts right under the editor) */}
      <div className="query-head">
      <fieldset className="query-box" onKeyDownCapture={keys}>
        <legend>
          Source:{" "}
          {SOURCES.map(([s, label]) => (
            <label key={s} className="query-source">
              <input type="radio" name="query-source" value={s} checked={s === source} onChange={() => onSource(s)} /> {s === "model" || s === "events" ? s : label}
            </label>
          ))}
        </legend>
        <QueryEditor key={source} source={EDITOR[source]} value={typed} label="Query" placeholder={PLACEHOLDER[source]}
          variables={source === "model" ? ["system", "item", "agent", "goal", "materialization", "session"] : undefined}
          values={bind} answered={source === "model" ? answeredOf(text, result) : null}
          problems={result?.error && source === "model" && Array.isArray(result.error_span)
            ? [{ at: result.error_span, message: String(result.error).replace(/^model: /, "") }] : undefined}
          onChange={setTyped} onSubmit={source === "events" ? (t) => run(t) : undefined} draft={drafter} />
      </fieldset>
      {/* (Run and ⋯ beside the box, in the flow: no heading row over the page; the owner, 2026-12-06) */}
      <span className="query-acts" data-testid="query-acts">
        {assistantOn && <a href="#ask" className="small" data-testid="query-ask-link" title="Ask about what this page shows, or for a change to the model (below)"
          onClick={(e) => { e.preventDefault(); document.getElementById("ask")?.scrollIntoView({ block: "start" }); }}>Ask about this page</a>}
        {said && <span className="muted small" role="status" data-testid="query-said">{said}</span>}
        {makes(typed) && <span className="muted small query-drafts" data-testid="query-drafts">Run drafts a query with AI</span>}
        <Button className="primary" onClick={() => run()} disabled={drafter.busy}
          title={makes(typed) ? "Draft the query with AI (⌘↵): the line ending !!make says what" : "Run the query (⌘↵)"}>
          {drafter.busy ? "Drafting…" : "Run"} <span className="muted">⌘↵</span></Button>
        {/* (the one quiet place for what is left of the actions: the link, the nav bar, a goal) */}
        <Menu label="⋯" right buttonClassName="dots query-more" title="Copy the link, keep this query in the nav bar, make a goal of it">
          <Menu.Item onSelect={() => { copy(window.location.href); setSaid("The link copied"); }}>Copy link</Menu.Item>
          <Menu.Item disabled={empty || log}
            onSelect={() => querySend("save", { source, text, kind, ...(Object.keys(draw).length ? { draw } : {}) })
              .then((r) => setSaid(r && typeof r === "object" && "name" in r ? `Kept in the nav bar as ${String((r as { name: unknown }).name)}` : ""))
              .catch((e) => setSaid(String((e as Error).message || e)))}>Keep in the nav bar</Menu.Item>
          {goalAction && <Menu.Item disabled={empty} onSelect={() => setGoaling(true)}>Make a goal…</Menu.Item>}
        </Menu>
      </span>
      <aside className="query-beside small" aria-label="The answer's index">
        <p className="muted query-help">
          {source === "sql" ? ":system, :since, :until · " : source === "promql" ? "$window · " : ""}
          {source === "events" ? "Enter or ⌘↵ runs it." : "⌘↵ runs it."}
          {" "}<a href={queryingGuide(source)} target="_blank" rel="noreferrer" data-testid="query-guide">How to write a query</a>
        </p>
        <div ref={setBeside} />
      </aside>
      </div>

      {slice ? <SliceView plan={slice} text={text} bind={bind} onRun={runText} onArranged={setArranged} beside={beside}
        // (each section's handle moves it on the slice's grid; let go over the dashboard below, story 12's canvas, it is
        //  put there, at its place's size)
        out={{ open: !!choice, drag: (a, e) => drag.drag(() => arrangedPanels([a], text, system), e),
          put: (a) => drag.put(arrangedPanels([a], text, system)) }} /> : <>
      <div className="query-answer" data-testid="query-answer">
        {empty ? <span className="muted small">Write a query and run it.</span>
          : log ? <span className="muted small">The record's events, the latest first{text.trim() ? ", those the query matches: how it was read is said over them" : ""}.</span>
          : result?.error && source === "model" ? null           // (said under the box, where it is)
          : <AnswerLine src={source} result={result} />}
        {!empty && !log && !result?.error && answers.results && (
          <p className="muted small query-drawn-by" data-testid="query-drawn-by">
            {by.length ? <>Drawn by: {by.join(", ")}</> : "No kind of panel draws this answer: end it with | as a shape (table, series, graph...)."}
          </p>)}
        <ErrorNote error={answers.error} />
      </div>
      {schema?.draw && !(source === "model" && !result) && (   /* (a model query's: once known not a whole slice) */
        <details className="query-options">
          <summary>Options</summary>
          {kind === "diagram"
            ? <DrawForm d={panel} options={schema.draw} set={setDraw} view={viewOfQuery(text || "$system | as dynamics")} />
            : <ComponentDrawForm d={panel} options={schema.draw} set={setDraw} bind={bind} />}
        </details>
      )}

      <section className="query-drawn" aria-label="The answer drawn">
        {empty || result?.error || (source === "model" && !result) ? null    // (a model query: drawn once known not a whole slice)
          : cant ? <p className="note small" data-testid="query-cannot">{cant}</p> : <SolvedDashboard key={`${source}:${kind}:${JSON.stringify(drawn.query)}`} panels={[drawn]} memo="/query#answer"
              every={source === "events" ? EVERY_EVENTS : EVERY} />}
      </section>
      </>}
      {goaling && goalAction?.(asked, () => setGoaling(false))}
      <Assistant system={system} source={source} query={text} sections={pageSections} onOn={setAssistantOn}
        trace={slice ? `The slice view's arrangement, in reading order (its first arrangement, or the one moved by hand in this browser): ${
          arranged.map(({ s, cell }, i) => `${i + 1}. ${s.section}${s.materialization ? ` of ${s.materialization}` : ""}, ${cell.size}${cell.tall ? ", taller" : ""}`).join("; ")}` : undefined} />
      </div>
      {choice && <Canvas system={system} choice={choice} onChoice={openCanvas} api={canvasApi} queued={queued} onQueued={() => setQueued([])}
        onIntoBox={intoBox} onClose={closeCanvas}
        onTried={(s, q) => { if (!isSrc(s)) return; setChanging(null); setTyped(q); change({ source: s, q, kind: null, draw: null }, true); }}
        onSlice={(q) => { setChanging(null); setTyped(q); change({ source: "model", q, kind: null, draw: null }, true); }} />}
      </div>
    </Page>
    </CanvasDragContext.Provider>
  );
}

/** A bare slice's sections as panels, in the order and at the places the slice view arranged them (each its query as
 *  its section asked it, named for the slice and what it shows: building.ts sectionPanel). */
function arrangedPanels(xs: ArrangedSection[], text: string, system: string): PanelDef[] {
  return xs.flatMap(({ s, cell }) => {
    const p = sectionPanel(s, text, system);
    return p ? [{ ...p, size: cell.size, ...(cell.tall ? { tall: true } : {}), ...(cell.fit ? { fit: true } : {}) } as PanelDef] : [];
  });
}
