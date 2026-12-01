import { Page } from "../ui";
import { EditableDashboard, useEditing } from "./EditableDashboard";

/* A new dashboard (the nav bar's +): empty, edited from the first; Save asks its name and writes it under `dashboards:`
   with `nav: true` in the system whose nav bar made it (its file; the main file for the top level), so it is in that
   nav bar at /SYSTEM/NAME (/NAME). Nothing is kept until then. Made from the Query page's "Make a dashboard of this…"
   (`hint`: its query), the Draft with AI box is focused and the query is given the drafter as a hint. */
export default function NewDashboard({ system = "", onSaved, onCancel, hint }: {
  system?: string; onSaved: (name: string) => void; onCancel: () => void; hint?: { source: string; query: string };
}) {
  const ed = useEditing({ base: { title: "New dashboard", panels: [] }, target: { name: "", new: true, system }, start: true,
    bind: { system }, onDone: (name) => onSaved(name), onCancel, hint, drafting: !!hint });
  return (
    <Page title="New dashboard" className="dash" actions={<span className="dash-actions">{ed.bar}</span>}>
      <EditableDashboard ed={ed} />
    </Page>
  );
}
