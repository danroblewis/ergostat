import { AppLink, ErrorNote, Loading, Page } from "../../components";
import { ApiError } from "../../lib/api";
import "../../components/agents/agents.css";
import { useApi } from "../../hooks/useApi";
import { AGENT } from "../../lib/pages";
import { usePage } from "../../state/design";
import { ObjectPage } from "../items/ObjectPage";

/* An agent's own page (/agents/NAME; the old /agent/NAME leads here): its object's item page (ergostat.agent/NAME:
   idle, failing or retired, always with its rung; its last run, its states over time, its history) with the
   agents group's panels, a dashboard made in advance (lib/designs: the design chosen, else current.json's agent): its head (its kind by its rung, what
   it serves), what it is, its definition as written, its place in the model, what it did (its runs, each an object of
   ergostat.run), the end of its log (drawn while it has one). Edited in place, it is saved as the `page: agent`
   dashboard, drawn on every agent's page in place of this one. */

const EVERY = 4000;

/** Whether an answer says the agent is not the model's (its endpoint's 404). */
const noAgent = (e: Error | null | undefined) => !!e && (e instanceof ApiError && e.status === 404 || /not in this snapshot/.test(e.message));

export default function AgentPage({ name, system = "" }: { name: string; system?: string }) {
  const { def: page, level } = usePage("agent", AGENT, name);       // this agent's own first
  const ag = useApi<any>(`agents/${encodeURIComponent(name)}`, {}, { every: EVERY });
  if (ag.data === undefined) {
    if (noAgent(ag.error)) {
      return <Page title={name}><p className="no-agent">{`no agent ${name} · `}<AppLink to="/agents">every agent</AppLink></p></Page>;
    }
    return <Page title={name}>{ag.error ? <ErrorNote error={ag.error} /> : <Loading />}</Page>;
  }
  return (
    <ObjectPage id={`${AGENT}/${name}`} materialization={AGENT} title={name} className="agent-page" panels={page.panels} variables={page.variables} level={level} base={page.base}
      target={{ name: "agent", page: "agent" }} bind={{ agent: name, system }} every={EVERY} />
  );
}
