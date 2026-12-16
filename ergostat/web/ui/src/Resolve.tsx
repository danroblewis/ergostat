import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { AppLink, ErrorNote, Loading, Page } from "./components";
import { agentHref, dashboardHref, diagramHref, goalHref, itemHref, materializationHref, scopeHref } from "./lib/hrefs";
import { kindOf } from "./lib/designs";
import { AGENT, GOAL, type PageName } from "./lib/pages";
import { newAddress } from "./lib/oldWords";
import { idOf, isMaterialization, keyOf, materializationsOfId } from "./lib/routes";
import { PAGED, resolve, type RouteTable } from "./lib/systemRoutes";
import { keptDrop, keptGet, keptSet, newMaterializationKey } from "./lib/kept";
import { ownOf, useDashboards, type DashboardListed } from "./state/dashboards";
import { usePanelApi } from "./components/panels/usePanelApi";

/* Every address but the server's, read one segment at a time from the top level by lib/systemRoutes.ts (the same rules
   as spec/routes.py, over GET /api/route-table): in each scope a segment is a dashboard (the model's, or a default:
   overview, diagrams, goals, agents, query, inbox), a materialization the scope contains (its list; under it, its items), a goal
   or an agent under goals/ and agents/, or a subsystem. A deeper address of a thing also at a higher scope redirects
   (replace) to the top-most; a system's own address (/, /factory) to its Overview. ?builtin=1 draws ergostat's own
   page where the model's dashboard replaces it. Old addresses (/record, /diagram, /agent/NAME, /item/ID of one
   materialization, /MATERIALIZATION of a materialization not at the top level, /items/NAME, /d/NAME, /loops) lead to their new ones;
   /item/ID stays the page of an id no materialization sees, or several see. A new dashboard (the nav bar's +) is drawn
   wherever it was asked for, until it is saved under its name in that scope. */

const Overview = lazy(() => import("./pages/overview"));
const Diagram = lazy(() => import("./pages/diagram"));
const Goals = lazy(() => import("./pages/goals"));
const Goal = lazy(() => import("./pages/goals/GoalPage"));
const Agents = lazy(() => import("./pages/agents"));
const Agent = lazy(() => import("./pages/agents/AgentPage"));
const Materialization = lazy(() => import("./pages/items/MaterializationPage"));
const Item = lazy(() => import("./pages/items/ItemPage"));

/** An address under a materialization names its item's whole id (/doc/doc/q/2505.1); one that leaves out its glob's
 *  prefix (/doc/q/2505.1, /question/spec for question/spec) names the same item when no item has the shorter id: sent
 *  there once that is known. */
function WholeId({ name, id, children }: { name: string; id: string; children: ReactNode }) {
  const whole = idOf(name, id);
  const got = usePanelApi<any>(whole !== id ? `items/${encodeURIComponent(id)}` : null, { materialization: name }, null);
  const missing = whole !== id && !!got.error && !got.data;
  const there = usePanelApi<any>(missing ? `items/${encodeURIComponent(whole)}` : null, { materialization: name }, null);
  if (missing && there.data && !there.error) return <Navigate replace to={itemHref(whole, undefined, name)} />;
  return <>{children}</>;
}
const Proposed = lazy(() => import("./pages/items/ProposedMaterialization"));
const Query = lazy(() => import("./pages/query"));
const MakeGoal = lazy(() => import("./pages/query/MakeGoal"));
const SavedQuery = lazy(() => import("./pages/query/SavedQueryPage"));
const Inbox = lazy(() => import("./pages/inbox"));
// a dashboard the model declares: loaded when one is shown, so the first load does not bring every panel
const Declared = lazy(() => import("./components/panels/Declared").then((m) => ({ default: m.DeclaredDashboard })));
const NewDashboard = lazy(() => import("./components/panels/NewDashboard"));

/** Each system's default dashboards, drawn by ergostat's own pages. */
const DEFAULT_PAGES: Record<string, (system: string) => ReactNode> = {
  overview: (system) => <Overview key={system} system={system} />,
  diagrams: (system) => <Diagram key={system} system={system} />,
  goals: (system) => <Goals key={system} system={system} />,
  agents: (system) => <Agents key={system} system={system} />,
  query: (system) => <Query key={system} system={system} goalAction={(asked, done) => <Suspense fallback={null}><MakeGoal asked={asked} onDone={done} /></Suspense>} />,
  inbox: (system) => <Inbox key={system} system={system} />,
};

/** ergostat's own page for an address, a link to it from a dashboard drawn in its place. */
function OwnLink({ pathname, search }: { pathname: string; search: string }) {
  const q = new URLSearchParams(search);
  q.set("builtin", "1");
  return <AppLink className="small" to={`${pathname}?${q}`} title="What ergostat draws here when the model names nothing">ergostat's own page</AppLink>;
}

/** A dashboard's name in its system (factory.board is board in factory). */
const localOf = (name: string, system: string) => (system && name.startsWith(system + ".") ? name.slice(system.length + 1) : name);

/** An address with a query added ("?a=1" or "a=1"). */
const joined = (to: string, keep: string) => { const k = keep.replace(/^\?/, ""); return k ? `${to}${to.includes("?") ? "&" : "?"}${k}` : to; };

export default function Resolve() {
  const { pathname, search, hash, state } = useLocation();
  const navigate = useNavigate();
  const { list, table, failed, items, kinds } = useDashboards();
  const q = new URLSearchParams(search);
  const builtin = q.get("builtin") === "1";
  const go = (to: string, keep = search) => <Navigate replace to={joined(to, keep) + hash} />;

  if (!table || !list) return failed ? <Page title="ergostat"><ErrorNote error="The server does not answer the page's addresses (GET /api/route-table)." /></Page> : <Loading />;
  const now = newAddress(pathname, search, isMaterialization("projections"));
  if (now) return <Navigate replace to={now + hash} state={state} />;
  const at = resolve(table, pathname);
  if (q.get("workbench") && q.get("proposal")) {               // a drafted materialization, opened in the workbench
    return <Proposed key={`${q.get("workbench")}:${q.get("proposal")}`} name={q.get("workbench")!} proposal={q.get("proposal")!} />;
  }
  if ((state as any)?.newDashboard || q.get("new") === "dashboard") {   // (at its own address: ?new=dashboard)
    const system = at?.scope ?? "";
    const h = (state as any)?.hint;
    return <NewDashboard key={(state as any)?.newDashboard ?? "new"} system={system}
      hint={h && typeof h.source === "string" && typeof h.query === "string" ? { source: h.source, query: h.query } : undefined}
      onSaved={(name) => navigate(`${table.scopes[system]?.path.replace(/\/$/, "") || ""}/${encodeURIComponent(localOf(name, system))}`)}
      onCancel={() => navigate(-1)} />;
  }
  // the nav bar's + after the materializations: until saved. Kept in the browser too (lib/kept.ts): a change to the address's
  // query (a search, the window) replaces the history entry without its state, and a reload drops it
  const st = state as any;
  const ask = st?.newMaterialization ? { name: String(st.newMaterialization), system: String(st.system || ""), at: st.at }
    : keptGet<{ name: string; system: string; at: unknown }>(newMaterializationKey(pathname));
  if (ask && !(at?.kind === "materialization" && at.name === ask.name)) {
    if (st?.newMaterialization) keptSet(newMaterializationKey(pathname), ask);
    const done = () => keptDrop(newMaterializationKey(pathname));
    return <Materialization key={`new:${ask.name}:${ask.at}`} materialization={ask.name} system={ask.system} creating
      onCreated={() => { done(); navigate(pathname, { replace: true }); }} onCancel={() => { done(); navigate(-1); }} />;
  }
  if (ask) keptDrop(newMaterializationKey(pathname));                   // saved: the model has it now
  const system = at?.scope ?? "";
  const own = <OwnLink pathname={pathname} search={search} />;
  // drawn in place of one of ergostat's pages (`page`): its Save offers every such page in the project too (`pages:`),
  // and an item's page (`item`: its materialization and key) this item alone
  const declared = (name: string, bind: Record<string, string>, resettable = true, page?: PageName, every = false,
    item?: { materialization: string; key: string }) =>
    <Declared key={`${name}:${JSON.stringify(bind)}`} name={name} bind={{ system, ...bind }} resettable={resettable}
      level={page ? { page, from: `its own dashboard, ${name}`, own: false, materialization: bind.materialization, system: system || undefined,
        ...(every ? { one: page === "agent" || page === "goal" ? `Save for every ${page}` : `Save as the dashboard ${name} (every ${page} page)` } : {}),
        ...(item ? { item: { ...item, own: false } } : {}) } : undefined}
      actions={resettable ? () => own : undefined} />;   // (a dashboard of the owner's own, in no page's place: no own page to link)
  // an item with a page of its own (its materialization's `dashboards: items: KEY:`): drawn over everything else (lib/designs pageLevels)
  const itsOwn = (materialization: string, key: string) => !builtin && !!items[materialization]?.[key];
  // its kind's (`dashboards: kinds: KIND:`, a built-in's `pages: P: kinds:`: every Inbox entry of a kind's): drawn under
  // the item's own and over the materialization's own show dashboard (lib/designs pageLevels)
  const itsKind = (materialization: string, key: string) => { const k = kindOf(key); return !builtin && !!k && !!kinds[materialization]?.[k]; };
  const template = (page: string) => list.find((d) => d.page === page);
  /** An item's page: its own, its kind's, its materialization's own show dashboard, the `page: item` dashboard, else the
   *  design's (ItemPage, lib/designs pageLevels). */
  const itemPage = (name: string, id: string) => <WholeId key={`${name}:${id}`} name={name} id={id}>{itemPageOf(name, id)}</WholeId>;
  const itemPageOf = (name: string, id: string) => {
    const key = keyOf(name, id), one = { materialization: name, key };
    // a query looked at or kept: a dashboard of its answer's panels (pages/query/SavedQueryPage.tsx)
    if (name === "ergostat.query" && !builtin && !itsOwn(name, key)) return <SavedQuery key={id} id={id} system={system} />;
    if (itsOwn(name, key) || itsKind(name, key)) return <Item key={`${name}:${id}`} id={id} materialization={name} system={system} />;
    const mine = !builtin && ownOf(list, name, "show");
    if (mine) return declared(mine.name, { item: id, materialization: name }, true, "item", false, one);
    const t = !builtin && template("item");
    return t ? declared(t.name, { item: id, materialization: name }, true, "item", true, one) : <Item key={`${name}:${id}`} id={id} materialization={name} system={system} />;
  };
  // (an address the route table does not name: an old one, or an item of one of ergostat's own no scope holds, drawn
  // as any item's page is)
  if (!at) return old(table, pathname, search, q, hash, itemPage) ?? <NothingHere pathname={pathname} />;
  if (at.redirect) return go(at.redirect);                         // a deeper address: the top-most

  switch (at.kind) {
    case "system":
      return go(scopeHref(system, "overview"));
    case "dashboard": {
      const local = localOf(at.name, system);
      if (local === "diagrams" && q.get("system") && q.get("system") !== system) {    // the old ?system=: its own
        const rest = new URLSearchParams(search);
        const s = rest.get("system")!;
        rest.delete("system");
        if (s in table.scopes) return go(diagramHref({ system: s }), rest.size ? `?${rest}` : "");
      }
      const mine: DashboardListed | undefined = list.find((d) => d.name === at.name && d.declared);
      if (at.materialization) {                                         // the model's dashboard named as a materialization there
        return builtin ? <Materialization key={at.materialization} materialization={at.materialization} system={system} />
          : declared(at.name, { materialization: at.materialization }, true, "materialization");
      }
      if (mine && !(builtin && DEFAULT_PAGES[local])) return declared(at.name, {}, !!DEFAULT_PAGES[local], DEFAULT_PAGES[local] ? local as PageName : undefined);
      const page = DEFAULT_PAGES[local];
      return page ? page(system) : <NothingHere pathname={pathname} />;
    }
    case "materialization": {
      const name = at.name;
      if (PAGED[name]) return go(scopeHref(system, PAGED[name][0]));   // ergostat.goal's list: Goals; ergostat.agent's: Agents
      const mine = !builtin && ownOf(list, name, "list");
      if (mine) return declared(mine.name, { materialization: name }, true, "materialization");
      const t = !builtin && template("materialization");
      return t ? declared(t.name, { materialization: name }, true, "materialization", true) : <Materialization key={name} materialization={name} system={system} />;
    }
    case "item": {
      const name = at.name, id = at.id!;
      if (PAGED[name] && id.startsWith(name + "/")) {               // a goal's or agent's object: its own page
        const rest = id.slice(name.length + 1);
        const to = PAGED[name][1] === "goal" ? goalHref(rest, system) : agentHref(rest, system);
        if (to !== pathname) return go(to);
      }
      return itemPage(name, id);
    }
    case "goal": {
      const t = !itsOwn(GOAL, at.name) && !builtin && template("goal");
      return t ? declared(t.name, { goal: at.name, item: `${GOAL}/${at.name}` }, true, "goal", true, { materialization: GOAL, key: at.name })
        : <Goal key={at.name} name={at.name} system={system} />;
    }
    case "agent": {
      const t = !itsOwn(AGENT, at.name) && !builtin && template("agent");
      return t ? declared(t.name, { agent: at.name, item: `${AGENT}/${at.name}` }, true, "agent", true, { materialization: AGENT, key: at.name })
        : <Agent key={at.name} name={at.name} system={system} />;
    }
  }
  return <NothingHere pathname={pathname} />;
}

/** The removed perspective pages' addresses → the Query page's query each drew (the model query's steps:
 *  ergostat/modelquery/perspectives.py, docs/QUERYING.md). */
const PERSPECTIVES: Record<string, string> = {
  since: "$system | since 1h | happened",
  progress: "$system | progress",
  forecast: "$system | forecast",
  focus: "$system | focus on ($system | goals stuck, correcting)",
};

/** An old address, at its new one where it has one; /item/ID (an id no materialization, or several, see) drawn here. */
function old(t: RouteTable, pathname: string, search: string, q: URLSearchParams, hash: string,
  itemPage: (materialization: string, id: string) => ReactNode): ReactNode | null {
  const parts = pathname.split("/").filter(Boolean).map((s) => { try { return decodeURIComponent(s); } catch { return s; } });
  const [head = "", ...rest] = parts;
  const go = (to: string, keep = search) => <Navigate replace to={joined(to, keep) + hash} />;
  const without = (...ks: string[]) => { const n = new URLSearchParams(q); ks.forEach((k) => n.delete(k)); return n.toString(); };
  if (head === "record" && !rest.length) return go(scopeHref("", "query", "source=events"));
  if (head === "diagram" && !rest.length) {
    const s = q.get("system") || "";
    return go(diagramHref({ system: s }), s in t.scopes ? without("system") : search);
  }
  if (head === "loops") return go(scopeHref("", "goals"));
  // the Since, Progress, Forecast and Focus pages, removed by the owner on 2026-12-06 ("i was asking to use these as
  // guidance in developing the Query system"): their addresses, in any system, open its Query page on the step's query
  const last = parts[parts.length - 1] ?? "";
  const step = Object.hasOwn(PERSPECTIVES, last) ? PERSPECTIVES[last] : null;
  if (step) {
    const path = `/${parts.slice(0, -1).map(encodeURIComponent).join("/")}`;
    const sys = Object.keys(t.scopes).find((s) => t.scopes[s].path.replace(/\/$/, "") === path.replace(/\/$/, ""));
    if (sys !== undefined) return go(scopeHref(sys, "query", `q=${encodeURIComponent(step)}`), without());
  }
  // a short address of a goal or an agent (/goals/NAME, /tasks/goals/NAME: written without its system's whole path),
  // at its one page when the model has one of that name
  const [seg, name] = parts.slice(-2);
  if (parts.length >= 2 && (seg === "goals" || seg === "agents")) {
    const to = seg === "goals" ? (name in t.goals ? goalHref(name) : null) : (name in t.agents ? agentHref(name) : null);
    if (to && to !== pathname) return go(to);
  }
  // a system named by its own name alone (/tasks/overview for /chirp/tasks/overview): at its whole path
  if (head && head in t.scopes && t.scopes[head].path !== `/${head}`) {
    const to = `${t.scopes[head].path.replace(/\/$/, "")}/${rest.map(encodeURIComponent).join("/")}`;
    if (to !== pathname) return go(to);
  }
  if (head === "agent" && rest.length) return go(agentHref(rest.join("/")));
  if (head === "agent") return go(scopeHref("", "agents"));
  if (head === "agents" && rest.length === 1) return <Agent key={rest[0]} name={rest[0]} />;   // one the model has not: said
  if (head === "d" && rest.length) return go(dashboardHref(rest.join("/")));
  if (head === "items") {
    const k = rest[0] || q.get("materialization");
    return k ? go(materializationHref(k), without("materialization")) : go(scopeHref("", "overview"), "");
  }
  if (head === "item" && rest.length) {
    const id = rest.join("/");
    const remote = q.has("remote");
    const ks = remote ? [] : materializationsOfId(id);
    const there = ks.length === 1 ? itemHref(id, undefined, ks[0].name) : null;   // an item of one materialization: there
    if (there && !there.startsWith("/item/")) return go(there);
    if (!remote && id.startsWith("ergostat.query/")) return itemPage("ergostat.query", id);   // (a saved query: its dashboard)
    return <Item key={id} id={id} materialization={ks.length === 1 ? ks[0].name : undefined} />;
  }
  if (head in t.materializations) {                     // a materialization's old top-level address: the scope that holds it
    const to = rest.length ? itemHref(idOf(head, rest.join("/")), undefined, head) : materializationHref(head);
    if (to !== pathname) return go(to);
  }
  if (isMaterialization(head)) {                        // one of ergostat's own that no scope holds: its pages here
    return rest.length ? itemPage(head, idOf(head, rest.join("/")))
      : <Materialization key={head} materialization={head} />;
  }
  return null;
}

function NothingHere({ pathname }: { pathname: string }) {
  return (
    <Page title="Nothing here">
      <p className="muted">The model names nothing at {pathname}: no dashboard, no materialization, no system and no page of
        ergostat's. <AppLink to={scopeHref("", "overview")}>The overview</AppLink></p>
    </Page>
  );
}
