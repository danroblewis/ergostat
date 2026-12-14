import { useEffect, useMemo, useRef, type MutableRefObject, type ReactNode } from "react";
import { Button, ErrorNote, Loading, Muted, Select } from "../../components";
import { targetOf, useDeclared } from "../../components/panels/Declared";
import { EditableDashboard, useEditing, type Editing, type PageLevel, type SaveTarget } from "../../components/panels/EditableDashboard";
import type { DashboardDef, PanelDef } from "../../components/panels/types";
import { dashboardOf } from "../../lib/designs";
import { dashboardHref, scopeHref } from "../../lib/hrefs";
import { useDashboards } from "../../state/dashboards";
import { useStatus } from "../../state/status";
import { usePage } from "../../state/design";
import { asDropped, choiceText, PAGES, sliceOfChoice, type CanvasApi, type CanvasChoice } from "./building";

/* The canvas (docs/stories/12-building-a-dashboard-on-the-query-page.md, G3): a dashboard of this system drawn below
   the Query page's box in edit mode, by the code that edits a dashboard where it is drawn (useEditing, EditableDashboard:
   SPEC 4f), with its own edit bar and Save at its levels. Which one: a select of this system's pages drawn from its
   design (its Overview, Goals, Agents: 12.8, their slice known) and the dashboards it declares, or a new one. A panel
   dropped from the box goes where the hairline is, at its kind's size; one whose query starts from the page's slice is
   written `$slice | …`. Each panel has Into the box, first in its tools: its query, kind and options put in the box
   above, Run redrawing it in its place. Save writes the panels in the new form (name:, the kind from the as). */

const PAGE_TITLES: Record<string, string> = { overview: "Overview", goals: "Goals", agents: "Agents" };

/** A canvas panel taken into the box: which one, on which dashboard, and the page's address its `$slice` reads. */
export interface Changing { id: string; title: string; on: string; slice?: string }

export function Canvas({ system, choice, onChoice, api, queued, onQueued, onIntoBox, onTried, onSlice, hint, onClose }: {
  system: string; choice: CanvasChoice; onChoice: (c: CanvasChoice) => void;
  /** set to what the canvas offers while it is open */
  api: MutableRefObject<CanvasApi | null>;
  /** panels to put at its end once it is editing (Put on the dashboard, Make a dashboard of this…) */
  queued: PanelDef[]; onQueued: () => void;
  onIntoBox: (def: PanelDef, c: Changing) => void;
  onTried: (source: string, query: string) => void;
  /** Open as a query: the page's slice put in the box, bare */
  onSlice: (slice: string) => void;
  hint?: { source: string; query: string };
  onClose: () => void;
}) {
  const { list } = useDashboards();
  const { status } = useStatus();
  const who = system || status?.name || "this project";
  const mine = (list || []).filter((d) => d.declared && !d.materialization && !d.page && (d.system || "") === system
    && !(PAGES as readonly string[]).includes(d.name.split(".").pop() || ""));
  const options = [
    ...PAGES.map((p) => ({ value: `page:${p}`, label: `${who} · ${PAGE_TITLES[p]}` })),
    ...mine.map((d) => ({ value: `dashboard:${d.name}`, label: `${d.title || d.name} (${d.name})` })),
    { value: "new", label: "A new dashboard…" },
  ];
  const common = { system, who, api, queued, onQueued, onIntoBox, onTried, onSlice, onChoice };
  const head = (
    <span className="query-canvas-choose">
      <label>Dashboard{" "}
        <Select aria-label="Dashboard" value={choiceText(choice)} options={options}
          onChange={(e) => { const v = e.target.value; onChoice(v === "new" ? { kind: "new" } : v.startsWith("page:")
            ? { kind: "page", page: v.slice(5) as "overview" } : { kind: "dashboard", name: v.slice(10) }); }} />
      </label>
      <Button variant="ghost" onClick={onClose} title="Close the dashboard: what is not saved is dropped">Close</Button>
    </span>
  );
  return (
    <section className="query-canvas" aria-label="The dashboard being built" data-testid="canvas">
      {choice.kind === "page" ? <PageCanvas key={`page:${choice.page}`} page={choice.page} head={head} {...common} />
        : choice.kind === "dashboard" ? <DeclaredCanvas key={`d:${choice.name}`} name={choice.name} head={head} {...common} />
        : <NewCanvas key="new" head={head} hint={hint} {...common} />}
    </section>
  );
}

type Common = {
  system: string; who: string; api: MutableRefObject<CanvasApi | null>; queued: PanelDef[]; onQueued: () => void;
  onIntoBox: (def: PanelDef, c: Changing) => void; onTried: (source: string, query: string) => void;
  onSlice: (slice: string) => void; onChoice: (c: CanvasChoice) => void; head: ReactNode;
};

/** A system's page drawn from its design (its Overview, Goals or Agents), saved as that page is (its levels). */
function PageCanvas({ page, ...c }: Common & { page: "overview" | "goals" | "agents" }) {
  const { list } = useDashboards();
  const own = (list || []).find((d) => d.declared && (d.system || "") === c.system && (d.name === page || d.name === `${c.system}.${page}`));
  if (own) return <DeclaredCanvas name={own.name} page={page} {...c} />;      // (the system's own, saved before)
  return <DesignedCanvas page={page} {...c} />;
}

function DesignedCanvas({ page, ...c }: Common & { page: "overview" | "goals" | "agents" }) {
  const { def, level } = usePage(page);
  const base = useMemo(() => dashboardOf(def), [def]);
  const address = scopeHref(c.system, page);
  return <Body base={base} target={{ name: page, system: c.system }} level={level} address={address}
    title={`${c.who} · ${PAGE_TITLES[page]}`} slice={sliceOfChoice({ kind: "page", page }, c.system)} {...c} />;
}

function DeclaredCanvas({ name, page, ...c }: Common & { name: string; page?: "overview" | "goals" | "agents" }) {
  const { d, error, refresh, materialization, role } = useDeclared(name);
  if (error) return <>{c.head}<ErrorNote error={error} /></>;
  if (!d) return <>{c.head}<Loading /></>;
  const level: PageLevel | undefined = page ? { page, from: `its own dashboard, ${name}`, own: false, system: c.system || undefined } : undefined;
  return <Body base={d} target={targetOf(name, d, materialization, role)} level={level} address={page ? scopeHref(c.system, page) : dashboardHref(name, c.system)}
    title={d.title || name} saved={!!page} onSaved={() => refresh()}
    slice={sliceOfChoice(page ? { kind: "page", page } : { kind: "dashboard", name }, c.system)} {...c} />;
}

function NewCanvas({ hint, ...c }: Common & { hint?: { source: string; query: string } }) {
  const base = useMemo(() => ({ title: "New dashboard", panels: [] }), []);
  return <Body base={base} target={{ name: "", new: true, system: c.system }} start hint={hint} title="a new dashboard" slice={null}
    onSaved={(name) => c.onChoice({ kind: "dashboard", name })} {...c} />;
}

function Body({ base, target, level, address, title, slice, saved = false, start = false, hint, onSaved, system, who: _who, api, queued, onQueued,
  onIntoBox, onTried, onSlice, head }: Common & {
  base: DashboardDef; target: SaveTarget; level?: PageLevel; address?: string; title: string; slice: string | null; saved?: boolean;
  start?: boolean; hint?: { source: string; query: string }; onSaved?: (name: string) => void;
}) {
  const bind = useMemo(() => ({ system, ...(address ? { slice: address } : {}) }), [system, address]);
  const ed: Editing = useEditing({ base, target, level, bind, saved, start, hint, drafting: !!hint, named: true, onTried,
    onDone: (name) => onSaved?.(name) });
  // editing from the first: the canvas is the dashboard being changed (after a Save it is drawn as saved, Edit beside it)
  const begun = useRef(start);
  useEffect(() => {
    if (begun.current) return;
    begun.current = true;
    ed.begin();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const dropped = (defs: PanelDef[]) => defs.map((d) => asDropped(d, slice, system));
  api.current = {
    dragIn: (make, e) => ed.dragIn(() => dropped(make()), e),
    putIn: (defs) => ed.putIn(dropped(defs)),
    replace: ed.replace,
  };
  useEffect(() => () => { api.current = null; }, [api]);
  useEffect(() => {                                  // what the page asked to put on it, once it is open
    if (!queued.length) return;
    ed.putIn(dropped(queued));
    onQueued();
  }, [queued]); // eslint-disable-line react-hooks/exhaustive-deps
  const into = (def: PanelDef) => {
    if (!ed.editing || !def.id) return null;
    const q = def.query as Record<string, unknown> | undefined;
    const one = q && !Array.isArray(q) && ["model", "sql", "promql", "events"].some((k) => typeof q[k] === "string")
      || (q && q.source === "events" && typeof q.text === "string");
    return (
      <Button variant="ghost" className="query-into" disabled={!one} aria-label={`Into the box: ${def.title || def.panel}`}
        title={one ? "Put its query, kind and options in the box above: Run redraws it here" : "Several queries or a preset: change it with Edit"}
        onClick={() => { const d = ed.find(def.id!); if (d) onIntoBox(d, { id: def.id!, title: d.title || d.panel, on: title, slice: address }); }}>Into the box</Button>
    );
  };
  return (
    <>
      <div className="query-canvas-head">
        {head}
        <span className="muted small">{ed.editing ? "editing: drag a panel here, or Put on the dashboard" : "saved"}</span>
        <span className="dash-actions">{ed.bar}</span>
      </div>
      {slice && (
        <p className="small query-canvas-slice" data-testid="canvas-slice">
          <Muted>this page's slice:</Muted> <code>{slice}</code>{" "}
          <Button variant="ghost" onClick={() => onSlice(slice)} title="Put it in the box, bare: its sections are the members to choose from">Open as a query</Button>
        </p>
      )}
      <EditableDashboard ed={ed} tools={into} />
    </>
  );
}
