import { Spark } from "./charts/Spark";
import { measuredRows } from "./diagram/PartDetail";
import { Fields } from "./Table";
import { AgentLink, ItemLink } from "./links";
import { Muted, Rung, StatusWord } from "./ui";
import { ago, dur, fmt } from "../lib/format";
import { goalKeeps, goalWord } from "../lib/goals";

/* A goal's correction at work, as its page's panels draw it from /api/loops/NAME (ergostat/correction.py, SPEC §8):
   its value over the window with where it should be shaded, and whether it is closing; what acts on it, each with its
   rung and its recent runs; what measures it and what its stock is measured from; and a maker of changes' steps as a
   funnel. */

const TREND: Record<string, string> = { closing: "closing", widening: "widening", flat: "not moving", met: "within it" };

/** Its value over the window, the allowed region shaded, and whether the distance outside it is closing. */
export function GoalError({ lp }: { lp: any }) {
  const pts = (lp.points || []) as [number, number][];
  const t = lp.trend;
  return (
    <div className="goal-error" data-goal-error>
      <p>
        <StatusWord status={goalWord(lp)} />{` · it ${goalKeeps(lp)}; now ${fmt(lp.value)}`}
        {lp.off_by_words && lp.status === "off" ? `, ${lp.off_by_words}` : ""}
        {t ? <span data-trend={t.word}>{` · ${TREND[t.word] || t.word}${t.word === "closing" || t.word === "widening" ? ` by ${fmt(Math.abs(t.per_hour))} an hour` : ""}`}</span> : null}
      </p>
      {pts.length > 1 ? <Spark points={pts} w={560} h={120} allowed={lp.allowed} />
        : <Muted>No readings in the window yet.</Muted>}
      {lp.counted && <p className="muted small">A count: it never goes below 0, so the chart starts at 0.</p>}
    </div>
  );
}

/** What acts on it: each block or valve's agent, with its rung, whether it runs now, and its last runs. */
export function GoalActing({ lp }: { lp: any }) {
  const acts = (lp.acting || []) as any[];
  if (!acts.length) {
    return <p className="muted">{lp.open_loop ? "It acts on its schedule and reads nothing." : "Nothing acts for it: no block serves it, and no valve of its loop has an agent."}</p>;
  }
  return (
    <div className="goal-acting" data-goal-acting>
      {acts.map((a) => (
        <div key={a.name} className="goal-actor" data-actor={a.name}>
          <p><b><AgentLink name={a.name} /></b> <Rung rung={a.rung} /> <Muted>{a.kind || ""}</Muted>
            {a.schedule ? <Muted>{` · ${a.schedule}`}</Muted> : null}
            {a.valves?.length ? <Muted>{` · its valve${a.valves.length > 1 ? "s" : ""} ${a.valves.join(", ")}`}</Muted> : null}
            {a.running_since ? <span className="s-correcting">{` · running for ${dur(Date.now() / 1000 - a.running_since)}`}</span>
              : a.failing ? <span className="s-stuck"> · its last run failed</span> : null}
            {a.cost_usd != null ? <Muted>{` · $${fmt(a.cost_usd)} over these runs`}</Muted> : null}
          </p>
          {a.runs?.length ? (
            <table className="runs"><tbody>
              {a.runs.map((r: any) => (
                <tr key={r.run}>
                  <td><ItemLink id={`ergostat.run/${r.run}`}>{r.at ? ago(r.at) : "a run"}</ItemLink></td>
                  <td className={r.outcome === "failed" || r.outcome === "timed-out" ? "s-stuck" : undefined}>{r.outcome}</td>
                  <td>{r.error ? <Muted>{r.error}</Muted> : r.produced || <Muted>produced nothing</Muted>}</td>
                  <td className="num">{r.seconds != null ? dur(r.seconds) : ""}</td>
                  <td className="num">{r.cost_usd != null ? `$${fmt(r.cost_usd)}` : ""}</td>
                </tr>
              ))}
            </tbody></table>
          ) : <Muted>It has not run yet.</Muted>}
        </div>
      ))}
    </div>
  );
}

/** What measures it: its sensor, and what the stock it keeps is measured from. */
export function GoalMeasure({ lp }: { lp: any }) {
  return (
    <div data-goal-measure>
      <Fields caption="What measures it" fields={[
        ["keeps", lp.stock],
        ["sensor", (lp.sensors || []).join(", ") || <Muted>none: it cannot be measured</Muted>],
        ["last read", lp.last_read ? ago(lp.last_read) : <Muted>never</Muted>],
        ...measuredRows(lp.measured_from),
      ]} />
    </div>
  );
}

/** A maker of changes' steps so far, as a funnel: drafted, judged, past the judge, waiting for you or after, written,
 *  and those stopped on the way. */
export function GoalFunnel({ funnel }: { funnel: any[] }) {
  const most = Math.max(1, ...funnel.map((r) => r.n));
  return (
    <table className="goal-funnel" data-goal-funnel><tbody>
      {funnel.map((r) => (
        <tr key={r.step} data-step={r.step}>
          <td>{r.says}</td>
          <td className="num">{r.n}</td>
          <td className="funnel-bar"><span style={{ width: `${(100 * r.n) / most}%` }} className={r.step === "stopped" ? "stopped" : undefined} /></td>
          <td>{r.parts?.length ? <Muted>{r.parts.map((x: any) => `${x.n} ${x.says}`).join(", ")}</Muted> : null}</td>
        </tr>
      ))}
    </tbody></table>
  );
}
