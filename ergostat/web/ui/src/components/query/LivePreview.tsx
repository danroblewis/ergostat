import { useEffect, useState } from "react";
import { PanelView } from "../charts";
import type { PanelDef } from "../panels/types";
import { modelWords } from "../panels/normalize";
import { PARAMS } from "../../lib/presets";
import { useApi } from "../../hooks/useApi";
import { useTime } from "../../state/time";
import { FAMILY } from "../../lib/forms";
import { encodeQuery, normalizeForm, type Answer, type Panel, type Query, type Result } from "../../lib/query";

/* A panel as it would draw, always: asked again on its own a moment (WAIT) after the last change, so typing asks
   nothing until it pauses; the answer asked before is dropped, and its request cancelled, when a newer one is asked
   (lib/api.ts). A query whose text is still empty is not asked. What a shortcut asked (its ``compiled`` SQL or PromQL)
   is shown under the panel, so it is plainly just SQL or PromQL. */
export const WAIT = 400;   // ms after the last change

function useSettled<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  const key = JSON.stringify(value);
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ms]);
  return settled;
}

/** A query written as text in a source's own language (an empty one is not asked). */
export const written = (q: Query) => ["sql", "promql", "ergostat", "model"].includes(q.source)
  || (q.source === "events" && typeof q.text === "string");
// a model query's answer says what it compiled beneath its own box (ModelNotes), not here
const shortcutOf = (q: Query | undefined) => !q || (q.source !== "model" && !(q.source === "events" && typeof q.text === "string"));

/** `onResults`: told each answer, so the editor offers the renderings its shapes allow (lib/forms.ts). */
export function LivePreview({ panel, onResults, bind }: { panel: Panel; onResults?: (r: Result[] | undefined) => void;
  /** the page's words: each query sent with those it reads (":projection" on a projection's page), as the page sends them */
  bind?: Record<string, string> }) {
  const settled = useSettled(panel, WAIT);
  const shown: Panel = { ...settled, id: `${settled.id}-preview`, size: "full" };
  return (
    <section className="qe-preview" aria-label="The panel as it will draw">
      <QueryPreview panel={shown} pending={JSON.stringify(panel) !== JSON.stringify(settled)} onResults={onResults} bind={bind} />
    </section>
  );
}

function QueryPreview({ panel, pending, onResults, bind = {} }: { panel: Panel; pending: boolean; onResults?: (r: Result[] | undefined) => void;
  bind?: Record<string, string> }) {
  const { seconds, at } = useTime();
  const { form, options } = normalizeForm(panel);
  const ask = FAMILY[form]?.ask;
  const asked = panel.queries.filter((q) => !written(q) || (q.text || "").trim());
  const q = asked.length ? encodeQuery({ since: seconds, until: at, points: 120,
    queries: asked.map((x, n) => { const one = { ...x, label: undefined, hidden: undefined, id: x.id ?? String(n) };
      const w = modelWords(one as Record<string, unknown>, bind);     // (the words its text reads, beside it: as params)
      const more = Object.fromEntries(Object.entries(w).filter(([k]) => !(k in one)));
      const worded = Object.keys(more).length && written(one) && one.source !== "model"
        ? { ...one, params: { ...more, ...((one as { params?: Record<string, unknown> }).params || {}) } } : one;
      return ask ? ask(worded, options) : worded; }) }) : null;
  const got = useApi<Answer>(q ? "query" : null, { q }, { window: false });
  useEffect(() => { onResults?.(got.data?.results); }, [got.data]); // eslint-disable-line react-hooks/exhaustive-deps
  const compiled = (got.data?.results || []).filter((r) => shortcutOf(asked.find((x, n) => (x.id ?? String(n)) === r.id)))
    .flatMap((r) => (r.compiled || []).map((c: { source: string; text: string }) => ({ id: r.id, ...c })));
  if (!q) return <p className="muted qe-preview-empty">{panel.queries.length ? "Write a query to see it drawn here." : "Add a query to see it drawn here."}</p>;
  const busy = pending || got.loading;
  return (
    <>
      <p className="qe-preview-state muted small" role="status" aria-live="polite">{busy ? "Updating…" : "Up to date"}</p>
      <div className="panel-grid"><PanelView panel={panel} results={got.data?.results} loading={got.loading} error={got.error} /></div>
      {compiled.length > 0 && (
        <div className="pe-compiled">
          <p className="muted small qe-flush">What the shortcuts asked (the same text can be asked of the source itself):</p>
          {compiled.map((c, i) => (
            <p key={i} className="qe-flush"><span className="muted small">{c.id} · {c.source}</span><br />
              <code className="qe-compiled-text">{c.text}</code></p>
          ))}
        </div>
      )}
    </>
  );
}

// ---- a model query's answer, beneath its box (docs/bible/proposals/model-query.md 5.8)

interface Compiled { source: string; text: string; params?: Record<string, unknown>; part?: string; reading?: string;
  /** the text a custom panel asks: the window and the page's words still parameters (modelquery/ask.py custom) */
  copy?: string;
  /** the values written in, no page word holding them */
  written_in?: string[] }
const DRAWN = new Set(["dynamics", "control", "process", "graph"]);
const SOURCES: [string, string][] = [["promql", "PromQL"], ["sql", "SQL"], ["events", "Events"]];
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** The panel a compiled query starts: in that source, with the text the server wrote for it (``copy``: the window and
 *  the page's words still parameters, so it follows the page), not linked to the model query it came from. A value
 *  no page word holds was written in, and its title says which. */
export function customPanel(c: Compiled): PanelDef {
  const base = c.part ? `${c.part} · ${c.reading}` : `A ${c.source} query`;
  const title = c.written_in?.length ? `${base} (written in: ${c.written_in.join(", ")})` : base;
  const text = c.copy ?? c.text;
  if (c.source === "events") return { panel: "events", title, size: "m", query: text, window: true };
  const used = pageWords(c.source, text);
  return { panel: "query", title, size: "m", form: c.source === "sql" ? "table" : "line",
    queries: [{ id: "a", source: c.source, text, ...(used.length ? { params: Object.fromEntries(used.map((w) => [w, `$${w}`])) } : {}) }] };
}

/** The page's words a text uses (SQL's `:NAME`, PromQL's `$NAME` and those worked out from them), each given the
 *  panel as `$NAME`, filled from the page's address where it is drawn (normalize.ts filled). */
function pageWords(source: string, text: string): string[] {
  const named = [...text.matchAll(source === "sql" ? /(?<!:):([A-Za-z_]\w*)/g : /\$([A-Za-z_]\w*)/g)].map((m) => m[1])
    .map((w) => (w.startsWith("system_") ? "system" : w === "projection_metric" ? "projection" : w));
  return [...new Set(named.filter((w) => (PARAMS as readonly string[]).includes(w)))];
}

/** The answer's shape and size ("dynamics · 6 of 23 parts · 9 readings (6 compiled, 3 computed)"), then what it
 *  compiled, folded, read-only, by source, the computed readings said as ergostat's own; each compiled query can start
 *  a custom panel (``onCopy``) in its source with its text. */
export function ModelNotes({ result, onCopy }: { result?: Result; onCopy?: (d: PanelDef) => void }) {
  const [copied, setCopied] = useState<string | null>(null);
  if (!result || result.error) return null;
  const shape = String(result.shape || "");
  const compiled: Compiled[] = result.compiled || [];
  const computed: { part: string; reading: string }[] = result.computed || [];
  const ofParts = compiled.filter((c) => c.part).length;
  const size = DRAWN.has(shape) || shape === "series" ? null
    : shape === "log" ? plural((result.events || []).length, "event")
    : Array.isArray(result.rows) ? plural(Number(result.total ?? result.rows.length), "row") : null;
  const parts = typeof result.parts === "number" ? `${result.parts}${typeof result.of_parts === "number" ? ` of ${result.of_parts}` : ""} parts` : null;
  const readings = ofParts + computed.length;
  const by = SOURCES.map(([k, words]) => [k, words, compiled.filter((c) => c.source === k)] as const);
  const said = [by.filter(([, , cs]) => cs.length).map(([, w, cs]) => `${cs.length} ${w}`).join(", "),
    computed.length ? `${computed.length} computed` : ""].filter(Boolean).join("; ");
  return (
    <div className="mq-notes">
      <p className="mq-meta small" data-testid="mq-meta">
        <strong>{[shape, size, parts, readings ? plural(readings, "reading") : null].filter(Boolean).join(" · ")}</strong>
        {readings ? ` (${ofParts} compiled, ${computed.length} computed)` : ""}
      </p>
      {(compiled.length > 0 || computed.length > 0) && (
        <details className="mq-compiled">
          <summary>Compiled · {said} (read-only)</summary>
          <div className="mq-cmp">
            {by.filter(([, , cs]) => cs.length).map(([k, words, cs]) => (
              <section key={k} aria-label={`Compiled ${words}`}>
                <div className="mq-src">{words}</div>
                {cs.map((c, i) => (
                  <div key={i} className="mq-row">
                    <span className="mq-who">{c.part ? `${c.part} · ${c.reading}` : "the query"}</span>
                    <code>{c.text}</code>
                    {onCopy ? <button type="button" className="mq-copy" onClick={() => { const d = customPanel(c); onCopy(d); setCopied(d.title || ""); }}>
                      Copy as a custom panel</button> : <span />}
                  </div>
                ))}
              </section>
            ))}
            {computed.length > 0 && (
              <section aria-label="Computed by ergostat">
                <div className="mq-src">Computed by ergostat</div>
                {computed.map((c, i) => (
                  <div key={i} className="mq-row">
                    <span className="mq-who">{c.part} · {c.reading}</span>
                    <span className="mq-who">no text: computed by ergostat</span><span />
                  </div>
                ))}
              </section>
            )}
          </div>
          {copied != null && <p className="muted small qe-flush" role="status">Added to the dashboard as a new panel, not linked: {copied}</p>}
        </details>
      )}
    </div>
  );
}
