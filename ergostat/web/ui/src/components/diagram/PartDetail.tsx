import { useCallback, useMemo, type ReactNode } from "react";
import { agentHref, diagramHref, goalHref, materializationHref } from "../../lib/hrefs";
import { sigValue } from "./layout";
import { SolvedDashboard } from "../panels/DashboardView";
import { useDashboards } from "../../state/dashboards";
import { designPage } from "../../lib/designs";
import type { PartPage } from "../../lib/pages";
import { filled, flatten } from "../panels/normalize";
import { Chart } from "../charts/Chart";
import { useDetail } from "../Detail";
import { asksForPage, useDialog } from "../dialogContext";
import { Fields } from "../Table";
import { AppLink, Async, Rich } from "../ui";
import { useApi } from "../../hooks/useApi";
import { failingOf, unmeasurableOf, useStatus } from "../../state/status";
import { ago, dur, fmt, rateText } from "../../lib/format";
import { measuredItemsHref, measuredWords, type Measured } from "../../lib/stocks";
import { useModelAnswer } from "./useModelAnswer";

/* What a click on a part opens in the side panel (details.js's openNodeNow, dynamics.js's openNodeSD, blocks.js's
   openBlock, process.js's openProcessNode), each shorter than the old: no causes strip, no loop tables, no what-if. */

const MINUS = "−";
const rows = (xs: [ReactNode, ReactNode][]) => xs.filter(([, v]) => v != null && v !== "" && v !== false);

function PointsChart({ points, label }: { points: [number, number][]; label: string }) {
  if (!points || points.length < 2) return null;
  return <Chart times={points.map((p) => p[0])} series={[{ label, values: points.map((p) => p[1]) }]} height={120} />;
}

/** What a stock is measured from (SPEC §6), as its panel's rows: a materialization's items with the SQL the count amounts
 *  to and its items one click away, or what reads it from outside (the command, the query), unmodelled. */
export function measuredRows(m: Measured | null | undefined): [ReactNode, ReactNode][] {
  if (!m) return [];
  const items = measuredItemsHref(m);
  return [
    ["measured from", <span data-measured-from={m.from}>{measuredWords(m)}</span>],
    ["materialization", m.from === "materialization" && m.materialization ? <AppLink to={materializationHref(m.materialization)}>{m.materialization}</AppLink> : null],
    ["its query", m.from === "materialization" && m.sql ? <code className="sql">{m.sql}</code> : null],
    [m.how === "promql" ? "its PromQL" : m.how === "program" || m.how === "daemon" ? "its command" : "it reads", m.from === "outside" && m.text ? <code>{m.text}</code> : null],
    ["its items", items ? <AppLink to={items}>{m.items?.materialization}{m.items?.state?.length ? `, ${m.items.state.join(", ")}` : ""}</AppLink> : null],
  ];
}

export function SystemPanel({ n, acts }: { n: any; acts: { toggleSystem: (s: string) => void; drill: (s: string) => void } }) {
  const side = (d: string) => (n.ports || []).filter((p: any) => p.side === d);
  const list = (ps: any[], none: string) => ps.length
    ? <table><tbody>{ps.map((p) => <tr key={p.id}><td>{p.label}</td><td className="muted">{p.kind}</td><td className="num">{p.value || ""}</td></tr>)}</tbody></table>
    : <p className="muted">{none}</p>;
  const loops = Object.entries(n.loops || {}).map(([k, v]) => `${v} ${k}`).join(", ");
  return (
    <>
      <div className="kind">{n.remote ? "System, remote" : "System"}</div>
      <h2>{n.label}</h2>
      {n.description && <p className="muted">{n.description}</p>}
      <Fields caption="The system" fields={rows([["loops", loops || "no loops"], ["size", n.size], ["inside", n.subsystems?.length ? n.subsystems.join(", ") : null]])} />
      {(n.charted || []).length > 0 && <p className="muted small">{n.charted.map((c: any) => `${c.label} ${c.value}`).join(" · ")}</p>}
      <h3>In, from outside</h3>
      {list(side("in"), "Nothing outside reaches in here.")}
      <h3>Out, to outside</h3>
      {list(side("out"), "Nothing outside sees it here.")}
      <div className="actions">
        <button type="button" onClick={() => acts.toggleSystem(n.label)}>Open it here</button>
        <button type="button" onClick={() => acts.drill(n.label)}>Draw it alone</button>
      </div>
      <p className="note"><code>ergostat explain system.{n.label}</code> says the same in sentences.</p>
    </>
  );
}

/** A stock, auxiliary or flow of the Dynamics view, with what /api/part/... says of it. */
export function SdPartPanel({ n, g }: { n: any; g: any }) {
  const flow = n.kind === "valve" || n.kind === "disturbance";
  const goalish = n.role === "desired" || n.role === "gap" || n.role === "decision";
  const shadowStock = n.kind === "terminal" && n.of === "stock";   // a stock drawn from another view: still a stock
  const path = shadowStock ? `part/stock/${encodeURIComponent(n.named || n.label)}`
    : goalish || n.inferred || n.kind === "cloud" || n.kind === "terminal" ? null
    : flow ? `part/${n.kind === "disturbance" ? "disturbance" : "flow"}/${encodeURIComponent(n.flow || n.label)}`
      : `part/stock/${encodeURIComponent(n.label)}`;
  const st = useApi<any>(path);
  const { status } = useStatus();
  const loops = (g.causalLoops || []).filter((c: any) => (c.nodes || []).includes(n.id) || (c.parts || []).includes(n.id.replace(":", "."))).map((c: any) => `${c.polarity || "?"} ${c.name}`);
  const kindWord = n.discovery ? (n.kind === "stock" ? "Stock, inferred: nobody measures it (the structure finder)" : "Flow, inferred: the model lacks it (the structure finder)") : n.inferred ? "Flow, inferred: a stock's residual" : flow ? "Valve" : shadowStock ? `Stock, shown here from ${n.in || "another system"}` : n.kind === "stock" ? "Stock" : n.kind === "auxiliary" ? "Auxiliary" : n.kind === "cloud" ? "Cloud" : n.kind;
  const tail = (
    <>
      {loops.length > 0 && <p><b>In the loops</b> {loops.join(", ")}</p>}
      {(n.kind === "stock" || flow) && (
        <p><AppLink to={diagramHref({ around: `${n.kind === "stock" ? "stock" : "flow"}/${n.flow || n.label}` })}>Draw what is around it</AppLink></p>
      )}
    </>
  );
  if (!path) {
    return (
      <>
        <div className="kind">{kindWord}</div>
        <h2>{n.label || n.flow || n.id}</h2>
        {goalish && n.goal && <p className="muted" data-goal-part={n.role}>{n.role === "gap"
          ? <>the gap of <AppLink to={goalHref(n.goal)}>{n.goal}</AppLink>: {n.of} against its desired level</>
          : <>the desired level of <AppLink to={goalHref(n.goal)}>{n.goal}</AppLink> for {n.of}</>}</p>}
        <Fields caption="It" fields={rows([
          ["desired level", !goalish && n.goal ? `desired ${n.of} ${n.setpoint || `= ${n.desired ?? n.valueText}`} (${n.goal})` : null],
          ["switching", n.switching], ["description", goalish ? null : n.description], ["flow", n.kind === "cloud" ? n.flow : null],
        ])} />
        {tail}
      </>
    );
  }
  return (
    <>
      <div className="kind">{kindWord}</div>
      <h2>{n.flow || n.named || n.label}</h2>
      {failingOf(status, flow ? `flow:${n.flow || n.label}` : n.id).map((x) => (
        <p key={x.sensor} className="lvl-bad unmeasured-note">
          <b>Unmeasured.</b> Sensor {x.sensor}: {x.in_a_row > 1 ? `its last ${x.in_a_row} reads failed` : "its last read failed"} ({ago(x.at)}): {x.why}.{" "}
          {x.last_read ? `Last read ${ago(x.last_read)}.` : "Never read."}
        </p>))}
      {unmeasurableOf(status, flow ? `flow:${n.flow || n.label}` : n.id).map((x) => (
        <p key={x.sensor} className="muted unmeasurable-note">
          <b>Not measurable yet.</b> Sensor {x.sensor} has nothing to measure ({ago(x.since)}): {x.why}.
        </p>))}
      <Async state={st}>
        {(d) => {
          const m = d?.model || {}, now = d?.now || {};
          if (flow) return (
            <>
              <p className="muted">the rate of {n.flow || n.label}</p>
              <Fields caption="The flow" fields={rows([
                // (its latest reading: a count over its sensor's own window, never the page's)
                [n.over ? `rate, averaged over its last ${dur(n.over)}` : "rate, its latest reading", now.rate !== undefined || n.rate != null ? rateText(now.rate ?? n.rate, d?.unit, n.flow) : "not measured"],
                ["how it is known", now.how || n.how], ["equation", n.equation || d?.equation], ["description", m.description || n.description],
                ["filled by", d?.agent ? <AppLink to={agentHref(d.agent)}>{d.agent}</AppLink> : null],
              ])} />
              <Residents part={`flow.${n.flow || n.label}`} />
            </>
          );
          return (
            <>
              <PointsChart points={now.points} label={n.label} />
              <Fields caption="The stock" fields={rows([
                ["description", m.description || n.description], ["now", `${fmt(now.value ?? n.value)} ${m.unit || n.unit || ""}`],
                ["measured", now.at ? `${ago(now.at)}${now.sensor ? ` by its sensor ${now.sensor}` : ""}` : null],
                ...measuredRows(d?.measured_from),
                ["inflow", n.kind === "stock" && now.inflow != null ? rateText(now.inflow) : null],
                ["outflow", n.kind === "stock" && now.outflow != null ? rateText(now.outflow) : null],
                ...(n.goals || []).map((gl: any) => ["desired level", `desired ${n.label} ${gl.setpoint || `= ${gl.desired}`} (${gl.name})`] as [ReactNode, ReactNode]),
              ])} />
            </>
          );
        }}
      </Async>
      {tail}
    </>
  );
}

const BD_KIND: Record<string, string> = { controller: "Controller", process: "Process", sensor: "Sensor", comparator: "Comparator",
  disturbance: "Disturbance", output: "Output", reference: "Reference", subsystem: "System", collector: "Collector" };
const ROLE_WORD: Record<string, string> = { actuator: "Valve (actuator)", sampler: "Sampler", "process-sum": "Summing junction",
  junction: "Summing junction", delay: "Delay", hold: "Hold", deadband: "Dead band", bus: "Bus" };

/** A MIMO process's transfer matrix, its structure only: each output (a row) by each input (a column), 0 where no path
 *  inside leads from the input to the output, its sign where every path has one, ± where they differ. */
function Structure({ pattern, ins }: { pattern: Record<string, Record<string, number[]>>; ins: string[] }) {
  const short = (k: string) => k.split(".").slice(1).join(".") || k;
  const cell = (s: number[] | undefined) => !s || !s.length ? "0" : s.length === 1 ? (s[0] > 0 ? "+" : MINUS) : "±";
  return (
    <>
      <h3>Its transfer matrix, structure</h3>
      <table className="bd-structure">
        <thead><tr><th>output \ input</th>{ins.map((i) => <th key={i} className="num">{short(i)}</th>)}</tr></thead>
        <tbody>{Object.entries(pattern).map(([o, row]) => (
          <tr key={o}><td>{short(o)}</td>{ins.map((i) => <td key={i} className="num">{cell(row[i])}</td>)}</tr>))}</tbody>
      </table>
      <p className="muted small">0: no path inside leads from the input to the output; + or {MINUS}: every path has that sign;
        ±: paths of both signs. The entries themselves are not identified.</p>
    </>
  );
}

/** The resident blocks next to a part (a flow's valve, a stock's valves: what moves it, as the model's edges say): each
 *  its line, so its chat opens from the Dynamics view as from Blocks (the Bible's dialogs, 10a), and from a process. */
function Residents({ part }: { part: string }) {
  const ok = /^[a-z]+\.[A-Za-z0-9_.-]+$/.test(part || "");
  const got = useModelAnswer(`residents-${part}`, ok ? `(all; ergostat) | around ${part} within 0 | where kind = block and resident | show name | as table` : "",
    {}, {}, 30000);
  const rows = ((got.data as any)?.rows || []) as unknown[][];
  const cols = ((got.data as any)?.columns || []).map((c: any) => c.name) as string[];
  const names = rows.map((r) => String(r[cols.indexOf("name")] ?? "")).filter(Boolean);
  return <>{names.map((b) => <div key={b} data-resident={b}><h3>{`${b}, resident`}</h3><BlockLine name={b} /></div>)}</>;
}

/** What a block is doing now (story 14), as the engine says it: its history's unit (runs, episodes or turns: a
 *  resident's), its `now` sentence, and its runs in the window. */
const NOW_QUERY = "(all; ergostat) | where kind = block and name = $agent | show history, now, runs in window | as table";

/** The side panel's line under a block's name (story 14): where its Now, its history and its page are, the same for
 *  every block whatever its rung; a resident's chat first. Then one grey line of what it is doing now. */
export function BlockLine({ name }: { name: string }) {
  const dialog = useDialog();
  const part = useDetail().key;                     // (the part clicked: panned into view as the canvas narrows)
  const now = useModelAnswer(`block-now-${name}`, NOW_QUERY, { agent: name }, {}, 10000);
  const row = (now.data as any)?.rows?.[0] as unknown[] | undefined;
  const cols = ((now.data as any)?.columns || []).map((c: any) => c.name) as string[];
  const val = (k: string) => (row ? row[cols.indexOf(k)] : undefined) as any;
  const page = agentHref(name);
  const history = val("history") as string | undefined;
  // (a continuous block's history is a link only once it has an episode: never a link to a section not drawn)
  const eps = useModelAnswer(`block-episodes-${name}`, history === "episodes"
    ? "(all; ergostat) | where kind = block and name = $agent | episodes | first 1 | as table" : "", { agent: name }, {}, 10000);
  const hasEpisodes = ((eps.data as any)?.rows || []).length > 0;
  const known = !!history && (history !== "episodes" || eps.data !== undefined || !!eps.error);   // (said once known)
  const runs = val("runs in window");
  const said = val("now");
  const links: [string, string, string][] = [
    ...(history === "turns" ? [["chat", "Open its chat", `${page}#chat`] as [string, string, string]] : []),
    ["now", "Now", `${page}#now`],
    history === "episodes" ? ["history", "Its history", `${page}#episodes`]
      : history === "turns" ? ["history", "Its turns", `${page}#its-runs`]
      : ["history", `Its runs${typeof runs === "number" ? ` (${runs})` : ""}`, `${page}#its-runs`],
    ["page", "Its page", page],
  ];
  return (
    <div className="block-line" data-block-line={known ? history : ""}>
      <p className="block-links">
        {links.map(([k, w, to], i) => (
          <span key={k}>{i > 0 && " · "}{k === "history" && history === "episodes" && !hasEpisodes
            ? <span className="muted" data-no-link={k}>no history yet</span>
            : k === "chat"           // a dialog (rule 3: one panel; the diagram is the state; about this part)
              ? <AppLink to={to} data-link={k} title="Open its conversation beside the diagram (Cmd-click: its page)"
                onClick={(e) => { if (asksForPage(e)) return; e.preventDefault(); dialog.open(to, { reveal: part, box: true }); }}>{w}</AppLink>
              : <AppLink to={to} data-link={k}>{w}</AppLink>}</span>))}</p>
      {said && <p className="muted small block-now" data-block-now>{String(said)}</p>}
    </div>
  );
}

/** A wire into or out of a part, as the panel lists it: its sign, its signal, what it is, its value now, and the part
 *  at its other end (a link that opens that part's panel). */
function Wires({ n, g, pick, io }: { n: any; g: any; pick?: (m: any) => void; io: "in" | "out" }) {
  const byId: Record<string, any> = Object.fromEntries((g?.nodes || []).map((x: any) => [x.id, x]));
  const es = (g?.edges || []).filter((e: any) => (io === "in" ? e.target : e.source) === n.id);
  if (!es.length) return null;
  const other = (e: any) => byId[io === "in" ? e.source : e.target];
  const named = (m: any) => m ? (m.name || m.label || m.id) : "";
  return (
    <>
      <h3>{io === "in" ? "Its inputs" : "Its outputs"}</h3>
      <table className="bd-wires" data-wires={io}><tbody>{es.map((e: any) => {
        const sig = e.signal || {}, m = other(e), val = sigValue(sig);
        return (
          <tr key={e.id}>
            <td className="num">{io === "in" && e.sign ? (e.sign === "-" ? MINUS : e.sign) : ""}</td>
            <td><i>{sig.sym}</i>{sig.sub && <sub>{sig.sub}</sub>}</td>
            <td className="muted">{sig.what || ""}</td>
            <td className="num">{val ? <span title={val.title}>{val.text}</span> : ""}</td>
            <td>{io === "in" ? "from " : "to "}{m && pick
              ? <a href="#" data-pick={m.id} onClick={(ev) => { ev.preventDefault(); pick(m); }}>{named(m)}</a> : named(m)}</td>
          </tr>);
      })}</tbody></table>
    </>
  );
}

export function BlockPanel({ n, acts, g, pick }: { n: any; acts: { toggleSystem: (s: string) => void; drill: (s: string) => void };
  /** the drawing it is in, for its inputs and outputs */ g?: any; /** opens another part's panel */ pick?: (m: any) => void }) {
  const fn = n.fn || {};
  const title = fn.sym ? <>{fn.sym}{fn.sub && <sub>{fn.sub}</sub>}{fn.arg && `(${fn.arg})`}</> : n.name || fn.name || n.label;
  const model = (n.rows || []).filter(([, v]: any) => v != null && v !== "");
  const me = n.id?.startsWith("blk:") ? n.id.slice(4) : null;
  return (
    <>
      <div className="kind">{BD_KIND[n.role] || ROLE_WORD[n.role] || n.role || n.kind}</div>
      <h2>{title}</h2>
      {fn.sym && n.name && <p className="muted" data-part-name>{n.name}</p>}
      {me && <BlockLine key={me} name={me} />}
      {(n.loops || []).length > 0 && <p className="muted small">In the loop{n.loops.length > 1 ? "s" : ""} of{" "}
        {n.loops.map((l: string, i: number) => <span key={l}>{i > 0 && ", "}<AppLink to={goalHref(l)}>{l}</AppLink></span>)}</p>}
      {(n.says || model.length > 0 || n.pattern || g) && (
        <details className="part-definition">
          <summary>Notes: its definition, its inputs and outputs</summary>
          {n.says && <p className="what"><Rich text={n.says} /></p>}
          <Wires n={n} g={g} pick={pick} io="in" />
          <Wires n={n} g={g} pick={pick} io="out" />
          {model.length > 0 && <Fields caption="In the model" fields={model.map(([k, v]: any) => [k, typeof v === "string" ? <Rich text={v} /> : String(v)])} />}
          {n.pattern && (n.pattern_in || []).length > 0 && <Structure pattern={n.pattern} ins={n.pattern_in} />}
        </details>)}
      {n.role === "subsystem" && (
        <div className="actions">
          <button type="button" onClick={() => acts.toggleSystem(n.system || n.label)}>Open it here</button>
          <button type="button" onClick={() => acts.drill(n.system || n.label)}>Draw it alone</button>
        </div>
      )}
    </>
  );
}

export function ProcessPanel({ n, g }: { n: any; g: any }) {
  const into = g.edges.filter((e: any) => e.target === n.id && e.source !== n.id);
  const out = g.edges.filter((e: any) => e.source === n.id && e.target !== n.id);
  const act = (id: string) => g.nodes.find((x: any) => x.id === id)?.label ?? id;
  const lines = (es: any[], other: (e: any) => string) => es.length
    ? <table><tbody>{es.map((e) => (
        <tr key={e.id}><td>{act(other(e))}</td><td className="muted">{e.rework ? `rework ×${e.returns}` : e.kind !== "follows" ? e.kind : ""}</td>
          <td className="num">{e.count}</td><td className="num muted">{e.median != null ? dur(e.median) : ""}</td></tr>))}</tbody></table>
    : <p className="muted">None in the window.</p>;
  return (
    <>
      <div className="kind">{n.kind === "activity" ? (g.by === "states" ? "State" : "Activity") : n.kind === "start" ? "Start" : "End"}</div>
      <h2>{n.label} <span className="muted">({n.materialization})</span></h2>
      <Fields caption="Counts" fields={rows([["times", n.count], ["items", n.items], ["now in it", n.now]])} />
      <h3>Came from</h3>{lines(into, (e) => e.source)}
      <h3>Went on to</h3>{lines(out, (e) => e.target)}
      <p><AppLink to={materializationHref(n.materialization)}>The {n.materialization} items</AppLink></p>
    </>
  );
}

type SysActs = { toggleSystem: (s: string) => void; drill: (s: string) => void };

/** What a click on a part does in any drawing: its panel, the view's own, opened in the side panel. */
/** What a click on a part opens, as the part says (blockdiagram.py `part_pages` and dynamics.py `opens`: `opens`): the
 *  default dashboard of its kind of part, the model query its panels read as `$slice`, and the part. None: the side
 *  panel's own. */
export function opensOf(n: any): { page: PartPage; slice: string; part: string } | null {
  return n?.opens?.page && n?.opens?.slice ? n.opens : null;
}

/** A part's detail: its kind of part's default dashboard (lib/designs current.json `part-KIND`, or the project's own
 *  `pages: part-KIND:`), its panels bound to the part (`$slice`) and laid out by the page solver as any dashboard's are
 *  (every page is solved: the owner, 2026-12-06), packed close when it says `density: compact`. Each panel is drawn
 *  whole at the side panel's width (never shrunk to sparklines or key columns). `lead`: what is drawn at its top (a
 *  block's line: its chat, its runs, its page; story 14). */
export function PartDashboard({ page, slice, lead }: { page: PartPage; slice: string; lead?: ReactNode }) {
  const { pages } = useDashboards();
  const def = designPage(page, "current", undefined, pages);
  const panels = useMemo(() => flatten(def.panels as unknown[]).filter((p) => p.panel !== "row").map((p) => {
    const d = filled(p, { slice });
    return { ...d, draw: { adapt: false, ...(d.draw || {}) } };
  }), [def, slice]);
  return (
    <div className={`part-page${def.density === "compact" ? " dash-compact" : ""}`} data-part-page={page}>
      <SolvedDashboard key={JSON.stringify(panels.map((d) => [d.id, d.panel, (d as { query?: unknown }).query]))} panels={panels} variables={def.variables} lead={lead} memo={`part:${page}`} top={2} />
    </div>
  );
}

export function usePartPanels(g: any, view: "dynamics" | "blocks" | "process", sysActs: SysActs): (n: any) => void {
  const { open } = useDetail();
  return useCallback((n: any) => {
    if (!g) return;
    const to = view === "process" ? null : opensOf(n);
    if (to) {
      // (under its head: a block's own line, or the lines of the resident blocks next to the part, each with its chat)
      const me = /^(blk|evs):/.test(n.id) && to.part?.startsWith("block.") ? to.part.slice(6) : null;
      const lead = me ? <BlockLine key={me} name={me} />
        : to.part && /^(stock|flow|auxiliary)\./.test(to.part) ? <Residents part={to.part} /> : undefined;
      open(n.id, <PartDashboard key={n.id} page={to.page} slice={to.slice} lead={lead} />);
    }
    else if (view === "process") open(n.id, <ProcessPanel n={n} g={g} />);
    else if (view === "blocks") {
      const pick = (m: any) => open(m.id, <BlockPanel key={m.id} n={m} acts={sysActs} g={g} pick={pick} />);
      pick(n);
    }
    else if (n.kind === "system") open(n.id, <SystemPanel n={n} acts={sysActs} />);
    else open(n.id, <SdPartPanel n={n} g={g} />);
  }, [g, view, open, sysActs]);
}
