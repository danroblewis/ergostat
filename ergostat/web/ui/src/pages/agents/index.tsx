import { useMemo } from "react";
import { EditableDashboard, useEditing } from "../../components/panels/EditableDashboard";
import type { PanelDef } from "../../components/panels/types";
import { useApi } from "../../hooks/useApi";
import { AGENT } from "../../lib/pages";
import { pageDashboard } from "../../lib/designs";
import { useDesign } from "../../state/design";

/* Agents (/agents, /SYSTEM/agents), a dashboard made in advance (lib/designs: the design chosen, else lib/pages.ts): the list page of the built-in projection
   ergostat.agent (each agent of the model an object, always with its rung, folded from its runs: its summary, the
   page's heading; its graph of states; what its objects hold; its objects), with the agents' own panels: the ladder,
   every agent by rung from the most general to none with what each costs in the window, and the daemons (when there
   are any). An agent's own page is its object's (pages/agents/AgentPage.tsx). Edited in place, it is saved as the
   dashboard named agents of that system, drawn here in place of this page. */


const EVERY = 3000;

export default function AgentsPage({ system = "" }: { system?: string }) {
  const daemons = useApi<Record<string, any>>("daemons", {}, { every: EVERY });
  const some = Object.keys(daemons.data || {}).length > 0;
  const { design } = useDesign();
  const base = useMemo(() => pageDashboard("agents", design), [design]);
  const ed = useEditing({ base, target: { name: "agents", system }, bind: { system } });
  const heading = (d: PanelDef): PanelDef => (d.panel === "projection-summary" && d.projection === AGENT ? { ...d, heading: 1 } : d);
  return (
    <div className="page agents-page">
      {ed.bar && <div className="page-edit">{ed.bar}</div>}
      <EditableDashboard ed={ed} every={EVERY} decorate={heading} only={(d) => d.panel !== "daemons" || some} />
    </div>
  );
}
