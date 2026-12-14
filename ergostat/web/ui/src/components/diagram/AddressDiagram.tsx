import { useCallback, useMemo } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { diagramHref } from "../../lib/hrefs";
import { useStatus } from "../../state/status";
import { useDetail } from "../Detail";
import { Menu } from "../Menu";
import { Segmented } from "../controls";
import { Tabs } from "../ui";
import { GRAPH_EVERY, graphParams, viewOf } from "./address";
import { modelFromAddress } from "./model";
import { useModelAnswer } from "./useModelAnswer";
import { DiagramCanvas } from "./DiagramCanvas";
import { usePartPanels } from "./PartDetail";
import { graphOf, type ViewKey } from "./useLayout";

/* The diagram whose choices are the page's address (a diagram panel with `controls: true`; the Diagrams page's own,
   diagram.js's pageDiagram): one control system, drawn three ways (Dynamics, Blocks, Process), its controls drawn over
   it (the view's tabs, the system drawn, the crumbs, the Process view's nodes, numbers and paths, around and the
   subset with their ×, open or close every system), every choice kept in the address (?view=, open=, around=, item=,
   materialization=; the Process view's materializations=, by=, paths=, show=), asked again every 2.5 s; going into a system goes
   to its Diagrams; a click on a part opens its detail beside the page (PartDetail.tsx: the app's detail, not a panel).
   The panels that read the same diagram (legend, feedback-loops, control-loops, diagram-materializations, with `views:`)
   ask the same graph (graphParams), so a page that asks it once (SharedAnswers) hands it to all of them. */

export const VIEWS: { key: ViewKey; label: React.ReactNode; title: string }[] = [
  { key: "dynamics", label: <>Dynamics<span className="what"> · what is</span></>, title: "The stock-and-flow diagram, as system dynamics draws it" },
  { key: "blocks", label: <>Blocks<span className="what"> · what is controlled</span></>, title: "The control system as a block diagram" },
  { key: "process", label: <>Process<span className="what"> · what happened</span></>, title: "The process map: how items really moved, from the record" },
];
const KEEP = ["view", "around", "open", "item", "materialization", "materializations", "by", "paths", "show", "window", "at"];

export function AddressDiagram({ system = "" }: { system?: string }) {
  const [q, setQ] = useSearchParams();
  const navigate = useNavigate();
  const view = viewOf(q);
  const around = q.get("around") || "";
  const params = graphParams(view, system, q);
  const item = String(params.item), materialization = String(params.materialization);
  const show = q.get("show") || "";
  const { status } = useStatus();
  const detail = useDetail();

  const go = useCallback((over: Record<string, string>) => {
    setQ((p) => {
      const n = new URLSearchParams();
      for (const k of KEEP) { const v = p.get(k); if (v) n.set(k, v); }
      for (const [k, v] of Object.entries(over)) { if (v) n.set(k, v); else n.delete(k); }
      if (n.get("view") === "dynamics") n.delete("view");
      return n;
    });
  }, [setQ]);

  // the address read as the model query it is (model.ts), asked of /api/query; the Process view's own choices (by,
  // paths) are its drawing's, sent beside it
  const asked = modelFromAddress(view, q);
  const vars = { ...asked.vars, ...(view === "process" ? Object.fromEntries(["by", "paths"].filter((k) => q.get(k)).map((k) => [k, [q.get(k)!]])) : {}) };
  const st = useModelAnswer("address-diagram", asked.text, { system }, vars, GRAPH_EVERY);
  const g = graphOf(view, st.data);

  const toggleSystem = useCallback((name: string) => {
    const now = new Set<string>(g?.open || []);
    if (now.has(name)) { now.delete(name); for (const [k, v] of Object.entries<any>(g?.tree || {})) if (v.within === name) now.delete(k); }
    else now.add(name);
    go({ open: [...now].join(",") || "-" });
  }, [g, go]);
  const drill = useCallback((name: string) => {        // into a system: its own Diagrams, in this view
    const keep = new URLSearchParams();
    for (const k of ["window", "at"]) { const v = q.get(k); if (v) keep.set(k, v); }
    const to = diagramHref({ system: name, view });
    navigate(keep.size ? `${to}${to.includes("?") ? "&" : "?"}${keep}` : to);
  }, [navigate, view, q]);
  const sysActs = useMemo(() => ({ toggleSystem, drill }), [toggleSystem, drill]);
  const pick = usePartPanels(g, view, sysActs);

  // the system picker as the tree it is: each system under the one it is within
  const tree: Record<string, any> = g?.tree || {};
  const sysOptions = useMemo(() => {
    const out: { value: string; label: string }[] = [{ value: "", label: "Everything" }];
    const names = Object.keys(tree).length ? null : (status?.systems || []);
    if (names) return [...out, ...names.map((x: string) => ({ value: x, label: x }))];
    const add = (p: string | null, depth: number) => {
      for (const x of Object.keys(tree).filter((k) => (tree[k].within || null) === p).sort()) { out.push({ value: x, label: "  ".repeat(depth) + x }); add(x, depth + 1); }
    };
    add(null, 0);
    return out;
  }, [JSON.stringify(tree), status?.systems]); // eslint-disable-line react-hooks/exhaustive-deps
  const crumbs: string[] = [];
  for (let x: string | undefined = system; x; x = tree[x]?.within) crumbs.unshift(x);

  const caption = `${view === "dynamics" ? "Stock-and-flow diagram (system dynamics)" : view === "blocks" ? "Block diagram (control)" : "Process map (from the record)"} · ${status?.name || ""}${system ? ` · ${system}` : ""}`;
  const file = `${status?.name || "ergostat"}-${system || "all"}-${view}.svg`;

  return (
    <div className="diagram-addressed">
      <DiagramCanvas g={g} view={view} show={show} acts={{ pick, toggleSystem, drill, sel: detail.key }}
        scope={`${view}|${system}|${around}|${item}|${materialization}`}
        labelledBy="diagram-caption" file={file} onBackground={detail.close}
        waiting={st.error ? <>{st.error}</> : "Loading…"}>
        <div className="toolbar">
          <Tabs label="View" tabs={VIEWS} value={view} onChange={(v) => go({ view: v })} />
          <span className="sep" />
          <select title="The system drawn" aria-label="System" value={system} onChange={(ev) => drill(ev.target.value)}>
            {sysOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
          {crumbs.length > 0 && (
            <span className="crumbs">
              <a href="#" onClick={(ev) => { ev.preventDefault(); drill(""); }}>Everything</a>
              {crumbs.map((x, i) => <span key={x}> › {i < crumbs.length - 1 ? <a href="#" onClick={(ev) => { ev.preventDefault(); drill(x); }}>{x}</a> : <b>{x}</b>}</span>)}
            </span>
          )}
          {view === "process" && (
            <>
              <span className="sep" />
              <Segmented label="Nodes" value={q.get("by") || g?.by || ""} onChange={(b) => go({ by: b })}
                options={[{ value: "states", label: "States" }, { value: "events", label: "Events" }]} />
              <span className="sep" />
              <Segmented label="Numbers" value={show === "times" ? "times" : ""} onChange={(v) => go({ show: v })}
                options={[{ value: "", label: "Counts" }, { value: "times", label: "Times" }]} />
              <span className="sep" />
              <input type="range" min={0} max={100} step={5} className="pm-paths" aria-label="Paths shown" defaultValue={q.get("paths") || "0"}
                title="Hide lines rarer than this share of their kind's most frequent"
                onMouseUp={(ev) => go({ paths: (ev.target as HTMLInputElement).value === "0" ? "" : (ev.target as HTMLInputElement).value })} />
              <span className="muted small pm-paths-word">paths ≥ {q.get("paths") || 0}%</span>
            </>
          )}
          {around && <span className="around">around <b>{around}</b> <button type="button" className="ghost" aria-label="Clear" onClick={() => go({ around: "" })}>×</button></span>}
          {(item || materialization) && (
            <span className="around subset">{item ? <>what <b>{item}</b> passed through </> : <>what every <b>{materialization}</b> touches </>}
              <button type="button" className="ghost" aria-label="Clear" onClick={() => go({ item: "", materialization: "" })}>×</button></span>
          )}
          {view !== "process" && (
            <Menu label="⋯" className="dots" title="More: open or close every system">
              <Menu.Item onSelect={() => go({ open: "*" })}>Open all systems</Menu.Item>
              <Menu.Item onSelect={() => go({ open: "-" })}>Close all systems</Menu.Item>
            </Menu>
          )}
          <h1 id="diagram-caption" className="caption" title={caption}>{caption}</h1>
        </div>
      </DiagramCanvas>
    </div>
  );
}
export default AddressDiagram;
