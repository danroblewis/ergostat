import type { ReactNode } from "react";
import { Page } from "../../components";
import { EditableDashboard, useEditing, type PageLevel, type SaveTarget } from "../../components/panels/EditableDashboard";
import { SharedAnswers } from "../../components/panels/shared";
import type { PanelDef } from "../../components/panels/types";
import type { Variables } from "../../state/variables";
import { usePanelApi } from "../../components/panels/usePanelApi";
import { headed } from "../../lib/designs";

/* The page of one of ergostat's own objects that is also a thing of the model (a goal, an agent): its object's item
   page (`id`, of `materialization`: its summary, states over time, fields and history) with the thing's own panels, one
   dashboard made in advance (lib/designs: current.json's goal and agent). The item's answer is asked once and handed to
   its panels; with nothing recorded about it yet (a record pruned past its start), its item panels are left out and
   the thing's own are drawn. Edited in place, it is saved as the `page:` dashboard `target` names, drawn on every
   such page in place of this one. */

export function ObjectPage({ id, materialization, title, panels, variables, target, bind, every, className, decorate, only, level, investigate, base }: {
  id: string; materialization: string; title: ReactNode; panels: PanelDef[]; variables?: Variables; target: SaveTarget; bind: Record<string, string>;
  every?: number; className?: string; decorate?: (d: PanelDef) => PanelDef; only?: (d: PanelDef) => boolean; level?: PageLevel;
  /** Investigate with AI on this object (a goal's): its question answered with panels, unsaved */
  investigate?: boolean;
  /** the page's base query (the layout solver takes its candidates from it) */
  base?: string;
}) {
  const asked = { materialization };
  const item = usePanelApi<any>(`items/${encodeURIComponent(id)}`, asked, every ?? 4000);
  const ed = useEditing({ base: { title: "", panels, variables, ...(base ? { base: { model: base } } : {}) }, target, bind: { ...bind, item: id }, level,
    investigate: investigate ? id : undefined });
  const none = !!item.error && !item.data;
  return (
    <Page title={headed(panels) ? null : title} className={className}>
      <div className="page-edit">{ed.bar}</div>
      <SharedAnswers answers={[{ path: `items/${encodeURIComponent(id)}`, params: asked, state: item }]}>
        <EditableDashboard ed={ed} every={every} decorate={decorate}
          only={(d) => !(none && String(d.panel).startsWith("item-")) && (!only || only(d))} />
      </SharedAnswers>
    </Page>
  );
}
