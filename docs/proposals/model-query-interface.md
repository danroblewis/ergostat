# The model query as the one interface (owner, 2026-12-05)

The owner: *"focus on model query, remove other dashboards, improve model query as the primary and only interface;
arbitrary dashboards can be made with model query; model query panels fit well together, show enough information;
panels dynamically adjust their rendering format based on their size; reduce white space, fit more information on a
page."* This is the inventory that work started from and what it did.

## What the default dashboards were (2026-12-05, before)

Six sets of default dashboards, each a set of pages (lib/designs/*.json): `current` (today's: every page) and five
alternative designs from Story 1 (`v1` system dynamics first, `v2` control first, `v3` process first, `v4` control-room
levels, `v5` question-led), switched by the header's *Design* select (`?design=`, the project's `page-design:`).

Every panel is already a query and a general component; there are no custom panel kinds left (the 16 kinds are the
Bible's components, and the Diagram). What is not a model query:

| set | page | panel | source | replaced by, or the gap |
|---|---|---|---|---|
| current | agent | Its states over time (`state-timeline`) | preset `item-state-timeline` | the preset is itself a model query: `all \| item $item \| items \| spans \| as table`, now written in place (done) |
| current | agent | Its sessions (`sessions`) | SQL | `all \| where kind = block and name = $agent \| sessions \| as table`: `sessions` lacked only the session's `model` column, now added (done; ordered by when it started, no longer running first) |
| current | agent | What it knows (`knows`) | SQL | `all \| where kind = block and name = $agent and resident \| show knows, unhandled, waiting on, handoffs, turn \| as document`: new readings of a resident block (from its state item), since `item` takes no id built from words and a variable (done) |
| current | overview | No materialization yet (`no-materialization`) | SQL | **kept, an edge case**: the model query has no count of the window's events by source restricted to the system's own blocks (`unexplained` counts what no materialization takes, not by source and system). Gap: `$slice \| blocks \| events \| count by source`, with the record's events of a block |
| v1 | agent, session, model-change item | sessions, daemon, head, state-timeline, draft | SQL | removed with the set |
| v2 | goal | steps-acted | SQL | removed with the set |
| v3 | goal | journey | SQL | removed with the set |
| v4 | model-change item | draft | SQL | removed with the set |
| v5 | unexplained item | draft | SQL | removed with the set |

So `current` is 212 model queries and one SQL panel; the alternative sets are the "other dashboards".

## What was done (2026-12-05)

1. **Panels adapt to their size** (Design Bible 5.7): each panel's frame measures its width, and the general
   components draw whole, narrow (below 420 px) or tiny (below 260 px): a time chart becomes one sparkline a series
   with its last value; a table keeps its key columns, or becomes its row count; bars drop the numbers beside them;
   stat tiles drop their sparklines; a diagram below 560 px is drawn reduced. `draw: {adapt: false}` keeps one whole.
2. **A denser page** (Bible 5.7): the page's and the panel head's padding, a table's cell padding and the leading
   tightened; a panel's title the body size, bold. No boxes, chips or cards added.
3. **The non-model panels converted** as the table says: the agent page's three. The one SQL panel kept is the
   Overview's *No materialization yet* (its gap above).
4. **The other dashboards removed**, in their own commit, after the screenshots: the designs `v1` to `v5` (their JSON,
   their browser tests), the header's *Design* select and `?design=`. `page-design:` takes only `current`; a removed
   set's name is a finding and `current` is drawn. An owner's own dashboards (`dashboards:`, `pages:`) are untouched.
   What the removed sets showed that `current` does not (each a model query, so the owner can put it back on a
   dashboard of his own): v1's per-source pipes on the Overview, v2's goal *steps acted* (SQL), v3's process-first
   goal page with Little's law per step (`$slice | states | where step and not finished | show step, items now, wip,
   arrivals, stay, median stay, p90 stay | as table`), v4's control-room levels, v5's question-led Overview.

## Not done (left for the owner)

- The Query page stays the place a model query is written; saved, named queries are another track's (savedq), new
  verbs (`focus`, `since`, `forecast`) another's (perspectives).
- The materialization workbench (`/new-materialization`) is an editor, not a dashboard: it stays.
