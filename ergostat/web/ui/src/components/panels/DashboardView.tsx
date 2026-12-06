import { useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { sayFirst } from "../../lib/says";
import { RowScope, useScope } from "../../state/variables";
import { isRow } from "./normalize";
import { isRepeat, PanelBox, useCopies } from "./PanelBox";
import type { PanelDef } from "./types";

/* A dashboard's panels on the page's grid, each asking for its own answer: what any page made of panels draws.
   ``tools`` puts a page's own buttons in a panel's head (the editor's).

   Its rows (normalize.ts: a row's mark, then its panels, each `inRow` its id): a row is its title, a heading in the
   textbook look (17/600, a hairline above, a small fold marker: no box, no fill), over its panels on a grid of their
   own. Its title folds and unfolds it, each viewer's fold remembered in their browser (localStorage, in try/catch: a
   convenience, never needed), else its `collapsed:`. A repeated row (`repeat: $VARIABLE` or `{by: QUERY}`) is drawn
   once per copy (PanelBox's `useCopies`, the binding a repeated panel has): each copy's panels in its scope (`$row`, its
   row's columns or the variable's value), its title a template of them (`row: "Goal: {name}"`, lib/says.ts). While
   editing (``row``) a repeated row is drawn once, as its source, and its fold is its `collapsed:`, saved. */

/** What the editor puts in a row's heading while editing: its handle, its title's field, its own buttons. */
export interface RowEditing {
  head: (mark: PanelDef, members: PanelDef[]) => ReactNode;
  /** a fold while editing is its `collapsed:` (saved) */
  fold: (id: string) => void;
}

type Section = { mark: PanelDef | null; panels: PanelDef[] };

/** The list cut where each row begins: the panels before a row, each row with its own, the panels after it. */
export function sections(panels: PanelDef[]): Section[] {
  const out: Section[] = [];
  for (const d of panels) {
    const last = out[out.length - 1];
    if (isRow(d)) out.push({ mark: d, panels: [] });
    else if (d.inRow && last?.mark?.id === d.inRow) last.panels.push(d);
    else if (last && !last.mark) last.panels.push(d);
    else out.push({ mark: null, panels: [d] });
  }
  return out;
}

/** The page's query (panels/kinds/pageQuery.tsx), every default dashboard's first panel. */
const isQuery = (d: PanelDef | undefined): boolean => !!d && (d.panel ?? d.kind) === "page-query";
/** A page's head: a Document drawn with `crumbs:` (its name, its breadcrumbs). */
const isHead = (d: PanelDef | undefined): boolean =>
  !!d && (d.panel ?? d.kind) === "document" && !!(d.draw as Record<string, unknown> | undefined)?.crumbs;

export function DashboardView({ panels, every, refreshKey, tools, row, lead }: {
  panels: PanelDef[]; every?: number | null; refreshKey?: unknown; tools?: (def: PanelDef, i: number) => ReactNode;
  /** editing: what a row's heading holds, and its fold */
  row?: RowEditing;
  /** drawn across the grid under the page's head (its first panel, a Document with `crumbs:`), else above every panel:
   *  the dashboard's variables */
  lead?: ReactNode;
}) {
  const box = (def: PanelDef) => <PanelBox key={def.id || panels.indexOf(def)} def={def} every={every} refreshKey={refreshKey}
    tools={tools?.(def, panels.indexOf(def))} />;
  const leadCell = lead ? <div key="dash-lead" className="dash-lead">{lead}</div> : null;
  // (the variables go under the page's query and its head: the panels the page begins with, before the first row)
  const first = isQuery(panels[0]) ? 1 : 0;
  const before = first + (isHead(panels[first]) ? 1 : 0);
  const top = sections(panels)[0];
  const leadIn = !!leadCell && before > 0 && !!top && !top.mark && before <= top.panels.length;
  const grid = (ps: PanelDef[]) => (
    <div className="panel-grid">
      {leadIn && ps[0] === panels[0] ? [...ps.slice(0, before).map(box), leadCell, ...ps.slice(before).map(box)] : ps.map(box)}
    </div>
  );
  const above = leadCell && !leadIn ? leadCell : null;
  const parts = sections(panels);
  if (parts.length === 1 && !parts[0].mark) return <>{above}{grid(parts[0].panels)}</>;
  return (
    <div className="dash-sections">
      {above}
      {parts.map((s, i) => (s.mark
        ? <RowOf key={s.mark.id || i} mark={s.mark} members={s.panels} grid={grid} row={row} every={every} refreshKey={refreshKey} />
        : <div key={`top-${i}`}>{grid(s.panels)}</div>))}
    </div>
  );
}

/** A row: drawn once, or once per copy of its repeat (never while editing). */
function RowOf({ mark, members, grid, row, every, refreshKey }: {
  mark: PanelDef; members: PanelDef[]; grid: (ps: PanelDef[]) => ReactNode; row?: RowEditing;
  every?: number | null; refreshKey?: unknown;
}) {
  if (!row && isRepeat(mark.repeat)) return <Copies mark={mark} members={members} grid={grid} every={every} refreshKey={refreshKey} />;
  if (row && isRepeat(mark.repeat)) return <Source mark={mark} members={members} grid={grid} row={row} every={every} refreshKey={refreshKey} />;
  return <RowBlock mark={mark} members={members} grid={grid} row={row} title={titled(mark.title, {})} copy="" />;
}

/** A repeated row while editing: drawn once, its panels in its first copy's scope (so they answer as they will). */
function Source({ mark, members, grid, row, every, refreshKey }: {
  mark: PanelDef; members: PanelDef[]; grid: (ps: PanelDef[]) => ReactNode; row: RowEditing; every?: number | null; refreshKey?: unknown;
}) {
  const first = useCopies(mark.repeat, { every, refreshKey })[0];
  const block = <RowBlock mark={mark} members={members} grid={grid} row={row} title={titled(mark.title, {})} copy="" />;
  return first ? <RowScope row={first.row} words={first.words}>{block}</RowScope> : block;
}

function Copies({ mark, members, grid, every, refreshKey }: {
  mark: PanelDef; members: PanelDef[]; grid: (ps: PanelDef[]) => ReactNode; every?: number | null; refreshKey?: unknown;
}) {
  const copies = useCopies(mark.repeat, { every, refreshKey });
  return (
    <>
      {copies.map((c) => (
        <RowScope key={c.row} row={c.row} words={c.words}>
          <RowBlock mark={mark} copy={c.row} grid={grid} title={titled(mark.title, { name: c.title, ...c.words, row: c.row })}
            members={members.map((d) => ({ ...d, id: `${d.id || "panel"}:${c.row}` }))} />
        </RowScope>
      ))}
    </>
  );
}

/** A row's title: its template filled from its copy's words, else as written. */
const titled = (t: unknown, words: Record<string, string>): string => {
  const s = typeof t === "string" ? t : "";
  return sayFirst([s], words) ?? s;
};

const FOLDS = "ergostat.row-folds";

function readFolds(): Record<string, boolean> {
  try {
    const v = JSON.parse(localStorage.getItem(FOLDS) || "{}");
    return v && typeof v === "object" ? v : {};
  } catch {
    return {};
  }
}

/** Whether a row is folded for this viewer (`key`: its page, its row and its copy), else its `collapsed:`; and the
 *  fold, remembered. */
function useFold(key: string, first: boolean): [boolean, () => void] {
  const [held, setHeld] = useState<{ key: string; shut: boolean }>(() => ({ key, shut: readFolds()[key] ?? first }));
  const shut = held.key === key ? held.shut : (readFolds()[key] ?? first);    // (its key changed: that fold's, afresh)
  const flip = () => {
    try {
      const all = readFolds();
      all[key] = !shut;
      localStorage.setItem(FOLDS, JSON.stringify(all));
    } catch { /* (a private window: the fold is this page's alone) */ }
    setHeld({ key, shut: !shut });
  };
  return [shut, flip];
}

function RowBlock({ mark, members, grid, row, title, copy }: {
  mark: PanelDef; members: PanelDef[]; grid: (ps: PanelDef[]) => ReactNode; row?: RowEditing; title: string; copy: string;
}) {
  const { pathname } = useLocation();
  const { chosen } = useScope();
  // (`collapsed: $VARIABLE`: folded while the address chooses it, a list filtered to a state; a fold of each remembered)
  const byVar = typeof mark.collapsed === "string" && mark.collapsed.startsWith("$") ? mark.collapsed.slice(1) : null;
  const first = byVar ? chosen(byVar) != null : !!mark.collapsed;
  const [viewerShut, flip] = useFold(`${pathname}|${mark.id}|${mark.title}|${copy}${byVar ? `|${first ? "chosen" : "not"}` : ""}`,
    first);
  const shut = row ? (byVar ? first : !!mark.collapsed) : viewerShut;
  const toggle = () => (row ? row.fold(mark.id!) : flip());
  const n = members.length;
  return (
    <section className={`dash-row${shut ? " is-folded" : ""}`} data-row={mark.id} data-copy={copy || undefined}
      aria-label={title}>
      <div className="dash-row-head">
        <button type="button" className="dash-row-fold" aria-expanded={!shut} onClick={toggle}
          title={shut ? "Unfold this row" : "Fold this row"}>
          <span className="dash-row-mark" aria-hidden="true">{shut ? "▸" : "▾"}</span>
          {!row && <h2 className="dash-row-title">{title}</h2>}
          {row && <span className="sr-only">{shut ? "Unfold" : "Fold"} {title}</span>}
        </button>
        {row?.head(mark, members)}
        {shut && <span className="muted small dash-row-count">{n} {n === 1 ? "panel" : "panels"}</span>}
        {row && isRepeat(mark.repeat) && <span className="muted small">repeated (drawn here as its first copy): one a {typeof mark.repeat === "string"
          ? `value of ${mark.repeat}` : "row of its query"}</span>}
      </div>
      {!shut && (n ? grid(members) : row ? <p className="muted small dash-row-empty">No panels in this row yet: drag one here.</p> : null)}
    </section>
  );
}
