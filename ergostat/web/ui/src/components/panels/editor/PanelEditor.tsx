import { useState, type ReactNode } from "react";
import { parse, stringify } from "yaml";
import { wordsOf } from "../../diagram/DiagramPanel";
import { useModelAnswer } from "../../diagram/useModelAnswer";
import { ModelNotes, QueryEditor } from "../../query";
import { useScope } from "../../../state/variables";
import { useApi } from "../../../hooks/useApi";
import { diagramHref, diagramOf } from "../../../lib/hrefs";
import { Button, Check, ErrorNote, Select } from "../../ui";
import { asQueryPanel, KINDS } from "../kinds/index";
import { filled, normalizePanel } from "../normalize";
import { PanelBox } from "../PanelBox";
import type { PanelDef } from "../types";
import { Editor, EditorFrame, SIZES } from "./Editor";

/* A panel's settings, whatever its kind (SPEC §4f, *Editing in place*). Every kind's editor says what it is: its
   kind's name, a select of every kind to change it, one sentence on what that kind shows and how, then a form of its
   own options, each drawn from the kind's declared schema (GET /api/panel-kinds, from spec/dashboards.py KINDS, ABOUT
   and OPTIONS; tests/test_panel_kinds_schema.py checks every kind has both): text, a number, a flag, a duration, a
   name (`$system`, `$projection`, `$item`, `$agent` or `$goal` take it from the page's address), a list
   (comma-separated, as the address writes it) or one of its words. Under the form, the panel drawn from that same
   declaration, as the page draws it (its `$WORD`s filled from the page's address): what is seen here is what is
   saved. Its YAML, as the model will hold it, is the advanced view, editable too. A chart of queries keeps the query
   editor's form (Editor.tsx) under the same head. */

type Option = { type: "text" | "number" | "flag" | "list" | "choice" | "duration" | "name" | "data"; about: string; words?: string[]; many?: boolean };
type KindSchema = { about: string; needs: string | null; instead?: string | null; params: Record<string, Option>; shared: Record<string, Option> };
type Kinds = Record<string, KindSchema>;

const VIEWS: [string, string][] = [["dynamics", "Dynamics (stocks and flows)"], ["blocks", "Blocks (the control system)"], ["process", "Process (how items moved)"]];
const SHARED_WORDS: Record<string, string> = { title: "Title", note: "Note", size: "Size", fit: "As tall as what it shows", quiet: "Not drawn while it has nothing to say" };
/** What a kind starts with when it is chosen: what it cannot do without, where there is a plain first choice. */
const STARTS: Record<string, Partial<PanelDef>> = { diagram: { query: { model: "$system | as dynamics", system: "$system" } },
  query: { form: "line", queries: [] } };
const asText = (v: unknown) => (v == null ? "" : Array.isArray(v) ? v.join(", ") : String(v));

/** The kind's head: its name, a select of every kind, and what it shows. */
function KindHead({ kind, schema, onKind }: { kind: string; schema?: KindSchema; onKind: (k: string) => void }) {
  const known = Object.keys(KINDS);
  return (
    <div className="pe-kind" data-kind={kind}>
      <label>Kind of panel<br />
        <Select aria-label="Kind of panel" value={kind} onChange={(e) => onKind(e.target.value)}
          options={[...(known.includes(kind) ? [] : [{ value: kind, label: `${kind} (not a kind this page draws)` }]),
            ...known.map((k) => ({ value: k, label: `${k}: ${KINDS[k].label}` }))]} />
      </label>
      <p className="pe-kind-about"><code className="pe-kind-name">{kind}</code>{" "}
        <span>{schema?.about || KINDS[kind]?.label || "Not a kind of panel this page knows."}</span></p>
    </div>
  );
}

/** The page's words a model query may name as variables, beside the dashboard's own (and a repeated copy's `$row`). */
const MODEL_WORDS = ["system", "item", "agent", "goal", "projection", "session", "row"];

/** A diagram's model query: the query box (components/query), and beneath it its answer's shape and size and what it
 *  compiled (ModelNotes), asked as the panel asks it. */
function DiagramQuery({ d, words, about, set, bind, onCopy }: {
  d: PanelDef; words: ReactNode; about: string; set: (k: string, v: unknown) => void; bind?: Record<string, string>;
  onCopy?: (d: PanelDef) => void;
}) {
  const q = d.query && typeof d.query === "object" ? d.query : {};
  const text = String(q.model || "");
  const asked = useModelAnswer(`${d.id || "panel"}-editor`, text.trim() ? text : "", wordsOf(filled(d, bind)), {}, null);
  const declared = Object.keys(useScope().declared);
  return (
    <div className="pe-model" title={about}>
      <span>{words} (a model query)</span>
      <QueryEditor source="model" value={text} label="Model query" placeholder="$system | drop where internal | as dynamics"
        variables={[...new Set([...declared, ...MODEL_WORDS])]} onChange={(t) => set("query", { ...q, model: t })} />
      <ModelNotes result={asked.data?.meta?.query === text ? asked.data : undefined} onCopy={onCopy} />
      <span className="pe-help muted small">{about}</span>
    </div>
  );
}

/** A panel's own form, from its kind's schema: its shared options (title, note, size...) and its own. */
function KindForm({ d, schema, set, bind, onCopy }: { d: PanelDef; schema: KindSchema; set: (k: string, v: unknown) => void;
  bind?: Record<string, string>; onCopy?: (d: PanelDef) => void }) {
  const typed = (k: string, o: Option, raw: string): unknown => {
    if (raw.trim() === "") return undefined;
    if (o.type === "number") return Number.isFinite(+raw) ? +raw : raw;
    if (o.type === "list" || (o.type === "choice" && o.many)) return raw.includes(",") || Array.isArray(d[k]) ? raw.split(",").map((x) => x.trim()).filter(Boolean) : raw;
    return raw;
  };
  const field = (k: string, o: Option, label: string) => {
    const words = <>{label}{k === schema.needs ? (schema.instead ? ` (needed, or ${schema.instead})` : " (needed)") : ""}</>;
    if (o.type === "flag") {
      return (
        <span key={k} className="pe-flag">
          <Check label={words} title={o.about} aria-label={label} checked={d[k] === true} onChange={(e) => set(k, e.target.checked || undefined)} />
          {k in SHARED_WORDS ? null : <span className="pe-help muted small">{o.about}</span>}
        </span>
      );
    }
    if (k === "size") {
      return <label key={k} title={o.about}>{words}<br /><Select aria-label={label} value={d.size || "m"} onChange={(e) => set("size", e.target.value)}
        options={SIZES.map(([value, l]) => ({ value, label: l }))} /></label>;
    }
    if (o.type === "choice" && o.many && (o.words || []).length <= 6) {     // a few words, any of them: a box each
      const on = new Set(Array.isArray(d[k]) ? d[k] : d[k] ? String(d[k]).split(",").map((x) => x.trim()) : []);
      return (
        <fieldset key={k} className="pe-many" title={o.about}>
          <legend>{words}</legend>
          {(o.words || []).map((w) => (
            <Check key={w} label={w} checked={on.has(w)} onChange={(e) => {
              const next = (o.words || []).filter((x) => (x === w ? e.target.checked : on.has(x)));
              set(k, next.length ? next : undefined);
            }} />
          ))}
          <span className="pe-help muted small">{o.about}</span>
        </fieldset>
      );
    }
    if (o.type === "choice" && !o.many) {
      return <label key={k} title={o.about}>{words}<br /><Select aria-label={label} value={asText(d[k])} onChange={(e) => set(k, e.target.value || undefined)}
        options={[{ value: "", label: "(as the panel chooses)" }, ...(o.words || [])]} /></label>;
    }
    if (k === "query" && d.panel === "diagram") {   // a diagram's model query, as text (its words beside it kept)
      return <DiagramQuery key={k} d={d} words={words} about={o.about} set={set} bind={bind} onCopy={onCopy} />;
    }
    return (
      <label key={k} title={o.about}>{words}<br />
        <input aria-label={label} value={asText(d[k])} type={o.type === "number" ? "number" : "text"}
          placeholder={o.type === "choice" ? (o.words || []).join(", ") : o.type === "list" ? "names, comma-separated"
            : o.type === "duration" ? "like 24h or 7d" : o.type === "name" ? `$${k}: the page's` : ""}
          onChange={(e) => set(k, typed(k, o, e.target.value))} />
        <span className="pe-help muted small">{o.about}</span>
      </label>
    );
  };
  const own = Object.entries(schema.params).filter(([k, o]) => o.type !== "data" || (k === "query" && d.panel === "diagram"));
  return (
    <>
      <div className="pe-fields">{Object.entries(schema.shared).filter(([, o]) => o.type !== "data")   /* (on:, repeat: in its YAML) */
        .map(([k, o]) => field(k, o, SHARED_WORDS[k] || k))}</div>
      {own.length > 0 && <h3 className="pe-sub">Its options</h3>}
      {own.length > 0 && <div className="pe-fields pe-own">{own.map(([k, o]) => field(k, o, k))}</div>}
      {!own.length && <p className="muted small">This kind takes no options of its own: only those above.</p>}
    </>
  );
}

/** Its declaration as YAML, as the model will hold it: the advanced view, edited in place. */
function YamlView({ d, onChange }: { d: PanelDef; onChange: (d: PanelDef) => void }) {
  const plain = Object.fromEntries(Object.entries(d).filter(([k, v]) => k !== "id" && v !== undefined));
  const [text, setText] = useState(() => stringify(plain));
  const [bad, setBad] = useState<string | null>(null);
  return (
    <details className="pe-yaml">
      <summary>As YAML (advanced)</summary>
      <textarea aria-label="The panel as YAML" rows={Math.min(16, text.split("\n").length + 1)} value={text} spellCheck={false}
        onChange={(e) => {
          setText(e.target.value);
          try {
            const x = parse(e.target.value);
            if (!x || typeof x !== "object" || typeof x.panel !== "string") throw new Error("a map, with panel: KIND");
            setBad(null);
            onChange({ ...x, id: d.id });
          } catch (err) { setBad(String((err as Error).message || err)); }
        }} />
      {bad && <p className="note lvl-error small">{bad}</p>}
    </details>
  );
}

export function PanelEditor({ def, adding, bind, onSave, onCancel, onCopy }: {
  def: PanelDef; adding?: boolean; bind?: Record<string, string>; onSave: (d: PanelDef) => void; onCancel: () => void;
  /** a model query's compiled query started as a panel of its own on the dashboard ("Copy as a custom panel") */
  onCopy?: (d: PanelDef) => void;
}) {
  const kinds = useApi<Kinds>("panel-kinds", {}, { window: false });
  const [d, setD] = useState<PanelDef>(() => ({ ...def }));
  const [yamlKey, setYamlKey] = useState(0);
  const schema = kinds.data?.[d.panel];
  const onKind = (k: string) => {
    // a new kind keeps the panel's words and place, and its system when that kind takes one
    const keep = ["id", "title", "note", "size", "tall", "fit", "quiet", ...(kinds.data?.[k]?.params.system ? ["system"] : [])];
    setD({ ...STARTS[k], ...Object.fromEntries([["panel", k], ...keep.filter((x) => d[x] !== undefined).map((x) => [x, d[x]])]) } as PanelDef);
    setYamlKey((n) => n + 1);
  };
  const head = <KindHead kind={d.panel} schema={schema} onKind={onKind} />;
  if (d.panel === "query") {
    return <Editor key={`query-${yamlKey}`} panel={asQueryPanel(d)} adding={adding} kindPicker={head} onCancel={onCancel} onCopy={onCopy}
      onSave={(x) => onSave({ ...normalizePanel(x), id: def.id, fit: d.fit, quiet: d.quiet })} />;
  }
  const set = (k: string, v: unknown) => {
    setD((x) => {
      const n = { ...x, [k]: v };
      if (v === undefined || v === "") delete n[k];
      return n;
    });
    setYamlKey((n) => n + 1);
  };
  const needs = schema?.needs;
  const empty = (k?: string | null) => !k || d[k] == null || d[k] === "";
  const missing = !!needs && empty(needs) && empty(schema?.instead);
  return (
    <EditorFrame heading={adding ? "Add panel" : "Edit panel"} onCancel={onCancel}>
      {head}
      <ErrorNote error={kinds.error} />
      {schema ? <KindForm d={d} schema={schema} set={set} bind={bind} onCopy={onCopy} /> : !kinds.error && <p className="muted">Reading the kinds of panel…</p>}
      <YamlView key={yamlKey} d={d} onChange={setD} />
      <section className="qe-preview pe-kind-preview" aria-label="The panel as it will draw">
        <PanelBox def={{ ...filled(d, bind), id: `${d.id || "panel"}-preview` }} />
      </section>
      <div style={{ display: "flex", gap: "var(--sp-2)", justifyContent: "flex-end" }}>
        <Button onClick={onCancel}>Cancel</Button>
        <Button className="primary" disabled={missing} title={missing ? `A ${d.panel} panel needs ${needs}${schema?.instead ? ` or ${schema.instead}` : ""}` : undefined}
          onClick={() => onSave(d)}>Save panel</Button>
      </div>
    </EditorFrame>
  );
}
