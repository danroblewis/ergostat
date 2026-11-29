# Panels consolidation: the migration to the Design Bible

> **Status (2026-11-29):** the Bible is adopted ([../DESIGN-BIBLE.md](../DESIGN-BIBLE.md), the owner's decisions at
> its end). Each phase leaves main working.
>
> **Change of plan (owner, 2026-11-29, later the same day):** pages are now designed one at a time from user stories
> and mockups the owner approves, then built as dashboards of the Bible's components. So phases 4 to 6 as written
> below (moving each page's panels onto presets, deleting the old kinds) stop: no default dashboard is moved and no
> old kind deleted except as an approved page's design says. What was pushed before the change stays (c953a1dcb: a
> projection's list page with its schema first and its events, stays and arrivals as presets; an item's states over
> time and relations as presets; the Inbox as `decisions`). The components and the query layer are what the owner
> designs with.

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

- SQL bound parameters: a SQL query's `params` (`:system`, `:projection`, `:item`, `:agent`, `:goal`, `:n`,
  `:offset`, `:q`, `:sort`), from a fixed list of names (query/parse.py `SourceQuery`, datasources/sql.py `rows`).
- PromQL derived words: `$projection_metric`, `$system_stocks`, `$system_flows`, `$system_blocks`, `$window`.
- The index views `item_links`, `projection_steps`, `projection_events`; the model views (`model_*`), made once per
  model version as temp tables (the precedent: `_forecast_tables`); in `views()` so the editor completes them.
- `_frame`: long-form series (`time, label, value`) and nested JSON cells a panel declares.
- **Guards:** tests/test_sql_views.py and tests/test_sql_source.py (each new view's columns stable, read only,
  refused writes, bounded in time and size); a test that no view's cost grows with the record (made per model
  version, never per event).

## Phase 3: the general components (begun, 2026-11-29)

**Built:** `table` (C1, with the cell formats text, number, duration, time, ago, share, bar, histogram, list, link,
chip, rung, code, json; a caption and the key from a `head` query), `stat` (C2), `bars` (C4, `range`), `spans` (C5),
`document` (C8), `log` (C7: `query: {events: QUERY}`, the record's events, folded) and `decisions` (C12, a decision a row: type, subject, the change with its diff, the evidence, who
asks with its rung, its age, buttons naming their object; alike requests folded with Deny all; the list holds still
while read), each `query:` + `draw:` (spec/dashboards.py DRAW; web/ui/src/components/panels/kinds/general.tsx). A
chart panel's `queries` may name a preset too. **Left:** C3's own options (split by role, band, marks, coarsen), C6
as a component (today's `projection-states` kind), the log's filter bar and per-event changes, sparkline and actions
cells, `group`, `page`, `search`. **Guards:** tests/test_react_components.py (one dashboard of every component, no
page error), tests/test_panel_presets.py (each preset against the endpoint it replaced; each component's query and
options checked).

- C1 to C8 (and C12, Decisions with *repeat by*) as panel kinds taking `query:` and `draw:` (C9 to C11 are today's `diagram`, C12 today's Decisions),
  built from the existing pieces each names (Plot, FlowChart, StateGraph, Bars, ItemsTable, EventsTable, Markdown),
  none fetching its own data: the panel asks `/api/query` and hands the answer down.
- Each component's options declared for the editor (spec/dashboards.py, as `OPTIONS` is now), and its shapes.
- **Guards:** tests/test_panel_kinds_schema.py extended (every component says its shapes and every option its type;
  every component drawn by the page); the browser smoke suite (tests/test_react_pages.py) with one dashboard of
  every component.

## Phase 4: the presets, page by page (begun, then stopped by the change of plan above)

**Done:** `ergostat/web/presets.yaml` (served at GET /api/presets, written out by query/presets.py and
web/ui/src/lib/presets.ts), each checked against its old endpoint in tests/test_panel_presets.py: projection-schema
(for projection-fields: first on every projection's list page), projection-stays, projection-events ("Events per
minute, by type of event"), projection-arrivals, projection-definition, item-relations, item-state-timeline,
inbox-decisions (the Inbox). `pages.yaml` is not made yet: the built-in pages are still lib/pages.ts.

- `ergostat/web/presets.yaml` (each preset: its query and its component with options) and
  `ergostat/web/pages.yaml` (the built-in pages' panels, out of `lib/pages.ts`), served by the server.
- One page at a time, each its own commit: a projection's page and an item's page first (most kinds, all SQL),
  then the agent's and the goal's pages, the Overview, the Diagrams page's lists, the Events page last (D3).
- **Guards:** a parity test per preset (tests/test_panel_presets.py): on a fixture record, the preset's answer
  against the old endpoint's (the same rows; percentiles within D6's tolerance); the browser smoke test of each page
  converted; `scripts/demo_check.py` over `~/ergostat-demos/`.

## Phase 5: saved dashboards in owners' YAML

**A one-time migration, not a rewrite on load** (no shim: the old names stop being kinds when it lands).
`ergostat migrate dashboards` rewrites every `dashboards:` and `projections: P: dashboards:` panel that names an old
kind as its preset, expanded (D5), through the same path as the page's Save (numbers/display.py: written where it
belongs, comments kept, a display change that must pass `check`, recorded as accepted). `ergostat check` says
"`panel: projection-stays` is not a kind of panel: `ergostat migrate dashboards` rewrites it as `bars` with the
`projection-stays` preset" at the line, so an owner who has not migrated sees exactly what to do and nothing is
silently read as something else. A rewrite on load was rejected: it would change files behind the owner's back on
every start, and keep the old names alive in the loader forever.

- **Guards:** a test that every old kind (spec/dashboards.py `KINDS` as of this phase) has a migration and that the
  migrated YAML passes `check`; a round trip of the demos' YAML.

## Phase 6: removal

- The old kinds' React (panels/kinds/*.tsx), their `KINDS`, `ABOUT` and `CHECKS` entries, and the endpoints only
  they called (`projection-stays`, `projection-fields`, `projection-events`, `item-compare`, `items-flow`, `runs`,
  `costs`, `items-overview`, ...), each checked unused by any other page first.
- **Guards:** the unit and browser suites; tests/test_panel_kinds_schema.py now asserts `KINDS` is exactly the
  Bible's components.
