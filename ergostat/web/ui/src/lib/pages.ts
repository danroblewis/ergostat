import type { DashboardDef, PanelDef } from "../components/panels/types";
import type { Variables } from "../state/variables";

/* ergostat's own pages as the dashboards they are: each one's panels, as a dashboard under `dashboards:` would
   declare them (SPEC §4f). A page draws these (with its own head and filters around them), and is edited where it is
   drawn (components/panels/EditableDashboard.tsx): saved, it is the model's own dashboard in its place (each system's
   `overview`, `goals`, `agents`, `events` by name, in that system's file; `page: agent`; a projection's own
   `dashboards: list:` and `show:`), drawn at its address instead (lib/systemRoutes.ts). Every one is a system's: its
   panels write `$system`, the system whose address it is drawn at ("" the top level). A page that shows one thing
   writes it `$agent`, `$item` or `$projection`: taken from the address. */

export const full = (d: PanelDef): PanelDef => ({ size: "full", fit: true, ...d });
/** Half the page's width, as tall as what it shows: most panels (a diagram, a wide time chart or a table that needs
 *  the width is `full`), two that belong together side by side. */
export const half = (d: PanelDef): PanelDef => ({ size: "m", fit: true, ...d });

/** A system's Overview, a summary of it about a screen long: its goals first (each one's status, value against its
 *  setpoint, and a trend with the allowed region shaded); what its work costs (AI spend, CPU, memory: capacity
 *  planning); the system at a glance (small tiles of its work, modelling and health, each linking its list); its three
 *  diagrams reduced (the real drawings, flows or signals alone, ergostat's own subsystems left out), each a way into
 *  the whole one; its stocks (levels, as steps) and its flows (rates), each its own chart; its runs; its projections,
 *  each with its graph of states. What waits for the owner is the Inbox's (its count in the nav bar); faults and the
 *  model's housekeeping are the Goals page's. */
const sys = (d: PanelDef): PanelDef => ({ size: "m", system: "$system", ...d });
export const OVERVIEW_PANELS: PanelDef[] = [
  full({ panel: "goals", id: "goals", title: "Goals", system: "$system" }),
  half({ panel: "costs", id: "costs", title: "What it costs", system: "$system" }),
  half({ panel: "glance", id: "glance", title: "At a glance", system: "$system" }),
  sys({ panel: "diagram", id: "dynamics", title: "Stocks and flows", compact: true,
    query: { model: "$system | drop where internal | drop edges information | as dynamics" } }),
  sys({ panel: "diagram", id: "blocks", title: "Control loops", compact: true, query: { model: "$system | drop where internal | as control" } }),
  sys({ panel: "diagram", id: "process", title: "Process map", compact: true, size: "full", query: { model: "$system | as process" } }),
  { panel: "chart", id: "stocks", title: "Its stocks: levels over the window", system: "$system", parts: "stocks", size: "m" },
  { panel: "chart", id: "flows", title: "Its flows: rates over the window", system: "$system", parts: "flows", size: "m" },
  full({ panel: "runs", id: "runs", system: "$system" }),
  full({ panel: "projections", id: "projections", title: "Its projections", system: "$system" }),
];

/** A projection's schema (the presets' projection-schema: its key first, then each field's type, declared values,
 *  how many distinct values, its share of nulls and a small histogram): first on every projection's list page. */
const schema = (projection: string): PanelDef =>
  half({ panel: "table", id: "schema", query: { preset: "projection-schema", projection } });
/** What its objects look like over time: its events by type of event, its time in each state, its items in each
 *  state, its arrivals and finishes. */
const looks = (projection: string): PanelDef[] => [
  { panel: "query", id: "events", size: "m", queries: [{ preset: "projection-events", projection }] },
  { panel: "bars", id: "stays", size: "m", fit: true, query: { preset: "projection-stays", projection } },
  { panel: "time-chart", id: "states-over-time", size: "m", fit: true, title: "Its items in each state over time",
    note: "each state not finished, stacked", draw: { style: "stacked", empty: "None of its items is in a state not finished, in the window." },
    query: { model: `all | projection ${projection} | states | where not finished | show items | as series` } },
  { panel: "query", id: "arrivals", size: "m", queries: [{ preset: "projection-arrivals", projection }] },
];

/** A projection's graph of states (C6: `projection P | moves | as graph`): each state's items now, the moves its items
 *  made with how many times, the arrivals, a state not reached faded, an end boxed double. `choose`: a state clicked
 *  sets the page's variable `state` (the list reads it: ProjectionPage); else a state leads to its list in that state. */
const states = (projection: string, choose = false): PanelDef => full({
  panel: "graph", id: "states", title: "Its states", query: { model: `all | projection ${projection} | moves | as graph` },
  ...(choose ? { draw: { select: { set: "state" } } } : {}) });
/** The projection page's variable: the state its graph chose, read by its list (none: every state). */
export const PROJECTION_VARIABLES: Variables = { state: { values: null, default: "none" } };

/** A built-in projection's list page's panels, for `projection`: what it is (the page's heading), `own` (its own
 *  panels at the top), its graph of states, `after` (its own panels after it), what its objects hold, its events,
 *  stays, states over time and arrivals, then its objects (`items`, the list's title). */
const listOf = (projection: string, items: string, own: PanelDef[] = [], after: PanelDef[] = []): PanelDef[] => [
  half({ panel: "projection-summary", id: "summary", projection }),
  schema(projection),
  ...own,
  states(projection),
  ...after,
  ...looks(projection),
  full({ panel: "item-list", id: "items", title: items, projection }),
];

/** A system's Goals: the list page of the built-in projection ergostat.goal (each goal an object: unmeasured, met,
 *  correcting, stuck, removed), with the goals' own panels: at the top, the goals stuck (each saying where its loop
 *  stops) and those correcting, the
 *  model's housekeeping and the suggestions; after its states, the quiet systems and every goal as the loops read
 *  now. */
export const GOAL = "ergostat.goal";
/** The quiet systems (the model query's system parts): each whose every goal is met, in its sentence. */
const QUIET_SYSTEMS = "all | where kind = system and quiet | show name, quiet | as table";
export const GOALS_PANELS: PanelDef[] = listOf(GOAL, "Each goal's object", [
  full({ panel: "attention", id: "attention", show: ["off", "housekeeping", "suggestions"], system: "$system" }),
], [
  full({ panel: "table", id: "quiet", title: "Quiet systems", quiet: true, query: { model: QUIET_SYSTEMS },
    draw: { columns: [{ name: "name", title: "system" }, { name: "quiet", title: "" }], flex: "quiet" } }),
  full({ panel: "goals", id: "goals", title: "Every goal", columns: "all", system: "$system" }),
]);

/** A system's Agents: the list page of the built-in projection ergostat.agent (each agent an object, always with its
 *  rung: idle, failing, retired), with the agents' own panels: the ladder, every agent by rung with what its
 *  runs cost in the window, and the daemons (drawn when there are any). */
export const AGENT = "ergostat.agent";
/** The daemons (the model query's daemon parts, as the engine last saw each: a warm one's processes together). */
const DAEMONS = "all | where kind = daemon | show name, object, state, why, serves, restarts, last line, in flight, "
  + "concurrency, cpu, memory, alarm | as table";
export const AGENTS_PANELS: PanelDef[] = listOf(AGENT, "Each agent's object", [
  full({ panel: "ladder", id: "ladder", title: "The ladder", system: "$system" }),
], [
  full({ panel: "agents", id: "agents", title: "Agents, by rung", system: "$system" }),
  full({ panel: "table", id: "daemons", title: "Daemons", quiet: true, query: { model: DAEMONS },
    note: "Long-lived processes the blocks' runs and the sensors' readings are handed to. Their CPU and memory are the "
      + "process's, sampled; an item's run is charged its wall time only.",
    draw: { columns: [{ name: "object", title: "daemon", format: "link", to: "item", text: "{name}" }, "state",
      { name: "why", none: "" }, { name: "serves", format: "list" }, { name: "restarts", format: "number" },
      { name: "last line", format: "ago" }, { name: "in flight", text: "{in flight} of {concurrency}" },
      { name: "cpu", title: "CPU", format: "duration" }, { name: "memory", format: "number", unit: "MB" },
      { name: "alarm", none: "" }], flex: "why" } }),
]);

/** A system's Inbox: the built-in projection ergostat.inbox's list page (what it is, its graph of states, its items):
 *  each decision waiting on a person (what `ergostat inbox` lists) a card answered in place, then everything it asked
 *  before, answered or not. */
export const INBOX_PANELS: PanelDef[] = [
  { panel: "projection-summary", id: "summary", projection: "ergostat.inbox" },
  { panel: "decisions", id: "decisions", title: "Waiting for you", query: { preset: "inbox-decisions" }, repeat: "row" },
  states("ergostat.inbox"),
  { panel: "item-list", id: "items", title: "Everything asked, answered or not", projection: "ergostat.inbox", finished: "show" },
].map(full);

/** A system's Events: those behind what it contains (its projections' items, its blocks' and agents' own), its filter
 *  its own, kept in the address. */
export const EVENTS_PANELS: PanelDef[] = [
  { panel: "events", id: "events", title: "Events, newest first", system: "$system", filter: true },
].map(full);

/** A system's Diagrams: its diagram, its controls its own and kept in the address (the view's tabs, the system drawn,
 *  around=, item=, ...), then what reads the view drawn: how to read it, and its own list (the Dynamics view's
 *  feedback loops, the Blocks view's control loops, the Process view's projections), each drawn for its `views:`. */
const beside = (d: PanelDef): PanelDef => ({ size: "m", fit: true, system: "$system", ...d });
export const DIAGRAMS_PANELS: PanelDef[] = [
  { panel: "diagram", id: "diagram", query: { model: "$system | as dynamics" }, system: "$system", controls: true, size: "full" },
  beside({ panel: "legend", id: "legend", title: "How to read it", system: undefined }),
  beside({ panel: "feedback-loops", id: "feedback-loops", title: "Feedback loops", views: ["dynamics"] }),
  beside({ panel: "control-loops", id: "control-loops", title: "Control loops", views: ["blocks"] }),
  beside({ panel: "diagram-projections", id: "projections", title: "Projections", views: ["process"] }),
];

/** An agent's page: its object's item page (ergostat.agent/NAME: its state, its states over time, its fields, its
 *  history) with the agent's own panels, each for the agent the address names: its head (its kind, by its rung, and
 *  where it serves), what it is, its definition as written, its place in the model, what it did (its runs), the end
 *  of its log. */
/** An item's states over time (the presets' item-state-timeline, spans): not drawn while it has none. */
const timeline = (): PanelDef => full({ panel: "spans", id: "state-timeline", quiet: true,
  query: { preset: "item-state-timeline", item: "$item" } });

/** An agent's AI sessions (the built-in projection `session`, each started by one of its runs, its block or its role
 *  the agent's), newest first: what a click on one shows beside it (B2: sets the page's $session). */
const SESSIONS = `select l.id, l.state, l.first as started,
  max(case when f.field = 'model' then f.value end) as model,
  max(case when f.field = 'turns' then cast(f.value as real) end) as turns,
  max(case when f.field = 'cost_usd' then cast(f.value as real) end) as cost
from item_list l join item_fields f on f.id = l.id and f.projection = l.projection
where l.projection = 'session' and l.id in (select id from item_fields where projection = 'session'
  and field in ('block', 'role') and value = :agent)
group by l.id order by l.first desc limit 50`;

/** A session's events, as its Transcript draws them (C18: the log shape's transcript profile), $session the one. */
const SESSION_EVENTS = "all | sessions | where id = $session | events | as log";

/** An agent's page's variables: the session its sessions' table chose (none chosen: its newest). */
export const AGENT_VARIABLES: Variables = { session: { values: null, default: "latest" } };

export const AGENT_PANELS: PanelDef[] = [
  half({ panel: "agent-summary", id: "agent", agent: "$agent" }),
  half({ panel: "item-summary", id: "summary", item: "$item" }),
  timeline(),
  ...[["agent-what", "what-it-is"], ["agent-definition", "its-definition"]].map(([panel, id]) => half({ panel, id, agent: "$agent" })),
  ...[["agent-place", "its-place"], ["agent-runs", "what-it-did"], ["agent-log", "its-log"]]
    .map(([panel, id]) => full({ panel, id, agent: "$agent" })),
  { panel: "table", id: "sessions", title: "Its AI sessions", size: "m", fit: true, quiet: true,
    query: { sql: SESSIONS, agent: "$agent" }, on: { click: { set: "session", from: "id" } },
    draw: { columns: [{ name: "id", title: "session" }, "state", { name: "started", format: "ago" }, "model",
      { name: "turns", format: "number" }, { name: "cost", format: "number", unit: "USD" }] } },
  { panel: "transcript", id: "session-transcript", title: "The session", size: "m", fit: true, quiet: true, live: true,
    query: { model: SESSION_EVENTS }, draw: { controls: ["expand", "thinking", "raw", "follow"] } },
  full({ panel: "item-fields", id: "fields", item: "$item" }),
  full({ panel: "item-history", id: "history", item: "$item" }),
];

/** A goal's page: its object's item page (ergostat.goal/NAME: met, correcting, stuck or unmeasured over time, its
 *  fields, each crossing in its history) with the goal's own panels: its correction at work (its value with where it
 *  should be shaded and whether it is closing; while it misses, its loop's steps and a maker of changes' funnel; what
 *  acts on it, with its runs; what measures it), its runbook, its spans of each state, its loop alone on the diagram,
 *  its parts along the loop, its control loop, its crossings and decisions. */
/** While a goal misses its setpoint (stuck or correcting): its loop step by step (the model query's `steps`: its
 *  blocks' runs, the changes they made, the stock; the step it stops at, or is at, said), and its maker of changes'
 *  steps as a funnel (`funnel`); neither drawn while it is met or unmeasured (quiet). */
const GOAL_STEPS: PanelDef[] = [
  full({ panel: "table", id: "stuck", title: "Its correction, step by step", quiet: true,
    note: "while it misses its setpoint: where its loop stops, or where its correction is",
    query: { model: "all | goal $goal | steps | as table" },
    draw: { columns: [{ name: "link", title: "step", format: "link", to: "path", text: "{says}" }, { name: "stops", title: "", none: "" }],
      flex: "link" } }),
  full({ panel: "table", id: "funnel", title: "Its changes so far", quiet: true,
    query: { model: "all | goal $goal | funnel | as table" },
    draw: { columns: [{ name: "link", title: "changes", format: "link", to: "path", text: "{says}" },
      { name: "changes", format: "bar" }, { name: "stopped by", format: "list", none: "" }] } }),
];

export const GOAL_PANELS: PanelDef[] = [
  full({ panel: "item-summary", id: "summary", item: "$item" }),
  full({ panel: "goal-error", id: "value", title: "Its value, where it should be shaded", goal: "$goal" }),
  ...GOAL_STEPS,
  half({ panel: "goal-acting", id: "acting", title: "What acts on it", goal: "$goal" }),
  half({ panel: "goal-measure", id: "measure", title: "What measures it", goal: "$goal" }),
  full({ panel: "goal-runbook", id: "runbook", goal: "$goal" }),
  timeline(),
  { panel: "diagram", id: "loop", title: "Its loop alone", query: { model: "all | goal $goal | as dynamics" }, size: "l" },
  full({ panel: "goal-parts", id: "parts", goal: "$goal" }),
  full({ panel: "goal-control", id: "control", goal: "$goal" }),
  half({ panel: "goal-crossings", id: "crossings", goal: "$goal" }),
  half({ panel: "goal-decisions", id: "decisions", goal: "$goal" }),
  full({ panel: "item-fields", id: "fields", item: "$item" }),
  full({ panel: "item-history", id: "history", item: "$item" }),
];

/** An item's page: a part with nothing to say (quiet) is not drawn. */
export const ITEM_PANELS: PanelDef[] = [
  { panel: "item-why", id: "why", quiet: true },
  { panel: "item-summary", id: "summary" },
  { panel: "spans", id: "state-timeline", quiet: true, query: { preset: "item-state-timeline", item: "$item" } },
  { panel: "item-compare", id: "compare", quiet: true },
  { panel: "item-field-chart", id: "numbers", quiet: true },
  { panel: "item-events-histogram", id: "events-over-time", quiet: true },
  { panel: "table", id: "relations", quiet: true, query: { preset: "item-relations", item: "$item" } },
  { panel: "item-fields", id: "fields" },
  { panel: "item-history", id: "history" },
].map((d) => full({ ...d, item: "$item" })).concat(
  [full({ panel: "events", id: "conversation", title: "Its AI sessions' conversation", sessions: "$item", quiet: true })]);

/** An AI session's page (an item `session/...`: sessionlog.py): what it is, then its Transcript as its main panel
 *  (C18: what was said, each call and its result, each turn's tokens and cost; a live tail while it runs), its fields
 *  and its history. */
export const SESSION_PANELS: PanelDef[] = [
  full({ panel: "item-summary", id: "summary", item: "$item" }),
  full({ panel: "transcript", id: "transcript", title: "Transcript", live: true,
    query: { model: "all | sessions | where id = $item | events | as log" }, draw: { controls: ["expand", "thinking", "raw", "follow"] } }),
  full({ panel: "item-fields", id: "fields", item: "$item" }),
  full({ panel: "item-history", id: "history", item: "$item" }),
];

/** A projection's fold rules, as the model defines them: a head line (its query, its key, its id pattern), a table of
 *  its kinds of event in the order they are tried (each one's when as written, the state it moves to, each field it
 *  writes and how, and the events it took in the window; last its remainder, the events its query matches that no
 *  kind takes), then the YAML, folded. */
export const foldRules = (projection: string): PanelDef[] => [
  full({ panel: "document", id: "rules", title: "Its fold rules",
    note: "which events it reads and the object each is about; its kinds of event, tried in order: the first whose when holds takes the event",
    query: { model: `all | projection ${projection} | where kind = projection | show query, key, id pattern | as document` },
    draw: { format: "fields", layout: "row" } }),
  full({ panel: "table", id: "kinds",
    query: { model: `all | projection ${projection} | kinds | as table` },
    draw: { columns: [{ name: "kind", format: "code" }, { name: "when", format: "code", none: "" }, { name: "moves to", none: "" },
      { name: "writes", format: "code", lines: true, none: "" }, { name: "events", format: "number", title: "events in the window" }],
    flex: "when", empty: "It reads no kind of event." } }),
  full({ panel: "document", id: "rules-yaml",
    query: { model: `all | projection ${projection} | definition | as document` },
    draw: { format: "yaml", fold: "As the model defines it" } }),
];

/** A projection's page: what it is (its name, count, description, system) beside its state now, what its objects hold
 *  (each field's distribution) beside its place in the model, its graph of states, its fold rules, its events over time, its time in
 *  each state, its items in each state over time, its arrivals and finishes, then its items. */
export const PROJECTION_PANELS: PanelDef[] = [
  half({ panel: "projection-summary", id: "summary", projection: "$projection" }),
  half({ panel: "projection-now", id: "now", title: "Now", projection: "$projection" }),
  schema("$projection"),
  half({ panel: "projection-model", id: "model", title: "In the model", projection: "$projection" }),
  states("$projection", true),
  ...foldRules("$projection"),
  ...looks("$projection"),
  full({ panel: "item-list", id: "items", title: "Items", projection: "$projection" }),
];

export type PageName = "overview" | "diagrams" | "goals" | "agents" | "events" | "inbox" | "agent" | "goal" | "item"
  | "session" | "projection";

/** A page's default dashboard: its title, its panels, and its variables. */
export type PageDef = { title: string; panels: PanelDef[]; variables?: Variables };

/** ergostat's own pages made of panels, today's (the `current` set of lib/designs.ts); `page:` names those of one
 *  thing. */
export const PAGES: Record<PageName, PageDef> = {
  overview: { title: "Overview", panels: OVERVIEW_PANELS },
  diagrams: { title: "Diagrams", panels: DIAGRAMS_PANELS },
  goals: { title: "Goals", panels: GOALS_PANELS },
  agents: { title: "Agents", panels: AGENTS_PANELS },
  events: { title: "Events", panels: EVENTS_PANELS },
  inbox: { title: "Inbox", panels: INBOX_PANELS },
  agent: { title: "An agent", panels: AGENT_PANELS, variables: AGENT_VARIABLES },
  goal: { title: "A goal", panels: GOAL_PANELS },
  item: { title: "An item", panels: ITEM_PANELS },
  session: { title: "An AI session", panels: SESSION_PANELS },
  projection: { title: "A projection", panels: PROJECTION_PANELS, variables: PROJECTION_VARIABLES },
};

/** The default dashboards every system has, with their links' words (spec/routes.py DEFAULTS), by the nav bar's
 *  section: ergostat's own irreducible pages (the drawing and the record), then the list pages of its own projections
 *  the owner works in (the Inbox, Goals and Agents: ergostat.inbox's, ergostat.goal's and ergostat.agent's). */
export const NAV_FIXED: [string, string][] = [["overview", "Overview"], ["diagrams", "Diagrams"], ["events", "Events"]];
export const NAV_OWN: [string, string][] = [["inbox", "Inbox"], ["goals", "Goals"], ["agents", "Agents"]];
export const DEFAULTS: [string, string][] = [...NAV_FIXED, ...NAV_OWN];
/** The built-in projections that are pages of the nav bar's own section (never again in its ergostat menu). */
export const PAGED_PROJECTIONS = ["ergostat.inbox", GOAL, AGENT];
