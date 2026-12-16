/* C8 `format: fields` with `arrange: shape`: an item's fields placed by the shape of each one's value, from facts its
   answer gives (each column's typical text length and words across the materialization, whether it is the key, the
   loop's bookkeeping, its section), never by a field's name. The page draws it (components/general.tsx FieldShape) and
   the solver sizes it (lib/layout/facts.ts documentStats) from the same arrangement.

   - the item's own words (a text whose typical value is long or many words, or this value long): full width, as prose;
     the first of them is the lede, drawn first and larger;
   - maps of plain values that share their keys: one table, a row a key and a column a map; a short field whose value
     is one of the keys (or ends in /KEY: an id naming it) marks that key's row with its name, in words;
   - short values (numbers, ids, short words, short lists): a grid of label and value pairs, in the answer's order;
   - a list of names or links typically many items long: a line of its own, its items flowing, the first LIST_FIRST
     drawn and "and N more";
   - the key, ergostat's and the loop's bookkeeping, a field with no value, and (with sections) one in no section:
     folded at the end, "N more fields";
   - with sections (the materialization's `sections:`), each a labelled part of its own, the rules inside each. */
import { linkPair, textOf } from "./format";

/** A column of a fields answer as the arrangement reads it (modelquery/rows.py own_fields). */
export interface ShapeMeta { name: string; apart?: string; about?: string; key?: boolean; section?: string;
  /** where its section is among the materialization's, and where it is in its section */
  section_at?: [number, number];
  /** its text's typical length (characters) and words, across the materialization's objects */
  length?: number; words?: number;
  /** a list's typical number of items, across the materialization's objects */
  items?: number;
  /** the thing's own words (its description): the lede, whatever its length */
  own?: boolean }

export const PROSE_LENGTH = 60;    // a field whose typical text is this many characters or more reads as prose
export const PROSE_WORDS = 6;      // ... or this many words
export const LONG_VALUE = 90;      // a value this long is drawn full width, whatever its field's typical length
export const WORDY_CELL = 40;      // a table with a cell this long is the item's words (drawn before the grid)
export const LIST_MANY = 6;        // a list of plain values typically this many items (or this long) is a line of its own
export const LIST_FIRST = 16;      // a long list's items drawn at first, the rest behind "and N more"

export interface MapTable { maps: string[]; keys: string[]; keyTitle: string; marks: Record<string, string[]>; words: boolean }
export type Block = { kind: "prose"; field: string } | { kind: "grid"; fields: string[] } | { kind: "table"; table: MapTable }
  | { kind: "whole"; field: string } | { kind: "list"; field: string };
export interface ShapeSection { label: string | null; blocks: Block[] }
export interface Arrangement { lede: string | null; sections: ShapeSection[]; folded: string[] }

const blank = (v: unknown) => v == null || v === "" || (Array.isArray(v) && !v.length)
  || (!!v && typeof v === "object" && !Array.isArray(v) && !linkPair(v) && !Object.keys(v as object).length);
const plain = (v: unknown) => v == null || typeof v !== "object" || !!linkPair(v);
const said = (v: unknown): string => { const l = linkPair(v); return l ? l.text : textOf(v); };
/** a field's name as a label: its words */
export const fieldWords = (n: string) => n.replace(/_/g, " ");

type Shape = "prose" | "short" | "list" | "map" | "whole";
function shapeOf(v: unknown, m: ShapeMeta | undefined): Shape {
  if (typeof v === "string") {
    const prose = (m?.length ?? 0) >= PROSE_LENGTH || (m?.words ?? 0) >= PROSE_WORDS;
    return prose || v.length >= LONG_VALUE || v.includes("\n") ? "prose" : "short";
  }
  if (plain(v)) return "short";
  if (Array.isArray(v)) {
    if (!v.every(plain)) return "whole";
    // (a list of names or links: short, in the grid, unless it is typically many items or this one is long: then a
    //  line of its own, its items flowing, the first LIST_FIRST drawn)
    return (m?.items ?? 0) >= LIST_MANY || v.length >= LIST_MANY || v.map(said).join(", ").length >= LONG_VALUE ? "list" : "short";
  }
  const vs = Object.values(v as Record<string, unknown>);
  return vs.every((x) => plain(x) || (Array.isArray(x) && x.every(plain))) ? "map" : "whole";
}

/** The fields `names` of `row` arranged by their values' shapes, `meta` the answer's columns. */
export function arrange(row: Record<string, unknown>, names: string[], meta: ShapeMeta[]): Arrangement {
  const of = new Map(meta.map((m) => [m.name, m]));
  // (a section "" is the thing's own head part, unlabelled, before the labelled ones: a datasheet's readings)
  const inSection = (n: string) => typeof of.get(n)?.section === "string";
  const sectioned = names.some((n) => !!of.get(n)?.section);
  const own = (n: string) => { const m = of.get(n); return !m?.apart && m?.about !== "process" && !m?.key && !blank(row[n]); };
  const shape = new Map(names.map((n) => [n, shapeOf(row[n], of.get(n))]));
  const lede = names.find((n) => own(n) && of.get(n)?.own && typeof row[n] === "string")
    ?? names.find((n) => own(n) && shape.get(n) === "prose" && typeof row[n] === "string" && !String(row[n]).includes("\n")) ?? null;
  // (with sections: in the model's order of them, each one's fields in its order; a query that showed them in another
  //  order is read as the model writes them)
  const at = (n: string) => of.get(n)?.section_at;
  const shown = names.filter((n) => n !== lede && own(n) && (!sectioned || inSection(n)))
    .map((n, i) => [n, i] as const).sort(([a, i], [b, j]) => (sectioned && at(a) && at(b)
      ? at(a)![0] - at(b)![0] || at(a)![1] - at(b)![1] : i - j)).map(([n]) => n);
  const folded = names.filter((n) => n !== lede && !shown.includes(n));
  const labels: (string | null)[] = sectioned ? [...new Set(shown.map((n) => of.get(n)!.section!))] : [null];
  const marking = shown.filter((n) => shape.get(n) === "short" && !Array.isArray(row[n]));
  const sections = labels.map((label) => {
    const fs = shown.filter((n) => !sectioned || of.get(n)?.section === label);
    label = label || null;
    // (maps of the same keys: one table)
    const tables: MapTable[] = [];
    const byKeys = new Map<string, MapTable>();
    for (const n of fs.filter((x) => shape.get(x) === "map")) {
      const keys = Object.keys(row[n] as object);
      const id = [...keys].sort().join("\u0000");
      const t = byKeys.get(id);
      if (t) { t.maps.push(n); continue; }
      const nt: MapTable = { maps: [n], keys, keyTitle: "", marks: {}, words: false };
      byKeys.set(id, nt); tables.push(nt);
    }
    for (const t of tables) {
      const ks = new Set(t.keys);
      // (its keys' column named by a list field holding exactly its keys: `rules: [prefix, mincut, none]`)
      const lister = names.find((n) => Array.isArray(row[n]) && (row[n] as unknown[]).length === ks.size
        && (row[n] as unknown[]).every((x) => ks.has(said(x))));
      t.keyTitle = lister ? fieldWords(lister) : "";
      t.words = t.maps.some((n) => Object.values(row[n] as object).some((x) => said(x).length >= WORDY_CELL));
      for (const n of marking) {
        const v = said(row[n]);
        const k = t.keys.find((x) => v === x || v.endsWith(`/${x}`));
        if (k) (t.marks[k] ||= []).push(fieldWords(n));
      }
    }
    const place = (b: Block) => fs.indexOf(b.kind === "grid" ? b.fields[0] : b.kind === "table" ? b.table.maps[0] : b.field);
    const grid = fs.filter((n) => shape.get(n) === "short");
    const blocks: Block[] = [
      ...fs.filter((n) => shape.get(n) === "prose").map((n): Block => ({ kind: "prose", field: n })),
      ...tables.map((t): Block => ({ kind: "table", table: t })),
      ...(grid.length ? [{ kind: "grid", fields: grid } as Block] : []),
      ...fs.filter((n) => shape.get(n) === "list" || shape.get(n) === "whole").map((n): Block => ({ kind: shape.get(n) === "list" ? "list" : "whole", field: n })),
    ];
    // (a section's parts in the order its fields are declared in it; without sections, the item's words first (its
    //  prose and the tables of words), then its short values, then the tables of numbers and the rest)
    const rank = (b: Block) => (b.kind === "prose" || (b.kind === "table" && b.table.words) ? 0 : b.kind === "grid" ? 1 : 2);
    blocks.sort((a, b) => (sectioned ? place(a) - place(b) : rank(a) - rank(b) || place(a) - place(b)));
    return { label, blocks };
  }).filter((s) => s.blocks.length);
  return { lede, sections, folded };
}

/** The arrangement's size, for the solver's document facts: its lede's and prose's characters, its tables' rows (with
 *  their heads), its grid's pairs, and its lines of their own (a section's label, the folded fields' line). */
export function arrangedStats(a: Arrangement, row: Record<string, unknown>): { chars: number; lede: number; rows: number; pairs: number; heads: number } {
  const blocks = a.sections.flatMap((s) => s.blocks);
  const chars = blocks.reduce((x, b) => x + (b.kind === "prose" || b.kind === "whole" ? said(row[b.field]).length
    : b.kind === "list" ? (row[b.field] as unknown[]).slice(0, LIST_FIRST).map(said).join(", ").length + 12 : 0), 0);
  const rows = blocks.reduce((x, b) => x + (b.kind === "table" ? 1 + b.table.keys.length : 0), 0);
  // (a grid's rows: four pairs across at most, the solver dividing them by its width; a section's grid starts a row)
  const pairs = blocks.reduce((x, b) => x + (b.kind === "grid" ? b.fields.length : 0), 0);
  const heads = a.sections.filter((s) => s.label).length + (a.folded.length ? 1 : 0);
  return { chars, lede: a.lede ? String(row[a.lede]).length : 0, rows, pairs, heads };
}
