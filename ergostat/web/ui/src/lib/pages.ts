import type { PanelDef } from "../components/panels/types";
import type { Variables } from "../state/variables";

/* ergostat's own pages, by name. Their default dashboards are configuration: today's in lib/designs/current.json (the
   `current` design set), each design's in its own set (lib/designs). A page draws its design's dashboard (with its own
   head and filters around it), and is edited where it is drawn (components/panels/EditableDashboard.tsx): saved, it is
   the model's own dashboard in its place (each system's `overview`, `goals`, `agents`, `events` by name, in that
   system's file; `page: agent`; a projection's own `dashboards: list:` and `show:`), drawn at its address instead
   (lib/systemRoutes.ts). */

export type PageName = "overview" | "diagrams" | "goals" | "agents" | "events" | "inbox" | "agent" | "goal" | "item"
  | "session" | "projection";

/** A page's default dashboard: its title, its panels, and its variables. */
export type PageDef = { title: string; panels: PanelDef[]; variables?: Variables };

/** The built-in projections whose list pages are the Goals and Agents pages. */
export const GOAL = "ergostat.goal";
export const AGENT = "ergostat.agent";

/** The default dashboards every system has, with their links' words (spec/routes.py DEFAULTS), by the nav bar's
 *  section: ergostat's own irreducible pages (the drawing and the record), then the list pages of its own projections
 *  the owner works in (the Inbox, Goals and Agents: ergostat.inbox's, ergostat.goal's and ergostat.agent's). */
export const NAV_FIXED: [string, string][] = [["overview", "Overview"], ["diagrams", "Diagrams"], ["events", "Events"]];
export const NAV_OWN: [string, string][] = [["inbox", "Inbox"], ["goals", "Goals"], ["agents", "Agents"]];
export const DEFAULTS: [string, string][] = [...NAV_FIXED, ...NAV_OWN];
/** The built-in projections that are pages of the nav bar's own section (never again in its ergostat menu). */
export const PAGED_PROJECTIONS = ["ergostat.inbox", GOAL, AGENT];
