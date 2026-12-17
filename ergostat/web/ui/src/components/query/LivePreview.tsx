import { useState } from "react";
import type { PanelDef } from "../panels/types";
import { PARAMS } from "../../lib/presets";
import type { Result } from "../../lib/query";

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
  // a component of its query (D9): SQL a table, PromQL a time chart; a SQL query's :WORDs read the page's words
  // themselves (never written beside it), PromQL's each given as $WORD
  const used = c.source === "sql" ? [] : pageWords(c.source, text);
  return { panel: c.source === "sql" ? "table" : "time-chart", title, size: "m",
    query: { [c.source === "sql" ? "sql" : "promql"]: text, ...(used.length ? { params: Object.fromEntries(used.map((w) => [w, `$${w}`])) } : {}) } };
}

/** The page's words a text uses (SQL's `:NAME`, PromQL's `$NAME` and those worked out from them), each given the
 *  panel as `$NAME`, filled from the page's address where it is drawn (normalize.ts filled). */
function pageWords(source: string, text: string): string[] {
  const named = [...text.matchAll(source === "sql" ? /(?<!:):([A-Za-z_]\w*)/g : /\$([A-Za-z_]\w*)/g)].map((m) => m[1])
    .map((w) => (w.startsWith("system_") ? "system" : w === "materialization_metric" ? "materialization" : w));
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
  const size = shape === "slice" ? `${Number(result.total ?? 0).toLocaleString("en-US")} held`
    : DRAWN.has(shape) || shape === "series" ? null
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
        {/* (answered by the new engine, slicequery: the text decided; said, with how long it took) */}
        {result.engine === "slice" && <span className="muted">{" "}· the new engine{result.timing
          ? `, ${(Number(result.timing.graph || 0) + Number(result.timing.slice || 0) + Number(result.timing.draw || 0)).toFixed(2)} s` : ""}</span>}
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
