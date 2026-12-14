# Panels consolidation: the migration to the Design Bible

> **Status (2026-11-29):** the Bible is adopted ([../DESIGN-BIBLE.md](../DESIGN-BIBLE.md), the owner's decisions at
> its end). Each phase leaves main working.
>
> **Change of plan (owner, 2026-11-29, later the same day):** pages are now designed one at a time from user stories
> and mockups the owner approves, then built as dashboards of the Bible's components. So phases 4 to 6 as written
> below (moving each page's panels onto presets, deleting the old kinds) stop: no default dashboard is moved and no
> old kind deleted except as an approved page's design says. What was pushed before the change stays (c953a1dcb: a
> materialization's list page with its schema first and its events, stays and arrivals as presets; an item's states over
> time and relations as presets; the Inbox as `decisions`). The components and the query layer are what the owner
> designs with.
>
> **Progress (2026-11-29, evening).** Phases 1 and 2 are done. Phase 3 is mostly built (below) and its leftovers are
> in progress. The pages are now designed as sets of default dashboards (the page designs v1, v2 and v3 beside
> today's, the Bible's 5.6), not moved page by page; phase 4's last step is done: today's pages are a set too
> (`current.json`). Phase 5 is replaced by a model error
> (the owner: no `ergostat migrate dashboards`; built for the deleted kinds, df68e73ef). Phase 6, the removal, is in
> done: every old kind is deleted, 60 (9 in round 1, `materialization-states` in round 2, `daemons`, `quiet-systems` and
> `goal-stuck` in round 3, `legend`, `feedback-loops`, `control-loops`, `glance`, `item-history`, `goals` and
> `attention` in round 4, `item-refused` and `agent-log` in round 5, `goal-error`, `goal-parts`, `goal-acting`,
> `goal-measure`, `goal-runbook`, `goal-decisions`, `item-list`, `ladder`, `agents`, `goal-crossings`, `states`,
> `materialization-now`, `item-state-timeline`, `item-relations`, `item-compare`, `materialization-fields`, `note`, `agent-summary`,
> `agent-what`, `agent-definition`, `agent-place`, `agent-runs`, `runs`, `goal-control`, `item-field-chart`,
> `item-events-histogram`, `materialization-summary` and
> `items-by-materialization`, `chart`, `materialization-model`, `materializations`, `costs`, `item-summary`, `item-why` and
> `item-fields` in round 6, `events` and `diagram-materializations` in round 7), none blocked; `query` deleted too (D9).
> What is left: the components and `diagram` (kept by design). The panel editor's Kind select has no "Old kinds,
> being replaced" heading any more: its list is empty.

> **Deleting the redundant kinds (owner, 2026-11-29):** *"deleting old panel types, yes, if they are redundant and now
> unused"*, and *"Don't build `ergostat migrate dashboards`"*. So phase 5's migration is not built: a dashboard that
> still names a deleted kind is a model error at its line that says the panel to write instead, the component and its
> query spelled out with the panel's own materialization, item or goal (spec/dashboards.py `DELETED`, `instead`), as the
> `diagram` kind's `address:` error does. The inventory below is what was deleted, what is kept, and what blocks the
> rest.

## The inventory (2026-11-29)

**Counts.** Kinds before: **72** (62 of today's kinds, appendix B of the Bible, and the 10 components `table`, `stat`,
`bars`, `time-chart`, `spans`, `document`, `log`, `graph`, `transcript`, `decisions`). **Deleted: 60** (round 1, 9:
df68e73ef; round 2, 1: `materialization-states`; round 3, 3: `daemons`, `quiet-systems`, `goal-stuck`; round 4, 7: `legend`,
`feedback-loops`, `control-loops`, `glance`, `item-history`, `goals`, `attention`; round 5, 2: `item-refused`,
`agent-log`; round 6, 32: `goal-error`, `goal-parts`, `goal-acting`, `goal-measure`, `goal-runbook`,
`goal-decisions`; `item-list`; `ladder`, `agents`; `goal-crossings`; `states`, `materialization-now`;
`item-state-timeline`, `item-relations`; `item-compare`, `materialization-fields`; `note`; `agent-summary`, `agent-what`, `agent-definition`,
`agent-place`, `agent-runs`, `runs`, `goal-control`; `item-field-chart`, `item-events-histogram`; `materialization-summary`; `items-by-materialization`; `chart`; `materialization-model`; `materializations`; `costs`; `item-summary`, `item-why`, `item-fields`; round 7, 2: `events`, `diagram-materializations`; and `query`, D9). Kept: **11** (the 10
components and `diagram`, kept by design; none blocked).

**Round 7 (2026-11-30: the Events page and the Diagrams page's materializations; decided by the builder, the owner
away).** Built: C7's `{events: ""}` (no query of its own: the record's newest events, the agents' runs and the AI
sessions' lines left out, as `ergostat event` lists them), `filter`'s `remotes` (each remote's link: its events, read
there, in the log's place), `address` (an event query's filter kept in the page's address: `q=`, `runs=1`, `remote=`,
`match=`, `about=`, `item=`, `machine=`, `from=`, `to=`, `window=1`, so the simulated SRE's `?q=` links still open the
view) and `read` (the line saying how the query was read: "1452 events match, the newest 80 shown · from the index,
17 ms"); the model query's `item I | sessions` (an item's AI sessions, sessionlog.sessions_of: by the run's id and
the agent's item, indexed); a materialization's readings `drawn`, `read since` and `capped` (the process map of the system
the query starts from: the diagram's own answer, kept a few seconds, never a second read of the record).
`events` is drawn by these and deleted: the Events page is a log of `{events: "", system: $system}` with its filter,
`address` and `read`; an item's AI sessions are a transcript (C18) of `all | item $item | sessions | events | as log`,
`quiet`, `live`. `diagram-materializations` is deleted: the Diagrams page's Process view has a table of `$system | where kind
= materialization and drawn | show name, objects, drawn, process map, ...`, `views: [process]`, its `says:` how many and
since when the record is read. What changed as drawn, information kept: the plain-words search stays one phrase and
the time columns stay "recorded" and "its own time"; the line says how long the query took. A conversation is drawn as
a transcript (turns, calls folded), not as a table of claude.* events. The materializations table lists the map's
materializations with their items now, how each is drawn and a link to its map alone; ergostat's schedules (drawn by runs:
not a materialization of the model) are not listed; "capped" is said only when the map left something out (the old list
said it whenever the map answered). Not kept: the list of states with items now, each opening its detail: the map
beside it draws each state's items now, and a click on it opens its detail.

**Round 6 (2026-11-30: what a system costs; decided by the builder, the owner away).** Built: the model query's expand
step `costs` after a system (`$system | costs`: a row a consumer, a block or a daemon serving blocks, its `spend`,
`cpu`, `memory` over the window and its `line`; `| show spend | as series`, or `cpu`, `memory`: a series a line, its
own and each internal subsystem's), read by costs/overview.py as the panel read it (the window's run ends by the index,
the daemons' own measurements). `costs` is drawn by these and deleted: current.json's Overview has a row "What it
costs" right after the goals: three Time charts (AI spend $/h, CPU cores, memory MB), a stat of its budgets' spent
against their cap, and a table of what consumed the most (bars). What changed as drawn, information kept: three
panels, not one with three columns; the day's spend against its cap is the budgets' own (`ai-daily`, `draft-budget`),
not a line per subsystem (the model's `budget.daily` has no part: not drawn); the consumers are one table across
resources, not a list under each; `span:` and `resources:` go (a panel's own window: none of the components has one).

**Round 6 (2026-11-30: the Overview's materializations; decided by the builder, the owner away).** Built: a materialization's
readings `finished an hour` (its items finished in the window, an hour: the card's "out") and `quiet` (it took no event
in the window). `materializations` is drawn by these and deleted: current.json's Overview has a row repeated by materialization
(`all | where kind = materialization and scope = $system and not name in (the four with pages of their own) | show quiet |
where not quiet`), each a document of its readings (its name a link to its page, its id pattern, unfinished, of, in and
out an hour), a graph of its states and moves (`where id = $row | moves`: `$row` is the part's id, as a repeated row
binds it) and a stacked Time chart of its states by stage; the quiet ones a table titled "Nothing in the window", quiet
while empty. What changed as drawn, information kept: a row per materialization with a heading, not a card; the trend is by
stage (waiting, working, stopped, done), not each state; an ancillary materialization is not greyer; the every-system
listing (grouped by system, with the count no materialization reads) is not drawn by any default page (the Overview is one
system's), so it goes with the kind.

**Round 6 (2026-11-30: what counts a materialization; decided by the builder, the owner away).** Built: the model query's
expand step `counted` after a materialization (`materialization P | counted`: each stock, auxiliary and flow its sensors count it
in, each block that takes it, each goal on those or served by them with its `state` now, each feedback loop through
them, each state nothing counts; with `why` it is there in words and `link` where it is drawn; spec/footprint, from the
model alone). `materialization-model` is drawn by it and deleted: current.json's materialization page has a table of it, grouped
by kind, full width. What changed as drawn, information kept: a row a thing, not a paragraph; a goal links its page
(`/goals/NAME`), not the Goals page with it selected; a block that takes it and the loops are rows of their own; a
goal's description is not said (its page says it).

**Round 6 (2026-11-30: a flow's rate where its sensor has not run; decided by the builder, the owner away).** Built: the
model query's `as series` of a flow no sensor's series reads is its rate as the chart read it (series.rate, in order:
its items moving, from the item index's moves over the window; its valves' openings in the window; its declared rate;
its stock's changes), each step of the query's grid, the last ending now; the series carries `how` (which it read) and
the flow's unit an hour (`tasks/h`); C3 says a series' `how` under the chart when it was not measured. Bounded by the
window, never a scan. `chart` is drawn by these and deleted: the Overview's two charts are Time charts of `all | where
kind in (stock, auxiliary) and scope = $system | as series` (`nulls: connect`, `split: unit`) and of `... kind = flow
...`; the model's `default` dashboard is a Time chart of `all | keep REFS | as series` (dashboard_api.measures_chart);
dev/model/landing.yaml's chart too. What changed as drawn, information kept: the levels are split by unit, not one
plot; at most 8 is not kept (every part the system contains is drawn); `replay` and `fan` (the model's replay and
forecast fan) are not drawn (used by no default dashboard); a `keep` naming no part is an error when answered, not at
check (the refs were checked at check).

**Round 6 (2026-11-30: every materialization's items).** Nothing built: `items-by-materialization` (used by no default) is a `table` of a materialization's items repeated by materialization (`repeat: {by: QUERY}`, its `$row` the materialization), each with its own columns since round 6's `its fields` and `...`; deleted. What changed as drawn: a table a materialization, titled by its name, not lists under each system; each searched on its own; `per_materialization` is the table's `page`; `finished: waits` (only those that wait) is gone.

**Round 6 (2026-11-30: a materialization's head).** Built: a materialization's readings `title` (a built-in's plain title,
Goals for `ergostat.goal`), `not finished` (its objects not in a finished state, said only of a materialization with
finished states: one that lives on has none) and `description` (its definition's); C8's `heading` (a fields
document's head without breadcrumbs, at level 1 to 3: its name, kind word and facts beside it), `columns` (with a head:
the facts said, in order, each as a table's cell is, the name's own column drawing the name: a link, code, a number;
`title: ""` no label) and `under` (a column said as a paragraph under the head's line); C1's link `to: system` (a
system the page knows, its Overview). `materialization-summary` is drawn fully by these and deleted: its uses in
current.json (the Goals, Agents and Inbox pages and a materialization's page, each its page's heading: `heading: 1`), v2
(Goals, under its head: 2; a materialization's page: 1) and v3 (a materialization's page, under its head: 2) are a document of
`all | where kind = materialization and name = P | show name, title, id pattern, objects, not finished, system, description
| as table`; the pages' own `heading: 1` binding of the kind is gone. What changed as drawn, information kept: "955
items, 19 not finished" is "items 955 not finished 19"; a built-in's name (`ergostat.goal`) is said by its id pattern
beside its title, not twice; an open materialization's id pattern (`task/*`, its ids not telling its items) is not said;
a materialization in no system says nothing of it ("in no system" is gone); while its definition is edited, its
description is the record's model's, not the draft's (a model query reads no draft).

**Round 6 (2026-11-30: one item's numbers and its events over its life).** Built: the model query's expand steps after one item's row `numbers` (`item I | items | numbers`: each change, `time`, `field`, `value`, of each numeric field that changed at least twice, its latest 200, with its `unit`, its materialization's declared one else what its name says; from the item index's `item_numbers`, kept as it folds, never the record) and `buckets` (`item I | items | buckets`: its own events per round bucket over its whole life, at most 30, by kind, `time`, `kind`, `events`, with the bucket's `size` and the item's `total`; read from that item's fold, spec/itemstats.item_events, as `?buckets=30` read them), each `as series` over its own times (a field a level series, a kind a count series); C3's `split: series` (a pane a series, headed with its name, unit and value now) and `range: series` (the times its series hold, not the window; its axis in dates past a day); a series answer's rows, as `says:` reads them, their `sum` and the answer's `step`; stacked bars keyed in the legend by their grey (a count's legend its total); `item I` finds an item a materialization keys by its data (not its id) in the item index (the item page's History found none for such an item before). `item-field-chart` and `item-events-histogram` are drawn by these and deleted; `GET /api/items/I?buckets=` with them. What changed as drawn, information kept: a field's chart is stepped (a level held between changes), not a line through points; the fields share one time axis; the bucket's size is said under the title ("a bar each 5m"), not in it; a bucket hovered says each kind's count in the chart's readout line, not a tip beside the bar.

**Round 6 (2026-11-30: a goal's page as tables and documents of the model query).** Built: the expand steps
`parts` after a goal (`goal G | parts`: its loop part by part in order, sensors, controller, valves, each with `n`,
`kind`, `name`, a valve's `mode` and its most a run, the `agent` filling it and its `rung`, `filled` (unfilled: it has
no agent and has not acted), its `last` reading's time and what it was, `reading`: read 41, decided ..., opened 3 in 2
openings; read as /api/loops/G reads them: a sensor's latest from the metrics, a valve's last opening by its key) and
`decisions` (`goal G | decisions`: its controller's decisions in the window alike when only their numbers differ, `N`
for a number, with `count` and `link` the Events page at them; state.decisions, by the index's key and type); a goal's
readings `trend` (correction.trend over its stock's series, in words: `widening by 3 an hour over its last 13m`),
`stock`, `sensors`, `last read`, `measured from` (in words, as the Dynamics diagram says it), `measured by` (the SQL,
PromQL or command, the absolute paths taken out), `remedy` (the ladder's hints about its loop) and `description`; a
run's columns `rung` (its start's, else its agent's), `took`, `produced`, `error` and `tokens` (`runs`, from the run's
own fields in the index); a document's field typed `share` said as a share. Six kinds are drawn by these and deleted;
their uses in `current.json`'s goal page converted: `goal-error` a C3 `mode: response` of `show r, y` with `says:`
its state, keeps, value, how far and trend; `goal-parts` a table of `parts`; `goal-acting` two tables, its blocks
(name, rung, state, its last run failing, runs and cost today) and their latest runs (`runs | first 15`); `goal-measure`
a fields document; `goal-runbook` a fields document of its readings and a table of its feedback loops (`loops`);
`goal-decisions` a table of `decisions`. What changed as drawn, information kept: the value's chart is the response
chart (y and r with the band where it is met, and e under it), not a sparkline; what acts on it is a table a block and
its runs a table, newest first across its blocks (15), not the last five under each; the runbook's four sentences are
its readings a line each (what acts and what it did: the acting tables); the decisions' link is each decision's, not
one "Each one in the Events" under them; its flows' rates (`moves`) are not in the runbook (the diagram's).

**Round 6 (2026-11-30: what the item index did not hold, a materialization's list).** Built: the `item_list` view's
`latest` (an item's latest event's type, as the index keeps it while it folds: a view's column, no layout change, no
rebuild) and the model query's item columns `latest` and `name` (its materialization's `name:` over its fields, computed for
the rows read alone, from `item_fields`; a field of its own called `latest` or `name` is that field instead); a `show`
column `its fields` after `items` (the fields its materialization's `show:` lists, one that holds every row's own id left
out, as the list left it out); `items` searched word by word (each word in its id or one of its fields) and its finished
never hidden while a state is chosen or it is searched, as the list did; C1's `sizes` (the viewer's rows a page, size=
in the address) and a column `...` (the answer's other columns, those named or said in another's `text` left out); a
table's flex column never crushed below 160 px (the table scrolls instead); a variable set only by a click (`values:
none`) said in the head of each panel whose query reads it while chosen ("state stopped ×", × lets it go). `item-list`
is drawn fully by these and deleted. What changed as drawn, information kept: an item is a link (the accent), not bold
ink; "in state 25s" is "entered its state 25s ago"; the pager says "Earlier 1 to 25 of 936 Later"; an id that several
materializations match links /item/ID, which asks which. And a goal's crossings, the model query's expand step
`crossings` after a goal (`goal G | crossings`: `time`, `crossing` missed or met, `value`, `how far` from the
crossing's own data in its unit's words, `link` the Events page from it to the next; state.crossings_of, the
record's index by key and type, as /api/loops/G reads them): `goal-crossings` is deleted, its use on a goal's
page a table ("N of M" when more than 20 is not said; the state a word, missed or met).

**Round 6, an agent's page, the Overview's runs and a goal's control loop (decided by the builder, the owner away).**
Built: a run's lease end folded into its run in the item index as it is folded (`ergostat.lease.ended`, caused by the
run's start, read as the run's own `ergostat.run.lease`: `lease_end` ack or nack, `given_back` why; one lookup of its
start a lease end, bounded per run; the index layout is 18 now: one rebuild on start); `runs` carries each run's
`lease`, `given back`, `item`, `cpu`, `memory`, `said` (its last line), `cost known` (est.), `note` and `asked` (the
outward actions its run asked for, from the index's action records by the run's start); a block's readings `machine`,
`serves`, `engaged`, `mode`, `defined at`, `definition`, `about`, `commanded by`, `commands`, `working now`, `rung over
versions` (its means' spans over the model's versions, as its page read them: kept, said when it changed), `on
blocks`, `what` (Markdown, by its rung) and `what heading`, `ran`, `failed in window`, `durations` (a spread of ten
buckets), `took p50`, `took p90`; a goal's expand step `proposals` (its loop's proposals with their diff and verbs) and
readings `control says`, `process`, `fit`, `not proposed`; the action set `control` (C1's `actions` with `answer:
control`: POST /api/control/ID/accept or dismiss, the calls its control box made; a step test's approve is an accept);
a document's list field said as its values. Seven kinds are drawn by these and deleted (`agent-summary`, `agent-what`,
`agent-definition`, `agent-place`, `agent-runs`, `runs`, `goal-control`). Decisions: the proposals are a table with
actions, not C12 (C12 reads the Inbox's own fields; the action set is the smaller change); the Overview's runs started
by outcome are a SQL time chart over the index (no model query step counts by a field), bars of counts, not stacked;
an agent's "what it is" is one Markdown reading by rung, its heading the panel's `says`. What changed as drawn,
information kept: the runs' tally's stale readings and daemon line are not in the agent's page (its daemons are on the
Agents page); a definition's references are not links; the runs' durations histogram is in seconds, not durations.

**Round 6, the Agents page.** Built: a block's readings over the page's window and as the Agents list said it:
`rung n` (its place on the ladder, 0 a person to 5 a rule, 6 retired) and `rung hint`, `roles` (a list: `valve work →
goal kept-short`), `hints` (the ladder's), `exception` and `exception why` (its daemon stopped, its last run failed,
it never ran, or `behind: 3 of ~15` its interval's runs over the window's record), `not run` and `not run why` (it acted
with no run here, or ergostat is not running here), `last run` (in words), `runs when`, `runs in window` (the
snapshot's), `cost in window`, `cost known`, `tokens in window`, `cpu in window` and `peak memory` (costs.per_block over
the window, read once a query for every block, as /api/agents read it); a group head's `{column}` may be words
(`{rung n}`). `ladder` is two stat panels of counted queries (a tile a rung, `scope = $system`; what stands out,
`hide_zero`) and `agents` a table grouped by rung (`group_head: "{rung} · rung {rung n}, {rung hint}"`, totals of runs,
cost, tokens and CPU) with a quiet table of the agents the system does not contain, by system (`not scope = $system`).
What changed as drawn, information kept: the exceptions are tiles of their own under the ladder; an agent's exception
is said after its name and why beside it, not on a line under it; its roles a line each.

**2026-11-30 (D9, awaiting the owner's review): `query` deleted.** Its chart families are components: C13 to C17 are
the kinds `xy`, `frequency`, `distribution`, `heatmap` and `candlestick`, and line, bar, stat, table and graph map
onto `time-chart`, `bars` (or a time chart's bars over time), `stat`, `table` and `graph`, with the options they lacked
ported (`time-chart`: `stack`, `nulls`, `points`, `width`, style `smooth`; `bars`: `sort`). A dashboard naming `query`
is `bad-dashboard`, the error writing the component its `form:` names (spec/query_panel.py). Its uses: the presets
`materialization-events` and `materialization-arrivals` (now `time-chart`, `style: bars`) on `current`'s goals, agents and
materialization pages. Every general component draws any table answer by defaults (lib/pivot.ts, the pivot rule).

**Round 5 (2026-11-30: the refused changes and D4's smallest form, under the owner's approval of model query
extensions).** Built: the model query's expand step `refused` after one item's row (`item $item | items | refused`:
its refused changes newest first, `time`, `type`, `form`, `why`, `event` and `link` the Events page at it; from the
item's fold as its history keeps it, spec/items.refused, costing that item's events only; after more than one item an
error); a block's readings `prompt` (its prompt file's text, the prompt or ask in its block, its program's first file,
or the command it runs) and `log` (its log's last 40 lines), read as its agent page reads them (web/agent_spec.files:
inside the project only, never under the state directory, under the size limit; agent_spec.plain: the absolute paths
taken out); C8's `format: log-tail` and `lines` (the rest behind "Show all N lines"); a goal's `keeps` in its unit's
words (a goal kept in hours `oldest-running ≤ 21m`, never `≤ 0.35`: state.goal_keeps, the status's words too) and its
reading `unit`, which a table's `number` and `indicator` cells take as `unit: "{unit}"` (a time kept in hours said as a
duration: its value, setpoint range and ends). Two kinds are drawn fully and deleted (`item-refused`, used by no
default; `agent-log`, the agent page's end of its log, converted in `current.json`). What changed as drawn,
information kept: a refused event links the Events page at its time and type, not the event's own drawer; the log's
file name is not in its title (always `logs/AGENT.log`); its 40 lines read are a click away ("Show all 40 lines").
`agent-what` stays: `prompt` draws its prompt or program's text, not the rest it shows by rung.

**Round 4 (2026-11-30: the blockers that were ordinary options or readings).** Built: the diagrams' `legend` option
(C9 to C11); the model query's `loops` step (the feedback loops through the parts selected, a row each: `loop`, `name`,
`polarity`, `closes`, `drawn`, `parts`, `goals`, `systems`; worked out once per model, never from the record) and
`views:` a key of any panel (drawn only beside those of the address's diagrams); C2's `group`, `hide_zero`, `count` (a
tile a query, its number how many rows it answers, its words the entry's `name:`, its link the entry's `href:`), `cap`,
`segments` and `to`, and a materialization's readings `by state` and `arrived`; C7's `page` (an event query asked with `n`
and `offset` through the index; a model query with the page's `n` and `offset`), and one item's events in a model
query its history (each with its move, changes and refusal, the transcript lines a `where` leaves out counted; folded
once in `spec/items.history` until the item has a new event); C1's `finished: hide` ("N finished not shown · show")
and `address: true` (its sort, search, page and finished kept in the page's address), and a model query's `items`
paged, sorted and searched by the source with its `total`; a goal's readings `behaviour` (the background's loop
analysis, held a while before it changes), `open loop`, `urgency`, `allowed lo`, `allowed hi`, `law`, `settling`,
`saturation`; the expand step `attention` (the status's attention list as rows: group, heading, word, what, link,
says, stops at, acting, diagnosis in) and the `where` property `scope` (`where scope = $system`: the parts the system
contains, the ancillary too). Seven kinds are drawn fully by these and deleted (the rows below); their uses in
`current.json` and v1 to v3 converted. What changed as drawn, information kept: a goal (in `goals`, the attention
list and the control loops) is a link to its page, not its detail beside the page (`?select=` still opens it); the
sparkline's allowed region is two dashes, not a shaded band; the glance's tiles are named by their materialization, not
its phrase ("waiting for you"), and its alarms and faults are counted, not red; the feedback and control loops list
the system's loops whether or not the address narrows the diagram (`around=`, `item=`); an empty attention group says
nothing ("No goal is stuck." is gone).

**The refused changes and file sources (D4), what each needed (round 4; built in round 5, above).** *The refused changes* (`item-refused`): a refused
changeset lives only in its item's fold (`Item.refused`: time, event, type, form, why), kept in the roll-up snapshots;
neither the event query's index nor the SQL views hold it. A model query step after one item, `item $item | items |
refused | as table`, would read the fold `spec/items.history` already keeps: its cost is one item's fold, growing only
with that item's events (a materialization not read by item folds through `events_for`, which reads the record, as every
item page already does). Recommended: build it (one step, no new component); `item-refused`, used by no default, then
goes. *A file source* (`agent-what`, `agent-log`): what each reads is a block's own files, so the smallest form is two
readings of a block, not a fifth source: `prompt` (its prompt, program or rule's text, from inside the project only and
under `GET /api/file`'s size limit, as `agent_spec.files` reads them) and `log` (its log's last N lines, through
`agent_spec.plain`, which takes the state's secrets out), each drawn by `document` (`format: markdown` or `code`; a
log's tail needs C8's `lines`, not built). D4's general form, a component taking a file's path from a field of its row
(`file:PATH` in an item's fields), is the second step. Recommended: build the two readings and `lines` (ordinary
reviewed code); the owner decides whether the general form is wanted.

**Round 3 (2026-11-29: the snapshot's values as the model query's readings).** The top blocker of round 2, values only
the engine's snapshot or status held (9 kinds), is read now: each value a reading of the part it belongs to, class
computed (the proposal's section 12, *The snapshot's values as readings*): a goal's `why`, `how far`, `time off`,
`off since`, `back in`, `times off`, `answers in`, `acted`; a sensor's `health`, `failing`, `failed in a row`, `last
read`; a block's `failing`, `fault`, `alarm`, `running since`; two part kinds for their readings only, `daemon`
(`state`, `why`, `serves`, `restarts`, `last line`, `in flight`, `cpu`, `memory`, `alarm`, ...) and `system` (`quiet`,
`goals`); a goal's `steps` and `funnel` (expand steps, while it misses); an item's `waiting`, `next`, `why`,
`evidence` and `expected done`, `expected by`, `expected why` (columns of `items`, computed when named; `item $item |
items` its own row). Three of the nine are drawn fully now and are deleted (`daemons`, `quiet-systems`, `goal-stuck`:
their uses in lib/pages.ts converted, each a `quiet` table). The other six keep their kinds: each row below says what
is still missing, now narrower (`goals`, `glance`, `attention`, `goal-control`, `item-summary`, `item-why`).

**Round 2 (2026-11-29, after C6 Graph, C7's filter bar and `changes`, C1's `group`, `totals`, `sparkline`,
`actions`, `indicator`, C3's `coarsen`, the model query's `kinds` step and its readings from the engine's snapshot).**
Every blocked kind was checked again against what is built. One is drawn fully now and is deleted:
`materialization-states`. The rest still draw something their replacement does not; the rows below say what, updated
where a blocker moved (`item-history`, `events`, `materializations`, `items-by-materialization`, `attention`, `goal-stuck`). The
snapshot readings the model query has now are a goal's `state`, `value`, `r`, `y`, `e`, `acting` and `stuck at`, a
stock's level, a flow's rate, a block's rung, runs and spend today: none of a goal's time off, back in or
performance, an item's estimate or why, the stuck steps, the quiet systems' sentences, the daemons or the loop
analysis, so the kinds that show those stay.

**The rule held.** A kind is deleted only when a component and a query draw everything it showed (the information,
not its pixels: a hue, a chip or a card the Bible does not allow is not counted) and, after its uses in ergostat's
own defaults (lib/pages.ts, lib/designs/), templates, examples and docs are converted, nothing uses it. A kind whose
replacement draws less is kept and listed with what is missing. A kind that was never drawn (`NotDrawn`) is deleted:
any panel draws at least as much.

**Where the kinds were used.** *cur*: the `current` design (lib/pages.ts); *v1*, *v2*, *v3*: the designs
(lib/designs/). ergostat/library/templates, examples/ and the owner's demos (~/ergostat-demos) name no kind of panel.
Every kind is also in its tests (tests/test_dashboard_kinds_*.py, tests/test_react_panels_*.py).

**Deleted (60).** Each error says the panel written here (`P` the panel's materialization, `$materialization` when it names none).

| kind | drew | now: component + query | its uses, converted |
|---|---|---|---|
| `items` | a materialization's items, filtered (state, where, moved, through, followed, search) | `table` + model query `all \| materialization P \| items \| where state = S \| as table` (a filter on moves: SQL over `transitions`, `item_links`) | none in the defaults; SPEC's example → `item-list` |
| `scope` | nothing (`NotDrawn`) | `time-chart` + `all \| goal G \| show r, y, e, u \| as series`, `draw: {mode: response}` | none |
| `items-graph` | nothing (`NotDrawn`) | `table` + SQL `select id, relation, target from item_links where materialization = :materialization` (no component draws items as a graph yet: C6 is not built) | none |
| `timeline` | nothing (`NotDrawn`) | `spans` + SQL over `item_spans` (lane id, label state, entered to left) | none |
| `materialization-definition` | a materialization's definition (JSON), folded | `document` + preset `materialization-definition` (its YAML as the model reads it, folded) | none (the list pages already had the preset) |
| `materialization-events` | its events per bucket, stacked by kind | `time-chart` + preset `materialization-events` (per minute by type of event, `style: bars, stack: stacked`) | none (cur already the preset) |
| `materialization-arrivals` | arrived and finished per bucket | `time-chart` + preset `materialization-arrivals` (`style: bars`, side by side) | none (cur already the preset) |
| `materialization-stays` | per state, p50 and p90 of its stays, with the longest and the count | `bars` + preset `materialization-stays` | none (cur already the preset) |
| `materialization-states-over-time` | its unfinished items in each state over the window, stacked | `time-chart` + model query `all \| materialization $materialization \| states \| where not finished \| show items \| as series`, `draw: {style: stacked}` (v3's own panel) | cur: every materialization's list page and a materialization's page (lib/pages.ts `looks`) |
| `daemons` (round 3) | the daemons as the engine last saw them: each one's state (why on hover, an alarm), the parts it serves, restarts, last line, runs in flight of its concurrency, CPU, memory; linked to its object | `table` + model query `all \| where kind = daemon \| show name, object, state, why, serves, restarts, last line, in flight, concurrency, cpu, memory, alarm \| as table`, `quiet: true` (not drawn while the model has none); the daemon its object's link (`to: item`), in flight `{in flight} of {concurrency}`, a warm daemon's processes together (as the status and its object page say them) | cur: Agents (lib/pages.ts `AGENTS_PANELS`; the page's own "drawn when there are any" is the panel's `quiet`) |
| `quiet-systems` (round 3) | each system whose every goal is met, in its sentence | `table` + `all \| where kind = system and quiet \| show name, quiet \| as table`, `quiet: true` | cur: Goals |
| `goal-stuck` (round 3) | while a goal misses: where its loop stops (or where its correction is), each step along it linked, and a maker of changes' steps as a funnel | two `table`s, `quiet: true`: `all \| goal $goal \| steps \| as table` (each step's words a link to its address, `to: path`; the one it stops at, or is at, said in `stops`) and `all \| goal $goal \| funnel \| as table` (each step's changes a `bar`, those stopped by what) | cur: a goal's page (`GOAL_STEPS`). A goal's detail beside the page (GoalDetail) still draws its steps itself |
| `legend` (round 4) | how to read a view's drawing: its marks, each with its meaning, for the address's view | the diagram's `draw: {legend: true}` (under the drawing, the view's marks; with `controls: true` the address's view) | cur: Diagrams; v1: Overview, Diagrams; v2: Diagrams |
| `feedback-loops` (round 4) | the Dynamics view's feedback loops: each one's tag, polarity, name, what it closes, named or minor | `table` + `$system \| loops \| show loop, name, polarity, closes, drawn \| as table`, `views: [dynamics]` | cur: Diagrams |
| `control-loops` (round 4) | each goal's loop: its status, the stock it keeps and its setpoint, its value now | `table` + `$system \| where kind = goal \| show name, state, keeps, r, value \| as table` (name a link to the goal), `views: [blocks]` | cur: Diagrams |
| `glance` (round 4) | tiles of a system's work (each materialization's unfinished of its total, its states as a bar), modelling (inbox, model changes, unexplained, findings, requests, step tests) and health (runs and running now, alarms, faults, daemons down, sensors and agents failing, or "No alarm...") | two `stat`s of model queries: At a glance (`$system \| where kind = materialization \| drop where internal \| where objects \| show name, by state, objects, open`, with `group`, `segments: by state`, `hide_zero`, `href` `to: materialization`) and Health (`count: true`, a query a tile: `where kind = block and alarm`, `materialization ergostat.fault \| items \| where state = open`, ...; `hide_zero`, the sentence its `empty`) | cur: Overview |
| `item-history` (round 4) | an item's events, newest first, 25 a page, each with its move, its field changes and its refusal, its transcript lines counted, live | `log` + `all \| item $item \| items \| events \| where not type ~ claude.* \| as log`, `draw: {changes: true, page: 25}`, `live: true` | cur: agent, goal, item and session pages; v1, v2, v3 (two each). `GET /api/items/ITEM?log=` stays (SPEC's API) |
| `goals` (round 4) | each goal: status, why, keeps, value, how far, time off, back in, its value's sparkline with the allowed region, its behaviour, acted, an open loop marked, the stuck first | `table` + `all \| where kind = goal and scope = $system \| show name, open loop, state, why, keeps, value, how far, time off, back in, y over window, allowed lo, allowed hi, behaviour, acted, urgency \| sort urgency, name \| as table` (the sparkline's `range: [allowed lo, allowed hi]`) | cur: Overview, Goals; the model's `default` dashboard (dashboard_api.goals_table) |
| `attention` (round 4) | what asks for the owner: goals stuck and correcting with where each loop stops, the model's housekeeping (about a part or none), the suggestions | `table` + `$system \| attention \| where group != waiting \| as table`, `group: [group]`, `group_head: "{heading}"` (what waits for the owner is the Inbox's `decisions`) | cur: Goals |
| `item-refused` (round 5) | the events one item's materialization refused: when, the event (opening it), as (its form), why; not drawn when none | `table` + `all \| item $item \| items \| refused \| as table`, `quiet: true`, its note the old words; the event a link (`format: link, to: path, text: "{type}"`) to the Events page at its time and type | none |
| `cycle-time` (round 6) | each item finished in the window a dot (when, how long it took, its scale in durations), "N finished; the median took T" | `time-chart` `draw: {style: points, steps: 1000, band: {query: median, label: median}}` + SQL over `item_spans` (`unit: s`: C3 says a pane in seconds as durations; SQL because the model query has no rows of finished items each at its own time) and the model query's `median took`; `says:` its `finished` and `median took` | none |
| `note` (round 6) | a Markdown text written in the panel | `document` + `draw: {text: ...}` (C8's own words, no query: the smaller change than a model query literal, which would be a reading of nothing) | v2's goals page ("How to read a loop") |
| `states` (round 6) | a materialization's items over the window, its states summed by stage (waiting, working, stopped, done), stacked; "N finished in the window, the median took T" | `time-chart` + `all \| materialization P \| states \| show stage, items \| as series`, `draw: {style: stacked}` (a real stack since round 6: from zero, a band a stage), `says:` of `all \| where kind = materialization and name = P \| show finished, median took \| as table` | none |
| `materialization-now` (round 6) | as `states`, with its link to the process map; a toggle to each state | as `states`, its `says:` with `· [process map]({process map})` (the materialization's reading `process map`; a `says:` line may hold a link since round 6); the each-state view is the page's own "Its items in each state over time" | cur: a materialization's page (`now`) |
| `agent-log` (round 5) | the end of an agent's log, its last 15 lines; drawn while it has one | `document` + `all \| where kind = block and name = $agent \| where log \| show log \| as document`, `draw: {format: log-tail, column: log, lines: 15}`, `quiet: true` | cur: an agent's page (`its-log`; the page's own "drawn while it has one" is the panel's `quiet`) |
| `item-compare` (round 6) | one item's time in each state it has been in that is not finished (the one it is in so far) against its peers' p50 and p90, past the p90 marked; its fields placed among its peers' | `bars` + `all \| item I \| items \| compare \| as table`, `draw: {category: state, range: [p50, p90], mark: took, format: duration, columns: [{name: took, title: it}, p50, p90, {name: now, title: "", none: ""}]}`, `quiet: true`; and `table` + `all \| item I \| items \| placed \| as table` (field, placed in words), `quiet: true` | cur: an item's page (`compare`, `placed`) |
| `materialization-fields` (round 6) | each field: its type, values, fold, description, key, `from:`, filled of its objects, its distribution (a number's min, median, max and histogram, a time's earliest and latest, true and false, a text's commonest, a map's keys, a list's lengths), not of its type | `table` + `all \| materialization P \| as schema` (its rows' `fold`, `description`, `from`, `unit`, `holds` in words and `not its type`, from itemstats.fields: the newest 2,000 objects, kept until the index folds something new), `spread` a `histogram` cell | none |
| `item-list` (round 6) | a materialization's items a page at a time: each its name (else its id, a link), state, the fields its `show:` lists, in its state since, events, latest event, last; sorted and searched by the server, the finished hidden with "show", the page's size chosen, the state chosen said beside it | `table` + `all \| materialization P \| items \| where state = $state \| show id, name, state, its fields, entered, events, latest, last \| as table`, `draw: {columns: [{name: id, format: link, to: item, text: ["{name}", "{id}"]}, state, ..., ...], page: 25, sizes: true, flex: id, sortable: true, search: true, finished: hide, address: true}` | cur: the Goals, Agents and Inbox pages and a materialization's page (`items`); v1 (a materialization's, the Inbox), v2, v3; pages/items/MaterializationPage.tsx binds nothing to it now |
| `item-state-timeline` (round 6) | one item's states over time as a band, from its moves (else its `state` field's changes), the time in each; a span hovered says the event that moved it there, its source and why | `spans` + preset `item-state-timeline`: `all \| item $item \| items \| spans \| as table` (`state`, `start`, `end`, `by`, `source`, `why`, `moved` in words, `event`), `hover: "moved here {moved}"` | none (cur already the preset: an item's, a goal's and an agent's pages) |
| `item-relations` (round 6) | one item's relations both ways, each related item by its name with its state and title, each relation's rule; "Waiting on X: not finished yet" | `table` + preset `item-relations`: `all \| item $item \| items \| relations \| as table` (`relation`, `rule`, `way`, `other`, `name`, `title`, `state`, `done`, `waiting`, `waiting on`, `waits on`), the link's text `{name}`, `says: ["Waiting on {waiting on}: not finished yet.", "Nothing it waits on is unfinished ({waits on})."]` | none (cur already the preset: an item's page) |
| `goal-crossings` (round 6) | a goal's crossings in the window, the newest 20 newest first: when (a link to the Events from it to the next), off or holding, its value, how far it was off | `table` + `all \| goal G \| crossings \| as table` (`time`, `crossing` missed or met, `value`, `how far`, `link`), the link's text `{time\|time}` | cur: a goal's page (`crossings`) |
| `item-field-chart` (round 6) | one item's numeric fields over its life, a chart each titled with its unit (its latest 200 changes; only those that changed twice; `field`: that one) | `time-chart` + `all \| item I \| items \| numbers \| as series`, `draw: {split: series, range: series}`, `quiet: true` (one field: `\| where field = F` after `numbers`) | cur: an item's page (`numbers`) |
| `item-events-histogram` (round 6) | one item's own events per round bucket over its whole life, stacked by kind, the bucket's size said, its total | `time-chart` + `all \| item I \| items \| buckets \| as series`, `draw: {stack: stacked, range: series}`, `says: {text: ["{sum(sum)} events, a bar each {step\|duration}"]}`, `quiet: true` | cur: an item's page (`events-over-time`); `GET /api/items/I?buckets=` is deleted |
| `materialization-states` (round 2) | its graph of states: each state's items now, the moves its items made with how many times, the arrivals, a state not reached faded, an end boxed double; a state chosen filters the page's list | `graph` + model query `all \| materialization $materialization \| moves \| as graph`, `draw: {select: {set: state}}` on a materialization's page (the page's variable `state`, `var-state=`, which its list reads; a link `?state=S` is read as it); without `select` elsewhere (a state leads to its list) | cur: a materialization's page, every materialization's list page (Goals, Agents), the Inbox (lib/pages.ts `states`). While a definition is edited, the graph draws the record's states, not the draft's (as the states over time has since round 1: a model query reads no draft) |
| `goal-error` (round 6) | a goal's value, the band it should be in, its trend | C3 `mode: response` + `all \| goal G \| show r, y \| as series`, `says:` from `show state, keeps, value, how far, trend` | cur (a goal's page) |
| `goal-parts` (round 6) | a goal's loop part by part: agent, rung, last reading | `table` + `all \| goal G \| parts \| as table` | cur |
| `goal-acting` (round 6) | what acts on a goal, each with its rung and runs | `table` + `goal G \| where kind = block \| show name, rung, state, failing, runs today, spend today`; `table` + `goal G \| where kind = block \| runs \| first 15` | cur |
| `goal-measure` (round 6) | its sensor and what its stock is measured from | `document` `format: fields` + `goal G \| where kind = goal \| show stock, sensors, last read, measured from, measured by` | cur |
| `goal-runbook` (round 6) | its runbook, remedy and numbers | `document` `format: fields` of its readings (state, keeps, why, value, how far, time off, times off, answers in, back in, slowest back, acted, open loop, remedy, control loop (a link to it drawn alone on Blocks), description) + `table` of `goal G \| loops` | cur |
| `goal-decisions` (round 6) | its controller's decisions, alike folded | `table` + `all \| goal G \| decisions \| sort -count \| as table` | cur |
| `ladder` (round 6) | how many agents fill each rung, and which stand out | `stat` `count: true`, a query a rung (`all \| where kind = block and scope = $system and rung = R \| as table`), and a `stat` of what stands out (`exception`), `hide_zero` | cur: Agents |
| `agents` (round 6) | every agent by rung: roles, runs, last run, schedule, cost, tokens, CPU, memory over the window | `table` + `all \| where kind = block and scope = $system \| show name, rung, rung n, rung hint, exception, ..., runs in window, cost in window, ... \| sort rung n, name`, `group: [rung]`, `totals`; and the agents elsewhere: `not scope = $system`, by system | cur: Agents |
| `materialization-summary` (round 6) | a materialization's name (its title, a link to its page), id pattern, how many items and how many not finished, its system (a link) and description; its page's heading | `document` + `all \| where kind = materialization and name = P \| show name, title, id pattern, objects, not finished, system, description \| as table`, `draw: {format: fields, heading: 2, name: name, under: description, columns: [{name: name, format: link, to: materialization, text: ["{title}", "{name}"]}, {name: id pattern, title: "", format: code}, {name: objects, title: items}, {name: not finished}, {name: system, title: "", format: link, to: system}]}` (`heading: 1` the page's own) | cur: Goals, Agents, Inbox, a materialization's page; v2: Goals, a materialization's page; v3: a materialization's page |
| `items-by-materialization` (round 6) | every materialization's newest items, a short list each under its system, searched across them | `table` repeated by materialization: `all \| materialization $row \| items \| show id, name, state, its fields, last \| as table`, `repeat: {by: {sql: "select distinct materialization from item_list order by materialization"}}`, `draw: {columns: [{name: id, format: link, to: item, text: ["{name}", "{id}"]}, state, ..., {name: last, format: ago}], page: 25, search: true, finished: hide}`: each materialization its own table with its own columns (round 6's `its fields` and `...`), titled by its name; its search is that materialization's, not every one's; not grouped by system; at most 24 materializations (a repeat's copies); finished: waits is not kept | none |
| `agent-summary` (round 6) | an agent's head: its kind by its rung, machine, system, what it serves, how it is set going, mode, where defined | `document` `format: fields` of a block's readings `rung, machine, system, serves, engaged, mode, defined at, about` | cur |
| `agent-what` (round 6) | what an agent is, by its rung | `document` `format: markdown` of the block's reading `what` (by rung: a person's ask and whether asked now; an AI agent's prompt, keys and wrapper; a narrow AI's specification; a decision's answers in the window; a program's command, daemon, own module and files; a rule's law), `says: "{what heading}"` | cur |
| `agent-definition` (round 6) | its block as written, where | `document` `format: yaml` of `definition`, `says: "{defined at}"` (FILE:LINE, or not written: ergostat put it in front of X) | cur |
| `agent-place` (round 6) | the goals it serves, its roles, its rung over versions, who commands it and whom, what it works now, Show on Blocks | `table` of `serves, roles, rung over versions, commanded by, commands, working now, on blocks` (a link) | cur |
| `agent-runs` (round 6) | its runs' tally and cost, its runs a page at a time | `document` `layout: row` of its runs over the window, and a `table` of `runs` (`page: 10`; each run's `lease` and `given back`, `asked`, `item`, `cpu`, `memory`, `said`, `note`) | cur |
| `runs` (round 6) | runs started per bucket by outcome; each block's runs, failures, durations, p50, p90, cost | `time-chart` of SQL over `item_list` (time, outcome, count; `kind: count`, bars) and a `table` of `where kind = block and scope = $system and ran`: `runs in window`, `failed in window`, `durations` (a histogram cell), `took p50`, `took p90`, `cost in window` | cur |
| `goal-control` (round 6) | its control loop as a control engineer reads it, and the proposals the owner accepts or dismisses | `document` `format: fields` of `control says, law, process, fit, time off, settling, saturation, behaviour, not proposed`, and a `table` of `goal G \| proposals` with `answer: control` (accept, approve, dismiss) | cur |
| `item-summary` (round 6) | an item's notes (not in the model, seen by several materializations, a draft, a group of unexplained events, a finding), what a built-in belongs to, its materialization, state, expected done, events, first, latest and its path on the diagrams | `document` `format: fields`, `layout: row`, `columns` of `item $item \| items \| show notes, belongs to, materialization, state, entered, expected done, expected by, expected why, events, first, latest, last, on the diagrams, examples`: the readings `notes`, `belongs to`, `on the diagrams` (link pairs) and `examples` (a group's newest events, whole, read by id), from its row, its fields and the model, never the record; an id no materialization reads has its row (`item I \| items`), the steps that fold it none | cur: agent, goal, item and session pages |
| `item-why` (round 6) | why it is not done: what holds it, who is to act, `ergostat why`'s paragraph and its evidence, each linked | `document` `format: fields` of `item $item \| items \| show waiting, next, why, evidence \| where waiting`, `quiet`; `evidence` a list of link pairs (`{text, to}`), `why` says why nothing holds it when nothing does (done, it lives on, ergostat's own, a past moment) | cur: an item's page |
| `item-fields` (round 6) | its fields, its materialization's shown first; a nested map as rows, an id a link, a built-in's bookkeeping folded apart | `document` `format: fields` of `item $item \| items \| fields` (the step: its own fields as one row, from `item_fields`; each column's `note` how it folds and `apart` a built-in's bookkeeping; an id of another item a link pair) | cur: agent, goal, item and session pages |
| `materializations` (round 6) | every materialization of the system: its title, not finished, objects, arrivals and finished an hour, quiet ones apart | a row repeated by materialization, `all \| where kind = materialization and scope = $system \| show quiet \| where not quiet`, each a `document` of its readings, a `graph` of its moves and a stacked `time-chart` of its states by stage; the quiet ones a `table` | cur: the Overview |
| `materialization-model` (round 6) | what counts a materialization: each stock, auxiliary and flow its sensors count it in, each block that takes it, the goals on those, the loops through them, each with why | `table` + `all \| materialization P \| counted \| as table`, grouped by `kind` | cur: a materialization's page |
| `costs` (round 6) | what a system's work consumes: AI spend, CPU and memory over the window, each with its top consumers, the day against its cap | a row "What it costs": a `time-chart` each of `$system \| costs \| show spend` (`cpu`, `memory`) `\| as series`, a `stat` of its budgets' `spent` against `cap`, a `table` of `$system \| costs \| first 8` | cur: the Overview |
| `events` (round 7) | the record's events, newest first, folded; its filter bar (the query box, unexplained only, the scope's words, the remotes' links, show runs) kept in the address; how the query was read; an item's AI sessions' conversation | `log` + `{events: "", system: $system}`, `draw: {fold: true, filter: [query, unexplained, scope, remotes, runs], address: true, read: true}`; an item's sessions: `transcript` + `all \| item $item \| sessions \| events \| as log`, `quiet`, `live` | cur: the Events page, an item's page |
| `diagram-materializations` (round 7) | the process map's materializations, each a link with its items and how it is drawn; since when the record is read, capped; the states items are in now | `table` + `$system \| where kind = materialization and drawn \| show name, objects, drawn, process map, read since, capped \| as table`, `views: [process]`, `says:` how many and since when | cur: the Diagrams page |

The endpoints only these kinds asked (round 1 left them; round 2): `/api/materialization-events` and
`/api/materialization-stays` are **deleted** (their tests check the presets against the record itself:
tests/test_panel_presets.py, tests/test_materialization_stats.py; `itemstats.stays` stays, as the model query's `compare`
reads it). `/api/materialization-fields` and `/api/item-compare` are **deleted** with their kinds (round 6): the model
query reads spec/itemstats.py itself.
**Kept:** `/api/loop-scope` (series.scope: its u says the valve's limits and the share of openings at them,
`saturated`, which no model query answers: `goal G | show u` says the changes and the runs only; tests/test_series.py)
and `/api/items-graph` (the dependency network with the estimates merged, `eta.calibration` and `eta_pending`: SPEC
§5a; the graph source `{source: graph, diagram: dependency}` carries no estimates; tests/test_graph_cli_web.py).

**Kept by design (2).**

| kind | why |
|---|---|
| `diagram` | C9 to C11, the three diagrams (invariant 9): a model query, drawn. Used everywhere (cur, v1, v2, v3) |
| `query` | the general chart panel: C13 to C17's renderings (scatter, phase, histogram, box, heatmap, candlestick, Bode, Nyquist, pole-zero) are drawn only by its forms, and the presets `materialization-events` and `materialization-arrivals` are `query` panels. It goes when those renderings are component kinds |

**Blocked: none** (round 7). Every old kind is drawn by a component and its query.

**The top blockers** (round 5; every one built by round 7), by how many kinds each holds back: what a block or a loop's parts would read and do
not yet (round 6: all read now); what the item index does not hold (an item's events per bucket
and its numbers over its life built in round 6; a related item's name built in round 6; an item's name and latest event and
a goal's crossings with how far off built in round 6); component options not built (C3's duration axis
and median line, a list cell's links and nested fields (built in round 6: link pairs, C8's nested fields, `apart`), C3's trend: `cycle-time`; C4's
`mark` built in round 6, `item-compare` deleted; round 6: a goal's trend is its reading); a materialization's state groups (`states: groups`) and its finished line (`states`,
`materialization-now`, `materializations`: 3); metrics not recorded or not over the window (CPU and memory per consumer, runs
and cost over the page's window: `costs`: 1; round 6 read a block's over the window);
the Events page's own (remotes, sessions, how the query was read: `events`, 1; built in round 7) (the proposals' action set: built in round 6).

## Phase 1: the renderings restored, and the shape matrix (done, 2026-11-29)

- The families the React port dropped, ported from git (`8ce5e040d^:ergostat/web/static/plots-*.js`) onto the
  server's surviving shapes: scatter and phase portrait (xy), Bode, Nyquist and pole-zero (freq), histogram and box
  (dist), heatmap, candlestick, graph; under the same names and options.
- The shape-to-renderings matrix in code (`ergostat/web/ui/src/lib/forms.ts`: each family's `shapes`, `reshape` and
  options, as panels.js registered them), read by PanelView (a rendering a shape does not allow says what it needs)
  and by the editor (only the renderings the answer allows).
- PanelView un-stubbed: every family drawn.
- **Guards:** tests/test_plot_forms.py restored in the new form (each family in Chromium against known data: a
  first-order system's exact response, quartiles by hand, the matrix), the browser smoke suite.
- **Left for later:** the stat and table families' own options (value, sparkline, delta, colour; columns, sort, bars
  in cells: declared on the old page, not yet drawn here); the old page's reshaping steps (pivot, join, group); the
  editor's choice of a family's `field` options from the answer's fields; a panel's legend placement.

## Phase 2: the query layer (done, 2026-11-29: d1f58f50f)

- SQL bound parameters: a SQL query's `params` (`:system`, `:materialization`, `:item`, `:agent`, `:goal`, `:n`,
  `:offset`, `:q`, `:sort`), from a fixed list of names (query/parse.py `SourceQuery`, datasources/sql.py `rows`).
- PromQL derived words: `$materialization_metric`, `$system_stocks`, `$system_flows`, `$system_blocks`, `$window`.
- The index views `item_links`, `materialization_steps`, `materialization_events`; the model views (`model_*`), made once per
  model version as temp tables (the precedent: `_forecast_tables`); in `views()` so the editor completes them.
- `_frame`: long-form series (`time, label, value`) and nested JSON cells a panel declares.
- **Guards:** tests/test_sql_views.py and tests/test_sql_source.py (each new view's columns stable, read only,
  refused writes, bounded in time and size); a test that no view's cost grows with the record (made per model
  version, never per event).

## Phase 3: the general components (mostly built, 2026-11-29; its leftovers in progress)

**Built:** `table` (C1, with the cell formats text, number, duration, time, ago, share, bar, histogram, list, link,
chip, rung, code, json; a caption and the key from a `head` query), `stat` (C2), `bars` (C4, `range`), `spans` (C5),
`document` (C8), `log` (C7: `query: {events: QUERY}`, the record's events, folded) and `decisions` (C12, a decision a row: type, subject, the change with its diff, the evidence, who
asks with its rung, its age, buttons naming their object; alike requests folded with Deny all; the list holds still
while read), each `query:` + `draw:` (spec/dashboards.py DRAW; web/ui/src/components/panels/kinds/general.tsx). A
chart panel's `queries` may name a preset too.

**Built since (the same day, the Bible's section 3 lists each option):** `time-chart` (C3: split by role or unit,
series by dash, band, marks, `y.clip`, `mode: response`, `limits: xmr`: bddfd3694, 7de52ba1c); C5's sheet options
(bddfd3694); C8's `layout: row`, the page head (`crumbs`, `kind`, `name`, `trail`) and `diff` (ca40ff2ef, 7de52ba1c);
the `diagram` panel as C9 to C11, drawn from one model query with each view's options (a2954fdd0, ebd9374ee,
5ac040724, a87a77bd9, efdca648e); `transcript` (C18, fecfc03d9); the table's `sortable`, `search` and `page`, and the
behaviours and variables (3543c595f); the editor's How it is drawn (7c1799855); the model query in the query box
(8d710266e).

Then: `graph` (C6: `layout` right or down, `node`, `edge`, `counts`, `select`; fed by the model query's `materialization P
| moves | as graph`, so the `materialization-states` kind is redundant), the log's `filter` bar and `changes` (a model query
of one item's events carries each event's move and field changes), the table's `sparkline` (a model query's `show R
over window` answers a series cell; or `from` and `join`), `actions` and `indicator` cells, `group` (with `totals`,
`group_head`), and C3's `coarsen`.

**Left, in progress:** segments cells, C2's `spark`, `cap` and `level`, C3's `fan`, the log's `page` (the Bible's
section 3 marks each "not built"). **Guards:** tests/test_react_components.py (one dashboard of every component, no
page error), tests/test_panel_presets.py (each preset against the endpoint it replaced; each component's query and
options checked).

- C1 to C8 (and C12, Decisions with *repeat by*) as panel kinds taking `query:` and `draw:` (C9 to C11 are today's `diagram`, C12 today's Decisions),
  built from the existing pieces each names (Plot, FlowChart, StateGraph, Bars, ItemsTable, EventsTable, Markdown),
  none fetching its own data: the panel asks `/api/query` and hands the answer down.
- Each component's options declared for the editor (spec/dashboards.py, as `OPTIONS` is now), and its shapes.
- **Guards:** tests/test_panel_kinds_schema.py extended (every component says its shapes and every option its type;
  every component drawn by the page); the browser smoke suite (tests/test_react_pages.py) with one dashboard of
  every component.

## Phase 4: the presets, page by page (stopped by the change of plan above; the built-in pages made configuration: done)

**Done:** `ergostat/web/presets.yaml` (served at GET /api/presets, written out by query/presets.py and
web/ui/src/lib/presets.ts), each checked against its old endpoint in tests/test_panel_presets.py: materialization-schema
(for materialization-fields: first on every materialization's list page), materialization-stays, materialization-events ("Events per
minute, by type of event"), materialization-arrivals, materialization-definition, item-relations, item-state-timeline,
inbox-decisions (the Inbox). **The built-in pages are configuration (done 2026-11-29):** today's pages moved out of
`lib/pages.ts` into `web/ui/src/lib/designs/current.json`, the `current` design set, the same form as v1 to v5
(bundled JSON, not a served `pages.yaml`: the Bible's appendix A says why), checked as the model checks dashboards
(tests/test_page_designs.py). Each page drew the same before and after on the Story 1 fixture. Moving the item
page's panels to that check took two keys the model refuses (`item:` on its `spans` and `table` panels, which read
their query's `item`), so the item page saved by the owner now checks.

- `ergostat/web/presets.yaml` (each preset: its query and its component with options) and
  ~~`ergostat/web/pages.yaml` (the built-in pages' panels, out of `lib/pages.ts`), served by the server~~: done as
  `lib/designs/current.json`, bundled (above).
- One page at a time, each its own commit: a materialization's page and an item's page first (most kinds, all SQL),
  then the agent's and the goal's pages, the Overview, the Diagrams page's lists, the Events page last (D3).
- **Guards:** a parity test per preset (tests/test_panel_presets.py): on a fixture record, the preset's answer
  against the old endpoint's (the same rows; percentiles within D6's tolerance); the browser smoke test of each page
  converted; `scripts/demo_check.py` over `~/ergostat-demos/`.

## Phase 5: saved dashboards in owners' YAML (not built: the owner, 2026-11-29)

**Not built** (*"Don't build `ergostat migrate dashboards`"*): `check` says the panel to write instead (the inventory
above); the owner rewrites it. **Guard:** tests/test_panel_kinds_deleted.py (each deleted kind's error at its line
says its panel, and that panel, written as said, checks). What was planned:

**A one-time migration, not a rewrite on load** (no shim: the old names stop being kinds when it lands).
`ergostat migrate dashboards` rewrites every `dashboards:` and `materializations: P: dashboards:` panel that names an old
kind as its preset, expanded (D5), through the same path as the page's Save (numbers/display.py: written where it
belongs, comments kept, a display change that must pass `check`, recorded as accepted). `ergostat check` says
"`panel: materialization-stays` is not a kind of panel: `ergostat migrate dashboards` rewrites it as `bars` with the
`materialization-stays` preset" at the line, so an owner who has not migrated sees exactly what to do and nothing is
silently read as something else. A rewrite on load was rejected: it would change files behind the owner's back on
every start, and keep the old names alive in the loader forever.

- **Guards:** a test that every old kind (spec/dashboards.py `KINDS` as of this phase) has a migration and that the
  migrated YAML passes `check`; a round trip of the demos' YAML.

## Phase 6: removal (in progress, 2026-11-29)

- The old kinds' React (panels/kinds/*.tsx), their `KINDS`, `ABOUT` and `CHECKS` entries, and the endpoints only
  they called (`materialization-stays`, `materialization-fields`, `materialization-events`, `item-compare`, `items-flow`, `runs`,
  `costs`, `items-overview`, ...), each checked unused by any other page first.
- **Guards:** the unit and browser suites; tests/test_panel_kinds_schema.py now asserts `KINDS` is exactly the
  Bible's components.
