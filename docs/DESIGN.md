# ergostat: design

What ergostat is, as built. The terms are in `NOTES.md`; the rules in `CLAUDE.md`. Where this file
records a choice made while the owner was away, it says so (*decided in the owner's absence*).

## 1. Purpose

ergostat keeps work going. Someone draws a control-system boundary around some work and describes
what is inside it: what accumulates, what moves it, what measures it, what decides, what acts, and
who (which agent) fills each of those roles. ergostat runs the agents that run themselves, records
what they do, estimates the state, says what needs attention, and draws the system.

## 2. The model: `ergostat.toml`

One file in the repository, read with the standard library (`tomllib`). Every part has a unique
`name` (lowercase letters, digits, `-`, `_`), an optional `description` and `systems`.

| Table | Declares | Keys |
|---|---|---|
| `[[stock]]` | what accumulates | `unit` |
| `[[flow]]` | what moves a stock | `from`, `to` (a stock; left out: outside the boundary), `unit` |
| `[[disturbance]]` | a flow no valve controls | `into` or `out_of`; `rate` (per hour) when it is known; `agent`: whose doing it is (a load, drawn on it, never a role) |
| `[[valve]]` | where an agent acts, on one flow | `flow`, `agent`, `mode` (auto, advise, manual); `max`: the most one opening moves |
| `[[sensor]]` | measures a stock or a flow | `measures`, `agent`, `unit` |
| `[[controller]]` | holds a stock at a setpoint | `holds`, `setpoint` (`<= 80`, `>= 1`, `== 0`), `tolerance`, `reads` (sensors), `drives` (valves), `agent`; `open_loop = true` for a timer that reads nothing (the stock's sensors only watch it) |
| `[[agent]]` | fills roles | `kind` (person, ai, narrow-ai, decision, program, rule), `command`, `every` / `cron` / `on`, `description` |
| `[[system]]` | names a selection | `description` |

**Loops are derived, never declared.** Each controller is a loop. It closes when one of its
sensors measures its stock (or a flow of it) and one of its valves acts on a flow of it; otherwise
it is open, with the gaps named.

**Systems are selections and overlap freely.** A part is in a system when it is tagged, or attached
to a tagged stock (the stock's flows and their valves, the sensors measuring it, the controllers
holding it). The system with no selection is everything.

In the YAML model (SPEC §4a) systems nest (`within:`), and **what a system contains is worked out from the graph**
(`spec/scope.py`): what is defined in it, and what an edge (a flow, a sensor counting a materialization, a goal and its
loop, a block's reads and writes, a relation between materializations) brings in from another system: an edge is in every
system from its ends up to their lowest common ancestor, and so are its ends, ancillary where they are not defined.
What stays inside a subsystem is not in its parent; the top level is the default system. `ergostat explain
--contains` and `GET /api/scope` say it, each ancillary thing with why.

**`ergostat check`** reports errors (a reference that does not resolve; a valve on a disturbance)
and warnings (a loop that cannot close; a part no agent fills; a flow with no valve that is not a
disturbance; an agent with nothing to do, no roles, or a command that is not found).

## 3. The record

(Where the record is kept, rolled up and downsampled, and its backends: SPEC §4b. What follows is
the SQLite backend of each.)

Two stores, kept apart because there are few events and many measurements: the events in
`$ERGOSTAT_HOME/<name>-<8 hex of the repository's path>/` (default home `~/.ergostat`;
*decided in the owner's absence*), and the measurements in VictoriaMetrics, the only metrics store (2026-11-25, the
owner's decision: every metric through PromQL; NOTES.md). Each thread keeps its own connection open (opening and closing
connections from many threads deadlocked inside SQLite's file locking).

- **`events.db`**: `events(seq, id, time, type, item, source, causedby, data)`, append-only,
  indexed by item, type, time and cause. An event's `item` is what it is about; an item is the fold
  of its events.
- **Measurements** (`ergostat/victoria.py`): each reading a sample in VictoriaMetrics. A sensor's readings are the
  series `sensor/<name>`; a valve's position, `valve/<name>`, each under its PromQL name and labels. A long span is
  averaged into buckets by the server (the first and last readings kept exact), so a week of readings never reaches
  Python one by one.
- **Keeping**: the top-level `keep = "30d"` (the default) says how long the record is kept; the
  runner forgets older events hourly (the readings are kept for VictoriaMetrics' own `-retentionPeriod`), except the model's history (`model.changed`),
  which is kept whole.

ergostat's own event types (agents may not publish them): `agent.started`, `agent.ran`,
`agent.failed`, `agent.refused`, `valve.opened`, `controller.decided`, `loop.off`,
`loop.holding`, `model.changed`, `ergostat.started`, `ergostat.stopped`, `budget.closed`,
`budget.refused`. `ergostat item` lists
only items that other events are about (the user's things); `--all` adds the parts.

## 4. Running agents

`ergostat run` starts a background process (`run --foreground` stays attached; `run --stop`) that
serves the web page and runs every agent that has a command and is not a person:

- **When**: `every` (a duration), `cron` (five fields, local time), or `on` (event-type globs,
  optionally `@item`, never its own events). One run at a time per agent; a scheduled run is skipped while the last one
  still waits.
- **Given** on stdin: the agent, its roles, every stock's current value, its controllers'
  setpoints, values and errors, and the triggering event.
- **Says** on stdout, one JSON object per line, naming the part:
  `{"sensor": N, "value": x}` (a measurement), `{"valve": N, "amount": x}` (`valve.opened`),
  `{"valve": N, "position": x}` (how far it is open, a setting kept as the measurement `valve/<name>`;
  it is u in the block view), `{"controller": N, "decision": "..."}` (`controller.decided`), or
  `{"event": TYPE, "item": ID, "data": {...}}`. Anything else goes to the agent's log.
- **Discipline**: a line naming a part the agent does not fill, or one of ergostat's own types,
  is refused and recorded as `agent.refused`. Every agent acts only through the roles it fills.
- **The edge detector**: after a reading, each loop that sensor serves is compared with its last
  crossing; a change records `loop.off` or `loop.holding`. This is the one place a measurement
  becomes an event.
- **The model's history**: each load that differs from the last recorded one records
  `model.changed` (added, removed, changed parts). A running ergostat notices an edited file; when
  it loads without errors it swaps the model in place at run boundaries: runs under way finish under
  the model they started with, new runs start under the new one, and nothing is killed (SPEC §9.1).

## 5. The state estimate

Over a window (default 1 hour), with every rate taken over the time actually recorded:

- **A stock's value** is the latest reading of a sensor that measures it; unmeasured is unknown.
- **A flow's rate** (per hour) is its sensors' average over the window (each reading covering the
  time back to the one before; several sensors averaged), else the amounts its valve opened over
  the window. The latest reading is shown as such ("now") where it is used, as for feedforward.
- **A residual** is a stock's change minus what its known flows explain (valve amounts between the
  first and last reading; measured flows integrated over time; declared rates). When an unmeasured
  disturbance pushes that stock, the residual is its estimate, unless it would have to run
  backwards to explain it: then it is flagged, never clamped. Such an estimate is *lumped*: it is
  the disturbance plus every error in the model (a valve that over-reports, a biased sensor), and
  one sensor on the stock cannot tell several disturbances apart, so the share among them by
  direction is a convention, not a measurement. Otherwise the residual is unexplained
  when it is larger than 5% of the flow and twice an ordinary non-zero step between readings
  (timing at the window's edges is noise), and the recent half of the window shows it too, the same
  way (a one-off long ago in the window is not flagged for an hour).
  An unexplained residual is drawn on the stock-and-flow diagram (owner, 2026-11-30: stocks and flows are conserved
  quantities, so a stock that loses what its flows do not say has an outflow to a cloud): a flow of its own from the
  stock to a cloud when it fell short (from a cloud when it rose more), its rate the residual over the window's hours,
  its pipe dashed and its bow tie hollow, labelled "inferred: not explained by its flows" (invariants 7 and 11: it is
  evidence, inferred from the record, never declared; graph.py, `residual:STOCK`). What the structure finder infers the
  model lacks (owner, 2026-12-01; SPEC §12e, *Discovery*) is drawn the same way: a flow between two stocks a dashed pipe
  with a hollow bow tie, a stock nobody measures a box with a dashed outline, each labelled "inferred: found by N
  searches" with its rate (`discovery:ID`); never what the model already has, and solid once a change writes it.
- **The error** is e = r − y, the control convention: negative when the value is too high, 0 on a
  one-sided setpoint's satisfied side.
- **A loop** is open (cannot close: it needs a sensor on the stock itself, since a sensor on a flow
  measures u or d and feeds forward), unknown (no reading), holding, or off. The *status* has
  hysteresis on the side that matters: off past the setpoint by more than the tolerance, holding
  again only back within the setpoint itself (for `==`, within half the tolerance); a strict bound
  (`<`, `>`) counts the bound as off. The band filters the alarm, not the agent's own control law,
  except for an agent woken by `loop.off`, for which the band is the control law (it sets the limit
  cycle). A loop acted when a reading and a decision or opening both fell in the window; its time
  off is measured from its crossings, so it is as precise as its sensor's period.
- **Hints**, apart from the problems:
  - the refactor path: a controller filled by a person, an AI agent or a decision that decided the
    same thing (numbers taken out) at least 80% of at least 10 times could be filled by a lower rung;
  - a goal off at least half the time though it acts (said as `goal NAME was off N% of the time`): *falling behind* when its valve moved less
    than the load came in (saturated only when every opening moved the same amount: the valve at
    its limit); otherwise it answers too late, and the slowest stage (sensor, controller or valve,
    by its schedule) is named. For a job emptying a stock under an upper setpoint, the longest
    period that can hold it is said (the room under the setpoint over the load), and when cron
    cannot run that often.
- **Attention**: problems first (goals off, goals open or unknown past two minutes of record,
  agents failing, lines refused or unreadable, missing readings while running, unexplained
  residuals), then the hints. An entry or hint about a goal reads `goal NAME` and carries the name as
  its `goal` field, which the page's Evidence link and the CLI read. What a run by hand refused is not
  kept as a problem.

## 6. The diagram

The control diagram is the product's main view. Conventions:

- **Shapes**: a stock is a tank (a meter under its title with the setpoint's tick, the setpoint
  written beside the value, a trend along the bottom on one scale with the setpoint, dashed); a flow is a pipe; a valve is a bow tie on the pipe (filled: auto, half: advise, open:
  manual); a disturbance is a diamond with a wave; outside the boundary is a cloud; a sensor is a
  gauge; a controller is a box with a summing junction, its setpoint, status and last decision;
  an open loop's controller has a clock in place of the junction and draws no signal from a sensor.
  Every role carries a badge: the agent's kind, name and schedule, with a dot coloured by kind and
  lettered (H person, A ai, N narrow-ai, D decision, P program, R rule), so colour is never the
  only cue; a disturbance may carry the badge of the agent whose doing it is.
- **Lines**: pipes are double lines with moving dots while they flow; measurement is dashed
  (stock to sensor), signal solid (sensor to controller). Their colours follow the rules under
  Colour (§8): the material path in full ink, information in the ink's second tone.
- **Layout** (ELK layered, vendored): the plant runs left to right along the pipes (pipes carry the
  highest straightness and direction priority), the feedback path above it; each loop a row.
  An open system is framed by its corners, the same in Dynamics, Blocks and Process: no fill, a hairline
  (`--frame`, square-cornered) joining L marks at its corners (`--frame-mark`, 13 px arms, 8 px when nested),
  its name in muted type on the top edge with the line broken behind it (one ink: no colour per system), labels
  never stacked. Modelling's hairline is dashed (its corners solid), a cascade's inner loop in Blocks dotted, a
  remote's materialization in Process dashed. A closed system's outline is `--frame-mark` at 1.2 px, so the top level is not
  ruled by its boxes; with a goal in it off it is full ink at 2 px. A chain of loops in series folds into rows at the pipes that
  join them (one loop per row, upstream first, the joining pipe routed by hand), by itself when it
  would be far wider than the window, or with "Wrap loops into rows" (the toolbar's ⋯ menu, beside "Open
  all systems", "Close all systems" and "Unpin all parts"). The first view keeps text legible (9px or
  more) and says which way more lies beyond the edge ("More to the right → and below ↓", clicked to pan
  there); "Fit" shows everything drawn, every part, line and label, clear of the toolbars (the Process
  view's map at no less than full size: its nodes' text never under 11px). A system
  opened (Open) stays where its box was unless part of it would lie beyond the edge: then it is
  panned, and zoomed out to no less than legible, until all of it is in view. At phone width (700px or
  less) each view opens fitted to the canvas down to 7.7px text (the Process view's map still at no
  less than 11px), and a drawing still too big is centred on its first part (a system box, else a stock).
- **The process view** (`process.py`, `process.js`; SPEC §5b) is process mining's process map: a
  directly-follows graph per materialization, from the record in the window (the states items entered, or
  the event types about them), each materialization's map laid out left to right in time order in a frame of its
  own, how often as line weight, rework marked, and dashed lines where an event on one materialization's item
  caused one on another's. It replaced the wiring view (machines and what passed between them),
  which stays on the command line (`ergostat system --wiring`). Its nodes and its materializations' frames are put by
  hand as the other views' parts are (below).
- **A goal's state in the dynamics view** is said on its gap: a goal not holding has the server's word after the gap's
  value (`36 · off by 36`, the one phrase of how far; `no feedback` for an open goal; `stale`, `unknown` muted),
  and a goal holding has none. Off, the word, the gap's outline and the marker of its balancing loop are red
  (`--bad`), never the accent, so a traced loop and an off goal never share a colour; a marker chosen still takes the
  accent. The word comes and goes with the values poll, on the value's own line, so nothing is laid out again.
- **The block view** draws each loop as a classic negative-feedback block diagram, one row per
  loop: the setpoint r into a summing junction (Σ, + and −), the error e into the controller C, its
  output u into the actuator (the valve), a second junction where the disturbance d joins, the
  plant (the stock), its output y, and the sensor H on the feedback path carrying ym back to Σ.
  Every block names the agent that fills it. No status colour: each loop's error label, at its junction's
  output, says e's value and, when its goal is not holding, the goal's word from the server (`e = −36 off`,
  bold when off; a junction with no error line says its word beside it, `e open`). An open
  loop has `t: <schedule>` driving C with no Σ, and ym ends in "watched against r, not fed
  back". With several systems the rows are grouped by system and tagged. The command line prints
  the same in text (`ergostat system --blocks`).
- **One selection, two views.** What is chosen is model parts (`stock.x`, `flow.x`, `auxiliary.x`,
  `goal.g` and its reference `goal.g.r`, `block.b`, `system.s`), never shapes, so it survives a change
  of view. Every graph comes with a correspondence (`ergostat/correspond.py`): each shape, the parts it
  is; each part, the shapes standing for it there. The rule is identity, never what a shape touches: a
  stock's integrator and its output y are the stock, a controller (with its sampler, hold and junction)
  its block and the valves it opens, a goal's comparator its desired level and gap, r the desired level,
  d its flow; a stock's summing junction, a MIMO process, a closed system and an open system's frame are
  regions holding what is in them. A part with no shape of its own in a view is stood for by the
  smallest region holding it, dashed, and its panel says so ("In the block diagram: inside P_service");
  a block, which the dynamics view does not draw, by what it moves. A click chooses what its shape is,
  Shift or a box adds, a loop chooses its members, the background or Escape lets go. A panel open on
  what is chosen stays open when the view is switched (Dynamics ↔ Blocks), on what stands for it there
  and titled in that discipline's words: a stock as "output y_quality of P_service", a flow a controller
  moves as "actuating signal u_tuner", a reference as "reference r = 0.93 and its summing junction". A
  part's panel opens at the click, its name first, and fills when its numbers come.
- **By keyboard.** The diagram is one tab stop: the part last on in that view (else the first of the first
  chain) takes it. The arrows follow the structure: in Dynamics Right and Left along the pipe (stock, valve,
  stock), Down and Up through the connectors into and out of the part (each named with its other end and its
  sign); in Blocks Right and Left along the signal (Σ, C, the actuator, P, through P's own summing point),
  Down along the return path. Down enters a closed box's goal rows; Shift and an arrow steps through every
  part in drawing order; Home goes to the first part. Enter opens the panel with the focus in it and Escape
  gives it back; I goes Into a system, Escape or Backspace back out onto it. The ring is the accent.
- **Parts put by hand.** In the Dynamics and the Blocks view alike, a part dragged (a block, a summing
  junction, a sensor, a stock, anything drawn) moves, with the others chosen if it is one of them; an open
  system dragged by its top (its outline, or its frame in the block diagram) moves with everything in it.
  While they move their lines keep their last shape, greyed, and take their new way from libavoid; let go,
  they are pinned there and only the lines are routed again, with no new layout. A pin is kept in the
  browser per project, view, system drawn and focus (the Blocks view's apart from the Dynamics view's),
  from the corner of the frame it is in, so it survives a reload and a system opened or closed; a
  system's box and its open outline (or frame) share one. A pin clicked, or "Unpin all parts" (⋯), lets
  the layout place it again. The Blocks view is laid out by its own ELK graph (`blocks.js`); the pins
  are applied to that layout afterwards, as to the Dynamics view's (`places.js`). So is the Process view's
  (`process.js`): a node (an activity, a start or an end) or the chosen ones, and a materialization's frame by its top
  with its whole map, pinned in its own set (apart from the other two views'), each node from its materialization's
  frame; a line within a materialization keeps ELK's way while its two ends moved together (a frame dragged) and that
  way crosses no node, and is routed by libavoid otherwise, as the dashed lines between materializations always are.
  A pin is kept by the node's name (its materialization and activity), not per States or Events: a node drawn in both
  stays where it was put in both, and the frames too; it holds through the map refreshed in place and laid
  out again as events come, and whichever materializations are drawn.
- **The caption.** One line under the view switch, the page's only h1 and the diagram's accessible name
  (`aria-labelledby`), names the drawing by its discipline, the model with its purpose (`purpose:`), the
  number of top-level systems, and the verdict as that view counts it: "Stock-and-flow diagram (system
  dynamics) · NAME: PURPOSE · 2 systems · 25 goals, 0 off" (every goal), "Block diagram (control) · … ·
  16 control loops, 2 off" (the goals a controller holds). The Process view gives its type, the model and
  its systems, and no goal count: a process map holds no goals.
- **Spoken names.** Every part Tab reaches is a button (keys.js) whose name says what a sighted reader
  sees on it, in that view's words only. Dynamics (sdSpoken): "stock users, 152 users of desired 180,
  off, in product, in balancing loop word of mouth and 2 others", "flow signups, 3.1 per hour, from cloud
  to users", "connector from churn to support load, positive", "goal gap users-at-180, off, off by 28";
  a closed system: "module NAME, its description, 2 goals holding, 1 goal off". Blocks (bdSpoken):
  "controller C keep-located-worked, on-off, control loop located-worked, off", "summing junction of
  located-worked, reference minus measurement", "signal e located-worked, error, minus 36, off". A goal's
  state is always the server's word (goalWord). Each name is worked out again at every draw, so it follows
  the values on the poll; the focus is kept on the part by keys.js, as it was before the names. The Process view keeps keys.js's own names.
- **Two views at once.** A grip on each edge of the canvas, dragged inward, reveals a second pane
  behind a separator (left or right: side by side; top or bottom: stacked); the separator resizes it,
  a double-click halves it, dragged back to the edge it closes; the edge and size are remembered in the
  browser. The second pane is the page itself in a frame, a whole diagram with its own pan, zoom, open
  systems and view (the other one at first), and its own view switch; the panes never follow each
  other's pan or zoom. They share the selection, and a shape pointed at in one lights what it is in
  the other, to be found at a glance: a thick ring that keeps its width at any zoom, haloed and pulsed
  once, with the rest of that pane stepped back. While the split is open the side panel and a part's
  panel are drawn over the pane clicked in, so the diagrams keep the whole width. At phone width there
  is no split.
- **Colour by correspondence** (the ⋯ menu, remembered; or C held). Off by default. Every shape of the
  dynamics and block views, in both panes, a closed system's box and an open one's outline included, is
  ringed in the colour of the model part it is (`correspond.colours`: one slot per part, the same in
  every view), so what stands for each other in the two views shares a colour; a shape that is several
  parts (a controller: its block, its valves, its setting) takes turns of each round its outline. Ten
  muted qualitative hues, then each again darker, then lighter; parts that touch get different hues.
  The ring for a part pointed at in the other pane takes its colours while they are shown.
- **Export** (the zoom bar's Export menu): "SVG" and "PNG" write a standalone file with a header (project, system, view,
  when) and, for the control view, a one-line legend, every style resolved; "Design SVG" leaves out
  what changes minute to minute (values, rates, status, decisions, trends) for a design document. The model behind the picture, as Markdown, for
  the system drawn: Dynamics' "Model (Markdown)" (a variable table: name, kind, unit, equation or sensor, now; the
  flows per stock; the feedback loops of the side list, with the goal each closes) and Blocks' "Loops (Markdown)" (a
  row per goal in the system drawn, the goal or the part it holds inside it at any depth: goal, reference, measured output, controller and its law in the panel's words, actuator,
  process, sensor and period, status). The server writes them (`GET /api/export?view=dynamics|blocks&system=S`,
  `format=md` by default, `json` for the page), so `curl` gets the same file.

## 7. The command line

`ergostat agent NAME --now` runs one agent at once, recorded like any run, and prints what it said;
it is how an agent is tried while it is being written (`docs/writing-agents.md`, shipped as
`ergostat help agents`).

People fill roles too, and say what they did: `ergostat valve NAME --opened N [--note]`,
`ergostat sensor NAME --read V`, `ergostat controller NAME --decided TEXT`, only for roles a person
fills, checked like any agent's lines and recorded as that person. These are records of what was
done, not changes to the system; a valve a person fills is manual unless the file says otherwise.
A plainly wrong reading is set aside with `ergostat sensor NAME --forget-above V` (or
`--forget-below`): kept apart, out of every estimate, with the crossings it caused, and recorded.
`ergostat run --service` prints a launchd agent or systemd unit that keeps the runner up; it
installs nothing.


`ergostat [TOPIC] [NAME] [FLAGS]`; topics are nouns, a name shows one. Bare `ergostat` is the
status. `system` draws (`--all`, `--around PART`, `--wiring`, `--list`, `--open`); `loop` adds each
part along the loop, its crossings and decisions; `agent`, `event` (`--follow`), `item`,
`residual`; the parts one at a time; `check`, `run`, `web`, `chat`. Every topic takes `-s SYSTEM`,
`--since`, `--at` (a past moment: the state is estimated as it was then, over the window before it)
and `--json`. Nothing on the command line changes the system except `run` and `chat`.
The review rounds that shaped it are in `docs/cli-rounds.md`.

## 8. The web page

Every page is a path, so its links are ordinary links (opened in a new tab, copied, reloaded). The addresses are the
model's: only `/api` (a project file at `/api/file/PATH`), `/static` and `/remote` are the server's, and the server
answers every other path with the page, the React app in `ergostat/web/ui` built into `static/app`. Every page is a
dashboard of a system (cascading control: a system is made of subsystems), and the address says which: it is read one
segment at a time from the top level (`web/ui/src/lib/systemRoutes.ts`, the same rules as `spec/routes.py`, over `GET
/api/route-table`; SPEC §4f, *Addresses*), each segment a dashboard, a materialization the scope contains, `goals/NAME`,
`agents/NAME` or a subsystem: `/overview` (the top level's), `/factory/intake/overview`, `/factory/qa/note` (a
materialization's list), `/factory/ticket/1` (an item, REST what its id glob's `*` matched), `/factory/board` (a dashboard
written in factory). A deeper address of a thing a higher scope also contains redirects to the top-most; every link is
written at its canonical address. `/item/ID` is the page of an id no materialization, or several, see. Old addresses
(`/record`, `/diagram?system=S`, `/agent/NAME`, `/MATERIALIZATION` of a materialization not at the top level, `/items/MATERIALIZATION`,
`/d/NAME`, `/loops`) lead to their new ones; `?builtin=1` shows ergostat's own page where the model's replaces it.

The header: top left, the **System** tree (the top level, by the model's name, then each system under the one it is
within; choosing one goes to its Overview). The nav bar is the address's system's (no other state keeps it): its
default dashboards (Overview, Diagrams, Goals, Agents, Events), the model's dashboards of that system with `nav:`, the
hover `+`, a bar, then one entry per materialization the system contains (a `group:` makes a menu of its members, labelled
by the group; ergostat adds no menus of its own). What a system shows and does not define is ancillary there, drawn
greyer (the `--ancillary` token) with a title saying where it is defined. Each default is ergostat's page, its panels
scoped by `$system`: an Overview (what needs attention there, its goals, its stocks and flows, its materializations), the
Diagrams of that system, its Goals, its Agents, and its Events (those behind what it contains: its materializations' items,
its blocks' and agents' own; `GET /api/events?system=`). A dashboard the model writes in a system with one of those
names replaces it there. The page routes with the History API: a plain click on one of its links draws the page in
place; a ctrl-, cmd-, shift- or middle-click is the browser's. The page knows one project, the one it serves: there is
no project list in its header (`ergostat projects` lists them).

Every page that is a dashboard is edited where it is drawn (SPEC §4f, *Editing in place*): Edit in its heading, then
move, remove, add and set up panels, and Save, which writes the YAML where the dashboard belongs and accepts it in the
same step (`POST /api/dashboards/save`, `numbers/display.py save`): a materialization's list and show under the materialization,
in the file it is defined in; a declared dashboard where it is; a system's Overview, Goals, Agents and Events as the
dashboards `overview`, `goals`, `agents`, `events` of that system, in its file (else the main file, with `system:`);
an agent's page as the `page: agent` dashboard. Reset to ergostat's takes a saved one out. A `+` shown on hover after
the nav bar's dashboards starts a new one of that system, saved under its name with `nav: true`. There is no
Dashboard editor page (owner, 2026-11-26).

Standard-library server on 127.0.0.1 (port 8781, the next free one when taken; *decided in the
owner's absence*), read only but for one kind of write: the owner's answer to a proposal (Accept,
Approve or Dismiss), asking for estimates (Calibrate, Estimate now), proposing the values tried as a
what-if (Propose these) and saving a dashboard edited in place (Save, Reset to ergostat's), each a `POST` the page makes. A request is served
only when addressed to the server by its own name (the Host header is `127.0.0.1`, `localhost` or
`[::1]` with its port: a page on another site whose name was pointed at 127.0.0.1, DNS rebinding,
sends its own), and a write only from the page's own origin (Origin, Sec-Fetch-Site) carrying the
token this run of the server wrote into the page it served (`X-Ergostat-Token`), which no other
page can read. Pages, each system's: Overview, Diagrams (dynamics, blocks and process views; the side panel:
attention, goals and their control loops, feedback loops or the process map's materializations, model changes, legend), Goals, Agents (one list, by rung), Events (with runs hidden by default), and a
page for each materialization (its items, by state), and no more: the Model, Check and Guide pages were removed (owner, 2026-11-25); the model's fit, residuals,
proposals and checks are the command line's (`ergostat fit`, `ergostat residual`, `ergostat proposals`, `ergostat
accept`, `ergostat check`, `ergostat findings`) and the MCP tools'. When the model file has errors, the header's run
state says "Model errors" and opens a small note with them. Clicking a part opens what `ergostat <topic> <name>` shows, in the detail panel, which
takes the side panel's place. Behaviour over time sits beside the structure, never on a page of
its own (`docs/proposals/charts.md`, drawn with uPlot, vendored): a part's panel in the dynamics
view opens with its causes strip (it, then what drives it, on one time axis; where the model works a part
out, its replay dashed over the measured line and its run forward past now dashed and lighter: open
loop, the controllers held, so it is left out downstream of a flow a block sets; the run forward's
Monte Carlo fan shaded, a short run forward given the chart's last quarter on its own time axis, the
spread over the record on request, a what-if in the accent: SPEC §12c), a
valve's and an auxiliary's panel show its equation in MathML with each parameter's value and
provenance, its calibrations side by side, and any proposal for it, with Accept (each value may be
typed over: a what-if, drawn on every chart until put back, its fit shown beside it, saved only by
Propose these and then Accept), a feedback loop's panel how much of the behaviour it drives over the
window at each stock it runs through, beside the loops competing there (loop dominance), parts chosen with
Shift chart in the side panel (with none chosen, no chart); a goal's panel, its
comparator, controller or output in the blocks view, and its sparkline on the Goals page open its
scope (y with r, u, e), and under it how its control loop is doing (Harris index or, for a ceiling or a floor,
how often and how far past it, oscillation, settling and overshoot, saturation, step tests and starts
left out; the Goals page says it in a word, or what it lacks); in the blocks view, the process block a
loop's y comes out of shows that loop's process identified (K, τ, θ, how sure, how tested, its step
response and Bode plot, with Accept, or a step test to Approve, or why none is offered yet), and its
controller's panel the closed loop with it (margins, at the worst the process could be too, its own
delay, what the linear numbers leave out, step response, Bode) and a SIMC tuning or a detuning (SPEC
§12c); a block's dead band is drawn before its law as a dead zone; each materialization's page draws
its cumulative flow and cycle times. Every
chart in one place shares its cursor and covers the page's window. One control in the header
holds the window and the moment: its menu sets the window and slides the page to a past moment
(the API's `at`), with "Back to live". A record younger than the default hour is looked over whole, "Since start": the window is `since=start`
(a query's `"since": "start"`), which the server anchors to the record's first moment: its earliest event by its own
time (a backfill's are hours before they were recorded), the lesser of the store's first time and the item index's
earliest move, each kept as it comes, never a scan (`itemindex.record_start`), so a stopped instance's numbers hold still from one reload to the next (owner, 2026-11-30); a
window measured back from now slides with the clock. Light theme first, a dark one from the same tokens; usable at
phone width.

### 8.1 How it looks, and why

ergostat is an instrument, so it looks like one. The references are tools whose quality comes from
restraint and a strict notation, not from personality: Linear and Grafana for density, tables and
side panels (Grafana's first principle: "don't get in the way of the data"); Observable for pages
that are mostly figures with a line of text; Vensim and Stella, and the figures in Sterman's
*Business Dynamics*, for the dynamics view; Åström and Murray's *Feedback Systems* figures for the
blocks view. The method is Refactoring UI's (limit the choices, set the scales first, design in
greyscale and add colour last, de-emphasise to emphasise, labels are a last resort) and Tufte's
(maximise data-ink; erase what is not data, then what repeats it; thin, light lines for structure
so the data reads on top). The craft checklist is Vercel's Web Interface Guidelines. The research
behind this, with the tells of a generated UI it removes, is kept outside the repository
(the redesign's `RESEARCH.md`).

The diagrams keep their notations (§6): the dynamics view is Sterman's and Vensim's, the blocks view
a textbook block diagram, monochrome, functions in the blocks. This section is about everything
around them, and their chrome and type.

**Decisions.** Every value below is a custom property in the one token block at the top of
`ergostat/web/ui/src/styles/style.css`; nothing else in that file may write a colour, a font size, a
radius or a spacing, or use `!important` (`tests/test_style_tokens.py` fails it).

- **Type.** One typeface for everything, the platform's own UI face (`system-ui`: San Francisco,
  Segoe UI, Cantarell or Roboto), chosen because it is built for dense interfaces, has tabular
  figures, needs nothing loaded and works in an offline snapshot. Numbers are always
  `tabular-nums`. Monospace only for ids, code, patterns and raw event data. Four sizes for the
  interface: 12 (meta, table headers, captions), 14 (body), 17 (section titles), 22
  (a document's own heading; since 2026-12-06 no page or panel title is drawn: *Page composition* below); and three for drawings: 11, 12, 13. Two weights, 400 and 600. Headings in sentence
  case, never upper case, never letter-spaced.
- **Space.** 4, 8, 12, 16, 24, 32 and 48 px (and 2 px for hairline offsets). More space around a
  group than within it.
- **Radius.** Two: 4 px for controls, inputs, code and menus; 6 px for the menus' own box. The
  diagrams' shapes keep their notations' corners (a stock is a rectangle). Circles are circles.
- **Colour.** A neutral ramp of eight steps with a slight cool bias (OKLCH hue 250, chroma under
  0.015): cool because the tool sits beside terminals and editors, and warm cream is a tell of its
  own. Not pure grey: the bias keeps the page from looking unfinished. Ink is not black (about 13:1
  on white), so long reading is not harsh; muted text stays above 4.5:1. Hue is reserved:
  red for off or failing, amber for open or a warning, *nothing* for fine (a healthy row is
  plain). Red and amber are told from ink, from muted text and from each other by lightness as
  well as hue, so a page read in greyscale, or by a deuteranope, still tells them apart (light:
  ink L* 16, red 32, muted 39, amber 48; dark: muted and red 73 at APCA Lc 60 or more, amber 81,
  ink 90; `check --layout` measures it, 2026-12-06); one blue accent for interaction only (links, focus, the selected thing, what is pointed
  at), never for data or decoration. Lines in charts are ink; a setpoint is a muted dash. A
  chart's several series are told apart by tone, dash and weight and named at their ends, never by a coloured key; a
  stack's bands and a chart's bars are greys of stepping lightness (`--area-1` to `--area-5`) with a hairline between
  (`components/charts/inks.ts`). The one
  line in the accent is a what-if: not the record nor the model, but values the owner is trying
  now, which go when they put them back (interaction state, so the accent). A run forward's fan is
  two greys of its own (`--fan-90`, `--fan-50`, darker than the gridlines so it never reads as one): nine
  in ten of its runs, and half. A run forward too short to see on the window's axis gets the last
  quarter of the chart, on a time axis of its own past now (+20s, +40s). A loop's dominance draws it in
  ink and the loops competing at the same stock in the muted grey. In the same way, while the Dynamics or Blocks
  drawing shows its numbers, a part where nothing moved in the window is drawn in the muted grey, in place, and what
  moved in ink; a part not measured is never greyed, and one pointed at is ink again (activity.py).

  The diagrams' colour rules, written here once (every view, legend and later change keeps to them):

  1. **The accent and its tone mean selection or trace, in both views, and nothing else.** A part
     chosen or pointed at, a line traced, a loop lit from its marker: the accent (`--accent`). A lit
     loop draws its pipes in the accent and its connectors in the accent's lighter tone (`--accent-2`).
     No goal, status or kind of part is ever drawn in the accent.
  2. **`--bad` together with the printed word means a goal is off**, in Dynamics and on lists only,
     never the colour alone. Blocks carries status in text and weight, never colour: it stays
     monochrome.
  3. **Tone carries importance, never status.** Each ink has a second tone, the ink mixed toward
     the paper (`--sd-ink-2`, about 55% in the light theme and 50% in the dark; `--ink-2-line` for
     Blocks), 3.0 to 4.5:1 on the paper where the ink is 10:1 or more (`tests/test_style_tokens.py`).
     It draws what carries information, not material: in Dynamics the connectors and their heads, the
     loops' names, shadow variables and stubs (the stocks, pipes, valves, clouds, part names and
     values, polarity signs and loop markers stay full ink, and so does the connector from a goal's
     gap to the flow it drives, the line that closes its loop); in Blocks what a collector records
     and its bus, a port's line and a disturbance's input (r, e, u, y and y_m stay ink). Each legend
     says so: "a lighter line: information, not material". The saved SVG and PNG keep the tones.
- **Themes.** Light first. The dark theme follows the system setting and is the same ramp read
  the other way, with the same hues, generated from the same OKLCH values (the hex values in the
  token block say which).
- **Surfaces.** The canvas and pages are the plain surface; the header and the side and detail
  panels sit on a faintly tinted one, divided by hairlines (1 px, the lightest line). No shadows:
  a menu or a tooltip, which floats, is edged by a hairline. No cards, no boxes in boxes, no coloured side stripes.
- **Status only for exceptions.** A loop holding says nothing; one off says "off" in red. No status
  dots, pills, chips or badges on rows; a state is a word in a column.
- **Controls.** The few that matter are visible; the rest are in a menu inside the toolbar that
  already holds them (the diagram's "⋯" and "Export" menus). Buttons are quiet (borderless) unless
  they are the selected one of a set. Nothing shifts when it is chosen: the active tab is marked by
  colour and a rule, not by weight. Hit targets at least 24 px. One hover style, one focus ring
  (2 px accent, outside). No animation on frequent actions.
- **Tables.** Hairline rules between rows only: no outer border, no rounded corners, no header fill.
  Numbers right-aligned, headers too over numbers. A wide table scrolls inside its own box; the page
  never scrolls sideways.
- **Numbers.** One formatter (`fmt` in `util.js`): integers as they are, with thousands separated;
  others to three significant figures; a real minus (−). Raw data on the Record is shown whole,
  never rounded. Setpoints and conditions use the
  real symbols: ≤, ≥, =, ≠, −, ×, and … for an ellipsis. Subscripts are subscripts (K<sub>p</sub>,
  not K_p).
- **Times.** One formatter (`stamp` in `util.js`): `2026-11-22 04:03:55 PST`, the date, the time and
  the browser's zone by its short name, on the Record, a goal's Crossings, a materialization's page and an item's
  page. A field named `*_at`, `raised`, `since` or `started` holding epoch seconds or ISO text is
  shown the same way.
- **Copy.** No paragraph under a page's title: what a thing is belongs to the Guide. Labels are
  terse and specific; a panel opens with what the thing is now, not its definition. Sentence case
  everywhere. No " · " chains to fake structure: two lines, or a label and a value. No arrows on
  links. Empty states say what is missing in one line; a panel whose model tool is not available yet
  (no equation, so no what-if; no process, so no margins) says why and what would make it available,
  in one line, never nothing.

**Page composition: figures on a textbook page** (the owner, 2026-12-06, after the LaTeX book prototype):

> "we may need to be a lot more mindful of our white space and space usage. We shouldn't excessively fill the space, but
> we need to put more things on the screen. Something that I liked about the LaTeX example was that it didn't have a top
> bar with a heading ... In the LaTeX pages, the diagrams were treated like diagrams, diagrams and tables and graphs, like
> they might have a little explanation text under them about the chart, and they were surrounded by paragraph text of
> course. We wouldn't have paragraph text, we might be able to find something similar to it without being text, but
> something that is low-effort to understand that keeps a flow of consciousness while reading and getting through charts.
> In any case, I think we should try less borders, less margins, less padding, no headers, treat the content of the
> 'panels' like they should be self-evident. They are a little less like dashboard panels now, more like regular
> components on a page, but I don't want to abandon the terminology ... They don't need titles, the content should make it
> self-evident. Otherwise, the content becomes part of the component. I also don't really know how valuable it is to be
> able to pan/zoom within a diagram ... might make more sense to make it a pop-up dialog that has pan/zoom."

What it means on every page (the word stays *panel*: a panel is composed like a figure, not boxed like a dashboard's
cell):

- **No heading row over a page.** The nav bar says where the reader is and the content says what it is; the page's
  title names it for assistive technology and the tab only. Its few actions are a quiet line at its foot (a
  dashboard's Edit and Draft a page, Refresh); the Query page's Run and ⋯ sit beside its box.
- **No title over a panel, no rule, little padding.** The content is self-evident: what a title carried that the
  reader needs comes from the content itself (axis labels and units, a stat's label, a table's headings). A panel's
  title names it for assistive technology and while its dashboard is edited. What a page puts beside a panel (Open in
  Query, a diagram's Open, a Query section's steps) floats over its top right corner on hover or focus.
- **A rhythm, not boxes.** Figures are set apart by space alone, one step down the page and a wider one across
  (`--rhythm` 16 px, `--rhythm-across` 24 px, `--rhythm-half` 4 px from a figure to its caption; the page solver's wide
  gaps are these).
- **A caption under a figure, from data.** One small grey line: the panel's most important takeaway, written from its
  data (`ergostat/layout/takeaways.py` `says`, for the panels the constraint model places), else its `says:`; never
  template words, and none when there is nothing to say: not the figure's own latest number again ("approval is 0"), a
  table's bare row count, a drawing's own size ("4 parts in 3 stages"), an absence, or a sentence about a measure
  nothing names ("count stepped"; `takeaways.captionable`). It is the connective that keeps the reader's flow from one
  figure to the next, the place a textbook's running text had. What filters the panel ("state stopped ×") is said in
  the same line.
- **Nothing empty is drawn.** A panel whose rendering draws nothing at its size (a strip with no lane, a cut drawing
  that keeps no node, a reduced drawing of auxiliaries alone) is not shown, and the page model is told so; a line of
  the template's ("Wired to nothing: ...") is not drawn under a figure.
- **A diagram is a still figure.** Drawn whole and fitted, with no pan, zoom or zoom box in the page; a click on a part
  opens the part (its side panel), a click anywhere else, or Enter, opens it large in a dialog (the conversation's
  centred frame), where the wheel zooms and a drag pans. The Diagrams page's own diagram, the explorer, keeps its
  canvas.

**A textbook you can reveal** (owner, 2026-12-05; the study, with its sources and mockups:
[docs/bible/proposals/dynamic-textbook.md](bible/proposals/dynamic-textbook.md)). Print cannot hide anything, so its
authors decide where each layer of a figure goes and how the reader finds it from the figure: a key, a callout, a
detail view, a footnote. A page keeps those jobs and swaps paper for a gesture. Two rules, and six that support them:

- **Draw it or cut it** (P1). Before a line of words goes into a panel, ask in order: is it drawn on the figure
  already? Cut it. Could it be drawn (a mark, a chart, a cut in a line)? Draw it. Is it the same for every part of
  its kind? It goes in the key or the Guide. Is it provenance (a query, a definition, where a number comes from)? It
  goes in the folded notes. Only what is specific to this part, true now and not drawable stays as words, as one line.
- **One gesture and one place per depth** (P3). Each depth of reading has one way in and one place it appears:

  | depth | print | gesture | place |
  |---|---|---|---|
  | 0 the figure | the plate | none | the canvas |
  | 1 a layer over the whole figure (values, what moved, loops) | acetate overlay | a toolbar toggle (Values) | on the figure, in register |
  | 2 one value | callout | hover | a tooltip at the point |
  | 3 one part, enlarged | detail view | click | the side panel; the part stays marked in the accent |
  | 4 a cut through the system | section view | the part's loop as a row; Draw it alone | in the detail, or the canvas narrowed by a query |
  | 5 inside a box | exploded view | Open it here | in place on the figure |
  | 6 the reasoning | worked solution | a fold, "why" | the foot of the detail |
  | 7 the sources | footnote | a fold, Notes | the foot of the detail |
  | 8 what a term or mark means | glossary, notation page | the kind word, a link | the Guide; the diagram's legend |

- **The figure is the plate** (P2): a reveal is laid over the figure or beside it, in register, and closing it leaves
  the figure as it was; pan, zoom and live values are never lost to it.
- **A detail is a figure first** (P4): a part's side panel opens with its own small figure, in the diagram's notation
  or as a chart of its signal, with its number beside its name; the scale is said on the axes.
- **Point, never repeat** (P5): what the figure's connectors show is not said again in words; a name in a detail is
  a cross-reference to the part on the figure.
- **A convention is said once, in the key** (P6): "worked out, not measured", "declared", "a lighter line is
  information" are the legend's and the Guide's, never a row per part.
- **Absence is drawn** (P7): an open loop is drawn open (in Dynamics a goal's gap whose connector ends in a short open
  stub, with no loop marker, Sterman's way; in Blocks the dashed "nothing acts" controller, Åström and Murray's broken
  loop); not measured is a value left blank. "No feedback" is never a row in a table.
- **Exceptions only** (P8), in words, in red or amber with the word; a detail says nothing about what is fine.

## 9. Not yet

- **Approvals.** A valve's `mode` is recorded and drawn; nothing waits for the owner yet. Whether
  approving at a valve is a command (it would be the command line's one write) is the owner's call.
- **Discovery.** Inferring the system from measurements alone. The record keeps what was declared
  and what was measured apart, so it can be added.
- **Cascades.** A controller setting another's setpoint is not modelled.
- **Channels.** The pub/sub topics as their own topic (`ergostat channel`) wait for a scenario
  that needs them.
- **Several repositories at once.** Each repository has its own record and page. `ergostat projects`
  lists every project on the machine (its record's folder remembers the repository) and the page
  header switches between running ones; one page drawing all of them together is not built.
