import type { ReactNode } from "react";
import { dur, fmt, plural } from "../../../lib/format";
import { agentHref } from "../../../lib/hrefs";
import { scopedBy } from "../../../lib/scoped";
import { useDashboards } from "../../../state/dashboards";
import { PanelFrame } from "../../charts/PanelView";
import { InkKey, Plot } from "../../charts/Plot";
import { AppLink, Loading } from "../../ui";
import { usePanelAnswer } from "../shared";
import type { PanelBodyProps, PanelDef, PanelKind } from "../types";
import { asQueryPanel } from "./core";

/* A system's Overview's own (also declared in ergostat/spec/dashboards.py, its overview block): `costs`, what its
   work consumes (its runs: a time chart of SQL over the index and a table of its blocks' readings since round 6).
   It asks one bounded endpoint (GET /api/costs). */

type FrameProps = PanelBodyProps & { tools?: ReactNode };

function Framed({ def, title, note, tools, children }: { def: PanelDef; title: string; note?: string; tools?: ReactNode; children: ReactNode }) {
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title || title, note: def.note || note }} tools={tools}
      className={`panel-kind-${def.panel}`}>
      {children}
    </PanelFrame>
  );
}

// ---- costs: what the system's work consumes, for capacity planning

const RESOURCE_WORDS: Record<string, string> = { usd: "AI spend", cpu: "CPU", memory: "Memory" };
const money = (v: number | null | undefined) => (v == null ? "–" : v < 0.01 && v > 0 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`);

/** Its top consumers: a short list of bars, each a block (or a daemon), its line's name when not the system's own. */
function TopBars({ rows, text, label }: { rows: any[]; text: (v: number) => string; label: string }) {
  if (!rows.length) return <p className="muted small costs-none">Nothing consumed it in the window.</p>;
  const most = Math.max(...rows.map((r) => r.value)) || 1;
  return (
    <table className="costs-top" aria-label={label}>
      <tbody>
        {rows.map((r) => (
          <tr key={`${r.who}|${r.line}`} data-who={r.who}>
            <th scope="row" title={r.line ? `in ${r.line}, ergostat's own` : undefined}>
              {r.who.startsWith("daemon ") ? r.who : <AppLink to={agentHref(r.who)}>{r.who}</AppLink>}
              {r.line && <span className="muted small"> · {r.line}</span>}
            </th>
            <td className="costs-bar"><span className="bars-bar"><span style={{ width: `${(100 * r.value) / most}%` }} /></span></td>
            <td className="num">{text(r.value)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function CostsFrame({ def, every, refreshKey, tools }: FrameProps) {
  const got = usePanelAnswer<any>("costs", { system: def.system, points: def.points ?? 24, span: def.span }, every, refreshKey);
  const d = got.data;
  const want: string[] = def.resources ? (Array.isArray(def.resources) ? def.resources : String(def.resources).split(",").map((x) => x.trim())) : ["usd", "cpu", "memory"];
  const lineName = (g: string) => (g ? g : d?.system || "its own");
  const lines: string[] = d?.lines || [];
  const seriesOf = (by: Record<string, (number | null)[]>) => lines.filter((g) => by?.[g]).map((g) => ({ label: lineName(g), values: by[g] }));
  const span = d ? `the last ${dur(d.until - d.since)}, per ${dur(d.size)}` : undefined;
  return (
    <Framed def={def} title="What it costs" note={span} tools={tools}>
      {!d ? (got.error ? <p className="note lvl-error">{got.error.message}</p> : <Loading />) : (
        <div className="costs" data-resources={want.join(",")}>
          {lines.length > 1 && (
            <p className="costs-key small">
              {lines.map((g, i) => (
                <span key={g} data-line={g || "own"}><InkKey n={i} count={lines.length} /> {lineName(g)}{g ? " (ergostat's own)" : ""}</span>
              ))}
            </p>
          )}
          {want.includes("usd") && (
            <section className="costs-col" data-resource="usd" aria-label="AI spend">
              <h4 className="costs-head">AI spend <span className="muted small">$ per hour</span></h4>
              <ul className="costs-day">
                {lines.map((g) => {
                  const cap = d.usd.caps?.[g], spent = d.usd.day?.[g] ?? 0;
                  return (
                    <li key={g} data-line={g || "own"}>
                      <span>{lineName(g)}: <b>{money(spent)}</b> in the last day</span>
                      {cap && (
                        <span className="costs-cap" title={cap.says}>
                          <span className={`bars-bar${spent > cap.daily ? " over" : ""}`}><span style={{ width: `${Math.min(100, (100 * spent) / cap.daily)}%` }} /></span>
                          <span className="muted small">of {money(cap.daily)} a day ({cap.by})</span>
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
              <div className="panel-plot-col costs-plot"><Plot times={d.times} series={seriesOf(d.usd.per_hour)} kind="line" unit="$/h" yMin={0} legend={lines.length > 1} /></div>
              <TopBars rows={d.usd.top} text={money} label="What spent the most" />
            </section>
          )}
          {want.includes("cpu") && (
            <section className="costs-col" data-resource="cpu" aria-label="CPU">
              <h4 className="costs-head">CPU <span className="muted small">cores used, on average</span></h4>
              {!d.cpu.measured ? <p className="note">{d.cpu.why}</p> : (
                <>
                  <div className="panel-plot-col costs-plot"><Plot times={d.times} series={seriesOf(d.cpu.cores)} kind="line" unit="cores" yMin={0} legend={lines.length > 1} /></div>
                  <TopBars rows={d.cpu.top} text={(v) => `${fmt(v)} cores`} label="What used the most CPU" />
                </>
              )}
            </section>
          )}
          {want.includes("memory") && (
            <section className="costs-col" data-resource="memory" aria-label="Memory">
              <h4 className="costs-head">Memory <span className="muted small">peak resident MB</span></h4>
              {!d.memory.measured ? <p className="note">{d.memory.why}</p> : (
                <>
                  <div className="panel-plot-col costs-plot"><Plot times={d.times} series={seriesOf(d.memory.peak_mb)} kind="line" step unit="MB" yMin={0} legend={lines.length > 1} /></div>
                  <TopBars rows={d.memory.top} text={(v) => `${fmt(v)} MB`} label="What held the most memory" />
                </>
              )}
            </section>
          )}
        </div>
      )}
    </Framed>
  );
}

export const OVERVIEW: Record<string, PanelKind> = {
  costs: { label: "What it costs: AI spend, CPU and memory", Frame: CostsFrame },
};
