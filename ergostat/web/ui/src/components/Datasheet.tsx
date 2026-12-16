import type { ReactNode } from "react";
import { goalHref, materializationHref } from "../lib/hrefs";
import { fieldWords } from "../lib/fieldShape";
import { AppLink } from "./ui";
import { FieldLines, type FieldMeta, type ColumnDef, type Head, PageHeadView, type Pick, type Row } from "./general";

/* C19, the Datasheet (docs/DESIGN-BIBLE.md; docs/bible/proposals/record-shape.md, decided 2026-12-16): one thing drawn
   by its attributes, each laid out by its type and size, from an answer of the table shape whose columns carry their
   facts (S2's datasheet profile: type, unit, description, typical size, section, declared or inferred). In order: a
   head (its kind word, its name, its facts); its own words, the lede; a red "off" line only when it is off; a grid of
   short values; maps with the same keys one aligned table; long lists inline with "and N more"; its sections; its
   bookkeeping folded (lib/fieldShape.ts arranges them, components/general.tsx FieldLines draws them). Also: a page's
   head (crumbs or heading), one row of facts (layout: row), a materialization's schema (each field a few words), and
   several things one under another (per item). It fetches nothing: its panel asks (panels/kinds/general.tsx). */

/** What an answer says of the thing a datasheet draws (modelquery/datasheet.py): its kind word, name, a link to its
 *  page, its facts; `off` only when it is off (a goal stuck: where). */
export interface SheetHead { kind?: string; name?: string; link?: string | null; facts?: string[]; off?: string; state?: string }

/** A column of a datasheet's answer: a field's facts, and a reading's (`field`, `stat`: a statistic of one field; `by`:
 *  grouped, its value a map). */
export interface SheetColumn extends FieldMeta { type?: string; unit?: string; description?: string; field?: string; stat?: string;
  by?: string; class?: string }

/** A row of a schema (`as schema`, `of fields`): one field of a materialization, in words. */
type SchemaRow = Record<string, unknown> & { field?: string; type?: string; "type word"?: string; held?: string | null;
  fill?: string | null; inferred?: boolean; description?: string | null };

export interface DatasheetProps {
  columns: SheetColumn[];
  rows: Row[];
  /** the thing each row is, as its answer heads it (none: a head is not drawn) */
  heads?: SheetHead[];
  /** what the rows are: `fields` (a schema: a row a field), `readings`, a goal, an item's kind */
  of?: string;
  /** every row there is (per item: the rest said under the last) */
  total?: number;
  /** its options (spec/dashboards.py DRAW["datasheet"]) */
  draw?: Record<string, any>;
  /** the page's head (crumbs: address, or heading: N), the head's crumbs worked out by its panel */
  head?: Head;
  /** a field's click (a schema's: set a variable from its name) */
  pick?: Pick;
}

export function Datasheet({ columns, rows, heads = [], of, total, draw = {}, head, pick }: DatasheetProps) {
  const types = Object.fromEntries(columns.map((c) => [c.name, c.type]));
  const units = Object.fromEntries(columns.map((c) => [c.name, c.unit]));
  const fieldCols = Array.isArray(draw.columns)
    ? (draw.columns as unknown[]).map((x) => (typeof x === "string" ? { name: x } : x)) as ColumnDef[] : undefined;
  if (!rows.length) return <p className="muted">{draw.empty || "Nothing to show."}</p>;
  if (head) return <PageHeadView row={rows[0]} head={head} types={types} units={units} />;
  // (as C8 drew a row of fields, measured as a document by the page's solver: lib/layout/elements/measure.ts)
  if (draw.layout === "row") return <div className="general-doc"><FieldLines row={rows[0]} columns={fieldCols} meta={columns} types={types} units={units} layout="row" /></div>;
  if (of === "fields") return <SchemaSheet rows={rows as SchemaRow[]} head={draw.head === false ? undefined : heads[0]} pick={pick} />;
  const arrange = draw.arrange === "list" ? undefined : "shape";
  const one = (row: Row, h: SheetHead | undefined, i: number) => {
    const [r, meta] = of === "readings" ? readingsOf(row, columns) : [row, columns];
    const t = Object.fromEntries(meta.map((c) => [c.name, (c as SheetColumn).type]));
    return (
      <article key={i} className="datasheet general-doc" data-datasheet={of || ""}>
        {h && draw.head !== false && <SheetHeadLine h={h} />}
        {h?.off && <p className="datasheet-off" data-off><span className="s-off">off</span>{h.off.replace(/^off\b/, "")}</p>}
        <FieldLines row={r} columns={fieldCols} meta={meta} types={t} units={units} arrange={arrange} />
      </article>
    );
  };
  if (rows.length === 1) return one(rows[0], heads[0], 0);
  const more = (total ?? rows.length) - rows.length;
  return (
    <div className="datasheets" data-sheets={rows.length}>
      {rows.map((r, i) => one(r, heads[i], i))}
      {more > 0 && <p className="muted small" data-more={more}>and {more.toLocaleString()} more</p>}
    </div>
  );
}

/** The thing's link: its answer's, else its page by its kind. */
const hrefOf = (h: SheetHead): string | null =>
  h.link || (h.name && h.kind === "goal" ? goalHref(h.name) : h.name && h.kind === "materialization" ? materializationHref(h.name) : null);

/** A datasheet's head: its kind word small and grey, its name, its facts beside it. */
function SheetHeadLine({ h }: { h: SheetHead }) {
  const to = hrefOf(h);
  return (
    <header className="datasheet-head" data-head>
      <h3 className="datasheet-name">{h.kind && <span className="page-head-kind">{h.kind} </span>}
        {to ? <AppLink to={to}>{h.name}</AppLink> : h.name}</h3>
      {!!h.facts?.length && <span className="datasheet-facts muted">{h.facts.join(" · ")}</span>}
    </header>
  );
}

/** Readings of the same field (`mean uses`, `p90 uses`, `max uses`) as one map of their statistics under that field
 *  (a table: its statistics, aligned with any other field's of the same ones); a lone reading stays as it is. */
function readingsOf(row: Row, columns: SheetColumn[]): [Row, SheetColumn[]] {
  const byField = new Map<string, SheetColumn[]>();
  for (const c of columns) if (c.field && c.stat) byField.set(c.field, [...(byField.get(c.field) || []), c]);
  const grouped = new Set([...byField].filter(([, cs]) => cs.length > 1).flatMap(([, cs]) => cs.map((c) => c.name)));
  if (!grouped.size) return [row, columns];
  const out: Row = {};
  const meta: SheetColumn[] = [];
  const done = new Set<string>();
  for (const c of columns) {
    if (!grouped.has(c.name)) { out[c.name] = row[c.name]; meta.push(c); continue; }
    if (done.has(c.field!)) continue;
    done.add(c.field!);
    const cs = byField.get(c.field!)!;
    const name = c.description ? `${c.field}: ${c.description}` : c.field!;
    out[name] = Object.fromEntries(cs.map((x) => [x.stat!, row[x.name]]));
    meta.push({ name, type: "json" });
  }
  return [out, meta];
}

/** A materialization's schema as a datasheet (`as schema`; the owner: "this is not a table"): its head (its items, its
 *  key), then each field a few lines: its name and type's word ("inferred" after it when the model does not declare
 *  it), its description, what its items hold (a range, the commonest, or "each once"), and its fill when not full. */
function SchemaSheet({ rows, head, pick }: { rows: SchemaRow[]; head?: SheetHead; pick?: Pick }) {
  const said = (r: SchemaRow): ReactNode => {
    const name = String(r.field ?? "");
    return pick ? <button type="button" className="name schema-pick" aria-pressed={pick.picked(r)} title={pick.label}
      onClick={() => pick.pick(r)}>{fieldWords(name)}</button> : fieldWords(name);
  };
  return (
    <article className="datasheet datasheet-schema general-doc" data-datasheet="fields">
      {head && <SheetHeadLine h={head} />}
      <dl className="schema-fields" data-fields={rows.length}>
        {rows.map((r) => (
          <div key={String(r.field)} className="schema-field" data-field={String(r.field)}>
            <dt><span className="schema-name">{said(r)}</span>{" "}
              <span className="muted small schema-type" title={String(r.type ?? "")}>{r["type word"] || r.type}{r.inferred ? ", inferred" : ""}</span></dt>
            {r.description && <dd className="schema-description">{String(r.description)}</dd>}
            {(r.held || r.fill) && <dd className="schema-held">{r.held && <span title={String(r.held)}>{String(r.held)}</span>}
              {r.fill && <span className="muted small"> {r.held ? "· " : ""}{String(r.fill)}</span>}</dd>}
          </div>
        ))}
      </dl>
    </article>
  );
}
