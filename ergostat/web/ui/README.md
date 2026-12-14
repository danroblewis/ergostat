# ergostat's page, in React

ergostat's page. It is built into `../static/app/` and served by ergostat's own server at every path but `/api`,
`/static` and `/remote`; the page resolves the path itself (`src/lib/systemRoutes.ts` over GET /api/route-table,
`src/Resolve.tsx`), one segment at a time from the top level: in each system's scope a dashboard (the model's, or a
default: overview, diagrams, goals, agents, events, inbox), a materialization it contains (`/factory/qa/note`, its items under
it), `goals/NAME`, `agents/NAME`, or a subsystem; a deeper address redirects to the top-most (SPEC §4f, *Addresses*).
Python needs nothing at runtime: the built files are committed. The old vanilla-JS page it was ported from is gone (2026-11-25), with its Model, Check and Guide pages, the
header's project list and `ergostat snapshot`.

    npm install
    npm run dev        # http://localhost:5173/overview, the API proxied to ERGOSTAT_URL (default 127.0.0.1:8781)
    npm run check      # tsc
    npm run build      # tsc, then vite into ../static/app

## Layout

    src/
      main.tsx, App.tsx      the shell around Resolve.tsx: every address resolved by what the model names there, each
                             page loaded lazily (a system's defaults: pages/overview, diagram, goals, agents, events)
      styles/                the page's styles (style.css, panels.css, plots.css, panel-editor.css, dashboard.css: the
                             editing bar and the nav bar's +)
      lib/                   pure functions: api.ts (apiGet, apiPost, apiSend), format.ts (fmt, dur, ago, stamp,
                             rateText, op, holdText, windowNote, plural...), rung.ts, systemRoutes.ts (resolve, href: the
                             addresses per system, as spec/routes.py), hrefs.ts (every link at its canonical address:
                             itemHref, materializationHref, agentHref, goalHref, dashboardHref, scopeHref, eventsHref,
                             diagramHref), scoped.ts (what a panel's `system` shows: has, ancillary), routes.ts (id
                             globs), goals.ts (a goal in words), query.ts (what a panel asks /api/query), pages.ts (the
                             page's own pages by name: PageName, DEFAULTS; their panels are designs/current.json),
                             designs/ (the sets of default dashboards: current.json, v1-v5.json; pageDashboard), forms.ts (the chart
                             families and the answer shapes each takes: the Design Bible's matrix, docs/DESIGN-BIBLE.md
                             2.15; the editor offers only what an answer's shape allows)
      state/                 app-wide context: time.tsx (window and moment, in the address), status.tsx (/api/status
                             every 5 s: useStatus()), dashboards.tsx (/api/routes and /api/route-table every 15 s,
                             asked again at once after a Save: the nav bar's dashboards and materializations, a materialization's
                             own dashboards: ownOf; useAddress(): what the address names and the system it is in)
      hooks/                 usePoll (a refresh that never overlaps, pauses while hidden), useApi (an answer, with
                             the window, polled when asked: { data, error, loading, refresh })
      components/            the components any page is composed of (index.ts):
        ui.tsx, Table, Menu,   Page, Section, Table/DataTable/Fields, Dl, Menu, Tabs, Detail (the side panel:
        Detail, Markdown       useDetail().open(key, node)), Markdown, Code, StatusWord, Rung, Button, Select...
        links.tsx            AgentLink, ItemLink (here or on a remote), MaterializationLink
        events.tsx           EventsTable (compact, fold), EventDetail, useShowEvent(), changeOf
        items.tsx            MaterializationBar, ItemsTable, FieldValue
        goals.tsx            GoalCells: one goal's row in the columns asked for
        charts/              Chart (uPlot), Plot, PanelView (a query's panel from its answer), QueryPanel and
                             usePanelResults (a panel that asks for its own answer), Spark, FlowChart; forms/: the
                             chart families ported from the 2026-11-22 page (scatter, phase portrait, histogram, box,
                             heatmap, candlestick, Bode, Nyquist, pole-zero, graph, and line and bar beyond uPlot), each
                             a build over the server's answer shape drawn by FormView (tests/test_plot_forms.py)
        controls.tsx         Segmented, SearchBox, Pager, FinishedToggle, FinishedNote, Meta, SystemGroup
        panels/              a panel of every kind, by its name in the model's dashboards: (SPEC §4f), one file a
                             group in kinds/ (core, agents, items, record, attention), checked by spec/dashboards.py
                             and answered by dashboard_api.py; PanelBox (one, framed), DashboardView (a grid),
                             DeclaredDashboard (one the model declares, by name), EditableDashboard and useEditing
                             (editing any dashboard where it is drawn: Edit, move/remove/add, Save into the YAML,
                             Reset to ergostat's), editor/ (PanelEditor: any kind's settings; Editor: a chart of
                             queries or a diagram), NewDashboard (the nav bar's +). Each
                             asks its own endpoint with exactly its parameters; GETs of one address under way at once
                             are one request (lib/api.ts). A new kind of panel: its component, its KINDS entry here and in
                             spec/dashboards.py, then `uv run python scripts/panel_schema.py` for the schema.
        query/               QueryEditor (a query's text in CodeMirror, highlighted and completed at the cursor:
                             SQL's views and columns from /api/query/fields, PromQL's names from /api/query/suggest;
                             its own chunk, loaded lazily; source="yaml" too, with check's errors on their lines:
                             `problems`; source="model": the model's words from /api/query/fields' vocabulary,
                             checked as typed by /api/query/check, its span underlined: modelQuery.ts) and LivePreview
                             (a panel asked again 400 ms after a change; ModelNotes: a model query's shape and size
                             and what it compiled, beneath its box)
        diagram/             imported from "components/diagram" (it brings ELK): Diagram (asks for its own graph:
                             <Diagram view="blocks" system="x" />), DiagramCanvas (draws a graph a page has), the
                             three drawings, useDiagramLayout, usePanZoom, a part's panels (usePartPanels)
      pages/<page>/          one folder per page; index.tsx is the page, composed of components/.
        items/MaterializationPage  a materialization's list page; its Edit also edits the materialization's definition
        items/workbench/     the materialization workbench (SPEC §5a, *The workbench*), the page's edit mode: five steps in
                             the main column (WhatStep: key: and fields:; QueryStep: POST /api/events/query, its count,
                             +added/−dropped, Accept all, the events folded; KindsStep: POST /api/events/kinds given
                             the kinds' when:s; MappingStep: each kind's key, values, Map these the same way, a sample
                             annotated beside its record from POST /api/materializations/fold, a value picked into a field,
                             the key, a new field or ignore:; ReviewStep: POST /api/materializations/review, the paths left
                             to decide), the YAML below them: the one thing edited (draft.ts reads it into the steps
                             and writes their edits back with the `yaml` package, comments kept); SidePanel on the
                             right: one object's record and lifespan, the residual (no 0 shown), lifecycles, fields.
        items/DefinitionEditor  the draft tried (POST /api/materializations/try, useTry) for check's errors on their lines
                             and the draft's id (draft=ID on items, materializations/P, items-flow), so the page's panels draw
                             its items; Save writes it (POST /api/materializations/save) before the list dashboard
                             (useEditing's `before`). The nav bar's + after the materializations (Shell.tsx NewMaterialization)
                             asks a name and opens the page in edit mode (Resolve.tsx, state newMaterialization), from
                             `query: type.startswith('NAME.')`, until it is saved.

## Rules

- A page is a dashboard, and every dashboard is a system's: its sections are panels (components/panels), drawn with
  `fit: true`, its panel list in `lib/designs/current.json`, scoped by `system: $system` (the address's system); only what is the
  page's own (its title, filters bound to the address) is written on the page. Links are built in `lib/hrefs.ts` only,
  never written by hand, so each is at its canonical address. The system is the address's: no state keeps it. It is
  editable where it is drawn: `useEditing` with where it is saved (a materialization's list or show, or a dashboard's
  name), and `EditableDashboard` (what the page hands a panel goes in `decorate`, never into what is saved). What a
  page hands a panel beyond its declared parameters (a click: `onOpen`; the list's choices: `onParams`; the goal
  chosen: `selected`) is optional: the same panel on a dashboard works without it. A dashboard declared with `page:`
  draws in that page's place (App.tsx, `Own`).
- Compose pages from `components/`. Anything another page could show (a table, a chart, a link, a drawing) is a
  component there, taking its data as props or asking for it itself; a page's folder keeps only what is that page's
  alone: its layout, its toolbar, what it keeps in the address.
- Data comes from `useApi(path, params, { every })`, never from fetch in a component. Writes use `apiPost`/`apiSend`
  from `lib/api.ts`, then `refresh()`.
- No global mutable state. The window and moment are `useTime()`; the status is `useStatus()`.
- Use the class names `styles/style.css` and friends draw; add new styles to the page's own `.css` file.
- Geometry and layout code (ELK, libavoid, routing, placing) is plain TypeScript in `lib/` folders, with no React and
  no DOM: React renders what it computes.
- The words are ergostat's (NOTES.md): work, item, sensor, controller, valve, agent, rung... never task or worker.

## Where the port stands (2026-11-25)

Every page has a route and draws from the real API; none is at parity with the old page yet. Its smoke tests are
`tests/test_react_pages.py` (each page renders with no page errors). Not ported:

- **Diagram:** the old layout presets (anchors, satellites, rows, upright pipes), libavoid routing, pins and dragging,
  loop markers, flows-only, correspondence colouring, dominance charts; Blocks' frames, fractions and MathML; inbox
  answer buttons, keys, the split pane, PNG/Markdown export, equations, `have=` (every poll fetches the whole graph).
- **Dashboards:** the stat and table families' own options; the 12-column grid with drag and resize;
  rows, repeats, variables; display options. (The Dashboard editor page is gone: every dashboard is edited where it is
  drawn.)
- **Goals / Agents:** the goal panel's charts (scope, forecast, step response, Bode, fit) and MathML; the agent page's
  run and cost charts, resources fold and version spans.
- **Items:** the Graph and Timeline views, item sets, set chips (`where=`, `moved=`...), built-in materializations' views
  (claims, decisions, messages, gated actions, reports), notes, Impact, leases, remote items.
- **Events:** its `window=1` scope shares the `window` parameter with the header's window, as on the old page.
- **Ancillary:** greyed in the nav bar and in a scoped goals, agents and materializations panel; not yet in a chart's legend
  (a system's stocks and flows defined elsewhere).

Still to move into `components/`: a segmented toggle, a goal panel (goals/GoalDetail, diagram/Side).
