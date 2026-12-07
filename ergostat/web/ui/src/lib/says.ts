import { ago, clock, dur, fmt, shareText, stamp, usd, wordsOf } from "./format";

/* Words filled from a query's answer (the Design Bible 4.3: a panel's `says:`, a stat's `of`, a table column's `text`):
   a template, never code. `{column}` is the row's value as the page says it; `{column|FORMAT}` in one of the page's
   formats (number, duration, ago, time, clock, share, text); `{#rows}` the number of rows; `{sum(column)}` (or `min`,
   `max`, `mean`) over the rows, in a format too (`{sum(cost)|number}`). A template whose every
   `{...}` the row holds (none of them empty) is said; one that names a column the row lacks, or holds no value for, is
   not, so a list of templates is tried in order and the first that can be said is ("Not stuck: moving at {step}",
   then "Stuck at {stuck}"). A template with no `{...}` is always said: the last of a list is the words when nothing
   else can be. */

export type Row = Record<string, any>;
export const SAY_FORMATS = ["number", "duration", "ago", "time", "clock", "share", "text", "usd"] as const;

/** How a panel declares its words (`says:`): a template, a list of them, or the map with its own query and row. */
export interface SaysDef {
  text: string[];
  /** its own query (a model, SQL or PromQL query, or a preset), else the panel's answer */
  query?: unknown;
  /** which of the panel's queries' answers it reads (an id), when it has several */
  from?: string;
  /** which row: first (none) or last */
  row?: "first" | "last";
}

const FIELD = /\{(#rows|(?:sum|min|max|mean)\([A-Za-z_][A-Za-z0-9_ ]*\)|[A-Za-z_][A-Za-z0-9_ ]*?)(?:\|([a-z]+))?\}/g;
const AGG = /^(sum|min|max|mean)\((.+)\)$/;

/** A column summed (or its least, most, mean) over the rows: null when no row holds a number there. */
function aggregate(fn: string, col: string, rows: Row[]): number | null {
  const xs = rows.map((r) => r[col]).filter((v) => v != null && v !== "" && Number.isFinite(Number(v))).map(Number);
  if (!xs.length) return null;
  return fn === "sum" ? xs.reduce((a, b) => a + b, 0) : fn === "min" ? Math.min(...xs) : fn === "max" ? Math.max(...xs)
    : xs.reduce((a, b) => a + b, 0) / xs.length;
}

/** A number in a sentence: grouped by thousands from 1,000 (a whole one, or one rounded past 100), else as the page
 *  writes it. */
const numberSaid = (n: number): string =>
  Math.abs(n) >= 1000 ? Math.round(n).toLocaleString("en-US").replace(/^-/, "−") : fmt(n);

/** One value in a format, as the page says it (null: nothing to say). */
export function sayValue(v: unknown, format?: string): string | null {
  if (v == null || v === "" || (typeof v === "number" && !Number.isFinite(v))) return null;
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : null;
  switch (format) {
    case "duration": return n == null ? String(v) : dur(n);
    case "ago": return n == null ? String(v) : ago(n);
    case "time": return n == null ? String(v) : stamp(n);
    case "clock": return n == null ? String(v) : clock(n);
    case "share": return n == null ? String(v) : shareText(n);
    case "number": return n == null ? String(v) : numberSaid(n);
    case "usd": return n == null ? String(v) : usd(n);
    case "text": return typeof v === "string" ? v : JSON.stringify(v);
    default:
      if (typeof v === "number") return numberSaid(v);
      if (typeof v === "boolean") return v ? "yes" : "no";
      return typeof v === "string" ? v : Array.isArray(v) ? v.map((x) => wordsOf(x, 1)).join(", ") : wordsOf(v);
  }
}

/** Words filled from an answer, and how many of their characters the answer filled (the rest the template's own: the
 *  data-ink, lib/layout/elements). */
export interface Said { text: string; data: number }

/** A template filled from one row, with the characters its values fill; null when a value it names is not there. */
export function fillParts(t: string, row: Row, rows: Row[] = [row]): Said | null {
  let missing = false, data = 0;
  const text = t.replace(FIELD, (_m, k: string, f?: string) => {
    let s: string | null;
    if (k === "#rows") s = fmt(rows.length);
    else {
      const agg = AGG.exec(k);
      s = agg ? sayValue(aggregate(agg[1], agg[2], rows), f) : k in row ? sayValue(row[k], f) : null;
    }
    if (s == null) missing = true;
    data += (s ?? "").length;
    return s ?? "";
  });
  return missing ? null : { text, data };
}

/** A template filled from one row (and its answer's rows for `{#rows}`); null when a value it names is not there. */
export const fill = (t: string, row: Row, rows: Row[] = [row]): string | null => fillParts(t, row, rows)?.text ?? null;

/** The first of the templates that can be said of the row, with the characters its values fill; null when none can. */
export function sayFirstParts(templates: string[], row: Row, rows: Row[] = [row]): Said | null {
  for (const t of templates) {
    const s = fillParts(t, row, rows);
    if (s != null) return s;
  }
  return null;
}
/** The first of the templates that can be said of the row; null when none can. */
export const sayFirst = (templates: string[], row: Row, rows: Row[] = [row]): string | null => sayFirstParts(templates, row, rows)?.text ?? null;

/** A panel's `says:` as written, read: a template, a list, or {text, query, from, row}. */
export function saysOf(v: unknown): SaysDef | null {
  if (typeof v === "string") return v.trim() ? { text: [v] } : null;
  if (Array.isArray(v)) { const t = v.filter((x) => typeof x === "string"); return t.length ? { text: t } : null; }
  if (v && typeof v === "object") {
    const o = v as Record<string, any>;
    const text = typeof o.text === "string" ? [o.text] : Array.isArray(o.text) ? o.text.filter((x: unknown) => typeof x === "string") : [];
    return text.length ? { text, query: o.query, from: o.from != null ? String(o.from) : undefined, row: o.row === "last" ? "last" : "first" } : null;
  }
  return null;
}

/** What a panel says of its answer's rows: the row its `says:` reads, filled into the first template that can be said
 *  (no rows: only a template with no values is said). */
export function said(s: SaysDef, rows: Row[]): string | null { return saidParts(s, rows)?.text ?? null; }
/** As `said`, with the characters the answer filled. */
export function saidParts(s: SaysDef, rows: Row[]): Said | null {
  const row = rows.length ? (s.row === "last" ? rows[rows.length - 1] : rows[0]) : {};
  return sayFirstParts(s.text, row, rows);
}

/** A template's own characters (what it says whatever the answer) and the fields it fills from the answer: the
 *  data-ink's estimate of words before they are filled (lib/layout/elements). */
export function templateChars(t: string): { fixed: number; fields: number } {
  let fields = 0;
  const fixed = t.replace(FIELD, () => { fields++; return ""; }).length;
  return { fixed, fields };
}
