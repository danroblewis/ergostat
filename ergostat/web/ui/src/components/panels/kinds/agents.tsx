import type { ReactNode } from "react";
import { ApiError } from "../../../lib/api";
import { AgentsTable, CostNote, LadderLine } from "../../agents/AgentsLists";
import { Definition, noSpec, Place, RUNG_SECTION, Runs, rungOf, Serves, WhatItIs } from "../../agents/AgentSections";
import { engagedText } from "../../agents/agentParts";
import { Meta } from "../../controls";
import { PanelFrame } from "../../charts/PanelView";
import { ancillaryMark, scopedBy, type Scoped } from "../../../lib/scoped";
import { scopeHref } from "../../../lib/hrefs";
import { usd } from "../../../lib/format";
import { RUNG_NAMES } from "../../../lib/rung";
import { useDashboards } from "../../../state/dashboards";
import { AppLink, Async, ErrorNote, Loading, Rung } from "../../ui";
import type { PanelBodyProps, PanelDef, PanelKind } from "../types";
import { usePanelApi } from "../usePanelApi";
import { asQueryPanel } from "./core";

/* The agents group's kinds of panel (each also declared in ergostat/spec/dashboards.py, its agents block): the Agents
   page's ladder and agents table, and each section of an agent's own page (its log's end: a document of the block's reading log), for the agent its `agent` names. */

/** Whether an answer says the agent is not the model's (its endpoint's 404). */
export const noAgent = (e: Error | null | undefined) => !!e && (e instanceof ApiError && e.status === 404 || /not in this snapshot/.test(e.message));

/** The agents a system contains (`system`), or every one. */
const mine = (d: Record<string, any>, s: Scoped | null) => (s ? Object.fromEntries(Object.entries(d).filter(([n]) => s.has("agents", n))) : d);

function LadderBody({ def, every, refreshKey }: PanelBodyProps) {
  const got = usePanelApi<Record<string, any>>("agents", {}, every, refreshKey);
  const s = scopedBy(useDashboards().table, def.system);
  return <Async state={got}>{(d) => <LadderLine agents={mine(d, s)} />}</Async>;
}

/** The agents a system's page leaves out, counted under the systems that hold them (modelling, ergostat's upkeep of
 *  the model, is its own system, as the diagrams draw it): by system, their rungs and what they cost, each a link. */
function Elsewhere({ agents, s }: { agents: Record<string, any>; s: Scoped | null }) {
  const table = useDashboards().table as any;
  if (!s) return null;
  const by: Record<string, any[]> = {};
  for (const [n, a] of Object.entries(agents)) {
    if (s.has("agents", n)) continue;
    const at = table?.agents?.[n]?.defined_in;
    (by[at || "ergostat's own"] ||= []).push(a);
  }
  const parts = Object.entries(by).map(([sys, xs]) => {
    const rungs = RUNG_NAMES.map((k, i) => [k, xs.filter((a) => a.rung === i).length] as const).filter(([, n]) => n)
      .map(([k, n]) => `${n} ${k}`).join(", ");
    const spent = xs.reduce((t, a) => t + ((a.use || {}).cost_usd || 0), 0);
    const n = `${xs.length} agent${xs.length === 1 ? "" : "s"} (${rungs}${spent ? `, ${usd(spent)}` : ", $0"})`;
    return (
      <span key={sys}>
        {sys === "ergostat's own" ? `ergostat's own upkeep, ${n}` : <><AppLink to={scopeHref(sys, "agents")}>{sys === "" ? "the top level" : sys}</AppLink>{`, ${n}`}</>}
      </span>
    );
  });
  if (!parts.length) return null;
  return (
    <p className="note elsewhere-agents">
      {"Not counted here, each under its own system as the diagrams draw it: "}{parts.map((x, i) => <span key={i}>{i ? "; " : ""}{x}</span>)}
      {"."}
    </p>
  );
}

function AgentsBody({ def, every, refreshKey }: PanelBodyProps) {
  const got = usePanelApi<Record<string, any>>("agents", {}, every, refreshKey);
  const s = scopedBy(useDashboards().table, def.system);
  return (
    <div className="panel-table">
      <Async state={got}>{(d) => <><AgentsTable agents={mine(d, s)} caption={def.title || "Agents, by rung"}
        mark={(n) => ancillaryMark(s, "agents", n)} label={s ? (n) => s.label("agents", n) : undefined} />
        <Elsewhere agents={d} s={s} /><CostNote /></>}</Async>
    </div>
  );
}

type Part = { a: any; name: string; def: PanelDef; every?: number | null; refreshKey?: unknown };

/** One section of an agent's page as a kind of panel: it asks /api/agents/AGENT, says when the model has no such
 *  agent, and takes its title from what the agent is when the declaration gives none. */
function agentKind(label: string, title: (a: any) => string, Part: (p: Part) => ReactNode): PanelKind {
  return {
    label, needs: "agent",
    Frame: ({ def, every, refreshKey, tools }) => {
      const name = String(def.agent || "");
      const got = usePanelApi<any>(name ? `agents/${encodeURIComponent(name)}` : null, {}, every, refreshKey);
      const a = got.data;
      const panel = asQueryPanel({ ...def, title: def.title || (a ? title(a) : label) });
      let body: ReactNode;
      if (!name) body = <p className="note lvl-error">This panel names no agent (agent:).</p>;
      else if (a === undefined) {
        body = noAgent(got.error) ? <p className="muted no-agent">{`No agent ${name} in the model · `}<AppLink to={scopeHref("", "agents")}>every agent</AppLink></p>
          : got.error ? <ErrorNote error={got.error} /> : <Loading />;
      } else body = <>{got.error && !noAgent(got.error) && <ErrorNote error={got.error} />}<Part a={a} name={name} def={def} every={every} refreshKey={refreshKey} /></>;
      return <PanelFrame panel={panel} tools={tools} className={`panel-kind-${def.panel} agent-part`}>{body}</PanelFrame>;
    },
  };
}

function WhatPart({ a, name, every, refreshKey }: Part) {
  const fs = usePanelApi<any>(`agents/${encodeURIComponent(name)}/files`, {}, every, refreshKey);
  return <WhatItIs a={a} files={fs.data?.files || []} />;
}

function PlacePart({ a, name, every, refreshKey }: Part) {
  const loops = usePanelApi<any>("loops", {}, every, refreshKey);
  return <Place a={a} name={name} loops={loops.data} />;
}

/** An agent's head: its kind, always by its rung (a retired one's said as a success), its machine, system, what it
 *  serves, how it is set going, its mode, where it is defined; then what it is for. */
function SummaryPart({ a, every, refreshKey }: Part) {
  const loops = usePanelApi<any>("loops", {}, every, refreshKey);
  const sp = a.spec, r = a.rung ?? a.agent?.rung, pl = a.place || {};
  return (
    <>
      <Meta rows={[
        ["Kind", <span title={sp?.rung_why || ""}><Rung rung={r} retired={r == null || r > 5} /></span>],
        ["Machine", sp?.machine ? `${sp.machine.name}${sp.machine.model ? `, ${sp.machine.model}` : ""}` : null],
        ["System", pl.system],
        ["Serves", loops.data ? <Serves a={a} loops={loops.data} /> : null],
        ["Engaged", engagedText(a)],
        ["Mode", pl.mode],
        ["Defined at", sp?.where ? `${sp.where.file}:${sp.where.line}` : sp?.implied ? "not written" : null],
      ]} />
      {a.agent?.description && <p className="muted">{noSpec(a.agent.description)}</p>}
    </>
  );
}

export const AGENTS: Record<string, PanelKind> = {
  ladder: { label: "The ladder: agents on each rung", Body: LadderBody },
  agents: { label: "Agents, by rung, with what their runs cost", Body: AgentsBody },
  "agent-summary": agentKind("An agent: its kind, by its rung, and where it serves", () => "The agent", SummaryPart),
  "agent-what": agentKind("What an agent is", (a) => RUNG_SECTION[rungOf(a) ?? 5] || "Its law", WhatPart),
  "agent-definition": agentKind("An agent's definition", () => "Its definition", ({ a }) => <Definition a={a} />),
  "agent-place": agentKind("An agent's place", () => "Its place", PlacePart),
  "agent-runs": agentKind("What an agent did", () => "What it did", ({ a, name, every, refreshKey }) => <Runs a={a} name={name} every={every} refreshKey={refreshKey} />),
};
