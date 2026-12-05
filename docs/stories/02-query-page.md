# Story 2: the Query page

Status: approved by the owner (2026-11-30); built (`ergostat/web/ui/src/pages/query`). It replaces the Events page.

Tests: tests/test_react_query_page.py, tests/test_goal_from_query.py

**Who:** the owner, exploring what the model, the record and the metrics hold.
**In their words:** "A generic Query page where we could basically build a panel of a dashboard without having the
whole dashboard, like Grafana's Explore. Those queries and configurations might make their way into a dashboard, but
they can also be used separately. They can also be used to define alerts/monitors. I use the explorer a lot: get the
information I need, then copy the query to a custom dashboard page and choose pleasing chart options."

| # | I do | I expect to see | The question it answers |
|---|---|---|---|
| 1 | open Query in the nav | a query box, its source the model query first | Where do I ask? |
| 2 | write a query, Run (⌘↵) | the answer's shape and size, then the answer drawn by a kind that can draw it | What is there? |
| 3 | change the kind, open Options | the same query drawn another way, its options chosen | How should it look? |
| 4 | copy the link, or Back | the same view from the link alone; Back the run before | Can I come back to it, or share it? |
| 5 | Add to a dashboard… | the panel at the end of a dashboard of this system, or of a new one, saved into the model | Can I keep it? |
| 6 | choose the events source | the record's events, the latest first, as the Events page drew them | What happened? |
| 7 | Make a goal… | a goal on what the query reads (an alert, a monitor) | Can ergostat hold it? |

## What this asks of a model

For modelling agents (`ergostat help stories 2`). Little of its own: the model query reads whatever parts the model
has, SQL the item views, PromQL the metrics, the events source the record. What it asks:

- **Parts named and described** (docs/MODELLING-WELL.md section 4, *The same names everywhere*, *Descriptions on
  everything*), so an answer reads in the world's words and `keep stock.NAME` finds the part the owner means.
- **A goal made from a query reads one series**: one part's series (a stock, flow or auxiliary with a sensor), one
  PromQL series, or SQL answering one number (docs/QUERYING.md).

## The owner's decisions (2026-11-30)

1. **The Query page replaces the Events page.** The nav's Events is Query. The events source is one of Query's sources;
   Query opened on events with the log kind is what the Events page was: its filter in the address, the latest first,
   its rows linking to items, live. Every link that went to the Events page goes to `/query?source=events&...`. No
   compatibility shim: the old page and its route are gone.
2. **Make a goal from this:** yes. An alert or a monitor, in ergostat's words, is a goal: a setpoint on what a sensor
   reads.
3. **No saved queries.** No `queries:` and no named-query store: this browser's recent queries (localStorage) and the
   link are enough.
4. **It opens on a base query** (2026-12-05): "it should start with $system and it should run immediately when the
   Query page is opened." Opened with no query in its address (the model source), the box holds `$system` and its
   answer is drawn at once, with no click; a query in the address wins. Cleared and run, the box stays empty.

## Mockup (approved, 1280 wide)

```
Query                                         [system: aws-sim v]  [last 6h v]  [Run  ⌘↵]
┌ Source: (•) model  ( ) SQL  ( ) PromQL  ( ) events ─────────────────────────────────┐
│ all | keep stock.* | as series                                                      │
│                                                                (syntax help, keys)  │
└─────────────────────────────────────────────────────────────────────────────────────┘
 Answer: series, 7 lines, 360 points                    Kind: [time-chart v]  Options ▸
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                      the chosen component draws the answer                          │
└─────────────────────────────────────────────────────────────────────────────────────┘
 ▸ Rows (first 50, as a table)          ▸ YAML of this panel           ▸ Recent queries
 [Add to a dashboard…]   [Copy YAML]   [Copy link]   [Make a goal…]
```

Each box and what draws it:

| Box | What draws it |
|---|---|
| Source and query | the panel editor's query box (components/query `QueryEditor`, each source's language) |
| Answer | the panel editor's answer line (`AnswerLine`: a model query's `ModelNotes`, else its shape and size) |
| Kind | the panel editor's kind select (`KindHead`: a kind that cannot draw the answer greyed, with what it needs) |
| Options | the panel editor's `draw:` form (`ComponentDrawForm`, a diagram's `DrawForm`) |
| The answer drawn | `PanelBox` of `{panel: KIND, query: {SOURCE: TEXT}, draw: OPTIONS}`, as any dashboard draws it |
| Rows | the panel editor's first rows (`AnswerRows`, 50 of them) |
| YAML | the panel as a dashboard holds it: `{panel, query, draw}` |
| Recent queries | this browser's last twelve runs (localStorage, read and written in try/catch) |
| Add to a dashboard… | a dialog: this system's dashboards or a new one; the panel appended and saved by POST /api/dashboards/save, as the dashboard's own Save writes it |
| Make a goal… | the `goalAction` slot of the page's action row (Story 2's second part) |

## The address

Everything chosen is in the address: `source=` (model, sql, promql, events; none: model), `q=` (the query),
`kind=` (none: the source's first, a table, a time chart for PromQL, a log for events), `draw=` (the options, as
JSON), and the header's `window=`. A link reproduces the view; each Run is a step Back returns to, while a change of
kind or option replaces the step. Changing the kind keeps the query and every option the new kind takes (the panel
editor's `kindChanged`). The events source as a log keeps the log's own filter in the address too (`match=`,
`item=`, `about=`, `from=`, `to=`, `runs=1`, `window=1`), so every link the Events page had still says the same.
