import { useMemo } from "react";
import { EditableDashboard, useEditing } from "../../components/panels/EditableDashboard";
import { dashboardOf } from "../../lib/designs";
import type { Perspective } from "../../lib/pages";
import { usePage } from "../../state/design";

/* A perspective on the running system (/since, /progress, /forecast, /focus, and under each system): the owner's
   2026-12-05, "what progress has been made; a timeline of what happened since I last looked; predictions of the
   system's future state; what is important". Each is a dashboard made in advance (lib/designs/current.json), all
   model-query panels over the perspective's step (happened, progress, forecast, focus on: ergostat/modelquery/
   perspectives.py; docs/stories/16 to 19). Edited in place, it is saved as the dashboard of that name in that system,
   drawn here in its place, as the Inbox is. */

const EVERY = 15000;

export default function PerspectivePage({ page, system = "" }: { page: Perspective; system?: string }) {
  const { def, level } = usePage(page);
  const base = useMemo(() => dashboardOf(def), [def]);
  const ed = useEditing({ base, target: { name: page, system }, bind: { system }, level });
  return (
    <div className={`page perspective-page perspective-${page}`}>
      {ed.bar && <div className="page-edit">{ed.bar}</div>}
      <EditableDashboard ed={ed} every={EVERY} />
    </div>
  );
}
