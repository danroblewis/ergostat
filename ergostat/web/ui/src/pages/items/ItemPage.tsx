import { Page } from "../../components";
import { EditableDashboard, useEditing } from "../../components/panels/EditableDashboard";
import { SharedAnswers } from "../../components/panels/shared";
import { usePanelApi } from "../../components/panels/usePanelApi";
import { useEffect, useMemo } from "react";
import { apiSend } from "../../lib/api";
import { useStatus } from "../../state/status";
import { headed } from "../../lib/designs";
import { keyOf } from "../../lib/routes";
import { usePage } from "../../state/design";

/* /item/ID, a dashboard made in advance (lib/designs: the design chosen, its own for the materialization if it has one, else current.json's item): its panels are why it is not done (a line, while
   something known holds it), what it is (its materialization, state, age, what it belongs to, and the notes on it: not in
   the model, seen by several materializations, a draft, a group of unexplained events), its states over time, its numbers
   over time, its events over time, its relations both ways, its fields, and its history (each event with what it
   changed, a page at a time). The page asks the item's answer once (its fields' changes not among it: the panels that
   draw them ask only what they draw) and hands it to every panel; a part with nothing to say is not drawn. Under a
   materialization's address, edited in place, it is saved as the materialization's show dashboard (`dashboards: show:`), drawn
   for each of its items in place of this one. An AI session's (session/...) is its Transcript (its design's
   `session` page). */


/** A run's or an episode's page (its trace, story 14) binds its block, `$agent` (the key's first part:
 *  ergostat.run/BLOCK/ID), and the goal its block serves, `$goal` (its trace's effect.goal), once its answer says one. */
export function traceWords(id: string, data: any): { agent?: string; goal?: string } {
  const m = /^ergostat\.(?:run|episode)\/(.+)\/[^/]+$/.exec(id);
  if (!m) return {};
  const goal = data?.fields?.effect?.goal ?? data?.effect?.goal;
  return { agent: m[1], ...(typeof goal === "string" && goal ? { goal } : {}) };
}

export default function ItemPage({ id, materialization, system = "" }: { id: string; materialization?: string; system?: string }) {
  const asked = materialization ? { materialization } : {};
  const item = usePanelApi<any>(`items/${encodeURIComponent(id)}`, asked, 4000);
  const { def, level } = usePage(id.startsWith("session/") ? "session" : "item", materialization,   // an AI session's: its Transcript
    materialization ? keyOf(materialization, id) : undefined);                                            // (this item's own first)
  const base = useMemo(() => ({ title: "", panels: def.panels, variables: def.variables, ...(def.scope ? { scope: def.scope } : {}),
    ...(def.base ? { base: { model: def.base } } : {}) }), [def]);
  const ed = useEditing({ base, target: materialization ? { materialization, role: "show" } : null,
    bind: { item: id, system, ...(materialization ? { materialization } : {}), ...traceWords(id, item.data) }, level,
    investigate: materialization === "ergostat.inbox" ? id : undefined });       // (Investigate with AI: only when clicked)
  const { refresh } = useStatus();
  useEffect(() => {          // an entry of a role in assist, opened: its candidate is asked once (ergostat/assist.py)
    if (materialization !== "ergostat.inbox" || !id.includes("person/")) return;
    apiSend("ladder/assist", { item: id }).then(() => refresh()).catch(() => { /* its panels say what came of it */ });
  }, [materialization, id]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Page title={headed(base.panels) ? null : item.data?.name || id}>
      {item.data?.name && !headed(base.panels) && <p className="muted small item-key" data-testid="item-key">{id}</p>}
      <div className="page-edit">{ed.bar}</div>
      {item.error && !item.data ? (
        <p className="muted">Nothing is recorded about this id.</p>
      ) : (
        <SharedAnswers answers={[{ path: `items/${encodeURIComponent(id)}`, params: asked, state: item }]}>
          <EditableDashboard ed={ed} />
        </SharedAnswers>
      )}
    </Page>
  );
}
