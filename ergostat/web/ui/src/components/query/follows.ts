/* What may follow a model query's text so far (GET /api/query/follows: modelquery/complete.py ``follows``), apart from
   the editor (modelQuery.ts) so the page asks it without loading CodeMirror. */

/** The kind of rows the text gives (null: the model's parts), the steps that take them, the shapes `as` may name for
    them (`ok` false: not drawable, its hint the fix; null: only the answer can say), how many rows there are when that
    is known, and the step that narrows them to one. */
export interface Follows {
  rows: string | null;
  steps: string[];
  /** (`panel`: a kind of panel's name, as stat, that means its shape) */
  shapes: { name: string; ok: boolean | null; hint?: string; panel?: boolean }[];
  count: number | null;
  narrow: string;
}

/** What the page already answered: its text and how many rows (or parts) it gave, reused for the same prefix. */
export interface Answered { text: string; count: number | null }

/** What the page answered for ``text``: how many rows it gave (none for a drawing or an error), for the editor to
    reuse when what follows the same text depends on it (`as document`: one row). */
export function answeredOf(text: string, result: { rows?: unknown; total?: unknown; error?: unknown } | undefined): Answered | null {
  if (!text.trim() || !result || result.error || !Array.isArray(result.rows)) return null;
  return { text, count: typeof result.total === "number" ? result.total : result.rows.length };
}

const same =(a: string, b: string) => a.replace(/\s+/g, " ").trim() === b.replace(/\s+/g, " ").trim();

/** ``f`` with the page's own answer to the same prefix where the model alone could not count: `as document` decided. */
export function withAnswered(f: Follows, prefix: string, answered: Answered | null): Follows {
  if (f.count != null || !answered || answered.count == null) return f;
  const text = answered.text.replace(/\|\s*as\s+[a-z-]+\s*$/, "");        // (its `as` is how it was drawn, not its rows)
  if (!same(text, prefix)) return f;
  const n = answered.count;
  return { ...f, count: n, shapes: f.shapes.map((s) => s.name !== "document" || s.ok !== null ? s
    : n > 1 ? { ...s, ok: false, hint: `one row; these are ${n}: narrow them first (${f.narrow})` } : { name: s.name, ok: true }) };
}
