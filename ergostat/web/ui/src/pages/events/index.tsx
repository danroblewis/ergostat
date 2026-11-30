import { useMemo } from "react";
import { Muted, Page } from "../../components";
import { EditableDashboard, useEditing } from "../../components/panels";
import { dashboardOf } from "../../lib/designs";
import { usePage } from "../../state/design";

/* A system's Events (/events for the top level, /SYSTEM/events), a dashboard made by ergostat (lib/designs: the design chosen, else lib/designs/current.json): one
   log (C7) of the event query as tall as what it shows, with its filter bar (`draw: {filter: [...], address: true,
   read: true}`, kinds/eventsFilter.tsx: the event query's box, "Unexplained only", the scope's words, the remotes'
   links and "Show runs", and how the query was read), what is chosen kept in the address (q=, runs=1, match=, about=, item=, machine=, remote=, from=, to=,
   window=1), so a link opens the same view; a sensor's observations and a goal's crossing link here. An event has no
   system: a system's are those behind what it contains (GET /api/events?system=); the top level's are every event.
   The page draws only its dashboard.

   window=1 is the old page's own "in the window" mode: the shared time window is ``window=`` too, so with window=1 the
   window shown is the default hour, and choosing another window in the header replaces the scope.

   Edited in place, it is saved as the dashboard named events of that system, drawn here in place of this page. */

const EVERY = 3000;          // ms: the record is asked again this often

export default function EventsPage({ system = "" }: { system?: string }) {
  const { def, level } = usePage("events");
  const base = useMemo(() => dashboardOf(def), [def]);
  const ed = useEditing({ base, target: { name: "events", system }, bind: { system }, level });
  return (
    <Page title={<>Events{system && <Muted>{` · behind what ${system} contains`}</Muted>}</>}>
      <div className="page-edit">{ed.bar}</div>
      <EditableDashboard ed={ed} every={EVERY} />
    </Page>
  );
}
