import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode, type RefObject } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { shownFor } from "../diagram/address";
import { apiSend, isPublic } from "../../lib/api";
import { dropAt, heightened, moved, nearestTall, nearestWidth, rowBlock, rowPlaced, rowRemoved, rowStepped, steppedInRows, widened,
  widthOf, WIDTH_WORDS } from "../../lib/arrange";
import { asDesign, kindOf, levelWords, PAGE_WORDS } from "../../lib/designs";
import { answerWords, usePageDraft, type Asking, type PageAnswer, type Placed, type Tried } from "../../lib/draftPage";
import { itemHref } from "../../lib/hrefs";
import type { PageName } from "../../lib/pages";
import { useDashboards } from "../../state/dashboards";
import { useStatus } from "../../state/status";
import { chosenSaid, DashboardScope, exceptedOf, expandScope, named, listedVariables, useScope, type ScopeSteps, type Variables } from "../../state/variables";
import { DataTable } from "../Table";
import { Previewing } from "../Transcript";
import { AppLink, Button, ErrorNote, Note, Select } from "../ui";
import { DashboardView, type RowEditing } from "./DashboardView";
import { PanelEditor } from "./editor/PanelEditor";
import { filled, flatten, isRow, kindOfQuery, nest } from "./normalize";
import { SolvedDashboard } from "./DashboardView";
import type { DashboardDef, PanelDef } from "./types";

/* Every page that is a dashboard is edited where it is drawn (SPEC §4f, *Editing in place*): Edit, then move, remove,
   add a panel and edit its settings; Save writes it into the model's YAML where it belongs, at once (the owner saving
   is the owner accepting: POST /api/dashboards/save, numbers/display.py save); Cancel forgets the edit; Reset to
   ergostat's takes a saved one out (POST /api/dashboards/reset), so ergostat's own is drawn there again.

   Where it is saved (``target``): a materialization's own list or show ({materialization, role}: under the materialization's
   `dashboards:`, in the file it is defined in), or a dashboard under `dashboards:` by its name (a declared one where it
   is; a system's Overview, Goals, Agents and Events as `overview`, `goals`, `agents`, `events` of that `system`, in its
   file; an agent's page as the `page: agent` dashboard; a new one, named when it is saved, with `nav: true`, in the
   system whose nav bar made it).

   Arranged where it is drawn: while editing, each panel's title row has a handle (drag it to move the panel; the
   place it would go is a hairline in the accent) and its right and bottom edges can be dragged to the grid's widths
   and heights (lib/arrange.ts), each snapping to the nearest. The handle takes the keyboard too: the arrow keys move
   the panel earlier or later, shift and an arrow key make it narrower, wider, shorter or taller. Each changes the
   draft as the panel editor's Size would, so Save writes it the same way and Cancel forgets it.

   Rows (`panels: - row: TITLE`, normalize.ts): Add row puts a titled row at the end; its heading holds a handle (drag
   it, or the arrow keys, to move the row and its panels between the other rows and the panels in none), its title's
   field (renamed where it is) and Remove row (its panels stay, in no row); its marker folds it while editing, saved as
   its `collapsed:`. A panel dragged onto a row's heading goes into that row; dragged beside a panel, into that panel's
   row; above everything or below everything, into none. Save writes each row holding its panels, as written. */

export type SaveTarget =
  | { materialization: string; role: "list" | "show" }
  | { name: string; page?: string | null; nav?: string | boolean | null; new?: boolean;
      /** the system it is saved for ("" or none: the top level, the main file) */
      system?: string };

/** A page drawn from a default (lib/designs pageLevels), saved at either of two levels: for this one (`target`, where
 *  Save wrote before) or for every such page in the project (`pages:` in the main ergostat.yaml). `from`: the level it
 *  is drawn from, in words; `own`: the project has its own (so it can go back to the design's); `materialization`: the
 *  address's, for the words. */
export type PageLevel = { page: PageName; from: string; own: boolean; materialization?: string;
  /** the system it is drawn in, for the words (none: the save target's, else the project's name) */
  system?: string;
  /** this one's Save in words, when they are not the page's (a `page:` dashboard: every such page already) */
  one?: string;
  /** an item's page: its materialization and key, saved for this item only (under its materialization, by its key); `own`: it
   *  has its own now (drawn from it, so Revert drops it to the next level); `kind`: its key leads with a kind (an
   *  Inbox entry's change/KEY), saved for every item of that kind too (under its materialization, by the kind), `own`: the
   *  kind has its page now */
  item?: { materialization: string; key: string; own: boolean; kind?: { name: string; own: boolean } } };

const NAME = /^[a-z][a-z0-9-]{0,63}$/;

const titleOf = (d: PanelDef | undefined) => (d ? d.title || (isRow(d) ? "row" : d.panel) : "");
const sizeSaid = (d: PanelDef) => `${titleOf(d)}: ${WIDTH_WORDS[widthOf(d)]}${d.tall ? ", taller" : ""}`;

export { filled };

/** Words joined as a sentence says them: "1, 2 and 3". */
const andWords = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);

/** A panel as it is saved: its declaration alone (the page's id, its handlers and what it chose are the page's). */
const plainOf = (d: PanelDef) => Object.fromEntries(Object.entries(d)
  .filter(([k, v]) => k !== "id" && k !== "selected" && typeof v !== "function" && v !== undefined)) as PanelDef;
/** A panel in the new form (docs/proposals/model-algebra.md 13.1, D16): `name:` its heading, `kind:` left out where
 *  its model query's `as` says it; one with no name stays as it was written (`panel:`), as a name is what it needs. */
export function namedOf(d: PanelDef): Record<string, unknown> {
  const { title, panel, ...rest } = d;
  if (!title || !panel || panel === "row") return d;
  return { name: title, ...(kindOfQuery(rest.query) === panel ? {} : { kind: panel }), ...rest };
}
/** The dashboard's panels as they are saved: each row holding its own (normalize.ts `nest`); `named`: in the new form. */
const savedOf = (ps: PanelDef[], named = false) => nest(ps, named ? (d) => namedOf(plainOf(d)) as PanelDef : plainOf);

const withIds = (ps: PanelDef[]) => {
  const seen = new Set<string>();
  return ps.map((d, i) => {
    let id = d.id || `p${i + 1}`;
    while (seen.has(id)) id = `${id}-${i + 1}`;
    seen.add(id);
    return { ...d, id };
  });
};

export type Editing = {
  editing: boolean;
  /** the panels to draw: the edit while editing, else the dashboard's, each `$WORD` filled from the address */
  panels: PanelDef[];
  /** the Edit control, or while editing the editing bar (Add panel, Save, Cancel, Reset to ergostat's) */
  bar: ReactNode;
  /** a panel's own buttons while editing (move, edit, remove), by its id */
  tools: (def: PanelDef) => ReactNode;
  /** a row's heading while editing (its handle, its title's field, Remove row) and its fold */
  row: RowEditing;
  /** the panel editor, when a panel is being edited or added */
  dialog: ReactNode;
  /** start editing (as the Edit control does) */
  begin: () => void;
  /** its variables, chosen in its top row (state/variables.tsx) */
  variables?: Variables;
  /** its scope: the page's named narrowing steps its panels' queries continue (a prototype) */
  scope?: ScopeSteps;
  /** what the page is: its base query (the solver takes its candidates from it) */
  baseQuery?: Record<string, unknown>;
  /** what the page is for (the solver offers the questions that serve it) */
  purpose?: string;
  /** while editing, the Draft with AI box (a question answered with a page: lib/draftPage.ts) */
  drafting: ReactNode;
  /** where the panels are drawn while they are arranged (the drop line is drawn in it), and that line */
  area: RefObject<HTMLDivElement>;
  arranging: ReactNode;
  /** a panel not in the draft yet, dragged in from outside the grid (the Query page's keep line, a bare slice's
   *  section: docs/stories/12-building-a-dashboard-on-the-query-page.md, G4): the pointer followed from `e`; let go over
   *  the grid, `make`'s panels are put where the hairline is, each its kind's size; elsewhere, nothing */
  dragIn: (make: () => PanelDef[], e: ReactPointerEvent<HTMLElement>) => void;
  /** panels put at the end of the draft (Put on the dashboard), editing begun when it was not */
  putIn: (defs: PanelDef[]) => void;
  /** a panel of the draft changed in its place (Into the box's Run): its query, kind and options */
  replace: (id: string, f: (d: PanelDef) => PanelDef) => void;
  /** a panel of the draft by its id */
  find: (id: string) => PanelDef | undefined;
};

/** The grid's width a panel of a kind is put in at first (story 12): a diagram two thirds, a stat a third, the rest
 *  half. */
export const sizeOfKind = (kind: string): "s" | "m" | "l" => (kind === "diagram" ? "l" : kind === "stat" ? "s" : "m");

const FIRST_SCREEN = 650;    // px of panels on the first screen at 1280x900, under the page's head (page-design.md)

/** Editing a dashboard where it is drawn. `base`: what is drawn when nothing is being edited (its panels as declared,
 *  `$WORD`s and all); `saved`: it is the model's own, and ergostat has a page of its own there (so it can be reset);
 *  `start`: editing from the first (a new dashboard); `onDone`: after a save or a reset, with the name it was saved
 *  under. With no `target` (or on a public, read-only name) nothing is editable. `before`: what Save writes first (a
 *  materialization's definition, edited beside its list); with it, the dashboard is saved only when its panels changed. */
export function useEditing({ base, target, saved = false, bind, start = false, onDone, onCancel, before, level, investigate,
  hint, drafting: draftFirst = false, named = false, onTried }: {
  base: DashboardDef | null; target: SaveTarget | null; saved?: boolean; bind?: Record<string, string>; start?: boolean;
  onDone?: (name: string, reset: boolean) => void; onCancel?: () => void; before?: () => Promise<void>;
  /** a page drawn from a default: Save offers its two levels (PageLevel) */
  level?: PageLevel;
  /** an Inbox entry's or a goal's id: Investigate with AI asks its question (only when clicked) */
  investigate?: string;
  /** a query the owner started from (the Query page's Make a dashboard of this…): given the drafter as a hint */
  hint?: { source: string; query: string };
  /** opened to draft: the Draft with AI box focused */
  drafting?: boolean;
  /** Save writes the panels in the new form (`name:`, the kind inferred from the `as`: namedOf) */
  named?: boolean;
  /** a query the drafter tried, clicked in its Tried list (the Query page: put into its box) */
  onTried?: (source: string, query: string) => void;
}): Editing {
  const { refresh, pages } = useDashboards();
  const { status } = useStatus();
  const [copied, setCopied] = useState("");
  const [draft, setDraft] = useState<PanelDef[] | null>(start ? [] : null);
  const [open, setOpen] = useState<{ def: PanelDef; adding: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const editable = (!!target || !!level) && !isPublic();
  const editing = editable && draft != null;
  const shown = editing ? draft! : withIds(flatten(base?.panels || []));
  const isNew = !!target && "name" in target && !!target.new;

  // a question answered with a page (lib/draftPage.ts): its panels shown in the edit, unsaved, known by their ids
  const location = useLocation();
  const place = isNew ? "new" : level?.item ? `item:${level.item.materialization}`
    : target && "materialization" in target ? `materialization:${target.materialization}` : target && "name" in target ? `dashboard:${target.name}`
    : level ? `page:${level.page}` : "";
  const asker = usePageDraft(location.pathname, place, bind?.system || "", bind || {});
  // the page's own words, and `$slice`: its address, the query the server resolves it to (docs/proposals/model-algebra.md 12.6)
  const bound = useMemo(() => ({ ...(bind || {}), slice: bind?.slice ?? location.pathname }), [bind, location.pathname]);
  const aiIds = useRef<Set<string>>(new Set());
  const placedBy = useRef<Map<string, Placed>>(new Map());   // why each drafted panel is where it is (G6), by its id
  const askedHere = useRef(false);
  const lastAsk = useRef<Asking>({});
  const [question, setQuestion] = useState("");
  const [fromPage, setFromPage] = useState(false);          // "Start from this page": its panels given the drafter
  const [focusBox, setFocusBox] = useState(draftFirst);     // the box focused once it is drawn
  const box = useRef<HTMLTextAreaElement>(null);
  const grow = (el: HTMLTextAreaElement | null) => {       // the box grows with what is written in it, to a limit
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight + 2, 320)}px`;
  };
  useEffect(() => grow(box.current), [question]);
  /** The page's own panels as saved (not the last answer's), each its title, query and kind. */
  // the page as it is now: the draft shown (a drafted page refined from itself), else the page's own panels
  const ownPanels = () => (draft ?? withIds(flatten(base?.panels || [])))
    .filter((x) => !isRow(x)).map((d) => { const { inRow: _r, ...x } = plainOf(d); return x as PanelDef; });
  const pageHas = !isNew && flatten(base?.panels || []).some((x) => !isRow(x));

  const area = useRef<HTMLDivElement>(null);
  const latest = useRef<PanelDef[]>([]);
  latest.current = draft || [];
  const [drop, setDrop] = useState<CSSProperties | null>(null);
  const [said, setSaid] = useState("");
  const [focus, setFocus] = useState<string | null>(null);
  useEffect(() => {                                   // a panel moved by the keyboard keeps its handle focused
    if (!focus || !area.current) return;
    const el = area.current.querySelector<HTMLElement>(`[data-arrange="${CSS.escape(focus)}"]`);
    if (el && document.activeElement !== el) el.focus();
  }, [draft, focus]);

  const begin = () => { setDraft(withIds(flatten(base?.panels || []).map((d) => ({ ...d })))); setError(null); setCopied(""); };
  useEffect(() => {                                   // Draft a page with AI…: the box focused once it is drawn
    if (!focusBox || !editing || !box.current) return;
    box.current.focus();
    box.current.scrollIntoView?.({ block: "nearest" });
    setFocusBox(false);
  }, [focusBox, editing]);
  const cancel = () => {
    if (askedHere.current) asker.dropped();             // a page proposed and left unsaved
    askedHere.current = false;
    aiIds.current = new Set();
    placedBy.current = new Map();
    setDraft(null); setOpen(null); setError(null); setDrop(null); setFocus(null); onCancel?.();
  };
  /** An answer's panels put in the edit in place of the last answer's (the owner's own stay), unsaved. */
  const apply = (a: PageAnswer | null) => {
    if (!a) return;
    const ps = (a.panels || []).map((d, i) => ({ ...d, id: `ai-${a.of.slice(-6)}-${i + 1}` }));
    const old = aiIds.current;
    aiIds.current = new Set(ps.map((d) => d.id));
    placedBy.current = new Map(ps.flatMap((d, i) => (a.placed?.[i] ? [[d.id, a.placed[i]] as [string, Placed]] : [])));
    // a question asked is answered with a whole page (the owner, 2026-11-30: "I wanted a whole page, big page"), from
    // this page's panels or a new idea; only an investigation adds its panels after the page's own (the four parts)
    setDraft((prev) => a.from_page || !lastAsk.current?.investigate ? ps
      : [...(prev ?? withIds(flatten(base?.panels || [])).map((d) => ({ ...d }))).filter((x) => !old.has(x.id!)), ...ps]);
    if (isNew && a.title) setName((n) => n || a.title!.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64));
    setQuestion(a.question);
    askedHere.current = true;
  };
  const askPage = async (how: "new" | "regenerate" | "fresh", what?: Asking) => {
    const w = what ?? (how === "new"
      ? { question, ...(fromPage && pageHas ? { start: ownPanels() } : {}), ...(hint ? { hint } : {}) } : lastAsk.current);
    if (!w.investigate && !(w.question || "").trim()) return;
    lastAsk.current = w;
    if (draft == null) begin();
    apply(await asker.ask(w, how));
  };
  // a question its role's candidate proposed about this entry (ergostat/assist.py: ?ask=QUESTION&from=CANDIDATE),
  // opened: its page drafted at once, as Investigate with AI drafts one, unsaved
  const [params] = useSearchParams();
  const proposed = investigate ? params.get("ask") : null;
  const askedFor = useRef<string | null>(null);
  useEffect(() => {
    if (!proposed || !editable || askedFor.current === proposed) return;
    askedFor.current = proposed;
    askPage("new", { investigate, question: proposed, suggested: params.get("from") || undefined });
  }, [proposed, editable]); // eslint-disable-line react-hooks/exhaustive-deps
  // the page designer's investigation of this entry or goal, drafted before it was opened (pages: auto): shown at
  // once, unsaved, as Investigate with AI shows one (query/pagedesigner.py)
  const readyFor = useRef<string | null>(null);
  useEffect(() => {
    if (!investigate || proposed || !editable || readyFor.current === investigate) return;
    readyFor.current = investigate;
    asker.ready(investigate).then((a) => {
      if (!a || readyFor.current !== investigate) return;
      lastAsk.current = { investigate };
      if (draft == null) begin();
      apply(a);
    });
  }, [investigate, proposed, editable]); // eslint-disable-line react-hooks/exhaustive-deps
  const change = (f: (ps: PanelDef[]) => PanelDef[]) => setDraft((ps) => (ps ? f(ps) : ps));
  const one = (id: string, f: (d: PanelDef) => PanelDef) => change((ps) => {
    const i = ps.findIndex((x) => x.id === id);
    if (i < 0) return ps;
    const d = f(ps[i]);
    return d.size === ps[i].size && d.tall === ps[i].tall ? ps : ps.map((x, j) => (j === i ? d : x));
  });

  /** A panel's box on the page (its first copy, when it is repeated), found by its handle. */
  const boxOf = (id: string) => area.current?.querySelector(`[data-arrange="${CSS.escape(id)}"]`)?.closest<HTMLElement>(".panel") ?? null;
  /** A row's heading on the page, by its mark's id. */
  const headOf = (id: string) => area.current?.querySelector<HTMLElement>(`.dash-row[data-row="${CSS.escape(id)}"] > .dash-row-head`) ?? null;
  const across = (y: number) => {             // a line across the whole width, at y (a row's place)
    const at = area.current?.getBoundingClientRect();
    return at ? { left: 0, top: y - at.top, width: at.width, height: 0, borderLeft: 0, borderTop: "var(--hair) solid var(--accent)" } as CSSProperties : null;
  };
  /** Follows the pointer from `e` until it is let go: `move` on each step, `done` at the end (false: cancelled). */
  const follow = (e: ReactPointerEvent<HTMLElement>, move: (ev: PointerEvent) => void, done: (ok: boolean) => void) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const el = e.currentTarget;
    el.setPointerCapture?.(e.pointerId);
    const end = (ok: boolean) => () => {
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", cancelled);
      done(ok);
    };
    const up = end(true), cancelled = end(false);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", cancelled);
  };
  /** Where a panel let go at the pointer goes among `rest` (the draft without it), and the hairline drawn there; none
   *  when the draft has nothing drawn to place it by. */
  const whereAt = (ev: PointerEvent, rest: PanelDef[]): { at: number; inRow?: string; line: CSSProperties | null } | undefined => {
    const at = area.current?.getBoundingClientRect();
    if (!at) return undefined;
    const heads = rest.filter(isRow).map((x) => ({ id: x.id!, r: headOf(x.id!)?.getBoundingClientRect() }))
      .filter((x): x is { id: string; r: DOMRect } => !!x.r);
    const rects = rest.filter((x) => !isRow(x))
      .map((x) => ({ id: x.id!, r: boxOf(x.id!)?.getBoundingClientRect() }))
      .filter((x): x is { id: string; r: DOMRect } => !!x.r);
    const all = [...heads, ...rects].map((x) => x.r);
    if (!all.length) return undefined;
    const top = Math.min(...all.map((r) => r.top)), bottom = Math.max(...all.map((r) => r.bottom));
    const head = heads.find((h) => ev.clientY >= h.r.top && ev.clientY <= h.r.bottom);
    if (head) {                                      // onto a row's heading: into that row, at its end
      const inside = rest.filter((x) => x.inRow === head.id);
      const last = inside[inside.length - 1];
      return { at: rest.findIndex((x) => x.id === (last ?? rest.find((y) => y.id === head.id))!.id) + 1, inRow: head.id,
        line: across(head.r.bottom) };
    }
    if (ev.clientY < top) return { at: 0, line: across(top) };                     // above everything: first, in no row
    if (ev.clientY > bottom + 8) return { at: rest.length, line: across(bottom) };  // below: last, in none
    const got = dropAt(ev.clientX, ev.clientY, rects);
    if (!got) return undefined;
    const near = rest.findIndex((x) => x.id === got.near);
    const grid = area.current?.querySelector(".panel-grid");
    const gap = grid ? parseFloat(getComputedStyle(grid).columnGap) || 0 : 0;
    return { at: near + (got.after ? 1 : 0), inRow: rest[near]?.inRow,                  // beside a panel: in its row
      line: { left: got.line.x - at.left + (got.after ? gap / 2 : -gap / 2), top: got.line.top - at.top, height: got.line.height } };
  };
  const grab = (id: string) => (e: ReactPointerEvent<HTMLElement>) => {
    let to: { at: number; inRow?: string } | undefined;
    follow(e, (ev) => {
      const w = whereAt(ev, latest.current.filter((x) => x.id !== id));
      if (!w) return;
      to = w;
      setDrop(w.line);
    }, (ok) => {
      setDrop(null);
      if (!ok || to === undefined) return;
      const list = moved(latest.current, id, to.at, to.inRow);
      change(() => list);
      const d = list.find((x) => x.id === id);
      const row = d?.inRow ? list.find((x) => x.id === d.inRow) : undefined;
      setSaid(`${titleOf(d)}: ${list.findIndex((x) => x.id === id) + 1} of ${list.length}${row ? `, in the row ${titleOf(row)}` : ""}`);
    });
  };
  /** A row's handle: dragged, the row and its panels go before the row or the panel in no row under the pointer. */
  const grabRow = (id: string) => (e: ReactPointerEvent<HTMLElement>) => {
    let before: string | null | undefined;
    follow(e, (ev) => {
      const block = rowBlock(latest.current, id);
      const targets = latest.current.filter((x) => !block.includes(x) && (isRow(x) || !x.inRow))
        .map((x) => ({ id: x.id!, r: (isRow(x) ? headOf(x.id!) : boxOf(x.id!))?.getBoundingClientRect() }))
        .filter((x): x is { id: string; r: DOMRect } => !!x.r);
      if (!targets.length) return;
      const t = targets.find((x) => ev.clientY < x.r.top + x.r.height / 2);
      before = t ? t.id : null;
      setDrop(across(t ? t.r.top - 4 : Math.max(...targets.map((x) => x.r.bottom)) + 4));
    }, (ok) => {
      setDrop(null);
      if (!ok || before === undefined) return;
      const list = rowPlaced(latest.current, id, before);
      change(() => list);
      setSaid(`${titleOf(list.find((x) => x.id === id))}: moved with its panels`);
    });
  };
  const stretch = (id: string, axis: "x" | "y") => (e: ReactPointerEvent<HTMLElement>) => {
    const box = boxOf(id), grid = box?.parentElement;
    if (!box || !grid) return;
    const h0 = box.getBoundingClientRect().height, y0 = e.clientY, tall0 = !!latest.current.find((x) => x.id === id)?.tall;
    follow(e, (ev) => {
      if (axis === "x") {
        const gap = parseFloat(getComputedStyle(grid).columnGap) || 0;
        const size = nearestWidth(ev.clientX - box.getBoundingClientRect().left, grid.clientWidth, gap);
        one(id, (d) => (widthOf(d) === size ? d : { ...d, size }));
      } else one(id, (d) => heightened(d, nearestTall(h0 + ev.clientY - y0, h0, tall0)));
    }, () => { const d = latest.current.find((x) => x.id === id); if (d) setSaid(sizeSaid(d)); });
  };
  /** New panels' ids, none of the draft's. */
  const idsFor = (defs: PanelDef[], list: PanelDef[]): PanelDef[] => {
    const taken = new Set(list.map((x) => x.id));
    let n = list.length + 1;
    return defs.map((d) => {
      while (taken.has(`p${n}`)) n++;
      taken.add(`p${n}`);
      return { ...d, id: `p${n}` };
    });
  };
  const inserted = (defs: PanelDef[], at: number, inRow?: string) => {
    const list = latest.current;
    const made = idsFor(defs, list).map((d) => (inRow ? { ...d, inRow } : (({ inRow: _r, ...x }) => x)(d) as PanelDef));
    const i = Math.max(0, Math.min(list.length, at));
    change(() => [...list.slice(0, i), ...made, ...list.slice(i)]);
    const row = inRow ? list.find((x) => x.id === inRow) : undefined;
    setSaid(`${made.map(titleOf).join(", ")}: put ${i + 1} of ${list.length + made.length}${row ? `, in the row ${titleOf(row)}` : ""}, unsaved`);
  };
  /** Follows the pointer to the page's edge too: past the bottom or the top, the page scrolls under it. */
  const scrolled = (ev: PointerEvent) => {
    let el: HTMLElement | null = area.current;
    while (el && !(el.scrollHeight > el.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(el).overflowY))) el = el.parentElement;
    const by = ev.clientY > window.innerHeight - 48 ? 24 : ev.clientY < 48 ? -24 : 0;
    if (by) (el ?? document.scrollingElement)?.scrollBy?.(0, by);
  };
  const dragIn = (make: () => PanelDef[], e: ReactPointerEvent<HTMLElement>) => {
    if (!editing) return;
    let to: { at: number; inRow?: string } | undefined;
    follow(e, (ev) => {
      scrolled(ev);
      const at = area.current?.getBoundingClientRect();
      const inside = !!at && ev.clientX >= at.left - 16 && ev.clientX <= at.right + 16 && ev.clientY >= at.top - 48 && ev.clientY <= at.bottom + 96;
      const w = inside ? whereAt(ev, latest.current) : undefined;
      if (inside && !w && at) {                     // an empty draft: anywhere over it, the first panel
        to = { at: 0 };
        setDrop({ left: 0, top: 0, width: at.width, height: 0, borderLeft: 0, borderTop: "var(--hair) solid var(--accent)" });
        return;
      }
      to = w;
      setDrop(w ? w.line : null);
    }, (ok) => {
      setDrop(null);
      if (!ok || to === undefined) return;
      const defs = make();
      if (defs.length) inserted(defs, to.at, to.inRow);
    });
  };
  const pending = useRef<PanelDef[]>([]);
  const putIn = (defs: PanelDef[]) => {
    if (!defs.length) return;
    if (draft == null) {                             // editing begun first; put in once its draft is there
      pending.current = [...pending.current, ...defs];
      begin();
      return;
    }
    inserted(defs, latest.current.length);
  };
  useEffect(() => {
    if (draft == null || !pending.current.length) return;
    const defs = pending.current;
    pending.current = [];
    inserted(defs, draft.length);
  }, [draft == null]); // eslint-disable-line react-hooks/exhaustive-deps
  const replace = (id: string, f: (d: PanelDef) => PanelDef) => change((ps) => ps.map((x) => (x.id === id ? f(x) : x)));

  // the first screen (G7): how many panels lie whole in the first 650 px of panels (page-design.md, *Above the fold*),
  // measured as drawn, and which of the drafter's questions are answered there
  const [screen, setScreen] = useState<{ first: number; all: number; questions: number[] } | null>(null);
  useEffect(() => {
    const el = area.current;
    if (!editing || !el) { setScreen(null); return; }
    const measure = () => {
      const top = el.getBoundingClientRect().top;
      const ps = latest.current.filter((x) => !isRow(x));
      let first = 0;
      const questions = new Set<number>(), out = new Set<number>();
      for (const d of ps) {
        const r = boxOf(d.id!)?.getBoundingClientRect();
        const whole = !!r && r.bottom - top <= FIRST_SCREEN;
        if (whole) first++;
        const p = placedBy.current.get(d.id!);
        if (p?.glance) (whole ? questions : out).add(p.glance);
      }
      const q = [...questions].filter((n) => !out.has(n)).sort((a, b) => a - b);
      setScreen((s) => (s && s.first === first && s.all === ps.length && s.questions.join() === q.join() ? s
        : { first, all: ps.length, questions: q }));
    };
    measure();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    ro?.observe(el);
    const t = window.setInterval(measure, 1000);      // (panels grow as their answers come)
    return () => { ro?.disconnect(); window.clearInterval(t); };
  }, [editing, draft]); // eslint-disable-line react-hooks/exhaustive-deps

  const keyed = (id: string) => (e: KeyboardEvent<HTMLElement>) => {
    const k = e.key;
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(k)) return;
    e.preventDefault();
    const d = latest.current.find((x) => x.id === id);
    if (!d) return;
    setFocus(id);
    const across = k === "ArrowLeft" || k === "ArrowRight";
    if (e.shiftKey) {
      const next = across ? widened(d, k === "ArrowLeft" ? -1 : 1) : d.fit ? d : heightened(d, k === "ArrowDown");
      one(id, () => next);
      setSaid(d.fit && !across ? `${titleOf(d)} is as tall as what it shows` : sizeSaid(next));
    } else {
      const list = steppedInRows(latest.current, id, k === "ArrowLeft" || k === "ArrowUp" ? -1 : 1);
      change(() => list);
      const row = list.find((x) => x.id === list.find((y) => y.id === id)?.inRow);
      setSaid(`${titleOf(d)}: ${list.findIndex((x) => x.id === id) + 1} of ${list.length}${row ? `, in the row ${titleOf(row)}` : ""}`);
    }
  };
  const keyedRow = (id: string) => (e: KeyboardEvent<HTMLElement>) => {
    if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
    e.preventDefault();
    setFocus(id);
    const list = rowStepped(latest.current, id, e.key === "ArrowUp" ? -1 : 1);
    change(() => list);
    setSaid(`${titleOf(list.find((x) => x.id === id))}: moved with its panels`);
  };
  const fresh = (): PanelDef => {
    let n = shown.length + 1;
    while (shown.some((x) => x.id === `p${n}`)) n++;
    return { panel: "table", id: `p${n}`, title: "", size: "m" };   // (a table draws any answer: its kind changed once it is asked)
  };
  const put = (def: PanelDef) => {          // (an edited panel stays in its row)
    change((ps) => (ps.some((x) => x.id === def.id)
      ? ps.map((x) => (x.id === def.id ? (x.inRow ? { ...def, inRow: x.inRow } : def) : x)) : [...ps, def]));
    setOpen(null);
  };
  const addRow = () => {
    let n = shown.filter(isRow).length + 1;
    while (shown.some((x) => x.id === `row-${n}`)) n++;
    change((ps) => [...ps, { panel: "row", id: `row-${n}`, title: "A row" }]);
    setFocus(`row-${n}:title`);
    setSaid("A row added at the end: name it, then drag panels onto it");
  };
  const panelCount = shown.filter((x) => !isRow(x)).length;

  const kind = level?.item ? level.item.kind?.name ?? kindOf(level.item.key) : undefined;
  const send = async (reset: boolean, project = false, item = false, ofKind = false) => {
    if (!(project || item || ofKind ? level : target)) return;
    setBusy(true);
    setError(null);
    const where = ofKind ? { level: "kind", materialization: level!.item!.materialization, kind, name: undefined }
      : item ? { level: "item", materialization: level!.item!.materialization, item: level!.item!.key, name: undefined }
      : project || !target ? { level: "project", page: level!.page, name: undefined } : "name" in target
      ? { name: isNew ? name : target.name, page: target.page ?? undefined, new: isNew || undefined,
          system: target.system || undefined,
          nav: isNew ? true : target.nav === "" ? true : target.nav ?? undefined }
      : { materialization: target.materialization, role: target.role };
    const body = reset ? where : {
      ...where, title: isNew ? name : base?.title || undefined,       // (its name as written: never "Sre fleet" for sre-fleet)
      description: base?.description || undefined, since: base?.since ?? undefined, panels: savedOf(draft || [], named),
      variables: base?.variables && Object.keys(base.variables).length ? base.variables : undefined,
    };
    try {
      if (!reset && before) {
        await before();
        const same = JSON.stringify(savedOf(draft || [])) === JSON.stringify(savedOf(withIds(flatten(base?.panels || []))));
        if (same) {                                   // the panels as they were: only what `before` wrote
          setDraft(null);
          refresh();
          onDone?.(String(where.name || ""), false);
          return;
        }
      }
      const got = await apiSend<any>(`dashboards/${reset ? "reset" : "save"}`, body);
      if (!reset && askedHere.current && asker.current) {       // the page for a question kept, at its level
        const mine = (draft || []).filter((x) => aiIds.current.has(x.id!));
        const same = JSON.stringify(mine.map(plainOf).map(({ inRow: _r, ...d }) => d)) === JSON.stringify(asker.current.panels || []);
        asker.kept(item ? "item" : ofKind ? "kind" : project ? "every" : isNew ? "new" : "one", savedOf(mine.length ? mine : draft || []) as PanelDef[],
          mine.length && same ? asker.current.rung : "person");
        askedHere.current = false;
        aiIds.current = new Set();
      }
      setDraft(null);
      refresh();
      onDone?.(String(got?.dashboard || where.name || ""), reset);
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  };

  const words = level ? levelWords(level.page, level.system || (target && "name" in target && target.system) || status?.name || "the project",
    level.materialization, level.item?.key) : null;
  /** Revert asks first, saying what it takes out and where that is drawn now (round 3: one click took a page out of
   *  every overview, with no word). */
  const revert = (item: boolean, ofKind = false) => {
    if (!level) return;
    const what = ofKind && level.item ? `the page of every ${kind} item of ${level.item.materialization}`
      : item && level.item
      ? `this item's own page (${level.item.key}): drawn for it alone`
      : `this project's ${PAGE_WORDS[level.page]}: drawn on every ${level.page === "materialization" ? "materialization's list"
        : level.page === "item" ? "item of every materialization" : PAGE_WORDS[level.page]} in every system of the project`;
    const then = item || ofKind ? "the next level's page is drawn for it again" : "ergostat's default is drawn there again";
    if (!window.confirm(`Take out ${what}? It is removed from the model's YAML, and ${then}.`)) return;
    send(true, !item && !ofKind, item, ofKind);
  };
  const copyDesign = async () => {
    const text = JSON.stringify(asDesign(pages), null, 2) + "\n";
    try { await navigator.clipboard.writeText(text); } catch { /* the download has it */ }
    try {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
      a.download = "design.json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch { /* the clipboard has it */ }
    setCopied(`This project's ${Object.keys(pages).length} pages, copied as a design (design.json)`);
  };

  // why Save cannot be pressed yet, said beside it (a disabled button that says nothing: usersim3)
  const unsaveable = !panelCount ? "Add a panel to save it."
    : isNew && !name.trim() ? "Name it to save it: its address, /NAME."
    : isNew && !NAME.test(name) ? "A name starts with a letter, then letters, digits or dashes (at most 64)." : null;
  const bar = !editable ? null : !editing ? (
    <>
      {investigate && <Button className="dash-investigate" onClick={() => askPage("new", { investigate })}
        title="Ask for panels that explain this, below its parts: the lowest rung that can answer does (a page kept before, else AI); shown unsaved">Investigate with AI</Button>}
      <Button className="dash-edit" onClick={begin} title="Change this dashboard where it is drawn; Save writes it to the model">Edit</Button>
      <Button className="dash-draft-open" onClick={() => { begin(); setFocusBox(true); }}
        title="Say what you are facing and what you want to know: a page is planned and drafted for it, shown unsaved (the editor, its box ready)">Draft a page with AI…</Button>
    </>
  ) : (
    <span className="dash-edit-bar" role="toolbar" aria-label="Editing this dashboard">
      <Button onClick={() => setOpen({ def: fresh(), adding: true })} disabled={panelCount >= 24}>Add panel</Button>
      <Button onClick={addRow} disabled={shown.filter(isRow).length >= 12}
        title="A titled row at the end: drag panels onto its heading; it folds by its title">Add row</Button>
      {isNew && <label className="muted small">Name <input aria-label="Its name" value={name} placeholder="its address, /NAME"
        onChange={(e) => setName(e.target.value.toLowerCase().replace(/^\s*\/+/, ""))} /></label>}
      {words?.item && <Button data-save="item" disabled={busy || !panelCount} onClick={() => send(false, false, true)}
        title="Write it under its materialization in the model's YAML, by this item's key: drawn for this item alone">{words.item}</Button>}
      {words?.kind && kind && <Button data-save="kind" disabled={busy || !panelCount} onClick={() => send(false, false, false, true)}
        title={`Write it under its materialization in the model's YAML, by its kind: drawn for every ${kind} item, under an item's own`}>{words.kind}</Button>}
      {target && <Button className="primary" data-save="one" disabled={busy || !!unsaveable} onClick={() => send(false)}
        title={unsaveable || "Write it to the model's YAML, where it belongs"}>{words ? level?.one || words.one : "Save"}</Button>}
      {target && unsaveable && <span className="muted small" role="status" data-testid="why-not-saved">{unsaveable}</span>}
      {words && <Button className={target ? undefined : "primary"} data-save="every" disabled={busy || !panelCount} onClick={() => send(false, true)}
        title="Write it to this project's pages: (the main ergostat.yaml), drawn wherever this page is, over ergostat's default">{words.every}</Button>}
      <Button disabled={busy} onClick={cancel}>Cancel</Button>
      {saved && <Button disabled={busy} onClick={() => send(true)}
        title="Take the saved dashboard out of the model's YAML: ergostat's own is drawn here again">Reset to ergostat's</Button>}
      {level?.item?.own && <Button data-save="revert" disabled={busy} onClick={() => revert(true)}
        title="Take this item's own page out of the model's YAML: the next level's is drawn here again">Revert</Button>}
      {level?.item?.kind?.own && !level.item.own && <Button data-save="revert-kind" disabled={busy} onClick={() => revert(false, true)}
        title={`Take the page of every ${kind} item out of the model's YAML: the next level's is drawn here again`}>Revert</Button>}
      {level?.own && !level.item?.own && <Button data-save="revert" disabled={busy} onClick={() => revert(false)}
        title="Take this page out of this project's pages, for every such page in every system (it asks first): ergostat's default is drawn here again">Revert to ergostat's default</Button>}
      {Object.keys(pages).length > 0 && <Button onClick={copyDesign}
        title="This project's pages: as a design's file (about, pages, items): copied, and downloaded as design.json">Copy as a design</Button>}
      {level && <span className="muted small dash-drawn" data-testid="drawn-from">drawn from: {level.from}</span>}
      {copied && <span className="muted small" role="status">{copied}</span>}
    </span>
  );

  const tools = (def: PanelDef) => {
    if (!editing || !def.id) return null;
    const t = titleOf(def), id = def.id;
    return (
      <>
      <button type="button" className="dash-grab" data-arrange={id} aria-label={`Arrange ${t}`}
        aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown Shift+ArrowLeft Shift+ArrowRight Shift+ArrowUp Shift+ArrowDown"
        title="Drag to move it. Arrow keys: earlier or later; shift and arrow keys: narrower, wider, shorter, taller"
        onPointerDown={grab(id)} onKeyDown={keyed(id)}>⠿</button>
      <span className="dash-edge dash-edge-x" aria-hidden="true" title="Drag to make it narrower or wider" onPointerDown={stretch(id, "x")} />
      {!def.fit && <span className="dash-edge dash-edge-y" aria-hidden="true" title="Drag to make it shorter or taller" onPointerDown={stretch(id, "y")} />}
      <span className="dash-panel-tools">
        <Button variant="ghost" onClick={() => { const d = draft?.find((x) => x.id === def.id); if (d) setOpen({ def: d, adding: false }); }}
          aria-label={`Edit ${t}`}>Edit</Button>
        <Button variant="ghost" onClick={() => change((ps) => ps.filter((x) => x.id !== def.id))} aria-label={`Remove ${t}`}>Remove</Button>
      </span>
      {placedBy.current.has(id) && (() => {             // why the drafter put it here (G6): one muted line, never saved
        const p = placedBy.current.get(id)!;
        return <span className="muted small dash-placed" data-testid="placed" title={p.answers ? `It answers: ${p.answers}` : undefined}>{p.said}</span>;
      })()}
      </>
    );
  };

  const cur = askedHere.current ? asker.current : null;
  const drafting = editing && (
    <div className="dash-draft" role="group" aria-label="Draft with AI" data-testid="page-draft">
      <span className="dash-draft-ask">
        <label className="small muted" htmlFor="dash-draft-q">Draft with AI</label>
        <textarea id="dash-draft-q" ref={box} rows={2} aria-label="The question this page should answer" value={question}
          disabled={asker.busy} aria-keyshortcuts="Meta+Enter Control+Enter"
          placeholder="What you are facing and what you want to know, in your own words: a sentence or a paragraph (⌘↵ drafts)"
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); askPage("new"); } }} />
        <Button onClick={() => askPage("new")} disabled={asker.busy || !question.trim()} title="Plan and draft a page for it (⌘↵)">Draft</Button>
        {pageHas && <label className="small dash-draft-from" title="Give the drafter this page's panels (their titles, queries and kinds) to start from; unchecked, it gets only the page's place and words, and draws a new idea">
          <input type="checkbox" checked={fromPage} disabled={asker.busy} onChange={(e) => setFromPage(e.target.checked)} /> Start from this page</label>}
        {cur && <Button onClick={() => askPage("regenerate")} disabled={asker.busy}
          title={cur.higher ? "A new answer to the same question, from the rung above" : "A new draft of the same question"}>Regenerate</Button>}
        {cur && cur.rung !== "ai" && <Button onClick={() => askPage("fresh")} disabled={asker.busy}
          title="Ask the AI agent for a new page, past the pages kept before">Draft new</Button>}
        {cur && asker.answers.length > 1 && <>
          <Button variant="ghost" aria-label="An earlier draft" disabled={asker.busy || asker.at <= 0} onClick={() => apply(asker.step(-1))}>‹</Button>
          <span className="small muted" data-testid="draft-step">draft {asker.at + 1} of {asker.answers.length}</span>
          <Button variant="ghost" aria-label="A later draft" disabled={asker.busy || asker.at >= asker.answers.length - 1} onClick={() => apply(asker.step(1))}>›</Button>
        </>}
      </span>
      <p className="small dash-draft-said" role="status">
        {asker.busy ? <span className="muted">Answering: the lowest rung that can answer first (a rule, a page kept before, then AI), each panel run and checked…</span>
          : asker.error ? <span>{asker.error}</span>
          : cur ? <span className="muted">{answerWords(cur)} Shown unsaved: Save keeps it, Cancel drops it.</span>
          : <span className="muted">Say what you are facing and what you want to know: a plan, then the panels that answer it, are drafted here, unsaved.</span>}
        {!asker.busy && cur?.session && <> <AppLink to={itemHref(cur.session)}>Its session</AppLink>.</>}
      </p>
      {hint && !cur && <p className="small muted dash-draft-hint">From the query ({hint.source}): <code>{hint.query}</code></p>}
      {!asker.busy && cur?.plan && (
        <details open className="dash-draft-plan" data-testid="draft-plan">
          <summary>The plan</summary>
          {cur.plan.problem && <p>{cur.plan.problem}</p>}
          {cur.plan.glance.length > 0 && <><p className="small muted">At a glance, in order</p>
            <ol>{cur.plan.glance.map((t, i) => <li key={i}>{t}</li>)}</ol></>}
          {cur.plan.panels.length > 0 && <><p className="small muted">The panels</p>
            <ol>{cur.plan.panels.map((t, i) => <li key={i}>{t}</li>)}</ol></>}
        </details>)}
      {!asker.busy && cur?.tried && cur.tried.length > 0 && (
        <details className="dash-draft-tried" data-testid="draft-tried">
          <summary>Tried: {cur.tried.length} {cur.tried.length === 1 ? "query" : "queries"}, {cur.tried.filter((x) => x.kept).length} kept</summary>
          <DataTable<Tried> caption="The queries the drafter tried" className="sub" rows={cur.tried} rowKey={(_, i) => String(i)}
            columns={[
              { key: "query", header: "query", render: (x) => (onTried
                ? <button type="button" className="dash-tried-query" title="Put it in the query box above"
                    onClick={() => onTried(x.source, x.query)}><code>{x.query}</code></button>
                : <code>{x.query}</code>) },
              { key: "shape", header: "its answer", className: "muted", render: (x) => `${x.shape}${x.size ? `, ${x.size}` : ""}` },
              { key: "why", header: "kept?", render: (x) => (x.kept ? `kept: ${x.why}`
                : <span className="muted">{x.shape === "slice" ? x.why : `dropped: ${x.why}`}</span>) },
            ]} />
        </details>)}
    </div>
  );

  const row: RowEditing = {
    fold: (id) => change((ps) => ps.map((x) => (x.id === id ? (x.collapsed ? (({ collapsed: _, ...r }) => r)(x) : { ...x, collapsed: true }) : x))),
    head: (mark) => {
      const id = mark.id!, t = titleOf(mark);
      return (
        <>
          <button type="button" className="dash-grab" data-arrange={id} aria-label={`Arrange row ${t}`}
            aria-keyshortcuts="ArrowUp ArrowDown" title="Drag to move the row and its panels. Arrow keys: earlier or later"
            onPointerDown={grabRow(id)} onKeyDown={keyedRow(id)}>⠿</button>
          <input className="dash-row-input" aria-label="Row title" data-arrange={`${id}:title`} value={mark.title || ""}
            title="Its title: words, or a template of its repeat's columns, like Goal: {name}"
            onChange={(e) => { const v = e.target.value; change((ps) => ps.map((x) => (x.id === id ? { ...x, title: v } : x))); }} />
          <span className="dash-panel-tools">
            <Button variant="ghost" onClick={() => change((ps) => rowRemoved(ps, id))} aria-label={`Remove row ${t}`}
              title="Take the row out; its panels stay, in no row">Remove row</Button>
          </span>
        </>
      );
    },
  };

  return {
    editing,
    row,
    // while editing, a quiet panel is drawn too, so it can be moved, changed or removed
    panels: shown.map((d) => filled(scoped(editing && d.quiet ? { ...d, quiet: undefined } : d, base?.scope), bound)),
    bar: <>{bar}{error && <ErrorNote error={error} />}</>,
    tools,
    dialog: open && <PanelEditor def={open.def} adding={open.adding} bind={bound} onSave={put} onCancel={() => setOpen(null)}
      onCopy={(d) => change((ps) => [...ps, { ...d, id: fresh().id }])} />,   // a compiled query, a panel of its own
    begin,
    variables: base?.variables,
    scope: base?.scope,
    baseQuery: (base as { base?: Record<string, unknown> } | null | undefined)?.base,
    purpose: (base as { purpose?: string } | null | undefined)?.purpose,
    drafting,
    area,
    arranging: editing && <>
      {drop && <div className="dash-drop" style={drop} aria-hidden="true" />}
      <p className="sr-only" aria-live="polite">{said}</p>
      {screen && screen.all > 0 && <p className="muted small dash-density" data-testid="first-screen">
        first screen: {screen.questions.length ? `question${screen.questions.length === 1 ? "" : "s"} ${andWords(screen.questions.map(String))} whole, ` : ""}
        {screen.first} {screen.first === 1 ? "panel" : "panels"}{screen.questions.length ? "" : " whole"} · {screen.all} {screen.all === 1 ? "panel" : "panels"} in all
        {screen.all > 12 ? " (more than twelve: a second page?)" : ""}</p>}
    </>,
    dragIn,
    putIn,
    replace,
    find: (id) => latest.current.find((x) => x.id === id),
  };
}

/** The dashboard's variables some panel's query reads (`$NAME`; SQL's `:NAME`): a choice of one is a step Back undoes. */
function readNames(panels: PanelDef[], names: string[]): string[] {
  const out = new Set<string>();
  for (const d of panels) {
    for (const e of [d.query, d.queries].flatMap((q) => (Array.isArray(q) ? q : q ? [q] : [])) as Record<string, unknown>[]) {
      if (!e || typeof e !== "object") continue;
      for (const src of ["model", "sql", "promql", "events"]) if (typeof e[src] === "string") named(e[src], names, src).forEach((n) => out.add(n));
    }
  }
  return [...out];
}

/** A panel whose model query starts with `scope` (or `scope except A`) with it written out as the page's steps, before
 *  its `$WORD`s are filled (so the scope's `$item` is the page's); `except` kept on it, for its head's words. */
function scoped(d: PanelDef, steps?: ScopeSteps): PanelDef {
  if (!steps || !Object.keys(steps).length) return d;
  let except: string[] = [];
  const one = (e: unknown) => {
    if (!e || typeof e !== "object" || Array.isArray(e) || typeof (e as { model?: unknown }).model !== "string") return e;
    const text = (e as { model: string }).model;
    except = [...except, ...exceptedOf(text)];
    return { ...(e as object), model: expandScope(text, steps) };
  };
  const q = (v: unknown) => (Array.isArray(v) ? v.map(one) : one(v));
  const out = { ...d, ...(d.query != null ? { query: q(d.query) } : {}), ...(d.queries != null ? { queries: q(d.queries) } : {}) } as PanelDef;
  return except.length ? ({ ...out, except } as PanelDef) : out;
}

/** The page's line (a prototype of the design panel's parent query: scratchpad p-pqdesign/synthesis.md): what the
 *  page is narrowed to now, said once under its head, each choice with × to let it go (Back undoes it too); "its whole
 *  life" when nothing is chosen. Drawn only on a page with a scope. */
function ScopeLine() {
  const s = useScope();
  if (!Object.keys(s.steps).length) return null;
  const said = chosenSaid(s);
  return (
    <p className="dash-scope small" data-scope-line>
      {said.length ? <><span className="muted">narrowed to </span>{said.map((x, i) => (
        <span key={x.key} className="panel-chosen" data-chosen={x.key}>{i ? <span className="muted"> · </span> : null}{x.words}{" "}
          <Button variant="ghost" title="Let it go" aria-label={`Let ${x.words} go`} onClick={x.go}>×</Button></span>))}</>
        : <span className="muted">its whole life: drag across a time chart to narrow it, click a lane to choose</span>}
    </p>
  );
}

/** The dashboard's top row: a choice for each variable whose values a query lists (one set only by a panel's click,
 *  values: none, has none), kept in the address; its first choice lets it go to its default. A variable with no value
 *  chosen filters nothing: its first choice says "All" (or "Latest"), never "None". Drawn under the page's head. */
function VariablesRow() {
  const s = useScope();
  const listed = listedVariables(s.declared);
  if (!listed.length) return null;
  return (
    <div className="dash-vars" role="group" aria-label="This dashboard's variables">
      {listed.map(([name, v]) => {
        const values = s.options(name) || [];
        const chosen = s.chosen(name);
        const first = v.default === "all" ? "All" : v.default === "latest" ? "Latest" : v.default === "first" ? "First" : v.default === "none" ? "All" : v.default;
        return (
          <label key={name} className="dash-var small">
            <span className="muted">{v.title || name}</span>
            <Select aria-label={v.title || name} data-variable={name} value={chosen ?? ""}
              onChange={(e) => s.set(name, e.target.value === "" ? null : e.target.value)}
              options={[{ value: "", label: first }, ...values.filter((x) => x !== v.default).map((x) => ({ value: x, label: x })),
                ...(chosen != null && !values.includes(chosen) ? [{ value: chosen, label: chosen }] : [])]} />
          </label>
        );
      })}
    </div>
  );
}

/** A dashboard drawn where it is, editable there: its panels on the grid, the editing bar given to the page (`head`:
 *  where the page puts it, its heading's actions), a panel's own buttons beside the page's (`tools`). `decorate`
 *  gives a drawn panel what the page hands it (a click, the address's choices); `only` leaves out a panel the page
 *  does not draw now (never while editing). */
/** An address's `#ID` (story 14: the side panel's *Now*, *Its runs*, *Open its chat*) scrolls the page to the panel of
 *  that id once it is drawn: looked for until it is there, a few seconds at most (its answer may still be coming). */
function usePanelAnchor() {
  const { hash, pathname } = useLocation();
  useEffect(() => {
    const id = decodeURIComponent(hash.replace(/^#/, ""));
    if (!id || !/^[\w.-]+$/.test(id)) return;
    let tries = 0;
    const t = window.setInterval(() => {
      const el = document.querySelector(`article[data-panel="${id}"]`);
      if (el || ++tries > 40) {
        window.clearInterval(t);
        el?.scrollIntoView?.({ block: "start" });
      }
    }, 150);
    return () => window.clearInterval(t);
  }, [hash, pathname]);
}

export function EditableDashboard({ ed, every, refreshKey, tools, decorate, only, empty }: {
  ed: Editing; every?: number | null; refreshKey?: unknown; tools?: (def: PanelDef) => ReactNode;
  decorate?: (def: PanelDef) => PanelDef; only?: (def: PanelDef) => boolean; empty?: ReactNode;
}) {
  const [q] = useSearchParams();
  usePanelAnchor();
  // a panel that says which views it shows (`views:`, beside the address's diagram) is drawn for those alone
  const panels = ed.panels.filter((d) => ed.editing || ((!only || only(d)) && shownFor(d.views, q)))
    .map((d) => (decorate ? decorate(d) : d));
  // every page is laid out by the solver (the owner, 2026-12-06: "i think we should just always use the solver, we dont
  // need a config anymore"): its YAML's rows, sizes and order are preferences it weighs. While editing, the page is
  // the YAML itself, its preferences arranged by hand on the grid.
  const lead = listedVariables(ed.variables).length || ed.scope
    ? <>{listedVariables(ed.variables).length ? <VariablesRow /> : null}<ScopeLine /></> : undefined;
  if (!ed.editing) {
    return (
      <>
        <SolvedDashboard key={JSON.stringify(panels.map((d) => [d.id, d.panel ?? d.kind, d.query, d.inRow]))} panels={panels} variables={ed.variables} scope={ed.scope} read={readNames(ed.panels, Object.keys(ed.variables || {}))}
          base={ed.baseQuery} purpose={ed.purpose} every={every} refreshKey={refreshKey}
          tools={tools ? (def) => <>{tools(def)}{ed.tools(def)}</> : undefined} lead={lead} />
        {ed.dialog}
      </>
    );
  }
  return (
    <DashboardScope variables={ed.variables} scope={ed.scope} read={readNames(ed.panels, Object.keys(ed.variables || {}))}>
      {ed.drafting}
      {ed.editing && !panels.length && (empty ?? <Note>No panels yet: Add panel.</Note>)}
      <div className={ed.editing ? "dash-arrange is-editing" : "dash-arrange"} ref={ed.area}>
        {/* (while editing, its panels are a preview: a send box in one sends nothing) */}
        <Previewing.Provider value={ed.editing}><DashboardView panels={panels} every={every} refreshKey={refreshKey} row={ed.editing ? ed.row : undefined}
          lead={lead} tools={(def) => <>{tools?.(def)}{ed.tools(def)}</>} /></Previewing.Provider>
        {ed.arranging}
      </div>
      {ed.dialog}
    </DashboardScope>
  );
}
