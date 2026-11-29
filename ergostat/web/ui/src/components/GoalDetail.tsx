import { crossingsTitle, decisionsTitle, GoalCrossings, GoalDecisions } from "./goalRecord";
import { GoalControlBox, GoalParts, GoalRunbook } from "./GoalParts";
import { GoalActing, GoalError, GoalMeasure } from "./GoalCorrection";
import { ItemLink } from "./links";
import { diagramHref } from "../lib/hrefs";
import { AppLink, Async, StatusWord } from "./ui";
import { useApi } from "../hooks/useApi";
import { fmt, op } from "../lib/format";
import { exceptional, goalWord } from "../lib/goals";

/* A goal's detail, in the side panel (details.js openLoopNow), composed of the goal panels' parts (GoalParts.tsx): its
   runbook (four lines), the remedy and its numbers, its parts along the loop, what breaks it, then its control loop
   (control.js): the process identified, its controller, and the proposals the owner accepts or dismisses; then its
   crossings and decisions. Not ported: its scope charts and the forecast ahead. */

/** A goal that misses its setpoint: where its loop stops (stuck) or where its correction is (correcting), then each
 *  step along it (its blocks' runs, the changes they made by what became of them, the stock), each linked to what it
 *  is about. */
export function GoalStuck({ stuck, word }: { stuck: any; word?: string }) {
  const link = (to: string | null | undefined, text: string) => (to ? <AppLink to={to}>{text}</AppLink> : <>{text}</>);
  return (
    <div className="goal-stuck" data-goal-stuck data-word={word}>
      <h3>{word === "correcting" ? "Where its correction is" : "Where it stops"}</h3>
      {stuck.says && <p>{link(stuck.link, stuck.says)}</p>}
      <ul>
        {(stuck.steps || []).map((s: any, i: number) => (
          <li key={i} className={s.stuck ? "stuck" : undefined}>
            {s.counts?.length ? (
              <>{String(s.says).split(": ")[0]}:{" "}
                {s.counts.map((k: any, j: number) => (
                  <span key={k.what}>{j ? ", " : ""}{link(k.link, `${k.n} ${k.says}`)}{k.latest ? ` (latest: “${k.latest}”)` : ""}</span>
                ))}
              </>
            ) : link(s.link, s.says)}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function GoalDetail({ name }: { name: string }) {
  const lp = useApi<any>(`loops/${encodeURIComponent(name)}`, {}, { every: 4000 });
  return (
    <Async state={lp} what="Goal">
      {(lp) => {
        const word = goalWord(lp);
        return (
          <>
            <div className="kind">{lp.open_loop ? "Goal, open loop" : "Goal"}</div>
            <h2>{name}{exceptional(word) && <> <StatusWord status={word} /></>}</h2>
            <GoalRunbook name={name} lp={lp} />
            {(lp.word === "stuck" || lp.word === "correcting") && lp.stuck && <GoalStuck stuck={lp.stuck} word={lp.word} />}
            {lp.points?.length > 1 && <GoalError lp={lp} />}
            <h3>What acts on it</h3>
            <GoalActing lp={lp} />
            <h3>What measures it</h3>
            <GoalMeasure lp={lp} />
            <GoalParts name={name} lp={lp} />
            {lp.breaking?.length > 0 && (
              <>
                <h3>{`Breaking it: ${lp.breaking_n} ${lp.per}${lp.breaking_n === 1 ? "" : "s"}`}</h3>
                <table><tbody>{lp.breaking.map((b: any, i: number) => {
                  const id = String(b.item ?? b.group);
                  return <tr key={i}><td>{id.includes("/") ? <ItemLink id={id} /> : id}</td><td className="num">{fmt(b.value)}</td></tr>;
                })}</tbody></table>
              </>
            )}
            <GoalControlBox goal={name} off={lp.off_share} />
            {(lp.gaps || []).map((g: string, i: number) => <p key={`g${i}`}><b className="lvl-warn">Cannot close: </b>{g}</p>)}
            {(lp.hints || []).filter((x: any) => x.about !== "loop").map((x: any, i: number) => <p key={`h${i}`}><b>Suggestion: </b>{op(x.says)}</p>)}
            {lp.crossings?.length > 0 && (
              <>
                <h3>{crossingsTitle(lp)}</h3>
                <GoalCrossings goal={name} lp={lp} />
              </>
            )}
            {lp.decisions?.count > 0 && (
              <>
                <h3>{decisionsTitle(lp)}</h3>
                <GoalDecisions goal={name} lp={lp} />
              </>
            )}
            <p><AppLink to={diagramHref({ around: `loop/${name}` })}>Draw this loop alone</AppLink></p>
          </>
        );
      }}
    </Async>
  );
}
