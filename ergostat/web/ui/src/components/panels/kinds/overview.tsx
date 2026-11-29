import type { ReactNode } from "react";
import { dur, fmt, plural } from "../../../lib/format";
import { projectionHref, scopeHref, agentHref } from "../../../lib/hrefs";
import { scopedBy } from "../../../lib/scoped";
import { useDashboards } from "../../../state/dashboards";
import { useStatus } from "../../../state/status";
import { PanelFrame } from "../../charts/PanelView";
import { colour, Plot } from "../../charts/Plot";
import { AppLink, Loading } from "../../ui";
import { usePanelAnswer } from "../shared";
import type { PanelBodyProps, PanelDef, PanelKind } from "../types";
import { asQueryPanel } from "./core";

/* A system at a glance, as its Overview reads it (each also declared in ergostat/spec/dashboards.py, its overview
   block): `glance`, a strip of small tiles grouped (its work: its own projections' counts and states now; modelling:
   what waits in the inbox, the model changes in flight, the unexplained events, the findings open; health: runs,
   alarms, faults, daemons), each linking its list and drawn only when it has something to show; and `runs`, how its
   blocks' runs went: started per bucket by outcome (stacked bars), each block's durations (a histogram) and cost.
   Each asks one bounded endpoint (GET /api/items-overview, the app's /api/status, GET /api/runs). */

type FrameProps = PanelBodyProps & { tools?: ReactNode };

function Framed({ def, title, note, tools, children }: { def: PanelDef; title: string; note?: string; tools?: ReactNode; children: ReactNode }) {
  return (
    <PanelFrame panel={{ ...asQueryPanel(def), title: def.title || title, note: def.note || note }} tools={tools}
      className={`panel-kind-${def.panel}`}>
      {children}
    </PanelFrame>
  );
}

// ---- the tiles

/** A thin segmented bar of how many are in each state now (its states' order), each part hovered with its count. */
function StatesBar({ k }: { k: any }) {
  const states: string[] = (k.states || []).filter((s: string) => k.now?.[s]);
  const total = states.reduce((a, s) => a + k.now[s], 0);
  if (!total) return null;
  const done = new Set<string>(k.finished || []);
  return (
    <span className="glance-bar" role="img" aria-label={states.map((s) => `${s} ${k.now[s]}`).join(", ")}>
      {states.map((s) => (
        <span key={s} className={done.has(s) ? "is-done" : "is-open"} style={{ flexGrow: k.now[s] }} title={`${s}: ${k.now[s]}`} />
      ))}
    </span>
  );
}

type Tile = { key: string; label: string; n: ReactNode; of?: string; href: string; extra?: ReactNode; level?: "bad" | "warn" };

function TileView({ t }: { t: Tile }) {
  return (
    <AppLink to={t.href} className={`glance-tile${t.level ? ` lvl-${t.level}` : ""}`} data-tile={t.key}>
      <span className="glance-n">{t.n}</span>
      <span className="glance-label">{t.label}</span>
      {t.of && <span className="glance-of muted small">{t.of}</span>}
      {t.extra}
    </AppLink>
  );
}

/** The built-in projections the modelling group reads, each with what its tile counts. */
const MODELLING: [string, string, (k: any) => number][] = [
  ["ergostat.inbox", "waiting for you", (k) => k.now?.waiting || 0],
  ["ergostat.model-change", "model changes in flight", (k) => k.unfinished || 0],
  ["ergostat.unexplained", "groups of unexplained events", (k) => k.unfinished || 0],
  ["ergostat.finding", "findings open", (k) => k.now?.open || 0],
  ["ergostat.modelling-request", "modelling requests open", (k) => k.unfinished || 0],
  ["ergostat.steptest", "step tests in progress", (k) => k.unfinished || 0],
];

function GlanceFrame({ def, every, refreshKey, tools }: FrameProps) {
  const got = usePanelAnswer<any>("items-overview", {}, every, refreshKey, true);
  const { status } = useStatus();
  const s = scopedBy(useDashboards().table, def.system);
  const system = s?.system ?? "";
  const d = got.data;
  const ks: any[] = d?.projections || [];
  const byName: Record<string, any> = Object.fromEntries(ks.map((k) => [k.name, k]));
  const mine = (n: string) => !s || s.has("projections", n);
  const work: Tile[] = ks.filter((k) => !k.name.startsWith("ergostat.") && k.name !== "session" && mine(k.name) && k.total)
    .map((k) => ({ key: k.name, label: k.title || k.name, n: fmt(k.unfinished), of: `unfinished of ${fmt(k.total)}`,
      href: projectionHref(k.name), extra: <StatesBar k={k} /> }));
  const modelling: Tile[] = MODELLING.flatMap(([name, words, count]) => {
    const k = byName[name];
    const n = k ? count(k) : 0;
    // the inbox is every system's (each has one); the rest only where the system contains them (so not at the top
    // level, nor in a system that only holds ergostat's own modelling: those are drawn on the modelling system's own)
    return k && n && (name === "ergostat.inbox" || (s ? mine(name) : false))
      ? [{ key: name, label: words, n: fmt(n), href: name === "ergostat.inbox" ? scopeHref(system, "inbox") : projectionHref(name),
        level: name === "ergostat.inbox" ? "warn" as const : undefined }] : [];
  });
  const att: any[] = status?.attention || [];
  const count = (pre: string) => att.filter((a) => typeof a.what === "string" && a.what.startsWith(pre) && a.level === "bad").length;
  const run = byName["ergostat.run"];
  const health: Tile[] = [
    run?.arrived ? { key: "runs", label: "runs in the window", n: fmt(run.arrived), href: projectionHref("ergostat.run"),
      of: run.now?.running ? `${run.now.running} running now` : undefined } : null,
    count("alarm ") ? { key: "alarms", label: "alarms raised", n: count("alarm "), href: scopeHref(system, "goals"), level: "bad" as const } : null,
    (status?.faults || []).length ? { key: "faults", label: "faults", n: status!.faults.length, href: scopeHref(system, "goals"), level: "bad" as const } : null,
    count("daemon ") ? { key: "daemons", label: "daemons down", n: count("daemon "), href: scopeHref(system, "agents"), level: "bad" as const } : null,
    (status?.sensors_failing || []).length ? { key: "sensors", label: "sensors failing", n: status!.sensors_failing.length, href: scopeHref(system, "goals"), level: "bad" as const } : null,
    count("agent ") ? { key: "agents", label: "agents failing", n: count("agent "), href: scopeHref(system, "agents"), level: "bad" as const } : null,
  ].filter(Boolean) as Tile[];
  const groups: [string, string, Tile[]][] = [["work", "Its work", work], ["modelling", "Modelling", modelling], ["health", "Health", health]];
  const shown = groups.filter(([, , ts]) => ts.length);
  return (
    <Framed def={def} title="At a glance" tools={tools}>
      {!d ? (got.error ? <p className="note lvl-error">{got.error.message}</p> : <Loading />) : (
        <div className="glance">
          {shown.map(([key, words, ts]) => (
            <section key={key} className="glance-group" data-group={key} aria-label={words}>
              <h4 className="glance-head">{words}</h4>
              <div className="glance-tiles">{ts.map((t) => <TileView key={t.key} t={t} />)}</div>
            </section>
          ))}
          {!shown.length && <p className="muted">Nothing is on the record here in the window.</p>}
          {!health.some((t) => t.level === "bad") && <p className="muted small glance-quiet">No alarm, fault, failing sensor or daemon down.</p>}
        </div>
      )}
    </Framed>
  );
}

// ---- runs

const OUTCOME_WORDS: Record<string, string> = { ran: "ran", running: "running", stopped: "stopped", "timed-out": "timed out", failed: "failed" };

/** A small histogram of a block's durations: a bar a bucket, hovered with its range and count. */
function DurHist({ rows, label }: { rows: [number, number, number][]; label: string }) {
  const top = Math.max(1, ...rows.map((r) => r[2]));
  const W = 120, H = 22, w = W / Math.max(1, rows.length);
  return (
    <svg className="runs-hist" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={label}>
      {rows.map((r, i) => (
        <rect key={i} x={i * w + 0.5} y={H - (H * r[2]) / top} width={Math.max(1, w - 1)} height={(H * r[2]) / top || 0}>
          <title>{`${dur(r[0])} to ${dur(r[1])}: ${plural(r[2], "run")}`}</title>
        </rect>
      ))}
    </svg>
  );
}

function RunsFrame({ def, every, refreshKey, tools }: FrameProps) {
  const got = usePanelAnswer<any>("runs", { points: def.points ?? 24 }, every, refreshKey);
  const s = scopedBy(useDashboards().table, def.system);
  const d = got.data;
  const blocks: any[] = (d?.blocks || []).filter((b: any) => !s || s.has("agents", b.block));
  const outcomes: Record<string, number[]> = d?.outcomes || {};
  const series = Object.entries(outcomes).filter(([, v]) => v.some((x) => x)).map(([o, v]) => ({ label: OUTCOME_WORDS[o] || o, values: v }));
  const most = Math.max(1, ...blocks.map((b) => b.cost_usd || 0));
  const costed = blocks.some((b) => b.cost_usd);
  return (
    <Framed def={def} title={d?.size ? `Runs started per ${dur(d.size)}, by how they ended` : "Runs"} tools={tools}
      note={d ? `${plural(d.sampled, "run")}${d.sampled < d.objects ? ` (the newest of ${fmt(d.objects)})` : ""}, ${plural(blocks.length, "block")}` : undefined}>
      {!d ? (got.error ? <p className="note lvl-error">{got.error.message}</p> : <Loading />) : !blocks.length ? (
        <p className="muted">No block has run yet.</p>
      ) : (
        <div className="runs">
          {series.length > 0 && (
            <div className="panel-plot-col runs-plot" data-outcomes={series.map((x) => x.label).join(",")}>
              <Plot times={d.times} series={series} kind="bar" stacked unit="" yMin={0} legend />
            </div>
          )}
          <table className="runs-blocks" aria-label="Each block's runs">
            <thead><tr><th>block</th><th className="num">runs</th><th>failed</th><th>duration</th><th className="num">p50</th><th className="num">p90</th>{costed && <th>cost</th>}</tr></thead>
            <tbody>
              {blocks.slice(0, def.n ?? 8).map((b) => {
                const bad = (b.outcomes.failed || 0) + (b.outcomes["timed-out"] || 0);
                return (
                  <tr key={b.block} data-block={b.block}>
                    <th scope="row"><AppLink to={agentHref(b.block)}>{b.block}</AppLink></th>
                    <td className="num">{fmt(b.runs)}</td>
                    <td className={bad ? "lvl-bad" : "muted"}>{bad ? fmt(bad) : "none"}</td>
                    <td>{b.seconds?.histogram?.length ? <DurHist rows={b.seconds.histogram} label={`${b.block}: its durations`} /> : <span className="muted">–</span>}</td>
                    <td className="num">{b.seconds ? dur(b.seconds.p50) : "–"}</td>
                    <td className="num">{b.seconds ? dur(b.seconds.p90) : "–"}</td>
                    {costed && (
                      <td className="runs-cost" title={b.cost_usd != null ? `$${b.cost_usd.toFixed(2)}` : "no cost recorded"}>
                        <span className="bars-bar"><span style={{ width: `${(100 * (b.cost_usd || 0)) / most}%` }} /></span>
                        <span className="num">{b.cost_usd != null ? `$${b.cost_usd.toFixed(2)}` : "–"}</span>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
          {blocks.length > (def.n ?? 8) && <p className="muted small">and {plural(blocks.length - (def.n ?? 8), "more block")}</p>}
        </div>
      )}
    </Framed>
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
                <span key={g} data-line={g || "own"}><span className="costs-swatch" style={{ background: colour(i) }} />{lineName(g)}{g ? " (ergostat's own)" : ""}</span>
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
  glance: { label: "A system at a glance: its work, modelling and health", Frame: GlanceFrame },
  runs: { label: "Runs: by outcome over time, each block's durations and cost", Frame: RunsFrame },
};
