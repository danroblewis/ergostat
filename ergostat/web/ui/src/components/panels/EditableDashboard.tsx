import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent as ReactPointerEvent, type ReactNode, type RefObject } from "react";
import { useSearchParams } from "react-router-dom";
import { shownFor } from "../diagram/address";
import { apiSend, isPublic } from "../../lib/api";
import { dropAt, heightened, nearestTall, nearestWidth, placed, stepped, widened, widthOf, WIDTH_WORDS } from "../../lib/arrange";
import { useDashboards } from "../../state/dashboards";
import { DashboardScope, useScope, type Variables } from "../../state/variables";
import { Button, ErrorNote, Note, Select } from "../ui";
import { DashboardView } from "./DashboardView";
import { PanelEditor } from "./editor/PanelEditor";
import { filled } from "./normalize";
import type { DashboardDef, PanelDef } from "./types";

/* Every page that is a dashboard is edited where it is drawn (SPEC §4f, *Editing in place*): Edit, then move, remove,
   add a panel and edit its settings; Save writes it into the model's YAML where it belongs, at once (the owner saving
   is the owner accepting: POST /api/dashboards/save, numbers/display.py save); Cancel forgets the edit; Reset to
   ergostat's takes a saved one out (POST /api/dashboards/reset), so ergostat's own is drawn there again.

   Where it is saved (``target``): a projection's own list or show ({projection, role}: under the projection's
   `dashboards:`, in the file it is defined in), or a dashboard under `dashboards:` by its name (a declared one where it
   is; a system's Overview, Goals, Agents and Events as `overview`, `goals`, `agents`, `events` of that `system`, in its
   file; an agent's page as the `page: agent` dashboard; a new one, named when it is saved, with `nav: true`, in the
   system whose nav bar made it).

   Arranged where it is drawn: while editing, each panel's title row has a handle (drag it to move the panel; the
   place it would go is a hairline in the accent) and its right and bottom edges can be dragged to the grid's widths
   and heights (lib/arrange.ts), each snapping to the nearest. The handle takes the keyboard too: the arrow keys move
   the panel earlier or later, shift and an arrow key make it narrower, wider, shorter or taller. Each changes the
   draft as the panel editor's Size would, so Save writes it the same way and Cancel forgets it. */

export type SaveTarget =
  | { projection: string; role: "list" | "show" }
  | { name: string; page?: string | null; nav?: string | boolean | null; new?: boolean;
      /** the system it is saved for ("" or none: the top level, the main file) */
      system?: string };

const NAME = /^[a-z][a-z0-9-]{0,63}$/;

const titleOf = (d: PanelDef | undefined) => (d ? d.title || d.panel : "");
const sizeSaid = (d: PanelDef) => `${titleOf(d)}: ${WIDTH_WORDS[widthOf(d)]}${d.tall ? ", taller" : ""}`;

export { filled };

/** A panel as it is saved: its declaration alone (the page's id, its handlers and what it chose are the page's). */
const plainOf = (d: PanelDef) => Object.fromEntries(Object.entries(d)
  .filter(([k, v]) => k !== "id" && k !== "selected" && typeof v !== "function" && v !== undefined)) as PanelDef;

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
  /** the panel editor, when a panel is being edited or added */
  dialog: ReactNode;
  /** start editing (as the Edit control does) */
  begin: () => void;
  /** its variables, chosen in its top row (state/variables.tsx) */
  variables?: Variables;
  /** where the panels are drawn while they are arranged (the drop line is drawn in it), and that line */
  area: RefObject<HTMLDivElement>;
  arranging: ReactNode;
};

/** Editing a dashboard where it is drawn. `base`: what is drawn when nothing is being edited (its panels as declared,
 *  `$WORD`s and all); `saved`: it is the model's own, and ergostat has a page of its own there (so it can be reset);
 *  `start`: editing from the first (a new dashboard); `onDone`: after a save or a reset, with the name it was saved
 *  under. With no `target` (or on a public, read-only name) nothing is editable. `before`: what Save writes first (a
 *  projection's definition, edited beside its list); with it, the dashboard is saved only when its panels changed. */
export function useEditing({ base, target, saved = false, bind, start = false, onDone, onCancel, before }: {
  base: DashboardDef | null; target: SaveTarget | null; saved?: boolean; bind?: Record<string, string>; start?: boolean;
  onDone?: (name: string, reset: boolean) => void; onCancel?: () => void; before?: () => Promise<void>;
}): Editing {
  const { refresh } = useDashboards();
  const [draft, setDraft] = useState<PanelDef[] | null>(start ? [] : null);
  const [open, setOpen] = useState<{ def: PanelDef; adding: boolean } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const editable = !!target && !isPublic();
  const editing = editable && draft != null;
  const shown = editing ? draft! : withIds(base?.panels || []);
  const isNew = !!target && "name" in target && !!target.new;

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

  const begin = () => { setDraft(withIds((base?.panels || []).map((d) => ({ ...d })))); setError(null); };
  const cancel = () => { setDraft(null); setOpen(null); setError(null); setDrop(null); setFocus(null); onCancel?.(); };
  const change = (f: (ps: PanelDef[]) => PanelDef[]) => setDraft((ps) => (ps ? f(ps) : ps));
  const one = (id: string, f: (d: PanelDef) => PanelDef) => change((ps) => {
    const i = ps.findIndex((x) => x.id === id);
    if (i < 0) return ps;
    const d = f(ps[i]);
    return d.size === ps[i].size && d.tall === ps[i].tall ? ps : ps.map((x, j) => (j === i ? d : x));
  });

  /** A panel's box on the page (its first copy, when it is repeated), found by its handle. */
  const boxOf = (id: string) => area.current?.querySelector(`[data-arrange="${CSS.escape(id)}"]`)?.closest<HTMLElement>(".panel") ?? null;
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
  const grab = (id: string) => (e: ReactPointerEvent<HTMLElement>) => {
    let before: string | null | undefined;
    follow(e, (ev) => {
      const at = area.current?.getBoundingClientRect();
      const rects = latest.current.filter((x) => x.id !== id)
        .map((x) => ({ id: x.id!, r: boxOf(x.id!)?.getBoundingClientRect() }))
        .filter((x): x is { id: string; r: DOMRect } => !!x.r);
      const got = at && dropAt(ev.clientX, ev.clientY, rects);
      if (!got || !at) return;
      before = got.before;
      const grid = area.current?.querySelector(".panel-grid");
      const gap = grid ? parseFloat(getComputedStyle(grid).columnGap) || 0 : 0;
      const atLeft = got.line.x === rects.find((x) => x.id === got.before)?.r.left;
      setDrop({ left: got.line.x - at.left + (atLeft ? -gap / 2 : gap / 2), top: got.line.top - at.top, height: got.line.height });
    }, (ok) => {
      setDrop(null);
      if (!ok || before === undefined) return;
      const list = placed(latest.current, id, before);
      change(() => list);
      setSaid(`${titleOf(list.find((x) => x.id === id))}: ${list.findIndex((x) => x.id === id) + 1} of ${list.length}`);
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
      const list = stepped(latest.current, id, k === "ArrowLeft" || k === "ArrowUp" ? -1 : 1);
      change(() => list);
      setSaid(`${titleOf(d)}: ${list.findIndex((x) => x.id === id) + 1} of ${list.length}`);
    }
  };
  const fresh = (): PanelDef => {
    let n = shown.length + 1;
    while (shown.some((x) => x.id === `p${n}`)) n++;
    return { panel: "query", id: `p${n}`, title: "", size: "m", form: "line", queries: [] };
  };
  const put = (def: PanelDef) => {
    change((ps) => (ps.some((x) => x.id === def.id) ? ps.map((x) => (x.id === def.id ? def : x)) : [...ps, def]));
    setOpen(null);
  };

  const send = async (reset: boolean) => {
    if (!target) return;
    setBusy(true);
    setError(null);
    const where = "name" in target
      ? { name: isNew ? name : target.name, page: target.page ?? undefined, new: isNew || undefined,
          system: target.system || undefined,
          nav: isNew ? true : target.nav === "" ? true : target.nav ?? undefined }
      : { projection: target.projection, role: target.role };
    const body = reset ? where : {
      ...where, title: isNew ? (name.charAt(0).toUpperCase() + name.slice(1)).replace(/-/g, " ") : base?.title || undefined,
      description: base?.description || undefined, since: base?.since ?? undefined, panels: (draft || []).map(plainOf),
      variables: base?.variables && Object.keys(base.variables).length ? base.variables : undefined,
    };
    try {
      if (!reset && before) {
        await before();
        const same = JSON.stringify((draft || []).map(plainOf)) === JSON.stringify(withIds(base?.panels || []).map(plainOf));
        if (same) {                                   // the panels as they were: only what `before` wrote
          setDraft(null);
          refresh();
          onDone?.(String(where.name || ""), false);
          return;
        }
      }
      const got = await apiSend<any>(`dashboards/${reset ? "reset" : "save"}`, body);
      setDraft(null);
      refresh();
      onDone?.(String(got?.dashboard || where.name || ""), reset);
    } catch (e) {
      setError(String((e as Error).message || e));
    } finally {
      setBusy(false);
    }
  };

  const bar = !editable ? null : !editing ? (
    <Button className="dash-edit" onClick={begin} title="Change this dashboard where it is drawn; Save writes it to the model">Edit</Button>
  ) : (
    <span className="dash-edit-bar" role="toolbar" aria-label="Editing this dashboard">
      <Button onClick={() => setOpen({ def: fresh(), adding: true })} disabled={shown.length >= 24}>Add panel</Button>
      {isNew && <label className="muted small">Name <input aria-label="Its name" value={name} placeholder="its address, /NAME"
        onChange={(e) => setName(e.target.value.toLowerCase())} /></label>}
      <Button className="primary" disabled={busy || !shown.length || (isNew && !NAME.test(name))} onClick={() => send(false)}
        title="Write it to the model's YAML, where it belongs">Save</Button>
      <Button disabled={busy} onClick={cancel}>Cancel</Button>
      {saved && <Button disabled={busy} onClick={() => send(true)}
        title="Take the saved dashboard out of the model's YAML: ergostat's own is drawn here again">Reset to ergostat's</Button>}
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
      </>
    );
  };

  return {
    editing,
    // while editing, a quiet panel is drawn too, so it can be moved, changed or removed
    panels: shown.map((d) => filled(editing && d.quiet ? { ...d, quiet: undefined } : d, bind)),
    bar: <>{bar}{error && <ErrorNote error={error} />}</>,
    tools,
    dialog: open && <PanelEditor def={open.def} adding={open.adding} bind={bind} onSave={put} onCancel={() => setOpen(null)}
      onCopy={(d) => change((ps) => [...ps, { ...d, id: fresh().id }])} />,   // a compiled query, a panel of its own
    begin,
    variables: base?.variables,
    area,
    arranging: editing && <>
      {drop && <div className="dash-drop" style={drop} aria-hidden="true" />}
      <p className="sr-only" aria-live="polite">{said}</p>
    </>,
  };
}

/** The dashboard's top row: a choice for each variable whose values a query lists (one set only by a panel's click,
 *  values: none, has none), kept in the address; "Any" lets it go to its default. */
function VariablesRow() {
  const s = useScope();
  const listed = Object.entries(s.declared).filter(([, v]) => v.values);
  if (!listed.length) return null;
  return (
    <div className="dash-vars" role="group" aria-label="This dashboard's variables">
      {listed.map(([name, v]) => {
        const values = s.options(name) || [];
        const chosen = s.chosen(name);
        const first = v.default === "all" ? "All" : v.default === "latest" ? "Latest" : v.default === "none" ? "None" : v.default;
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
export function EditableDashboard({ ed, every, refreshKey, tools, decorate, only, empty }: {
  ed: Editing; every?: number | null; refreshKey?: unknown; tools?: (def: PanelDef) => ReactNode;
  decorate?: (def: PanelDef) => PanelDef; only?: (def: PanelDef) => boolean; empty?: ReactNode;
}) {
  const [q] = useSearchParams();
  // a panel that says which views it shows (`views:`, beside the address's diagram) is drawn for those alone
  const panels = ed.panels.filter((d) => ed.editing || ((!only || only(d)) && shownFor(d.views, q)))
    .map((d) => (decorate ? decorate(d) : d));
  return (
    <DashboardScope variables={ed.variables}>
      {ed.editing && !panels.length && (empty ?? <Note>No panels yet: Add panel.</Note>)}
      <VariablesRow />
      <div className={ed.editing ? "dash-arrange is-editing" : "dash-arrange"} ref={ed.area}>
        <DashboardView panels={panels} every={every} refreshKey={refreshKey}
          tools={(def) => (ed.editing || tools ? <>{tools?.(def)}{ed.tools(def)}</> : undefined)} />
        {ed.arranging}
      </div>
      {ed.dialog}
    </DashboardScope>
  );
}
