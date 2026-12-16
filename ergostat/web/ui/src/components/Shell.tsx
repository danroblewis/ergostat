import { useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { isPublic } from "../lib/api";
import { ago, clock, dur, recordedShort } from "../lib/format";
import { dashboardHref, diagramHref, itemHref, materializationHref, scopeHref } from "../lib/hrefs";
import { querySend, useSavedQueries, type SavedQuery } from "../lib/savedQueries";
import { DEFAULTS, NAV_FIXED, NAV_OWN, PAGED_MATERIALIZATIONS } from "../lib/pages";
import { THEME_WORDS, THEMES, useTheme } from "../state/theme";
import { useApi } from "../hooks/useApi";
import type { MaterializationRoute } from "../lib/routes";
import { ancillaryMark, scopedBy, type Scoped } from "../lib/scoped";
import { useRecordViews } from "../lib/use";
import { nameAt, PAGED, resolve, type RouteTable } from "../lib/systemRoutes";
import { useAddress, useDashboards, type DashboardListed } from "../state/dashboards";
import { goalsOff, useStatus, waitsOnYou, type SensorFailing } from "../state/status";
import { isWindow, WINDOW_WORDS, WINDOWS, type WindowKey, useTime } from "../state/time";
import { Menu, useMenuClose } from "./Menu";
// (the solver's explain view's status line: an inspection tool, never page content: src/inspect)
import { ExplainStatus } from "../inspect/ExplainStatus";
import { ElementsOverlay } from "../inspect/ElementsOverlay";

/* The app's frame: the header (brand, the System tree, run state, what waits for the owner, the chosen system's nav
   bar, the window) and the page beneath it. The system is the address's (useAddress: the scope it is read in), never
   kept anywhere else (cascading control: the nav bar is the chosen system's). The nav bar, in three sections between
   two bars: ergostat's irreducible pages (Overview, Diagrams, Events); the list pages of its own materializations the owner
   works in (Inbox with its waiting count, Goals, Agents) and "ergostat ▾", its other built-in materializations; then the
   owner's own: the model's dashboards with `nav:` (and the hover +), the materializations the system contains (an ancillary
   one greyer; those with one `group:` one menu labelled by the group) and the hover + for a new one. */

export function Shell({ children }: { children: ReactNode }) {
  const { since, whole } = useTime();
  const carried = since === "1h" || whole ? "" : `?window=${since}`;   // the window chosen, carried to the page gone to (the whole record: not)
  const { list, materializations, table } = useDashboards();
  const { scope, at } = useAddress();
  const s = scopedBy(table, scope);
  const segs = table?.scopes[scope]?.segments || {};
  const present = ([d]: [string, string]) => !table || !!segs[d];
  const fixed = NAV_FIXED.filter(present), own = NAV_OWN.filter(present);
  const navDashboards: [string, string][] = (list || []).filter((d) => d.nav != null && isScopes(d, scope, table))
    .map((d) => [dashboardHref(d.name), d.nav || d.title || d.name]);
  const builtIn = (p: MaterializationRoute) => p.name.startsWith("ergostat.");
  // (none until the route table is known: before it, the address's system is not, and the top level's would be drawn
  //  in its place, each one unmarked, then redrawn as the system's)
  const shown = !table ? [] : (materializations || []).filter((p) => !builtIn(p) && (s ? s.has("materializations", p.name) : p.declared));
  // ergostat's other built-in materializations, as the model compiled them: the top level's every one, a system's its own
  const others = (materializations || []).filter((p) => builtIn(p) && !PAGED_MATERIALIZATIONS.includes(p.name)
    && (!scope || !s || s.has("materializations", p.name)));
  const making = isNewDashboard(useLocation().search);
  useRecordViews();                                          // each page shown, with record-use: true (lib/use.ts)      // (a new dashboard is drawn at its own address: no tab is it)
  const link = ([d, label]: [string, string]) => (
    <NavLink key={d} to={scopeHref(scope, d) + carried} className={({ isActive }) => (!making && (isActive || ownPage(d)) ? "on" : undefined)}>
      {label}{d === "inbox" && <InboxCount />}</NavLink>
  );
  const ownPage = (d: string) => (d === "goals" && at?.kind === "goal") || (d === "agents" && at?.kind === "agent");
  return (
    <>
      <header className="bar">
        <span className="where">
          <Link className="brand" to={scopeHref("", "overview")}>ergostat</Link>
          <SystemTree table={table} scope={scope} carried={carried} />
          <RunState />
          <Failing />
          <EngineFaults />
          <Waits />
        </span>
        <nav id="nav" aria-label={`${scope || "The top level"}: its dashboards and materializations`}>
          <span className="nav-section" data-nav-section="ergostat">{fixed.map(link)}</span>
          <span className="nav-bar-sep" aria-hidden="true" />
          <span className="nav-section" data-nav-section="own">
            {own.map(link)}
            {others.length > 0 && <ErgostatMenu materializations={others} carried={carried} scoped={s} />}
          </span>
          <span className="nav-bar-sep" aria-hidden="true" />
          <span className="nav-section" data-nav-section="owner">
          {navDashboards.map(([to, label]) => (
            <NavLink key={to} to={to + carried} className={({ isActive }) => (isActive && !making ? "on" : undefined)}>{label}</NavLink>
          ))}
          <SavedQueriesNav carried={carried} />
          <NewDashboard path={table?.scopes[scope]?.path || "/"} />
          <MaterializationNav materializations={shown} carried={carried} scoped={s} />
          <NewMaterialization scope={scope} path={table?.scopes[scope]?.path || "/"} taken={(materializations || []).map((p) => p.name)} />
          </span>
        </nav>
        <span id="when"><Remark /><WindowMenu /><ThemeChoice /></span>
      </header>
      <main id="main">{children}</main>
      <ExplainStatus />
      <ElementsOverlay />
    </>
  );
}

/** Whether a dashboard the model writes is this scope's own, for its nav bar (not one in place of a default, or a
 *  materialization's list there, which have their own entries). */
function isScopes(d: DashboardListed, scope: string, t: RouteTable | undefined): boolean {
  if ((d.system || "") !== scope || d.page || d.materialization) return false;
  const local = scope && d.name.startsWith(scope + ".") ? d.name.slice(scope.length + 1) : d.name;
  const seg = t?.scopes[scope]?.segments[local];
  return !DEFAULTS.some(([x]) => x === local) && !seg?.materialization;
}

/** The default dashboard the page shown is (overview, diagrams, goals, agents, events, inbox), so choosing another
 *  system lands on the same one there: a goal's page on its Goals, an agent's on its Agents; anything else (a
 *  materialization's list, an item, a dashboard of the model's own) on its Overview. */
export function samePage(t: RouteTable, pathname: string): string {
  const r = resolve(t, pathname);
  if (!r) return "overview";
  if (r.kind === "goal") return "goals";
  if (r.kind === "agent") return "agents";
  if ((r.kind === "materialization" || r.kind === "item") && PAGED[r.name]) return PAGED[r.name][0];   // (their objects' own)
  if ((r.kind === "materialization" || r.kind === "item") && r.name === "ergostat.inbox") return "inbox";
  if (r.kind !== "dashboard" || r.materialization) return "overview";
  const local = r.scope && r.name.startsWith(r.scope + ".") ? r.name.slice(r.scope.length + 1) : r.name;
  return DEFAULTS.some(([x]) => x === local) ? local : "overview";
}

/** The System tree, top left: the top level first (the model's name, or Everything), then each system under the one
 *  it is within; choosing one goes to the same page there (samePage), else its overview. */
function SystemTree({ table, scope, carried }: { table: RouteTable | undefined; scope: string; carried: string }) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const { status } = useStatus();
  if (!table) return null;
  const page = samePage(table, pathname);
  const top = status?.name || "Everything";
  const rows: [string, number][] = [];
  const add = (parent: string, depth: number) => {
    for (const x of Object.keys(table.scopes).filter((k) => k !== "" && table.scopes[k].within === parent)) {
      if (rows.some(([r]) => r === x)) continue;
      rows.push([x, depth]);
      add(x, depth + 1);
    }
  };
  add("", 1);
  return (
    <Menu label={<><span className="muted small">System </span>{scope || top}</>} className="system-menu"
      title="The system the nav bar is of: systems contain systems">
      <Menu.Item checked={scope === ""} onSelect={() => navigate(scopeHref("", page) + carried)}>{top}</Menu.Item>
      {rows.map(([x, depth]) => (
        <Menu.Item key={x} checked={scope === x} onSelect={() => navigate(scopeHref(x, page) + carried)}>
          <span className="depth" style={{ width: `${depth * 1.1}em` }} aria-hidden="true" />{table.scopes[x].name || x}
        </Menu.Item>
      ))}
    </Menu>
  );
}

/** A new dashboard's own address: its scope's, with ?new=dashboard (no tab is marked while it is made there). */
export const newDashboardHref = (path: string) => `${path.replace(/\/$/, "") || "/"}?new=dashboard`;
export const isNewDashboard = (search: string) => new URLSearchParams(search).get("new") === "dashboard";

/** The + at the end of the nav bar's dashboards, seen on hover: a new, empty dashboard, drawn where the page is until it
 *  is saved under its name, in the system whose nav bar it is (Resolve.tsx, components/panels/NewDashboard.tsx). */
function NewDashboard({ path }: { path: string }) {
  const navigate = useNavigate();
  const { search } = useLocation();
  if (isPublic()) return null;
  const making = isNewDashboard(search);
  return (
    <button type="button" className={`ghost nav-new${making ? " on" : ""}`} onMouseEnter={placeWords} onFocus={placeWords} title="A new dashboard: saved under a name, it is in the nav bar"
      aria-label="New dashboard" aria-current={making ? "page" : undefined}
      onClick={() => navigate(newDashboardHref(path), { state: { newDashboard: Date.now() } })}>+<span className="nav-new-words">new dashboard</span></button>
  );
}

/** The + after the nav bar's materializations, seen on hover: a new materialization, asked its name (lowercase letters, digits
 *  and -), then its list page at the scope's address for it, in edit mode with a starting definition (Resolve.tsx,
 *  pages/items/MaterializationPage.tsx); nothing is in the model until it is saved there. */
function NewMaterialization({ scope, path, taken }: { scope: string; path: string; taken: string[] }) {
  const navigate = useNavigate();
  const [asking, setAsking] = useState(false);
  const [name, setName] = useState("");
  if (isPublic()) return null;
  const ok = /^[a-z][a-z0-9-]{0,63}$/.test(name);
  const go = () => {
    if (!ok) return;
    setAsking(false);
    setName("");
    const to = `${path.replace(/\/$/, "")}/${encodeURIComponent(name)}`;
    if (taken.includes(name)) navigate(to);
    else navigate(to, { state: { newMaterialization: name, system: scope, at: Date.now() } });
  };
  if (!asking) {
    return (
      <button type="button" className="ghost nav-new" onMouseEnter={placeWords} onFocus={placeWords} title="A new materialization: named, then defined and tried on its own page"
        aria-label="New materialization" onClick={() => setAsking(true)}>+<span className="nav-new-words">new materialization</span></button>
    );
  }
  return (
    <span className="nav-ask">
      <input autoFocus aria-label="The new materialization's name" placeholder="its name: lowercase, digits, -" value={name}
        onChange={(e) => setName(e.target.value.toLowerCase())}
        onKeyDown={(e) => { if (e.key === "Enter") go(); if (e.key === "Escape") { setAsking(false); setName(""); } }}
        onBlur={() => { if (!name) setAsking(false); }} />
      <button type="button" className="ghost" disabled={!ok} onClick={go}>Make</button>
    </span>
  );
}

/** The scope's materializations after a bar, each its own link to its list; those the model gives one `group:` are one
 *  menu, labelled by the group, in the place of the group's first. An ancillary one (defined in another system, or
 *  ergostat's own) is greyer, its title saying where it is defined. */
function MaterializationNav({ materializations, carried, scoped }: { materializations: MaterializationRoute[]; carried: string; scoped: Scoped | null }) {
  const navigate = useNavigate();
  const { at, table, scope } = useAddress();
  // (its name as the model writes it, never capitalised: ec2inst, not Ec2inst; a remote's by its short name in it)
  const named = (n: string) => materializations.find((p) => p.name === n)?.title || nameAt(table, "materializations", n, scope);
  const here = at && (at.kind === "materialization" || at.kind === "item") ? at.name : at?.materialization ?? null;
  const to = (name: string) => materializationHref(name, "", scoped?.system) + carried;
  const seen = new Set<string>();
  const out: ReactNode[] = [];
  for (const p of materializations) {
    const mark = ancillaryMark(scoped, "materializations", p.name);
    if (!p.group) {
      out.push(<NavLink key={p.name} to={to(p.name)} title={mark.title}
        className={({ isActive }) => [isActive || here === p.name ? "on" : "", mark.className || ""].join(" ").trim() || undefined}>{named(p.name)}</NavLink>);
    } else if (!seen.has(p.group)) {
      seen.add(p.group);
      const members = materializations.filter((q) => q.group === p.group);
      const all = members.every((q) => ancillaryMark(scoped, "materializations", q.name).className);
      out.push(
        <Menu key={`group:${p.group}`} label={p.group}
          buttonClassName={[members.some((q) => q.name === here) ? "on" : "", all ? "ancillary" : ""].join(" ").trim()}>
          {members.map((q) => <Menu.Item key={q.name} checked={q.name === here}
            onSelect={() => navigate(to(q.name))}>
            <span {...ancillaryMark(scoped, "materializations", q.name)}>{named(q.name)}</span></Menu.Item>)}
        </Menu>);
    }
  }
  return <>{out}</>;
}

/** "ergostat ▾": the model's other built-in materializations (ergostat.*: the system `ergostat`, ergostat's own bookkeeping, which
 *  `all` and `$system` leave out and `ergostat | ...` asks of; but the Inbox's, the Goals' and the Agents', which
 *  are pages of their own), each by its plain title with how many objects it has now (GET /api/materialization-counts; none when 0, "not counted" when nothing in the model makes them),
 *  leading to its list page; as the model compiles them, so a new built-in is here by itself. */
function ErgostatMenu({ materializations, carried, scoped }: { materializations: MaterializationRoute[]; carried: string; scoped: Scoped | null }) {
  const navigate = useNavigate();
  const { at } = useAddress();
  const counts = useApi<Record<string, number | null>>("materialization-counts", {}, { every: 15000, window: false });
  const here = at && (at.kind === "materialization" || (at.kind === "item" && at.name !== "ergostat.query")) ? at.name : null;   // (a saved query's page: its own nav link)
  const words = (p: MaterializationRoute) => p.title || title(p.name.slice("ergostat.".length));
  return (
    <Menu label="ergostat" className="nav-ergostat" title="ergostat's own materializations: what it keeps as objects"
      buttonClassName={materializations.some((p) => p.name === here) ? "on" : ""}>
      {[...materializations].sort((a, b) => words(a).localeCompare(words(b))).map((p) => (
        <Menu.Item key={p.name} checked={p.name === here} onSelect={() => navigate(materializationHref(p.name, "", scoped?.system) + carried)}>
          <span data-materialization={p.name} title={p.name}>{words(p)}</span>
          {counts.data && p.name in counts.data && (counts.data[p.name] == null
            ? <span className="nav-count muted" title="Nothing in the model makes these: modelling's drafting is off (ai: false)"> not counted</span>
            : counts.data[p.name] ? <span className="nav-count"> {counts.data[p.name]}</span> : null)}
        </Menu.Item>
      ))}
    </Menu>
  );
}

/** The queries the owner looked at most and lately, or kept, as dashboards in the nav bar (the pinned first; the best
 *  five: ergostat/savedqueries.py), each leading to its page (/ergostat.query/SIGNATURE, a dashboard of its answer's
 *  panels); then "proposed", the companion's proposals waiting (a model's companion design, examples/query-companion),
 *  each with why, to look at, accept (kept in the nav bar) or dismiss. Nothing without them. */
function SavedQueriesNav({ carried }: { carried: string }) {
  const got = useSavedQueries();
  const [said, setSaid] = useState<Record<string, string>>({});
  const d = got.data;
  if (!d || d.off) return null;
  const href = (q: SavedQuery) => itemHref(q.id, undefined, "ergostat.query");
  const tip = (q: SavedQuery) => [q.named ? q.name : `${q.name} (its own words)`, q.pinned ? "pinned" : `looked at ${q.looked}×, ${Math.round(q.dwell / 60)} min in all`,
    q.text].join("\n");
  const act = (q: SavedQuery, what: "save" | "dismiss") => querySend(what, { id: q.id })
    .then(() => { setSaid((m) => ({ ...m, [q.id]: what === "save" ? "kept" : "dismissed" })); got.refresh(); })
    .catch((e) => setSaid((m) => ({ ...m, [q.id]: String((e as Error).message || e) })));
  return (
    <>
      {d.bar.map((q) => (
        <NavLink key={q.id} to={href(q) + carried} title={tip(q)} data-saved-query={q.id}
          className={({ isActive }) => ["nav-saved-query", isActive ? "on" : ""].join(" ").trim()}>{q.name}</NavLink>
      ))}
      {d.proposals.length > 0 && (
        <Menu label={<>proposed<span className="nav-count" data-proposed-count>{d.proposals.length}</span></>} className="nav-proposed"
          title="Queries proposed for you, from what you looked at and said: accept to keep one in the nav bar">
          {() => d.proposals.map((q) => (
            <Menu.Block key={q.id}>
              <div className="nav-proposal" data-proposal={q.id}>
                <span><ClosingLink to={href(q)}>{q.name}</ClosingLink>
                {q.panels && q.panels.length > 1 && <span className="muted small"> · {q.panels.length} panels</span>}</span>
                {q.why && <div className="muted small">{q.why}{q.by ? ` (${q.by})` : ""}</div>}
                <div className="nav-proposal-acts">
                  {said[q.id] ? <span className="muted small" role="status">{said[q.id]}</span> : <>
                    <button type="button" onClick={() => act(q, "save")}>Accept</button>
                    <button type="button" onClick={() => act(q, "dismiss")}>Dismiss</button>
                  </>}
                </div>
              </div>
            </Menu.Block>
          ))}
        </Menu>
      )}
    </>
  );
}

/** A link in a menu that closes the menu as it is followed. */
function ClosingLink({ to, children }: { to: string; children: ReactNode }) {
  const close = useMenuClose();
  return <Link to={to} onClick={close}>{children}</Link>;
}

/** "Say…": a remark to no one (POST /api/remark, ergostat.remark.said): no agent is asked it; a block that listens for
 *  it (on: {event: ergostat.remark.said}) hears it. Only with an ergostat.yaml model. */
function Remark() {
  const got = useSavedQueries();
  const [text, setText] = useState("");
  const [said, setSaid] = useState("");
  const { pathname } = useLocation();
  if (!got.data || got.data.off || isPublic()) return null;
  const say = () => {
    const t = text.trim();
    if (!t) return;
    querySend("remark", { text: t, where: pathname }).then(() => { setText(""); setSaid("Said. No agent is asked it; blocks that listen hear it."); })
      .catch((e) => setSaid(String((e as Error).message || e)));
  };
  return (
    <Menu label="Say…" className="remark" right title="Say something to no one in particular: what matters, what you want to know. Blocks that listen hear it.">
      <Menu.Block>
        <label className="menu-label" htmlFor="remark-text">Say something, to no one in particular</label>
        <textarea id="remark-text" className="remark-text" rows={3} value={text} placeholder="the billing queue matters more this week"
          onChange={(e) => { setText(e.target.value); setSaid(""); }}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); say(); } }} />
        <span className="remark-acts"><button type="button" className="primary" disabled={!text.trim()} onClick={say}>Say it</button>
          <span className="muted small" role="status">{said || "⌘↵ says it"}</span></span>
      </Menu.Block>
    </Menu>
  );
}

/** A name as a link's words: ready-for-review → Ready for review. */
const title = (n: string) => { const w = n.replace(/[-_]+/g, " "); return w.charAt(0).toUpperCase() + w.slice(1); };

function RunState() {
  const { status: st } = useStatus();
  if (!st) return <span className="runstate" />;
  const { off, upkeep } = goalsOff(st);
  const edited = st.edited;
  const cls = "runstate" + (off || edited ? " bad" : !st.running ? " warn" : "");
  const stopped = !st.running && st.engine ? `Not running${st.engine.since ? ` since ${clock(st.engine.since)}` : st.engine.started ? ` (started ${clock(st.engine.started)})` : ""}` : "Not running";   // since when, its why in the hover
  const said = edited ? "Model errors" : off ? `${off} stuck` : st.running ? "Running" : stopped;   // ergostat's own upkeep: in the hover, never "0 stuck"
  const names = !off ? [] : Object.entries(st.loops || {}).filter(([, l]: [string, any]) => l.word === "stuck" && !l.upkeep).map(([n, l]: [string, any]) => `${n}: stuck${l.why ? `, ${l.why}` : ""}`);
  const tip = [
    edited ? `${edited.banner}:\n${edited.errors.join("\n")}` : off || upkeep ? `${off} goal${off === 1 ? "" : "s"} stuck${st.running ? "" : ", not running"}` : "",
    upkeep ? `model upkeep ${upkeep}` : "",
    !st.running && st.engine?.why ? `${stopped}: ${st.engine.why}` : "",
    ...names,
  ].filter(Boolean).join("\n");
  if (edited) return <ModelErrors cls={cls} said={said} banner={edited.banner} errors={edited.errors || []} />;
  return <Link id="running" className={cls} to={scopeHref("", "goals")} title={tip || undefined}>{said}</Link>;
}

/* the model file's errors, said in a small note under the run state (`ergostat check` says the same in a terminal) */
function ModelErrors({ cls, said, banner, errors }: { cls: string; said: string; banner: string; errors: string[] }) {
  return (
    <Menu label={said} buttonClassName={`${cls} model-errors`} title={banner}>
      <Menu.Block>
        <div id="model-errors" className="model-errors-note">
          <strong>{banner}</strong>
          <ul>{errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
          <span className="muted small">ergostat check says the same in a terminal.</span>
        </div>
      </Menu.Block>
    </Menu>
  );
}

/** The sensors whose newest read failed: their parts are unmeasured, said in the header whatever page is open, linked
 *  to the diagram around the (first) part unmeasured. A fault, not a decision: never in "for you". */
function Failing() {
  const { status } = useStatus();
  const xs: SensorFailing[] = status?.sensors_failing || [];
  if (!xs.length) return null;
  const tip = xs.map((x) => `${x.sensor}: ${x.why}`).join("\n");
  return <Link id="sensors-failing" className="runstate bad" to={diagramHref({ around: xs[0].part.replace(".", "/") })} title={tip}>
    {xs.length} sensor{xs.length === 1 ? "" : "s"} failing</Link>;
}

/** The engine's own faults open now (/api/status's faults, faults.py): a part of its loop failing, beside the failing
 *  sensors; linked to the list of the built-in materialization ergostat.fault, those open first. A fault, not a decision:
 *  never in "for you". */
function EngineFaults() {
  const { status } = useStatus();
  const xs: { fault: string; says: string; link: string }[] = status?.faults || [];
  if (!xs.length) return null;
  return <Link id="engine-faults" className="runstate bad" to={materializationHref("ergostat.fault", "state=open")} title={xs.map((x) => x.says).join("\n")}>
    {xs.length} engine fault{xs.length === 1 ? "" : "s"}</Link>;
}

/** How many decisions wait on a person: the inbox's entries (the Inbox page lists the same). */
const decisionsWaiting = (status: any): number => (status?.attention || []).filter(waitsOnYou).length;

function Waits() {
  const { status } = useStatus();
  const n = decisionsWaiting(status);
  return (
    <span className="waits-said" aria-live="polite" aria-atomic="true">
      {n > 0 && <Link id="waits" className="waits" to={scopeHref("", "inbox")} title={`${n} decision${n === 1 ? "" : "s"} wait for you: the Inbox`}>{n} for you</Link>}
    </span>
  );
}

/** The Inbox's count beside its name in the nav bar (none while nothing waits). */
function InboxCount() {
  const { status } = useStatus();
  const n = decisionsWaiting(status);
  return n > 0 ? <span className="nav-count nav-inbox" data-inbox-count aria-label={`${n} waiting`}>{n}</span> : null;
}

/* the colour theme, at the header's right end: one small button that steps through the system's, light and dark
   (state/theme.ts), its word the theme now, the whole choice in its title */
function ThemeChoice() {
  const { theme, setTheme } = useTheme();
  const next = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
  return (
    <button type="button" className="theme-choice small muted" aria-label={`Colour theme: ${THEME_WORDS[theme]}. Change to ${THEME_WORDS[next]}`}
            title={`Colour theme: ${THEME_WORDS[theme]} (the system's, light or dark, whatever the system says; remembered in this browser). Click for ${THEME_WORDS[next]}.`}
            data-theme-choice={theme} onClick={() => setTheme(next)}>
      {THEME_WORDS[theme]}
    </button>
  );
}

/* the window the page looks over, and the moment it shows: the slider's right end is now (live) */
function WindowMenu() {
  const { since, at, seconds, whole, recorded, setSince, setAt } = useTime();
  const { status } = useStatus();
  const r = !whole && status?.window === seconds ? recordedShort(status) : null;
  const words = isWindow(since) ? since : dur(seconds);
  // the record's start: the whole of it, as long as its events' own times span (a backfill's reach back before it was
  // recorded: said so, so the window's words and its charts' times agree)
  const back = whole && recorded != null && seconds - recorded > Math.max(120, recorded * 0.2);
  const label = whole && !at ? `Since start (${dur(seconds)}${back ? `, recorded in ${dur(recorded!)}` : ""})`
    : (at ? `${words} to ${clock(at)}` : `Last ${words}`) + (r != null ? ` (${dur(r)} recorded)` : "");
  const now = Date.now() / 1000;
  const lo = Math.max(now - seconds * 3, status?.first || now - seconds);
  const hi = now;
  const [drag, setDrag] = useState<number | null>(null);
  const shown = drag ?? at;
  return (
    <Menu label={label} right buttonClassName={at ? "past" : ""} title={whole && !at ? "The window: since the record began, the whole of it (younger than the default hour)" : "The window the page looks over, and the moment it shows"}>
      <Menu.Label>Window</Menu.Label>
      {(Object.keys(WINDOWS) as WindowKey[]).map((k) => (
        <Menu.Item key={k} checked={since === k} onSelect={() => setSince(k)}>{WINDOW_WORDS[k]}</Menu.Item>
      ))}
      <Menu.Sep />
      <Menu.Block>
        <Menu.Label>Moment</Menu.Label>
        <input
          type="range"
          min={0}
          max={1000}
          aria-label="The moment shown"
          defaultValue={at ? Math.round(((at - lo) / (hi - lo || 1)) * 1000) : 1000}
          onInput={(e) => { const v = +(e.target as HTMLInputElement).value; setDrag(v >= 998 ? null : lo + (hi - lo) * (v / 1000)); }}
          onChange={(e) => { const v = +e.target.value; setAt(v >= 998 ? null : lo + (hi - lo) * (v / 1000)); setDrag(null); }}
        />
        <span className="muted small">{shown ? `${clock(shown)}, ${ago(shown)}` : "Live"}</span>
      </Menu.Block>
      {at && <Menu.Item onSelect={() => setAt(null)}>Back to live</Menu.Item>}
    </Menu>
  );
}

/** The words under a nav bar's + are fixed (the bar scrolls sideways, and would clip them), placed under it as it is
 *  pointed at or focused. */
function placeWords(ev: { currentTarget: HTMLElement }) {
  const words = ev.currentTarget.querySelector<HTMLElement>(".nav-new-words");
  if (!words) return;
  const r = ev.currentTarget.getBoundingClientRect();
  words.style.top = `${r.bottom}px`;
  words.style.left = `${r.left}px`;
}
