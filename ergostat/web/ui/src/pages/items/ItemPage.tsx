import { Page } from "../../components";
import { EditableDashboard, useEditing } from "../../components/panels/EditableDashboard";
import { SharedAnswers } from "../../components/panels/shared";
import { usePanelApi } from "../../components/panels/usePanelApi";
import { useMemo } from "react";
import { designPage, headed } from "../../lib/designs";
import { useDesign } from "../../state/design";

/* /item/ID, a dashboard made in advance (lib/designs: the design chosen, its own for the projection if it has one, else lib/pages.ts ITEM_PANELS): its panels are why it is not done (a line, while
   something known holds it), what it is (its projection, state, age, what it belongs to, and the notes on it: not in
   the model, seen by several projections, a draft, a group of unexplained events), its states over time, its numbers
   over time, its events over time, its relations both ways, its fields, and its history (each event with what it
   changed, a page at a time). The page asks the item's answer once (its fields' changes not among it: the panels that
   draw them ask only what they draw) and hands it to every panel; a part with nothing to say is not drawn. Under a
   projection's address, edited in place, it is saved as the projection's show dashboard (`dashboards: show:`), drawn
   for each of its items in place of this one. An AI session's (session/...) is its Transcript (lib/pages.ts
   SESSION_PANELS). */

/** The page an item is drawn on, in a design: an AI session's, the design's own for its projection, or an item's. */
const baseOf = (id: string, design: Parameters<typeof designPage>[1], projection?: string) => {
  const p = id.startsWith("session/") ? designPage("session", design) : designPage("item", design, projection);
  return { title: "", panels: p.panels, variables: p.variables };
};


export default function ItemPage({ id, projection, system = "" }: { id: string; projection?: string; system?: string }) {
  const asked = projection ? { projection } : {};
  const item = usePanelApi<any>(`items/${encodeURIComponent(id)}`, asked, 4000);
  const { design } = useDesign();
  const base = useMemo(() => baseOf(id, design, projection), [id, design, projection]);
  const ed = useEditing({ base, target: projection ? { projection, role: "show" } : null,
    bind: { item: id, system, ...(projection ? { projection } : {}) } });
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
