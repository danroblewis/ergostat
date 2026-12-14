import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ErrorNote, Page } from "../../components";
import { Contained } from "../../components/Contained";
import { EditableDashboard, useEditing } from "../../components/panels/EditableDashboard";
import { SharedAnswers } from "../../components/panels/shared";
import type { PanelDef } from "../../components/panels/types";
import { usePanelApi } from "../../components/panels/usePanelApi";
import { apiSend } from "../../lib/api";
import { draftKey, keptDrop, keptGet, keptSet, stepsKey } from "../../lib/kept";
import { usePage } from "../../state/design";
import { starter, useTry } from "./DefinitionEditor";
import { Workbench, WorkbenchYaml } from "./workbench/Workbench";

/* /MATERIALIZATION, a dashboard made in advance (kindpage.js), all panels: what it is (a document of its readings: its name, the
   page's heading, its id pattern, count, description and system), its graph of states (a graph of `materialization P | moves |
   as graph`: a state chosen sets the variable state, var-state=, which filters the list), Now (a Time chart of `states | show stage, items | as series`, stacked, saying how many finished in the window and
   how long they took, with a link to its process map), In the
   model (materialization-model: what counts it, the goals and loops it is in), and its items (a table of `materialization
   $materialization | items | where state = $state | ...`: a page at a time, searched and sorted by the source, its choices
   in the address as the table keeps them). The page asks its frame's answers once and hands them to its panels. Every
   choice is in the address: var-state= (or state=, read as it), q=, finished=show, sort=, page=, size=. Edited in place, it is saved as the materialization's list dashboard (`dashboards: list:`, in the file the
   materialization is defined in), drawn at /MATERIALIZATION in place of this one.

   Editing also edits the materialization's definition in the workbench (workbench/Workbench.tsx: query, kinds of event,
   mapping, review; the YAML at the very bottom of the page, below its panels), the draft tried on the record as it changes (DefinitionEditor.tsx), the
   page's panels drawing the draft's items (draft=ID) meanwhile; Save writes the definition into the model
   (POST /api/materializations/save) and then the list dashboard if its panels changed; Cancel forgets both. A new
   materialization (the nav bar's + after the materializations, `creating`) opens here in edit mode with a starting definition. */

/** A panel whose model queries are about this materialization (`materialization $materialization`, its name, or `$slice`: this page's
 *  slice is the materialization, docs/proposals/model-algebra.md 12.6), each asked of the
 *  draft while it is edited (`draft` beside the query: its graph of states, its states over time, its stays draw the
 *  draft's states and moves, not the recorded ones; the owner, 2026-11-29: "the draft's states"). Others as they are. */
function drafted(d: PanelDef, materialization: string, draft: string): PanelDef {
  const name = materialization.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const about = new RegExp(`\\bmaterialization\\s+(\\$materialization|${name})(?![\\w.-])|\\$slice\\b`);
  const one = (e: any) => (e && typeof e === "object" && typeof e.model === "string" && about.test(e.model) ? { ...e, draft } : e);
  const q = d.query;
  const query = Array.isArray(q) ? q.map(one) : one(q);
  const queries = Array.isArray(d.queries) ? d.queries.map((e: any) => (e?.source === "model" && about.test(String(e.text || "")) ? { ...e, draft } : e)) : d.queries;
  return query === q && queries === d.queries ? d : { ...d, query, queries };
}

export default function MaterializationPage({ materialization, system = "", creating = false, onCreated, onCancel, proposed }: {
  materialization: string; system?: string; creating?: boolean; onCreated?: () => void; onCancel?: () => void;
  /** a drafted definition a model change proposes (/?workbench=NAME&proposal=ID): opened in the workbench, to edit */
  proposed?: string;
}) {
  const [q, setQ] = useSearchParams();
  // the state chosen: the page's variable (var-state=), set by its graph's click; a link to the list in a state
  // (state=, lib/hrefs.ts) is read as that variable chosen
  useEffect(() => {
    const st = q.get("state");
    if (st) setQ((p) => { const n = new URLSearchParams(p); n.delete("state"); n.set("var-state", st); return n; }, { replace: true });
  }, [q, setQ]);
  const [saved, setSaved] = useState(0);                  // asked again once a save is written
  const [text, setText] = useState<string | null>(null);  // the definition while editing
  const [was, setWas] = useState<string | null>(null);    // as it was when editing began

  const set = (changes: Record<string, string | null>, keepPage = false) =>
    setQ((p) => {
      const n = new URLSearchParams(p);
      for (const [k, v] of Object.entries(changes)) { if (v) n.set(k, v); else n.delete(k); }
      if (!keepPage && !("page" in changes)) n.delete("page");   // a new filter or sort: page 1
      return n;
    }, { replace: true });

  const tried = useTry(materialization, text, system);
  const { def, level } = usePage("materialization", materialization);
  const base = useMemo(() => ({ title: "", panels: def.panels, variables: def.variables, ...(def.base ? { base: { model: def.base } } : {}) }), [def]);
  // Save, while editing, saves the materialization: its definition first, then its list's panels if they changed
  const saving = useMemo(() => ({ ...level, one: `Save the materialization (${materialization})` }), [level, materialization]);
  const ed = useEditing({
    base, target: { materialization, role: "list" }, bind: { materialization, system }, level: saving,
    before: async () => {
      if (text != null && (creating || text !== was)) {
        await apiSend("materializations/save", { name: materialization, yaml: text, system: system || undefined, new: creating || undefined });
      }
    },
    onDone: () => { forget(); setSaved((x) => x + 1); if (creating) onCreated?.(); },
    onCancel: () => { forget(); if (creating) onCancel?.(); },
  });
  // the draft kept in the browser while editing (lib/kept.ts), so that a reload, a remount or another tab loses no
  // work: restored when the page opens again, forgotten on Save or Cancel
  const kk = draftKey(system, materialization);
  const forget = () => keptDrop(kk, stepsKey(system, materialization));
  const fp = usePanelApi<any>(`materializations/${encodeURIComponent(materialization)}`, {}, 30000, saved);
  useEffect(() => { if ((creating || proposed != null || keptGet(kk)) && !ed.editing) ed.begin(); }, [creating, proposed]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                                       // editing: the definition as written (a new one: a start)
    if (!ed.editing) { setText(null); setWas(null); return; }
    if (text != null) return;
    if (proposed != null) {                               // the draft proposed, against the definition as written
      if (!creating && !fp.data && !fp.error) return;
      setText(proposed);
      setWas(creating || fp.error ? "" : (fp.data?.yaml ?? ""));
      return;
    }
    const kept = keptGet<{ text: string; was: string }>(kk);
    if (kept && typeof kept.text === "string") { setText(kept.text); setWas(typeof kept.was === "string" ? kept.was : kept.text); return; }
    const t = creating || fp.error ? starter(materialization) : fp.data ? (fp.data.yaml ?? null) : null;
    if (t != null) { setText(t); setWas(t); }
  }, [ed.editing, fp.data, fp.error]);                    // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!ed.editing || text == null) return;
    if (creating || text !== was) keptSet(kk, { text, was }); else keptDrop(kk);
  }, [text, was]);                                        // eslint-disable-line react-hooks/exhaustive-deps
  // an unsaved draft (a new materialization, or a definition changed) asks before the page is left or reloaded: it is kept
  // in the browser all the same (lib/kept.ts), and opened again here
  const unsaved = ed.editing && text != null && (creating || text !== was);
  useEffect(() => {
    if (!unsaved) return;
    const ask = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [unsaved]);
  const problems = useMemo(() => (tried.report && !tried.report.ok ? tried.report.errors : tried.report ? [] : undefined), [tried.report]);
  const draft: string | undefined = ed.editing && tried.report?.ok ? tried.report.draft : undefined;

  const decorate = (d0: PanelDef): PanelDef => {
    const d = draft ? drafted(d0, materialization, draft) : d0;
    const mine = d.materialization === materialization && draft ? { ...d, draft } : d;
    return mine;
  };
  // (the materialization's frame: whether the model has it, and its answer shared)
  const asked = { materialization, n: 1, shown: 1, draft };
  const items = usePanelApi<any>("items", asked, 5000, saved);
  const fpAsked = draft ? { draft } : {};
  const fpShown = usePanelApi<any>(draft ? `materializations/${encodeURIComponent(materialization)}` : null, fpAsked, 30000);
  const k = items.data?.materializations?.find((x: any) => x.name === materialization);

  return (
    <div className="page materialization-page">
      {k ? null : items.error && !creating ? (
        <Page title={materialization}><ErrorNote error={items.error} /></Page>
      ) : (
        <h1>{materialization}{creating && <span className="muted small"> (new: not in the model until it is saved)</span>}</h1>
      )}
      {ed.bar && <div className="page-edit">{ed.bar}</div>}
      {ed.editing && text != null && (
        <Contained label="The workbench">
          <Workbench name={materialization} system={system} text={text} creating={creating}
            setText={(v) => setText((p) => (typeof v === "function" ? (p == null ? p : v(p)) : v))}
            />
        </Contained>
      )}
      <SharedAnswers answers={[
        { path: "items", params: asked, state: items },
        { path: `materializations/${encodeURIComponent(materialization)}`, params: fpAsked, state: draft ? fpShown : fp },
      ]}>
        <EditableDashboard ed={ed} decorate={decorate} />
      </SharedAnswers>
      {ed.editing && text != null && <WorkbenchYaml text={text} setText={(t) => setText(t)} problems={problems} />}
    </div>
  );
}
