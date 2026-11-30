import { type ReactNode, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import type { RecordEvent } from "../../events";
import { crossingsTitle, decisionsTitle, GoalCrossings, GoalDecisions } from "../../goalRecord";
import { RecordEvents, RemoteEvents } from "../../recordEvents";
import { PanelFrame } from "../../charts/PanelView";
import { Async } from "../../ui";
import type { PanelBodyProps, PanelKind } from "../types";
import { usePanelApi } from "../usePanelApi";
import { asQueryPanel, paramsOf } from "./core";
import { EventsFilter, filteredDef } from "./eventsFilter";

/* The record group's kinds of panel (each also declared in ergostat/spec/dashboards.py, its record block):
   - events: the record's events (GET /api/events), newest first, a run of identical ones folded, a click showing an
     event in the side panel; `system` only those behind what that system contains ("" every one); `remote` names a
     remote whose events are shown instead, read there (SPEC §4c); `query` the event query (plain words a full-text
     search, else an expression of the event, unexplained() the events no projection takes: SPEC §5a), read through
     its index, its count and how it was read said above the events; `filter: true` draws its filter bar above them
     (the query box, "Unexplained only", the scope's words, the remotes' links, "Show runs": eventsFilter.tsx), what
     is chosen kept in the page's address (q=, runs=, the scope) over its own parameters; `sessions` the conversation
     of an agent's latest AI session, a run's or a session's (their claude.* events: sessionlog.py); `quiet: true` not
     drawn while it has no events (a page's: a run with no AI session);
   - goal-crossings, goal-decisions: what a goal's loop recorded in the window (GET /api/loops/{goal}). */

/** What an events panel asks GET /api/events, by the endpoint's own names (none: its newest 80). */
export const EVENTS_PARAMS = ["match", "query", "item", "about", "machine", "runs", "window", "from", "to", "n", "system",
  "sessions"] as const;

const wrap = (def: PanelBodyProps["def"]) => (def.fit ? "panel-events" : "panel-table panel-events");

/** A query's answer (GET /api/events?query=): its events, and how many matched and how they were read. */
interface Queried { events: RecordEvent[]; total: number; shown: number; scanned?: boolean; exact?: boolean; capped?: boolean;
  candidates?: number; walked?: number; unexplained?: string; dropped?: number; took_ms?: number }

function QuerySays({ a }: { a: Queried }) {
  const how = a.scanned ? `the newest ${a.walked ?? ""} events scanned: no part of the query is indexed`
    : a.exact ? "from the index" : `${a.candidates ?? 0} candidates from the index, each evaluated`;
  return (
    <>
      {a.unexplained && <p className="note" data-testid="events-unexplained-note">{a.unexplained}</p>}
      <p className="muted small" data-testid="events-query-count">
        {a.unexplained && !a.total ? "Unexplained events: not counted"
          : `${a.total} event${a.total === 1 ? "" : "s"} match`}{a.shown < a.total ? `, the newest ${a.shown} shown` : ""}
        {` · ${how}${a.capped ? " (cut at the most it reads)" : ""}`}
        {a.dropped ? ` · ${a.dropped} a projection now takes left out` : ""}
      </p>
    </>
  );
}

type EventsAnswer = { data?: RecordEvent[] | Queried; error: Error | null };

function LocalEventsBody({ def, every, refreshKey, pre }: PanelBodyProps & { pre?: EventsAnswer }) {
  const asked = paramsOf(def, ...EVENTS_PARAMS);
  const own = usePanelApi<RecordEvent[] | Queried>(pre ? null : "events", { n: 80, ...asked }, every, refreshKey);
  const got = pre || own;
  const d = got.data;
  const queried = d && !Array.isArray(d) ? d : null;
  const listed = { data: queried ? queried.events : (d as RecordEvent[] | undefined), error: got.error };
  return (
    <div className={wrap(def)}>
      {queried && <QuerySays a={queried} />}
      <RecordEvents got={listed} match={(def.query as string | undefined) || def.match} scope={asked} />
    </div>
  );
}

function RemoteEventsBody({ def, every, refreshKey }: PanelBodyProps) {
  const got = usePanelApi<any>("events", { n: 80, ...paramsOf(def, "remote", "match", "n") }, every, refreshKey);
  return <div className={wrap(def)}><RemoteEvents remote={String(def.remote)} got={got} match={def.match} /></div>;
}

function ListBody(p: PanelBodyProps) {
  return p.def.remote ? <RemoteEventsBody {...p} /> : <LocalEventsBody {...p} />;
}

/** With `filter: true`, its filter bar above its events, what is chosen kept in the address (eventsFilter.tsx). */
function FilteredBody(p: PanelBodyProps) {
  const [q] = useSearchParams();
  const key = q.toString();
  const def = useMemo(() => filteredDef(p.def, q), [p.def, key]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <EventsFilter def={def} own={p.def} />
      <ListBody {...p} def={def} />
    </>
  );
}

function EventsBody(p: PanelBodyProps) {
  return p.def.filter ? <FilteredBody {...p} /> : <ListBody {...p} />;
}

function useLoop({ def, every, refreshKey }: PanelBodyProps) {
  return usePanelApi<any>(def.goal ? `loops/${encodeURIComponent(def.goal)}` : null, {}, every, refreshKey);
}

function CrossingsBody(p: PanelBodyProps) {
  const lp = useLoop(p);
  const goal = String(p.def.goal || "");
  if (!goal) return <p className="note lvl-error">A goal-crossings panel needs goal:.</p>;
  return (
    <div className="panel-table">
      <Async state={lp} what="Its crossings">
        {(d) => d?.crossings?.length ? (
          <>
            {!p.def.title && <p className="muted small">{crossingsTitle(d)}</p>}
            <GoalCrossings goal={goal} lp={d} />
          </>
        ) : <p className="muted">{d ? `${goal} did not cross its bound in the window.` : `${goal} is not a goal.`}</p>}
      </Async>
    </div>
  );
}

function DecisionsBody(p: PanelBodyProps) {
  const lp = useLoop(p);
  const goal = String(p.def.goal || "");
  if (!goal) return <p className="note lvl-error">A goal-decisions panel needs goal:.</p>;
  return (
    <div className="panel-table">
      <Async state={lp} what="Its decisions">
        {(d) => d?.decisions?.count ? (
          <>
            {!p.def.title && <p className="muted small">{decisionsTitle(d)}</p>}
            <GoalDecisions goal={goal} lp={d} most={p.def.fit ? 50 : 12} />
          </>
        ) : <p className="muted">{d ? `${goal}'s controller decided nothing in the window.` : `${goal} is not a goal.`}</p>}
      </Async>
    </div>
  );
}

/** Framed; a quiet one (a page's) not drawn at all while it has no events, its answer then given to its body. */
function EventsFrame(p: PanelBodyProps & { tools?: ReactNode }) {
  const quiet = !!p.def.quiet && !p.def.remote && !p.def.filter;
  const got = usePanelApi<RecordEvent[] | Queried>(quiet ? "events" : null,
    { n: 80, ...paramsOf(p.def, ...EVENTS_PARAMS) }, p.every, p.refreshKey);
  const evs = got.data && !Array.isArray(got.data) ? got.data.events : got.data;
  if (quiet && !evs?.length) return null;
  return (
    <PanelFrame panel={asQueryPanel(p.def)} tools={p.tools} className="panel-kind-events">
      {quiet ? <LocalEventsBody {...p} pre={got} /> : <EventsBody {...p} />}
    </PanelFrame>
  );
}

export const RECORD: Record<string, PanelKind> = {
  events: { label: "Events of the record", Frame: EventsFrame },
  "goal-crossings": { label: "A goal's crossings", needs: "goal", Body: CrossingsBody },
  "goal-decisions": { label: "A goal's decisions", needs: "goal", Body: DecisionsBody },
};
