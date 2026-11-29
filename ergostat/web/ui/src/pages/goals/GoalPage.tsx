import { GOAL, GOAL_PANELS } from "../../lib/pages";
import { ObjectPage } from "../items/ObjectPage";

/* A goal's own address (/goals/NAME, /SYSTEM/goals/NAME, in the top-most scope that contains it): its object's item
   page (ergostat.goal/NAME: holding, off, unmeasured or removed; each time off and back in its history, with how long
   it lasted) with the goal's own panels: where its loop stops while it is off (the stuck line, kept current), its
   runbook, its loop alone on the diagram, its parts, its control loop, its crossings and decisions. Edited in place,
   it is saved as the `page: goal` dashboard, drawn on every goal's page in place of this one. */
export default function GoalPage({ name }: { name: string }) {
  return (
    <ObjectPage id={`${GOAL}/${name}`} projection={GOAL} title={name} className="goal-page" panels={GOAL_PANELS}
      target={{ name: "goal", page: "goal" }} bind={{ goal: name }} />
  );
}
