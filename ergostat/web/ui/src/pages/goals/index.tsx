import { useCallback, useEffect, useMemo, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import { GoalDetail, Note, useDetail } from "../../components";
import { EditableDashboard, useEditing } from "../../components/panels/EditableDashboard";
import type { PanelDef } from "../../components/panels/types";
import { windowNote } from "../../lib/format";
import { GOAL } from "../../lib/pages";
import { headed, pageDashboard } from "../../lib/designs";
import { useDesign } from "../../state/design";
import { useStatus } from "../../state/status";

/* Goals (/goals, /SYSTEM/goals), a dashboard made in advance (lib/designs: the design chosen, else lib/designs/current.json): the list page of the built-in projection
   ergostat.goal (each goal of the model an object, folded from its crossings: its summary, the page's heading; its
   graph of states; what its objects hold; its objects), with the goals' own panels: the goals off, each saying where
   its loop is stuck, the quiet systems (drawn only when a system is quiet) and every goal as its loop reads now. A
   click in that table opens the goal's detail beside the page, the goal chosen kept in the address (?select=NAME): the
   page's own, handed to the panel; a goal's own page is its object's (pages/goals/GoalPage.tsx). Edited in place, it
   is saved as the dashboard named goals of that system, drawn here in place of this page. */


const EVERY = 3000;

export default function GoalsPage({ system = "" }: { system?: string }) {
  const { status } = useStatus();
  const detail = useDetail();
  const [q, setQ] = useSearchParams();
  const selected = q.get("select");

  const open = useCallback((name: string) => {
    setQ((p) => { const n = new URLSearchParams(p); n.set("select", name); return n; }, { replace: true });
  }, [setQ]);
  const shown = useRef<string | null>(null);
  useEffect(() => {
    if (selected && detail.key !== `goal:${selected}`) detail.open(`goal:${selected}`, <GoalDetail key={selected} name={selected} />);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected]);
  // the panel closed (or showing something else): the address forgets the goal
  useEffect(() => {
    const was = shown.current;
    shown.current = detail.key;
    if (was?.startsWith("goal:") && detail.key !== was && selected === was.slice(5)) {
      setQ((p) => { const n = new URLSearchParams(p); n.delete("select"); return n; }, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail.key]);

  const { design } = useDesign();
  const base = useMemo(() => pageDashboard("goals", design), [design]);
  const ed = useEditing({ base, target: { name: "goals", system }, bind: { system } });
  const decorate = useMemo(() => (d: PanelDef) => (d.panel === "goals" ? { ...d, onOpen: open, selected }
    : d.panel === "projection-summary" && d.projection === GOAL && !headed(base.panels) ? { ...d, heading: 1 } : d), [open, selected, base]);
  const w = windowNote(status);

  return (
    <div className="page goals-page">
      {ed.bar && <div className="page-edit">{ed.bar}</div>}
      <EditableDashboard ed={ed} every={EVERY} decorate={decorate} />
      {w && <Note>Time off and back in: {w}. Back in: typically, from going off to holding again.</Note>}
    </div>
  );
}
