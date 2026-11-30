import { AppLink, ErrorNote, Loading, Page } from "../../components";
import { noAgent } from "../../components/panels/kinds/agents";
import { useApi } from "../../hooks/useApi";
import { AGENT, AGENT_PANELS, AGENT_VARIABLES } from "../../lib/pages";
import { ObjectPage } from "../items/ObjectPage";

/* An agent's own page (/agents/NAME; the old /agent/NAME leads here): its object's item page (ergostat.agent/NAME:
   idle, failing or retired, always with its rung; its last run, its states over time, its history) with the
   agents group's panels, a dashboard made in advance (lib/pages.ts AGENT_PANELS): its head (its kind by its rung, what
   it serves), what it is, its definition as written, its place in the model, what it did (its runs, each an object of
   ergostat.run), the end of its log (drawn while it has one). Edited in place, it is saved as the `page: agent`
   dashboard, drawn on every agent's page in place of this one. */

const EVERY = 4000;

export default function AgentPage({ name }: { name: string }) {
  const ag = useApi<any>(`agents/${encodeURIComponent(name)}`, {}, { every: EVERY });
  if (ag.data === undefined) {
    if (noAgent(ag.error)) {
      return <Page title={name}><p className="no-agent">{`no agent ${name} · `}<AppLink to="/agents">every agent</AppLink></p></Page>;
    }
    return <Page title={name}>{ag.error ? <ErrorNote error={ag.error} /> : <Loading />}</Page>;
  }
  const logged = !!ag.data?.log?.length;
  return (
    <ObjectPage id={`${AGENT}/${name}`} projection={AGENT} title={name} className="agent-page" panels={AGENT_PANELS} variables={AGENT_VARIABLES}
      target={{ name: "agent", page: "agent" }} bind={{ agent: name }} every={EVERY}
      only={(d) => d.panel !== "agent-log" || logged} />
  );
}
