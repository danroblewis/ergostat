import { createContext, useContext, useEffect, useMemo, type ReactNode } from "react";
import type { ItemPages, ProjectPages } from "../lib/designs";
import { useLocation } from "react-router-dom";
import { useApi } from "../hooks/useApi";
import { setRouteTable } from "../lib/hrefs";
import { setMaterializations, type MaterializationRoute } from "../lib/routes";
import { resolve, type Resolved, type RouteTable } from "../lib/systemRoutes";

/* What the page's addresses name, asked for the whole app: the dashboards the model declares and its materializations with
   their id globs and groups (GET /api/routes), and the route table: every system's scope, the segments of each, and
   which scopes contain each materialization, goal and agent (GET /api/route-table, lib/systemRoutes.ts). Asked again every
   15 s, so a dashboard, materialization or system added to the model shows without a reload. */

export type DashboardListed = {
  name: string; title: string; description?: string; panels: number; window?: number | null; declared: boolean;
  nav?: string | null; page?: string | null;
  /** a materialization's own (`materializations: P: dashboards:`): P, and which (list at /P, show at /P/REST) */
  materialization?: string | null; role?: "list" | "show" | null;
  /** the system it is written in (its file's `defaults: system:`, or its own `system:`); none: the top level */
  system?: string | null;
};
type Routes = { dashboards: DashboardListed[]; materializations: MaterializationRoute[]; reserved: string[]; builtin: string[];
  /** the project's `page-design:` ("": none set) */
  design?: string;
  /** the project's own pages (`pages:`), each as GET /api/dashboard/NAME?plain=1 says a dashboard */
  pages?: Record<string, any>;
  /** each item's own page, by materialization then key, each as a dashboard is said */
  items?: Record<string, Record<string, any>>;
  /** every item of a kind's page, by materialization then the kind (its items' keys' first part) */
  kinds?: Record<string, Record<string, any>> };

type Known = { list: DashboardListed[] | undefined; materializations: MaterializationRoute[] | undefined; table: RouteTable | undefined;
  failed: boolean;
  /** the project's `page-design:` (state/design.tsx): undefined while not known, or none set */
  design?: string;
  /** the project's own pages (`pages:`), by the page's name: each drawn over the design's (lib/designs pageLevels) */
  pages: ProjectPages;
  /** each item's own page (a materialization's `dashboards: items:`), by materialization then the item's key */
  items: ItemPages;
  /** every item of a kind's page (a materialization's `dashboards: kinds:`, a built-in's `pages: P: kinds:`), by materialization
   *  then the kind: an Inbox entry's `change` (/ergostat.inbox/change/KEY) */
  kinds: ItemPages;
  /** ask again now (a dashboard was saved) */
  refresh: () => void };
const Ctx = createContext<Known>({ list: undefined, materializations: undefined, table: undefined, failed: false, pages: {}, items: {}, kinds: {}, refresh: () => {} });

/** The project's pages as the page draws a default: its title, panels (as declared, rows holding theirs), variables. */
const pagesOf = (raw: Record<string, any>): ProjectPages => Object.fromEntries(Object.entries(raw).map(([k, d]) =>
  [k, { title: d?.title || "", panels: Array.isArray(d?.panels) ? d.panels : [],
    ...(d?.variables && Object.keys(d.variables).length ? { variables: d.variables } : {}),
    ...(d?.density === "compact" ? { density: "compact" as const } : {}) }]));

export function DashboardsProvider({ children }: { children: ReactNode }) {
  const { data, error, refresh } = useApi<Routes>("routes", {}, { every: 15000, window: false });
  const rt = useApi<RouteTable>("route-table", {}, { every: 15000, window: false });
  useEffect(() => { if (data) setMaterializations(data.materializations || []); }, [data]);
  if (data) setMaterializations(data.materializations || []);          // before this render's links are built
  if (rt.data) setRouteTable(rt.data);
  const again = () => { refresh(); rt.refresh(); };
  const said = JSON.stringify(data?.pages || {});
  const pages = useMemo(() => pagesOf(JSON.parse(said)), [said]);     // the same while what is declared is
  const saidItems = JSON.stringify(data?.items || {});
  const items = useMemo(() => Object.fromEntries(Object.entries(JSON.parse(saidItems) as Record<string, Record<string, any>>)
    .map(([k, ds]) => [k, pagesOf(ds) as Record<string, any>])) as ItemPages, [saidItems]);
  const saidKinds = JSON.stringify(data?.kinds || {});
  const kinds = useMemo(() => Object.fromEntries(Object.entries(JSON.parse(saidKinds) as Record<string, Record<string, any>>)
    .map(([k, ds]) => [k, pagesOf(ds) as Record<string, any>])) as ItemPages, [saidKinds]);
  return <Ctx.Provider value={{ list: data?.dashboards, materializations: data?.materializations, table: rt.data,
    design: data?.design || undefined, pages, items, kinds, failed: (!!error && !data) || (!!rt.error && !rt.data), refresh: again }}>{children}</Ctx.Provider>;
}

export const useDashboards = () => useContext(Ctx);

/** What the address names (lib/systemRoutes.ts resolve), and the scope it is in: the system whose dashboards and
 *  materializations the nav bar shows. An address that names nothing is at the top level. */
export function useAddress(): { at: Resolved | null; scope: string; table: RouteTable | undefined } {
  const { pathname } = useLocation();
  const { table } = useDashboards();
  const at = table ? resolve(table, pathname) : null;
  return { at, scope: at?.scope ?? "", table };
}

/** A materialization's own dashboard (`list` or `show`), when the model declares one. */
export function ownOf(list: DashboardListed[] | undefined, materialization: string, role: "list" | "show"): DashboardListed | undefined {
  return (list || []).find((d) => d.materialization === materialization && d.role === role);
}

/** The dashboard declared for a page of one thing (`page: agent|item|materialization`): undefined while not known, else it or null. */
export function useTemplateFor(page: string): DashboardListed | null | undefined {
  const { list, failed } = useDashboards();
  if (failed) return null;
  if (!list) return undefined;
  return list.find((d) => d.page === page) || null;
}

export { dashboardHref } from "../lib/hrefs";
