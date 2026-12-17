"""``dashboards:``: shared, named dashboards, read and checked like a system's ``show:`` (SPEC §4f). Each panel's
parameters are exactly those its endpoint and page address take; every reference in them must name something
the model has, or it is an error at its line, so a renamed stock is a finding instead of a blank panel."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

from ..durations import DurationError, parse_duration
from .ir import NAME, Dashboard, Panel, Ref, Row
from .load import Map, Problem

MOST = 24                          # panels in one dashboard (docs/proposals/dashboard.md, section 6, rule 5)
MOST_ROWS = 12                     # rows in one dashboard
ROW_KEYS = {"row", "repeat", "collapsed", "panels"}   # a row of its panels: its title (a template of its repeat's
#                                                  columns), drawn once, or once per row of a query or value of a
#                                                  variable; folded until opened (collapsed); rows don't nest
SIZES = ("s", "m", "l", "full", "s-tall", "m-tall", "l-tall", "full-tall")
DASHBOARD_KEYS = {"title", "description", "window", "panels", "nav", "page", "system", "variables", "base", "purpose"}   # base: its base query (the solver: lib/layout); system: the system it is
#                                                  the dashboard of, over its file's defaults: (named SYSTEM.NAME)
# the server's own first parts of a path: nothing of the model's is drawn at them (every other path is the page's)
RESERVED = ("api", "static")
# ergostat's own pages: each system's default dashboards (spec/routes.py DEFAULTS: at /SYSTEM/NAME, and at /NAME for
# the top level), replaced there by the model's dashboard of that name, and an agent's and an item's page
# the sets of built-in default dashboards the page may draw (web/ui/src/lib/designs): one, `current`. Story 1's design
# directions v1 to v5 and the header's choice of them were removed (owner, 2026-12-05: "remove other dashboards"); a
# project's `page-design:` naming one is said as a finding and drawn with `current`
DESIGNS = ("current",)
REMOVED_DESIGNS = ("v1", "v2", "v3", "v4", "v5")
BUILTIN = ("overview", "diagrams", "goals", "agents", "query", "inbox", "agent", "goal", "item")
# the pages of one thing a dashboard may be drawn for (``page:``) → the address's word it binds: a panel's parameter
# written ``$WORD`` (``agent: $agent``) takes it from the address (/agents/NAME, /MATERIALIZATION/ID, /MATERIALIZATION). A
# dashboard named as a materialization is that materialization's page and binds ``$materialization`` too. Every dashboard binds
# ``$system``: the system whose address it is drawn at ("" the top level: everything)
PAGES = {"agent": ("agent", "item"), "goal": ("goal", "item"), "item": ("item",), "materialization": ("materialization",)}   # (a goal's and an
#                                                      agent's page are its object's item page: $item, ergostat.goal/NAME)
# a materialization's own dashboards (``materializations: P: dashboards:``), each drawn where the materialization is: ``list`` at /P,
# ``show`` for each of its items at /P/REST → the address's words its panels may write ``$WORD`` for
MATERIALIZATION_DASHBOARDS = {"list": ("materialization",), "show": ("item", "materialization")}
# one item's own page (``materializations: P: dashboards: items: KEY:``, a built-in materialization's under ``pages: P: items:``),
# drawn for that item alone over everything else the item's page is drawn from → the words its panels may write
ITEM_BINDS = {"ergostat.agent": ("agent", "item"), "ergostat.goal": ("goal", "item"),   # else ("item", "materialization")
              # a run's or an episode's page, its trace (story 14): its block ($agent, from its key) and the goal its
              # block serves ($goal, its trace's effect.goal when it has one)
              "ergostat.run": ("agent", "goal", "item", "materialization"),
              "ergostat.episode": ("agent", "goal", "item", "materialization")}
# the project's own default pages (``pages:``, the main file only): one per page of ergostat's (the page's lib/pages.ts
# `PageName`), drawn in every system over the chosen design's, under any dashboard the model names for one system or
# one materialization → the address's words its panels may write ``$WORD`` for (and ``system``, as every page's)
PART_KINDS = ("gap", "stock", "flow", "process", "sum", "valve", "controller", "sensor", "sampler")
PAGE_KINDS = {"overview": (), "diagrams": (), "goals": (), "agents": (), "inbox": (),
              "agent": ("agent", "item"), "goal": ("goal", "item"), "materialization": ("materialization",), "item": ("item",),
              "session": ("item",),
              # a part's detail, what a click on a part of a diagram opens (owner, 2026-12-05): a default dashboard per
              # kind of part, its panels reading $slice, the part and what is next to it (blockdiagram.py part_pages)
              **{f"part-{k}": () for k in PART_KINDS}}
OWN_KEYS = {"title", "description", "window", "panels", "variables", "density"}   # a materialization's own: drawn at its addresses, so
#                                                  no nav or page
PANEL_KEYS = {"name", "kind", "panel", "title", "size", "note", "fit", "quiet", "none_is_answer", "on", "axis", "repeat", "live",
              "says", "views", "why"}   # fit: as tall
#                                                  as what it shows (a page made of panels); quiet: not drawn while it has
#                                                  nothing to say (an item's part, quiet systems); on, axis, repeat, live:
#                                                  what it does when used (the behaviours: ON_EVENTS below); views: drawn
#                                                  only beside these of the address's diagrams (the Diagrams page's lists)
# each kind of panel → the parameters it takes (those of its endpoint, by the same names)
KINDS = {
    "diagram": {"query", "system", "controls", "compact", "draw"},   # a model query ({model: TEXT}: modelquery/), drawn by
    #                                                       the page from its answer (GET /api/query); compact: drawn
    #                                                       reduced to read at a cell's size; system: the system drawn,
    #                                                       the query's $system; controls: its view's tabs and the
    #                                                       system drawn its own, kept in the page's address
}
# ---- the agents group: none since round 6 (an agent's page is panels of its block's readings)
NEEDS_AGENTS: dict[str, str] = {}      # (round 6: an agent's page is panels of its block's readings; none needs agent:)

# ---- the items group's kinds of panel: none since round 6 (each a component of a model query)
KINDS.update({
})
# (what a materialization's objects hold, materialization-fields, and one item among its peers, item-compare: deleted in round
#  6, a table of the model query's `materialization P | as schema` and bars of `item I | items | compare`; one item's
#  summary, why and fields, item-summary, item-why and item-fields: deleted in round 6, documents of `item I | items`'s
#  readings and of `item I | items | fields`: none is left)
NEEDS_ITEMS: dict[str, str] = {}


def _one_of(*words):
    def check(v):
        return None if v in words else f"one of {', '.join(words)}"
    check.words = words                       # what the page's panel editor offers (dashboard_api.kinds)
    return check


def _flag(v):
    return None if isinstance(v, bool) else "true or false"


def _whole(low: int, top: int):
    return lambda v: None if not isinstance(v, bool) and isinstance(v, int) and low <= v <= top else \
        f"a whole number from {low} to {top}"


# KIND → {parameter: its check, None or what it must be}: read before the shared checks (which then check its names)
CHECKS_ITEMS = {
}

# (a system's runs and costs: a time chart and a table since round 6, and the model query's costs step: the costs
#  kind, deleted)
CHECKS_OVERVIEW = {"diagram": {"compact": _flag}}

# (the record's events: a log of the event query since round 7, its filter kept in the page's address, and an item's AI
#  sessions a transcript of the model query's item I | sessions: the events kind, deleted; the process map's
#  materializations: a table of their readings drawn, read since and capped: the diagram-materializations kind, deleted)


def _bad_query(text: str, variables: tuple = ()) -> str | None:
    """What is wrong with an events panel's query (eventquery.compile_query's words), or None; each of ``variables``
    (its dashboard's, a repeated copy's row) a value of the parse, as the page asks it."""
    from ..eventquery import QueryError, as_query, compile_query
    try:
        compile_query(as_query(text), {v: ["x"] for v in variables})
    except QueryError as e:
        return str(e)
    return None


# (views: drawn only beside these diagrams of the address: any panel's, EditableDashboard)
CHOICES_VIEWS = {"views": ("dynamics", "blocks", "process")}   # a parameter → the words it may be

# ---- the Design Bible's general components (docs/DESIGN-BIBLE.md section 3; web/ui/src/components/panels/kinds/
# general.tsx): each draws the answer of its query (SQL or PromQL text, or a preset: ergostat/web/presets.yaml), as its
# options (draw:) say. COMPONENT → each option it takes: its type for the editor, and what it does.
DRAW: dict[str, dict[str, tuple[str, str]]] = {
    "table": {
        "columns": ("data", "the columns, in order, each {name, title, format, unit, to, none, lines, text, aside, off, beside} (or ...: "
                            "the answer's other columns in its order, those named or said in a text left out): text: the "
                            "cell's words filled from its row, {column} or {column|FORMAT} (a list: the first its row "
                            "holds; none: its value); aside: words said small and grey after the text's (filled as "
                            "text is; left out when they are the same or not all there: an item's key beside its name); beside: ID, the cell a "
                            "link opening the panel ID of the row's page beside this page, a dialog (the row still "
                            "goes to its page); off: a column of the "
                            "row, where it is true the cell said in red (its words say what stopped); formats text, "
                            "number, duration, time, ago, share, bar, histogram, list, link (to item, materialization, agent, "
                            "goal or system, or path: the value an address ergostat wrote, /...), rung, code (a list: each value in code), json; none: what a cell with no "
                            "value says (– when not given, \"\" nothing); lines: a list cell a value a line, not "
                            "separated by dots; sparkline (a series cell: {range: [LO, HI] two muted "
                            "dashes, numbers or columns; style: bars, a bar a bucket; y: {max: N} a bucket above it "
                            "cut, with a break; from: ID, a series of that query matched to the row by join; bucket: "
                            "seconds a point, its counts summed, 60 a point a minute}), "
                            "actions (the row's verbs as buttons, answered through draw.answer; id: the column "
                            "naming what they answer, none: id), indicator (a hairline scale, the setpoint range a "
                            "grey segment, the value an ink tick: {value: COLUMN, band: [LO, HI], scale: [LO, HI or "
                            "auto]}, numbers or columns; empty: the words when there is no value, {column}s)"),
        "group": ("list", "the pivot's hierarchy: rows headed by these columns' values (source: ec2-feed), outermost "
                          "first, each heading folding its rows when clicked"),
        "totals": ("list", "with group: the columns summed in each heading (none: no totals)"),
        "folded": ("flag", "with group: each heading folded at first, saying how many rows it holds; a click opens it (a "
                           "count by the group's columns: an agent's What it made, by materialization)"),
        "group_head": ("text", "with group: a heading's words, filled from its first row: {column}s (none: COLUMN: "
                               "VALUE)"),
        "join": ("text", "the column a cell's from: query is matched on (a series named by its value)"),
        "answer": ("text", "the action set an actions cell's buttons answer through: inbox, control (a loop's proposals)"),
        "rows": ("text", "the query whose answer is its rows (the others: its caption's head)"),
        "caption": ("text", "words above it, filled from the head query's one row: {column}"),
        "key": ("text", "the head's column naming the key fields, said first and large"),
        "emphasis": ("text", "a column: rows where it is true are marked"),
        "cut": ("data", "a hairline rule after the first N rows, with its words, so a list shows a limit as a chart shows "
                        "a setpoint (the rows under it are past it): {after: N, or a column of the head query's row "
                        "(its first number: r ≤ 1 is 1), label: words, {column}s of the head row}"),
        "flex": ("text", "the column cut short with an ellipsis when the panel is narrow, its full words on hover (none: "
                         "the one of the longest words; 'none': no column is cut); every column is on one line"),
        "empty": ("text", "the words when there are no rows"),
        "sortable": ("flag", "a click on a column's heading sorts by it: asked again with :sort (COLUMN, -COLUMN)"),
        "search": ("flag", "a search box over it: asked again with :q, the words typed"),
        "page": ("number", "rows a page, with Earlier and Later: asked with :n and :offset (said with how many there "
                           "are, when its answer says: a model query's items)"),
        "finished": ("choice", "hide: its finished items left out until asked (asked with :finished hide; a model "
                               "query's items answer it), said under it: N finished (their states) not shown · show"),
        "sizes": ("flag", "with page: the viewer chooses the rows a page (page, 25, 100 or 300; size= in the "
                          "address)"),
        "address": ("flag", "its sort, search, page, size and finished kept in the page's address (sort=, q=, page=, "
                            "size=, finished=show): a link or a reload keeps them; one such table a page"),
    },
    "stat": {
        "value": ("text", "the column of each tile's number"), "label": ("text", "the column of each tile's words"),
        "reduce": ("choice", "values over time: each series' last (none), or its avg, min, max or sum over the window"),
        "unit": ("text", "the numbers' unit"), "format": ("text", "number, duration, share or ago"),
        "href": ("text", "the column of each tile's link"), "empty": ("text", "the words when there are no rows"),
        "of": ("text", "a line under each tile, filled from its row: {column} or {column|FORMAT} (number, duration, ago, "
                       "time, clock, share), or a list of them, the first whose values the row holds"),
        "to": ("text", "what href's column names, its link built as a table's link is: item, materialization, agent, goal, "
                       "path (an address ergostat wrote) or dashboard (a dashboard's name at the page's system); none: "
                       "the column is the address"),
        "group": ("text", "a column: the tiles under a heading for each of its values, in the order first met (a "
                          "counted tile's: its query's group:)"),
        "hide_zero": ("flag", "a tile whose number is 0 or none is not drawn (the words of empty when none is left)"),
        "count": ("data", "true (every query) or a list of query ids: a tile a query, its number how many rows the "
                          "query answers, its words the query's name:, "
                          "its link the query's href: (an address, or a dashboard's name at the page's system), its "
                          "heading the query's group:"),
        "cap": ("text", "a column (or a number): the tile's number against it, a hairline bar filled to the share and "
                        "'of CAP' under it; over it, the bar full and 'over its cap' said"),
        "spark": ("text", "a sparkline under each tile's number, in ink: a column of a series cell (a model query's show "
                          "R over window, or a list of numbers); values over time: true, each series' own over the window"),
        "segments": ("text", "a column of {state, n, finished} lists (a materialization's by state): a thin bar under the "
                             "number, a part a state as wide as its count, a finished state lighter, each hovered with its "
                             "count"),
    },
    "bars": {
        "category": ("text", "the column each bar is named by"), "value": ("text", "the column of each bar's length"),
        "range": ("list", "two columns: the bar solid to the first, lighter to the second (the median, the 90th)"),
        "mark": ("text", "a column whose value is marked on each bar, a tick in ink (one item against its peers' "
                         "range: each bar then scaled to its own row); a row whose mark is past the range's second "
                         "said in amber"),
        "format": ("text", "how the numbers are said: number, duration or share"),
        "columns": ("data", "the columns said beside each bar, in order: each a column's name, or {name, title, "
                            "format, none} (its own format: number, duration, share or ago; none: the bars' format; "
                            "none: what an empty cell says, – unless given)"),
        "hover": ("text", "what a bar says when hovered: {column}"),
        "sort": ("choice", "value-desc: the longest bar first; value-asc: the shortest first (none: the answer's order)"),
        "reduce": ("choice", "values over time: each series' bar its last (none), or its avg, min, max or sum over the "
                             "window"),
        "empty": ("text", "the words when there are no rows"),
    },
    "time-chart": {
        "style": ("choice", "how each series is drawn: line, smooth, step, area, stacked, bars or points (none: levels "
                            "step, rates a line, counts bars)"),
        "stack": ("choice", "stacked: a pane's series drawn each on the ones before it (bars on bars, areas on areas); "
                            "percent: each step's share of the pane's total (none: each from zero)"),
        "nulls": ("choice", "a step with no value: gap (none: the line broken), connect (drawn across it) or zero"),
        "points": ("choice", "always: a dot at each value of a line (none: a line alone)"),
        "width": ("number", "a line's width in px, 1 to 4 (none: 1.5)"),
        "split": ("choice", "role: each kind (level, rate, count) its own pane; unit: each unit its own pane too; each "
                            "pane headed with its unit (levels and rates are never one chart); series: each series "
                            "its own pane, headed with its name and unit (an item's numeric fields, a chart each)"),
        "range": ("choice", "window: the page's window (none: the window); series: the times its series hold, first "
                            "to last (one item's own life: its numbers' changes, its events' buckets); {query: ID}: "
                            "the times that query's rows cover, its first start (or time) to its last end, an open "
                            "one to now (one item's life, as a Spans panel of the same rows draws it with range: "
                            "spans: the two on one axis)"),
        "series": ("data", "a query's own drawing, by its id: {style, dash} (dash: auto, each series a dash of its own, "
                           "never a hue)"),
        "legend": ("choice", "end: each series named with its value now at its line's end; below: under the chart, with "
                             "its last; none"),
        "y": ("data", "the scale: {min, max, clip} (clip: p95, outliers (above the far fence, q3 + 3 IQR, of the values "
                      "read: a backfill recorded at once) or a number; a value above it cut, with a break, and "
                      "named under the chart)"),
        "band": ("data", "a setpoint drawn as a muted dash, or a region shaded between two values: {query: ID (its one "
                         "row's value, or lo and hi), value: N, values: [LO, HI], on: ID (the pane of that query), "
                         "label: the words it is named with (none: setpoint N; a goal's threshold its goal's words)}"),
        "marks": ("data", "times marked with a muted dash from a query's rows (time, label, id): {query: ID (or a "
                          "list of IDs, each's rows marked), label: COLUMN (or a list: the first a row has), delta: "
                          "true (the series' change across it), emphasis: COLUMN (where it is true, marked in full "
                          "ink: a bad event)}; a click follows its id with on: {click: link}"),
        "mode": ("choice", "chart, or response: panes of y and r (the setpoint dashed, the band where it is met "
                           "shaded), e = r - y and u (the controller's output), on one time axis, each with its "
                           "symbol, value now and scale"),
        "u": ("data", "in response mode, the controller's output: {style: impulses (a dot a change made, a hollow dot "
                      "a run that made none), effort: ID (a query of its runs: start, end; none: the u series' own)}"),
        "limits": ("choice", "xmr: the centre line (the mean) and the natural process limits (mean ± 2.66 × the mean "
                             "moving range), a point outside drawn open and named"),
        "exclude": ("data", "a named special cause left out of the limits and drawn off the scale: {first: N} or "
                            "{query: ID} (its rows' times), and say: the words it is named with"),
        "empty": ("data", "the words while a series has no points yet (never drawn as failing): text, or {say, head: "
                          "ID} filled from that query's one row ({column}, {row})"),
        "bucket": ("number", "seconds a point (60: a point a minute, on the clock's minutes): the query's steps in each "
                             "merged, counts summed, a rate their mean, a level its last; a step already as long or "
                             "longer is drawn as it is"),
        "coarsen": ("number", "at most this many buckets drawn: neighbouring buckets merged (counts summed, a rate "
                              "their mean, a level its last), the merged step said under the chart"),
        "steps": ("number", "the steps its queries ask the window in (2 to 1000; none: 120): finer, a dot an item of "
                             "points that come close together (a cycle time)"),
    },
    "spans": {
        "lane": ("data", "the column each lane is named by (none: one band), or {column, link: true} (a lane's name a "
                         "link to its item's page)"),
        "label": ("text", "the column a span says"),
        "start": ("text", "the column of its start (a time)"), "end": ("text", "the column of its end (null: still open)"),
        "lanes": ("list", "the lanes and their order, each drawn even when it has no span"),
        "still_open": ("choice", "an open span drawn to now: outline (white, an ink outline) or dashed"),
        "now": ("flag", "a dashed rule at now, labelled"),
        "label_at": ("choice", "where a span's words go: inside, after, auto (inside, else after) or hover (only "
                               "when they do not fit)"),
        "emphasis": ("text", "a column: the spans where it is true in full ink, the others lighter (tone, never hue)"),
        "range": ("choice", "window (the page's: what axis: share takes) or spans (their own)"),
        "hover": ("text", "what a span says besides its time: {column}"),
        "empty": ("text", "the words when there are no rows"),
        "height": ("number", "how tall it is drawn, in pixels; under 80 it is a strip (a fit chosen by height): its "
                             "lanes one row of ticks, its axis named at its ends (a prototype: story 20)"),
    },
    "document": {
        "format": ("text", "markdown, yaml, json, code or log-tail (a log's end: its last lines, in mono); a row as "
                           "its fields is a datasheet (kind: datasheet)"),
        "column": ("text", "the column holding the text (none: the first)"),
        "lines": ("number", "the lines drawn (1 to 1000), the rest a click away (Show all N lines): a log-tail's "
                            "last N, any other text's first N"),
        "rows": ("text", "the query whose answer is its text (none: the first; the others: a diff's other side)"),
        "fold": ("text", "folded under these words until asked"), "empty": ("text", "the words when there is none"),
        "text": ("text", "its own words, drawn in its format (Markdown when none), with no query: a note"),
        "diff": ("data", "the text against another, each line added (+) or taken out (−) marked: {against: a query id "
                         "or a column of the same row, context: all or N (the lines kept around each change)}"),
    },
    # C19, the datasheet (decided 2026-12-16, docs/bible/proposals/record-shape.md): one thing drawn by its attributes,
    # each laid out by its type and size (a table's row, its columns' facts: S2's datasheet profile). It took over C8's
    # fields (format: fields, layout: row, arrange: shape, the page's head)
    "datasheet": {
        "arrange": ("choice", "shape (none, for a thing's datasheet): each attribute placed by its value's shape (its own "
                              "words full width, the first the lede; maps of the same keys one table; a list of rows one "
                              "table; a long list inline, the first 16 and \"and N more\"; short values a grid of pairs, "
                              "four across; the key and the bookkeeping folded; its sections, each a part); list: a name "
                              "and its value a line"),
        "layout": ("choice", "row: one wrapped row of labelled values (a page's head facts)"),
        "crumbs": ("choice", "address, the page's head: its breadcrumbs from the page's address (system path / kind / "
                             "name), its name after its kind word, its other fields beside it"),
        "kind": ("text", "a head's kind word, small and grey before its name: a column, or {column}s (a rung said in "
                         "words: AI, program); none: the answer's own, else the column kind"),
        "name": ("text", "a head's name: a column, or {column}s (source: {source} · {type}); none: the answer's own, "
                         "else the column name"),
        "trail": ("flag", "a head's link up one level (Up to modelling)"),
        "heading": ("number", "a heading of its own, without breadcrumbs, at this level (1 to 3: 1 the page's): its name, "
                              "its kind word and its other fields beside it (a materialization's head)"),
        "columns": ("data", "the fields said, in order, each as a table's column is ({name, title, format, to, text}; "
                            "title \"\": no label; none \"\": left out when empty): a link, a code, words filled from "
                            "the row; with crumbs or heading, beside the name"),
        "under": ("text", "with crumbs or heading: a column said as a paragraph under the head's line (a description)"),
        "rows": ("text", "the query whose answer it draws (none: the first)"),
        "fields": ("number", "the attributes drawn before \"N more fields\" (none: all; a box in a graph: 6)"),
        "first": ("number", "per item: the datasheets drawn before \"and N more\" (none: 20)"),
        "head": ("flag", "its head line, the thing's kind word, name and facts (none: shown when the answer has one; "
                         "false: left out, the page's own head says it)"),
        "empty": ("text", "the words when there is nothing to draw"),
    },
    "log": {
        "fold": ("flag", "runs of identical events folded into one row, opened beside the page"),
        "compact": ("flag", "without its item and source columns"),
        "empty": ("text", "the words when no event is found"),
        "filter": ("list", "the filter bar: query (a box in the events language, its words added to the query's), "
                           "unexplained (unexplained only), scope (the scope's words the query is asked with), runs "
                           "(show runs: an event query's agents' runs, agent.started and agent.ran, shown, else left "
                           "out; a model query's alike events in a row each shown, else folded), remotes (each of the "
                           "model's remotes a link: its events, read there, in the log's place)"),
        "address": ("flag", "an event query's filter kept in the page's address (q=, runs=1, remote=, and the scope: "
                            "match=, about=, item=, machine=, from=, to=, window=1), so a link opens the same view; "
                            "what the address names none of is the panel's own"),
        "read": ("flag", "the line saying how its query was read: how many events match and how many are shown, from "
                         "the index or the newest scanned, cut at the most it reads, those a materialization now takes left "
                         "out, how long it took"),
        "changes": ("flag", "each event with the move and the field changes it made (an item's history: its query a "
                            "model query of one item's events)"),
        "page": ("number", "events a page, newest first, with Prev and Next past the newest: an event query asked with "
                           "n and offset, a model query with the page's words n and offset (through the record's index)"),
        "open": ("data", "a work log's rows opened in place: {session: transcript (its conversation, as the Transcript "
                         "draws it), run: log (its log's last lines)}; a row of a kind not named opens its page"),
        "order": ("choice", "newest (none): the newest first; oldest: the oldest first, as a diary reads"),
    },
    "graph": {
        "layout": ("choice", "right (none): layered left to right in the order items pass, a move back drawn under "
                             "the boxes; down: layered top to bottom"),
        "node": ("data", "what each node says: {label: FIELD (none: its label), value: FIELD (a measure in its box: "
                         "none, items), finished: FIELD (true: boxed double; none, finished), faded: FIELD (false or 0: "
                         "drawn faded, not reached; none, entered), lines: [TEMPLATE, ...] (a box: lines of words under "
                         "its name, each a template over its fields, or a list of them, the first that can be said), "
                         "datasheet: {of: fields, fields: N} (a box its kind's datasheet: what it is, its items and key, "
                         "its first N fields (6) each with its type and what its items hold, \"▸ N more fields\" "
                         "opening the rest over the graph, never growing it; its relations are its edges: the query's "
                         "as graph nodes as schema)}"),
        "edge": ("data", "what each edge says: {label: FIELD (none: n, a move's count), text: [TEMPLATE, ...] (its words, "
                         "a line each, templates over its fields), ends: {from: FIELD, to: FIELD} (words at each end, "
                         "beside the node they count: an association's multiplicities), dashed: FIELD (true, or the "
                         "word inferred: drawn dashed), link: FIELD (an address its click follows), orders: FIELD "
                         "(empty: the edge does not decide the layers, drawn where its ends fall: a one-to-one)}"),
        "group": ("text", "a field of the nodes (group: the answer's groups, a model graph's systems): each group's "
                          "nodes boxed together under its name"),
        "counts": ("flag", "the numbers in the boxes and on the edges (none: shown; false: the graph alone)"),
        "select": ("data", "a node's click: {set: VARIABLE, from: id or label} (the panels reading it ask again; a "
                           "second click clears it), or link (a state's list, a part's page)"),
        "empty": ("text", "the words when there is nothing to draw"),
    },
    "transcript": {
        "fold": ("data", "what is folded: {tools: line | open | hidden (each call one line that opens to its input), "
                         "thinking: folded | shown | hidden (folded: one line with its tokens)}"),
        "cut": ("number", "a result's lines shown before \"Show all N lines\" (none: 6)"),
        "margin": ("list", "each turn's right margin: turn, tokens_in, tokens_out, cost, time (none: all but time)"),
        "controls": ("list", "its toolbar: expand (Expand all), thinking (Show its thinking), raw (Raw JSON), follow "
                             "(the live tail's Follow)"),
        "links": ("text", "ids: ids of known kinds in the text are links to their pages; none: plain"),
        "notes": ("data", "shown (none: shown): a margin of sidenotes beside the conversation, level with what each "
                          "is about: the items a call acted on or names, by id, with the fields it changed (field  "
                          "before → after); each says how it was linked (by id, held, seen afterwards, refers to: the "
                          "last two inferred, in italic); hidden; or {shown: true, correct: true}: an inferred refers "
                          "to gains right · not this on hover, the owner's word recorded (action set correct)"),
        "who": ("data", "the words for each role ({user: you, assistant: AI}; none: user, assistant)"),
        "order": ("text", "oldest (the conversation as it was had) or newest first; with send: oldest only (a chat)"),
        "height": ("number", "with send: the chat's height in pixels, the conversation scrolling inside it and the box "
                             "under it (none: 560; in a dialog, the dialog's)"),
        "empty": ("text", "the words when the session has said nothing"),
        "send": ("data", "a box under the conversation that sends the owner's words to it, as a message (POST "
                         "/api/message: routed to the work, delivered to its running session as its next turn): {about: "
                         "agent | item | session (the page's word it is about; agent: its block), placeholder: its grey "
                         "words ({agent}: the page's word), when: running (none: the box only while the session runs) "
                         "| always}"),
    },
    "decisions": {
        "answer": ("text", "the action set its buttons answer through: inbox"),
        "empty": ("text", "the words when nothing waits"),
        "why": ("text", "a column of each entry's row said under its title as why it is asked (root: what holds the "
                        "goal it is about)"),
        "link": ("choice", "entry: each entry's title opens its own page (the Inbox entry's); none: what it is about"),
    },
    # C13 to C17, the chart families restored from 2026-11-22 (web/ui/src/components/charts/forms/), each a component
    # of its own (2026-11-30, D9): its options those the family had
    "xy": {
        "form": ("choice", "scatter (none: a point a row), phase (one signal against another in time order) or line (a "
                           "line whose X is a number, not time)"),
        "x": ("text", "a table's column read as X (none: its first number)"),
        "y": ("text", "a table's column read as Y (none: its next number)"),
        "size": ("text", "scatter: a point's size in px, or a numeric column whose area it shows (4)"),
        "opacity": ("number", "scatter: the points' opacity, 0.1 to 1 (0.7)"),
        "trend": ("choice", "scatter: linear, the least-squares line, its slope and R² said (none: no trend)"),
        "color_by": ("text", "scatter: series (none), or a column: each of its values its own ink (tone, never hue)"),
        "direction": ("flag", "phase: the way time runs marked along the path (none: marked; false: not)"),
        "fade": ("flag", "phase: older points fainter (none: faded; false: not)"),
        "markers": ("flag", "phase: its start and end marked (none: marked; false: not)"),
        "style": ("choice", "line: linear, smooth, step-after, step-before or step-middle"),
        "fill": ("choice", "line: none or area"),
        "stack": ("choice", "line: none, stacked or percent"),
        "points": ("choice", "line: auto, always or never"),
        "width": ("number", "line: its width in px, 1 to 4 (1.5)"),
        "nulls": ("choice", "line: a missing value a gap, connected across, or zero"),
        "unit": ("text", "the numbers' unit (none: the answer's)"),
        "empty": ("text", "the words when there is nothing to draw"),
    },
    "frequency": {
        "form": ("choice", "bode (none: magnitude over phase on one log frequency axis), nyquist (the complex plane, "
                           "the unit circle and -1) or pole-zero (a model's poles and zeros)"),
        "coherence": ("choice", "where coherence is low: shade (none), hide-low or off; an estimate never dropped quietly"),
        "phase_wrap": ("choice", "bode: the phase unwrapped (none) or wrapped"),
        "unit_circle": ("flag", "nyquist: the unit circle drawn (none: drawn; false: not)"),
        "mirror": ("flag", "nyquist: the negative frequencies mirrored (true), or not (none)"),
        "empty": ("text", "the words when there is nothing to draw"),
    },
    "distribution": {
        "form": ("choice", "histogram (none: bars that touch, its X continuous) or box (a box plot)"),
        "value": ("text", "a table's column whose values are spread (none: its first number)"),
        "by": ("text", "box: a table's column, a box for each of its values (none: its first text column)"),
        "bins": ("number", "histogram: how many bins (none: Freedman-Diaconis)"),
        "cumulative": ("flag", "histogram: a running total (true), or not (none)"),
        "normalize": ("choice", "histogram: its height a count (none), a percent or a density"),
        "stack": ("choice", "histogram: several series stacked, or none (overlaid)"),
        "whiskers": ("choice", "box: tukey (none: 1.5 IQR), min-max or p5-p95"),
        "outliers": ("flag", "box: the points beyond the whiskers drawn (none: drawn; false: not)"),
        "orientation": ("choice", "box: vertical (none) or horizontal"),
        "violin": ("flag", "box: a kernel density of the same values behind it (true), or not (none)"),
        "unit": ("text", "the numbers' unit (none: the answer's)"),
        "empty": ("text", "the words when there is nothing to draw"),
    },
    "heatmap": {
        "x": ("text", "a table's column read as X (none: its first time or number)"),
        "y": ("text", "a table's column read as Y (none: its next number)"),
        "y_bins": ("number", "how many bins of Y (none: as many as its values want, 6 to 24)"),
        "scale": ("choice", "the colour scale: linear (none) or log"),
        "palette": ("choice", "sequential (none: grey to ink) or diverging (about the mean)"),
        "empty": ("choice", "a cell with nothing in it: blank (none) or zero"),
        "unit": ("text", "the numbers' unit (none: the answer's)"),
    },
    "candlestick": {
        "style": ("choice", "candle (none), ohlc-bar or hollow"),
        "volume": ("flag", "a count pane under the candles (true), or not (none)"),
        "up_is": ("choice", "a rise is good (none) or bad: which is drawn solid"),
        "unit": ("text", "the numbers' unit (none: the answer's)"),
        "empty": ("text", "the words when there is nothing to draw"),
    },
}
# a component's option that is one of some words (the editor offers them: GET /api/panel-kinds): COMPONENT → option →
# its words, checked at load
DRAW_WORDS: dict[str, dict[str, tuple[str, ...]]] = {
    "time-chart": {"style": ("line", "smooth", "step", "area", "stacked", "bars", "points"), "split": ("role", "unit", "series"),
                   "range": ("window", "series"),
                   "stack": ("none", "stacked", "percent"), "nulls": ("gap", "connect", "zero"), "points": ("auto", "always"),
                   "legend": ("end", "below", "none"), "mode": ("chart", "response"), "limits": ("none", "xmr")},
    "spans": {"still_open": ("outline", "dashed"), "label_at": ("inside", "after", "auto", "hover"),
              "range": ("window", "spans")},
    "datasheet": {"layout": ("row",), "arrange": ("shape", "list"), "crumbs": ("address",)},
    "table": {"finished": ("hide",)},
    "graph": {"layout": ("right", "down")},
    "bars": {"sort": ("none", "value-desc", "value-asc"), "reduce": ("last", "avg", "min", "max", "sum")},
    "stat": {"reduce": ("last", "avg", "min", "max", "sum")},
    "xy": {"form": ("scatter", "phase", "line"), "trend": ("none", "linear"), "style": ("linear", "smooth", "step-after", "step-before", "step-middle"), "fill": ("none", "area"),
           "stack": ("none", "stacked", "percent"), "points": ("auto", "always", "never"),
           "nulls": ("gap", "connect", "zero")},
    "frequency": {"form": ("bode", "nyquist", "pole-zero"), "coherence": ("shade", "hide-low", "off"),
                  "phase_wrap": ("unwrapped", "wrapped")},
    "distribution": {"form": ("histogram", "box"), "normalize": ("count", "percent", "density"),
                     "stack": ("none", "stacked"), "whiskers": ("tukey", "min-max", "p5-p95"),
                     "orientation": ("vertical", "horizontal")},
    "heatmap": {"scale": ("linear", "log"), "palette": ("sequential", "diverging"), "empty": ("blank", "zero")},
    "candlestick": {"style": ("candle", "ohlc-bar", "hollow"), "up_is": ("good", "bad")},
}
LOG_FILTER = ("query", "unexplained", "scope", "runs", "remotes")      # a log's filter bar: what it holds
# the slice picture (proposed, off the Bible until decided: docs/bible/proposals/slice-picture.md): what a query of the
# new language holds with no `as` (slicequery/picture.py's view, the shape `slice`); its one option its empty words
DRAW["slice-picture"] = {
    "empty": ("text", "the words when the slice holds nothing (none: what the last step cut, and that a step earlier "
                      "in the trail holds it)"),
}
COMPONENTS = tuple(DRAW)
# the Process map's options (the Design Bible's C11; the component sheet K-Process, v3's proposals 1 and 4): drawn when
# the diagram's model query answers ``as process``. Any of them draws the map on a fixed column grid (readable boxes:
# the state's short name in its box, the full name on hover; counts in the gap above each line; returns and bypasses
# in strips outside the row; a finished state double-ruled), never laid out by ELK.
DRAW_DIAGRAM: dict[str, tuple[str, str]] = {
    "node": ("data", "what each state's box says: {wip: the count now, median: the median stay, tokens: the items "
                     "themselves, as links, when it holds tokens_most or fewer: true, each by its id, or a "
                     "template of its fields, {source} · {type}}"),
    "tokens_most": ("number", "items named in a state when it holds this many or fewer (1 to 10; 5)"),
    "counts": ("flag", "each move's count, in the gap above its line"),
    "times": ("text", "on each move, the time in the state before it: none, median, or p90 (the median and the 90th)"),
    "hide_unreached": ("flag", "states no item has entered are left out, and named under the map"),
    "grid": ("number", "the column grid, px (152: a 104 px box and a 48 px gap), shared by a page's diagrams"),
    "value_stream": ("data", "a value-stream map: {steps: [{name, states, queue, who}] (none: the steps the model "
                             "declares for the materialization, its owner's step the owner's), suppliers: [{name, into, who, "
                             "says}], owner: {states, after, before} or true, queues, bottleneck, ladder (or {label: "
                             "TEXT}, a rung's words from its item's {field}s), sources, written (each true or {name, "
                             "says})}: each step's data box (who fills it and its rung, in work, done, cycle p50), "
                             "queue triangles with the count and the oldest wait, a second supplier, the owner's step, "
                             "the bottleneck, the Sources box before the steps (the collectors: their events, a minute) "
                             "and the Materializations box after them (each written: its objects, the events it took), and "
                             "the full lead-time ladder under the steps (every step reached, waits up and work down; "
                             "an open item's steps ahead dashed)"),
    "exceptions": ("data", "which moves off a row's main path are drawn, each with its words (43 pending → "
                           "deprovisioning): {share: 0.02, most: 3}, those carrying at least that share of the row's "
                           "items (its arrivals), the largest few; all: every one. The rest are summed in a line "
                           "under the row: and 22 rarer moves, 31 items; most: 0, a small map's main path alone, the "
                           "moves off it said in words under the row, the two largest named"),
    "empty": ("text", "the words when there is nothing to draw yet"),
}
VALUE_STREAM = ("steps", "suppliers", "owner", "queues", "bottleneck", "ladder", "sources", "written")
NODE_SAYS = ("wip", "median", "tokens")
TIMES = ("none", "median", "p90")
KINDS.update({k: {"query", "draw"} for k in COMPONENTS})
# the page's query (web/ui panels/kinds/pageQuery.tsx; the owner's, 2026-12-05, a prototype ahead of approval): what
# the page is about, its $slice written out as a model query, in the query editor at the top of the page. It takes no
# parameter: its text is the page's address, and it draws no data shape (the Design Bible, *Not a component*)
KINDS["page-query"] = set()
# the Blocks diagram's options (the Bible's C10; the component sheet K-Blocks, v2's Proposal 1), on the diagram panel
# that draws a model query's `as control`: how each loop is laid out, what it says on it
DRAW["diagram"] = {
    "layout": ("text", "row: each goal's loop as one textbook row, r → Σ → controller → actuators → Σ ← d → process → "
                       "y, the sensor on the return path below, the same geometry for every loop; system: the "
                       "whole control system, as the Diagrams page draws it; none: the answer's own, row when its "
                       "query is centred on goals (goal X | as control), else system. Dynamics: chain (none: the main chain on "
                       "one row left to right, wrapped at the width, side chains under it), or snake: the same in "
                       "rows of per-row stocks, each row turning back at the edge, a flow that skips stocks "
                       "dropping between the rows"),
    "values": ("text", "live: each signal's value under its wire (r, e, u, v, d, y, yₘ); none: the symbols alone. The "
                       "whole Blocks diagram's default is live, and its Values button lets a viewer turn them off (kept "
                       "in their browser); a loop row's (layout: row) is none"),
    "live": ("flag", "a block working now drawn heavier (status by weight, never colour)"),
    "mark": ("data", "the current step of a stuck or correcting loop, drawn heavier with its word: true (where its "
                     "steps say it is), {part, says} (a block's name, process, sensor or valve, and the word), or "
                     "{stops: off}: where a stuck loop stops, its word for what stopped in red (failed, never ran, "
                     "capped), a quiet step's in amber (waiting for you, nothing produced): that one part only"),
    "notes": ("text", "stuck: one line under the loop, where it is stuck or what it is doing"),
    # C9 Dynamics' (the Bible's C9; the component sheet K-Dynamics, v1's proposals 2, 3 and 9): how the answer is
    # drawn, never what is selected (that is its model query's steps)
    "loops": ("list", "Dynamics: the feedback loops marked, each with its tag (B1, R1) and its name muted: their "
                      "names, tags or goals, or all (none: no loop marked)"),
    "subscript": ("data", "Dynamics: an SD array, {flow: NAME, by: source}: one pipe a source of the flow's events "
                          "(a collector's block, a block's run), each labelled NAME[source: VALUE] with its rate, read "
                          "by the model query itself (the flow's rate by source); the array's label always says its "
                          "field"),
    "pending": ("flag", "Dynamics: a dashed frame, with words, for each materialization that counts no stock or flow yet "
                        "(never drawn as failing)"),
    "levels-only": ("flag", "Dynamics: the stocks and their levels alone (Level 1): no valves, flow names or rates, no "
                            "information links; a stock named without its chain's prefix (its full name on hover)"),
    "per-row": ("number", "Dynamics: the stocks in a snake's row (4)"),
    "per": ("text", "Dynamics: every flow's rate in one time unit, min, h or day (none: each in its own), the number "
                    "and /UNIT alone, so the diagram says one unit"),
    "spark": ("text", "Dynamics: level, each stock's level over the window drawn under it (its behaviour over time, "
                      "stepped, in ink, at the stock's width), with its range and its value now; none: not drawn"),
    # every view's: how to read it, drawn with it (the legend kind's, deleted in round 4)
    "legend": ("flag", "how to read the view it draws, under the drawing: each of its marks and what it means (with "
                       "controls: the view the address names)"),
}
DIAGRAM_DRAW = {"layout": ("row", "system", "chain", "snake"), "values": ("live", "none"), "notes": ("stuck",),
                "per": ("min", "h", "day"), "spark": ("level",)}
DRAW["diagram"].update(DRAW_DIAGRAM)          # and the Process map's (C11), each drawn when its view is
KINDS["diagram"] = KINDS["diagram"] | {"draw"}
ANSWERS = ("inbox", "control", "correct")    # the action sets a component's writes go through (the Bible: actions are not queries)
BUTTONS = ("inbox", "control")               # those an actions cell's buttons answer through (answer:); correct: a
#                                              transcript's notes (notes: {correct: true}, POST /api/textlink/correct)
# What the panel editor's "How it is drawn" form offers for each draw: option beyond its type (the Bible 5.4 step 4;
# GET /api/panel-kinds): the words one may be (a select; a list's: a box each), the options that name a column of the
# answer (offered by name), and a diagram's options by the view its model query draws (its layout's words by view).
# DRAW_OFFERS: words offered beside those DRAW_WORDS checks at load (these are not checked: offered, never required).
DRAW_OFFERS: dict[str, dict[str, tuple[str, ...]]] = {
    "diagram": {"values": DIAGRAM_DRAW["values"], "notes": DIAGRAM_DRAW["notes"], "per": DIAGRAM_DRAW["per"], "times": TIMES,
                "spark": DIAGRAM_DRAW["spark"]},
    "stat": {"format": ("number", "duration", "share", "ago"),
             "to": ("item", "materialization", "agent", "goal", "path", "dashboard")},
    "bars": {"format": ("number", "duration", "share")},
    "document": {"format": ("markdown", "yaml", "json", "code", "log-tail")},
    "transcript": {"order": ("oldest", "newest"), "links": ("ids", "none"), "notes": ("shown", "hidden"),
                   "margin": ("turn", "tokens_in", "tokens_out", "cost", "time"),
                   "controls": ("expand", "thinking", "raw", "follow")},
    "decisions": {"answer": BUTTONS, "link": ("entry",)},
    "table": {"answer": BUTTONS},
    "log": {"filter": LOG_FILTER, "order": ("newest", "oldest")},
}
DRAW_COLUMNS: dict[str, tuple[str, ...]] = {
    "table": ("key", "emphasis", "flex", "group", "totals", "join"),
    "stat": ("value", "label", "href", "group", "cap", "segments", "spark"), "bars": ("category", "value", "range", "mark", "columns"),
    "xy": ("x", "y", "size", "color_by"), "distribution": ("value", "by"), "heatmap": ("x", "y"),
    "spans": ("lane", "label", "start", "end", "emphasis"), "document": ("column",)}
DRAW_VIEWS: dict[str, tuple[str, ...]] = {
    "blocks": ("layout", "values", "live", "mark", "notes", "legend"),
    "dynamics": ("layout", "loops", "subscript", "pending", "levels-only", "per-row", "per", "spark", "legend"),
    "process": (*DRAW_DIAGRAM, "legend")}
LAYOUTS = {"blocks": ("row", "system"), "dynamics": ("chain", "snake")}
# (each component's query: KIND_OPTIONS below; its words, like materialization: $materialization, are inside it)

NEEDS = {"diagram": "query",
         **{k: "query" for k in COMPONENTS}}
NEEDS.update({**NEEDS_AGENTS, **NEEDS_ITEMS})
INSTEAD: dict[str, str] = {}     # KIND → the parameter that does instead of what it needs
CHECKS = {**CHECKS_ITEMS, **CHECKS_OVERVIEW}      # KIND → {parameter: its check}: a group's kinds' own parameters
TEXTS = {"text"}
LISTS = {"refs", "state"}     # a list, or one string (comma-separated as the address writes it)
LISTS |= {"views"}
CHOICES: dict[str, tuple] = {**CHOICES_VIEWS}   # a parameter whose every word is one of these

# ---- the kinds deleted (2026-11-29: docs/roadmap/panels-consolidation.md, its inventory), each drawn now by a Design
# Bible component and its query: KIND → (the word it is about: materialization, item or goal; the panel to write, {P} that
# word as the panel says it, {B} where a model query is sent it). A dashboard that still names one is a model error
# that says this panel (no shim).
CYCLE_TIME_SQL = (      # (a dot an item that first finished in the window: when, and how long since it arrived)
    "with fs as (select state from model_states where materialization = :materialization and finished = 1), f as (select id, "
    "min(entered) as at from item_spans where materialization = :materialization and state in (select state from fs) and entered "
    "> :since and entered <= :until group by id) select f.at as time, f.at - (select min(s.entered) from item_spans s "
    "where s.materialization = :materialization and s.id = f.id) as took from f where not exists (select 1 from item_spans e "
    "where e.materialization = :materialization and e.id = f.id and e.state in (select state from fs) and e.entered <= :since) "
    "order by time")
DELETED: dict[str, tuple[str | None, str]] = {
    "items": ("materialization", '{panel: table, query: {model: "all | materialization {P} | items | where state = STATE | as '
                            'table"{B}}} (a filter on its moves: {sql: ...} over transitions)'),
    "scope": ("goal", '{panel: time-chart, query: {model: "all | goal {P} | show r, y, e, u | as series"{B}}, draw: '
                      '{mode: response}}'),
    "items-graph": ("materialization", '{panel: table, query: {sql: "select id, relation, target from item_links where '
                                  'materialization = :materialization", materialization: {P}}} (it was never drawn; no component '
                                  'draws items as a graph yet)'),
    "timeline": ("materialization", '{panel: spans, query: {sql: "select id as lane, state as label, entered as start, '
                               '`left` as end from item_spans where materialization = :materialization and coalesce(`left`, '
                               ':until) >= :since", materialization: {P}}, draw: {lane: lane, label: label, start: start, '
                               'end: end}}'),
    "materialization-definition": ("materialization", "{panel: document, query: {preset: materialization-definition, materialization: "
                                            "{P}}}"),
    "materialization-events": ("materialization", "{panel: time-chart, query: {preset: materialization-events, materialization: {P}}}"),
    "materialization-arrivals": ("materialization", "{panel: time-chart, query: {preset: materialization-arrivals, materialization: {P}}}"),
    "materialization-stays": ("materialization", "{panel: bars, query: {preset: materialization-stays, materialization: {P}}}"),
    "materialization-states-over-time": ("materialization", '{panel: time-chart, query: {model: "all | materialization {P} | states '
                                                  '| where not finished | show items | as series"{B}}, draw: {style: '
                                                  'stacked}}'),
    "materialization-states": ("materialization", '{panel: graph, query: {model: "all | materialization {P} | moves | as graph"{B}}, '
                                        'draw: {select: {set: state}}} (with variables: {state: {values: none}} on its '
                                        'dashboard: a state chosen filters what reads $state; without select, a state '
                                        'leads to its list)'),
    # (round 3: the engine's snapshot read as the model query's readings, of the parts they belong to)
    "daemons": (None, '{panel: table, query: {model: "all | where kind = daemon | show name, object, state, why, '
                      'serves, restarts, last line, in flight, concurrency, cpu, memory, alarm | as table"}, quiet: '
                      'true}'),
    "quiet-systems": (None, '{panel: table, query: {model: "all | where kind = system and quiet | show name, quiet | '
                            'as table"}, quiet: true}'),
    "goal-stuck": ("goal", '{panel: table, query: {model: "all | goal {P} | steps | as table"{B}}, quiet: true} '
                           '(and its changes as a funnel: {panel: table, query: {model: "all | goal {P} | funnel | as '
                           'table"{B}}, quiet: true})'),
    # (round 6: a goal's loop parts and its controller's decisions as expand steps; its trend, what it is measured
    #  from and by, its remedy and description as readings; a run's rung, took, produced, error and tokens)
    "goal-error": ("goal", '{panel: time-chart, query: {model: "all | goal {P} | show r, y | as series"{B}}, draw: '
                           '{mode: response}, says: {query: {model: "all | goal {P} | where kind = goal | show state, '
                           'keeps, value, how far, trend | as table"{B}}, text: "{state} · it keeps {keeps}; now '
                           '{value|number} · {trend}"}}'),
    "goal-parts": ("goal", '{panel: table, query: {model: "all | goal {P} | parts | as table"{B}}, draw: {columns: '
                           '[kind, name, {name: agent, format: link, to: agent, text: ["{agent}", "{filled}"]}, {name: '
                           'rung, format: rung}, {name: reading, text: ["{reading} {last|ago}", "{reading}"]}]}}'),
    "goal-acting": ("goal", '{panel: table, query: {model: "all | goal {P} | where kind = block | show name, rung, '
                            'state, failing, runs today, spend today | as table"{B}}} (and their runs: {panel: table, '
                            'query: {model: "all | goal {P} | where kind = block | runs | first 15 | as table"{B}}})'),
    "goal-measure": ("goal", '{panel: datasheet, query: {model: "all | goal {P} | where kind = goal | show stock, '
                             'sensors, last read, measured from, measured by | as document"{B}}}'),
    "goal-runbook": ("goal", '{panel: datasheet, query: {model: "all | goal {P} | where kind = goal | show state, '
                             'keeps, why, value, how far, time off, times off, answers in, back in, slowest back, '
                             'acted, open loop, remedy, control loop, description | as document"{B}}} (its '
                             'feedback loops: {panel: table, query: {model: "all | goal {P} | loops | as table"{B}}})'),
    # (round 6: a block's readings over the page's window, its exception and how it is set going)
    "ladder": (None, '{panel: stat, query: [' + ", ".join(
        f'{{id: {r}, name: {r}, model: "all | where kind = block and scope = $system and rung = {r} | as table"}}'
        for r in ("person", "ai", "narrow-ai", "decision", "program", "rule")) + '], draw: {count: true}} (and what '
        'stands out: {panel: stat, query: [{id: failed, name: last run failed, model: "all | where kind = block and scope = $system '
        'and exception = \'last run failed\' | as table"}, {id: never, name: never ran, model: "all | where kind = '
        'block and scope = $system and exception = \'never ran\' | as table"}], draw: {count: true, hide_zero: true}})'),
    "agents": (None, '{panel: table, query: {model: "all | where kind = block and scope = $system | show name, rung, '
                     'rung n, rung hint, '
                     'exception, roles, runs in window, last run, runs when, cost in window, tokens in window, cpu in '
                     'window, peak memory | sort rung n, name | as table"}, draw: {group: [rung], group_head: "{rung} · '
                     'rung {rung n}, {rung hint}", totals: [runs in window, cost in window]}}'),
    # (round 6: an agent's block's readings, a run's lease end and asked actions, a loop's proposals)
    "agent-summary": ("agent", '{panel: datasheet, query: {model: "all | where kind = block and name = {P} | show rung, '
                               'machine, system, serves, engaged, mode, defined at, about | as document"{B}}}'),
    "agent-what": ("agent", '{panel: document, query: {model: "all | where kind = block and name = {P} | show what, '
                            'what heading | as document"{B}}, says: "{what heading}", draw: {format: markdown, column: '
                            'what}}'),
    "agent-definition": ("agent", '{panel: document, query: {model: "all | where kind = block and name = {P} | show '
                                  'definition, defined at | as document"{B}}, says: "{defined at}", draw: {format: '
                                  'yaml, column: definition}}'),
    "agent-place": ("agent", '{panel: table, query: {model: "all | where kind = block and name = {P} | show serves, '
                             'roles, rung over versions, commanded by, commands, working now, on blocks | as '
                             'table"{B}}}'),
    "agent-runs": ("agent", '{panel: table, query: {model: "all | where kind = block and name = {P} | runs | as '
                            'table"{B}}, draw: {page: 10}} (and its tally: {panel: datasheet, query: {model: "all | '
                            'where kind = block and name = {P} | show runs in window, failed in window, took p50, took '
                            'p90, cost in window | as document"{B}}, draw: {layout: row}})'),
    "runs": (None, '{panel: table, query: {model: "all | where kind = block and scope = $system and ran | show name, '
                   'runs in window, failed in window, durations, took p50, took p90, cost in window | as table"}, '
                   'draw: {columns: [name, runs in window, failed in window, {name: durations, format: histogram}, '
                   'took p50, took p90, cost in window]}} (and the runs started by outcome: a time-chart of SQL over '
                   'item_list, time, label, value)'),
    "goal-control": ("goal", '{panel: table, query: {model: "all | goal {P} | proposals | as table"{B}}, draw: '
                             '{answer: control, columns: [kind, title, reason, {name: diff, format: code, lines: true}, '
                             '{name: actions, format: actions}]}} (and its loop: {panel: datasheet, query: {model: "all '
                             '| goal {P} | where kind = goal | show control says, law, process, fit | as document"{B}}})'),
    "goal-decisions": ("goal", '{panel: table, query: {model: "all | goal {P} | decisions | sort -count | as '
                               'table"{B}}, draw: {columns: [{name: count, format: number}, {name: link, title: '
                               'decision, format: link, to: path, text: "{decision}"}]}}'),
    # (round 4: the diagrams' legend option; the model's feedback loops as rows, its control loops its goals)
    "legend": (None, '{panel: diagram, query: {model: "$system | as dynamics"}, draw: {legend: true}} (the legend is '
                     'an option of the diagram it explains: draw: {legend: true} on that diagram panel)'),
    "feedback-loops": (None, '{panel: table, query: {model: "$system | loops | show loop, name, polarity, closes, '
                             'drawn | as table"}, views: [dynamics]}'),
    "control-loops": (None, '{panel: table, query: {model: "$system | where kind = goal | show name, state, keeps, r, '
                            'value | as table"}, draw: {columns: [{name: name, format: link, to: goal}, state, keeps, '
                            'r, value]}, views: [blocks]}'),
    # (round 4: stat's group, hide_zero, count, cap and segments)
    "glance": (None, '{panel: stat, title: At a glance, query: [{id: work, group: Its work, model: "$system | where kind '
                     '= materialization | drop where internal | where objects | show name, by state, objects, open | as '
                     'table"}, {id: runs, group: Health, model: "ergostat | where kind = materialization and name = ergostat.run | '
                     'show name, open, arrived | as table"}], draw: {label: name, href: name, to: materialization, of: '
                     '["unfinished of {objects}", "runs in the window, {open} running now"], segments: by state, '
                     'hide_zero: true}} (and its health counted: {panel: stat, query: [{id: alarms, name: alarms raised, '
                     'href: goals, model: "all | where kind = block and alarm | as table"}, {id: faults, name: faults, '
                     'href: goals, model: "ergostat | materialization ergostat.fault | items | where state = open | as table"}], '
                     'draw: {count: true, hide_zero: true}}; the Overview of today\'s pages has both whole)'),
    # (round 4: a log's page)
    "item-history": ("item", '{panel: log, query: {model: "all | item {P} | items | events | where not type ~ '
                             'claude.* | as log"{B}}, draw: {changes: true, page: 25}, live: true}'),
    # (round 5: the model query's refused, one item's fold)
    "item-refused": ("item", '{panel: table, title: Refused, note: "Events recorded that changed nothing: their '
                             'changeset could not apply, so none of it did.", query: {model: "all | item {P} | items | '
                             'refused | as table"{B}}, draw: {columns: [{name: time, format: time}, {name: link, title: '
                             'event, format: link, to: path, text: "{type}"}, {name: form, title: as}, {name: why}]}, '
                             'quiet: true}'),
    # (round 5: a block's reading log, the document's log-tail and lines)
    "agent-log": ("agent", '{panel: document, title: End of its log, query: {model: "all | where kind = block and '
                           'name = {P} | where log | show log | as document"{B}}, draw: {format: log-tail, column: log, '
                           'lines: 15}, quiet: true}'),
    # (round 6: a goal's crossings, the model query's)
    "goal-crossings": ("goal", '{panel: table, title: Its crossings, query: {model: "all | goal {P} | crossings | as '
                               'table"{B}}, draw: {columns: [{name: link, title: when, format: link, to: path, text: '
                               '"{time|time}"}, {name: crossing}, {name: value, format: number}, {name: how far, none: '
                               '""}], empty: It did not cross its bound in the window.}}'),
    # (round 6: one item's spans and relations, the model query's, from its fold)
    "item-state-timeline": ("item", '{panel: spans, query: {preset: item-state-timeline, item: {P}}} (the model query '
                                    '"all | item {P} | items | spans | as table": its moves, else its state field\'s '
                                    'changes, each with what moved it)'),
    "item-relations": ("item", '{panel: table, query: {preset: item-relations, item: {P}}, says: ["Waiting on {waiting '
                               'on}: not finished yet.", "Nothing it waits on is unfinished ({waits on})."], quiet: true} '
                               '(the model query "all | item {P} | items | relations | as table")'),
    # (round 6: bars' mark, one item against its peers: the model query's compare and placed after one item)
    "item-compare": ("item", '{panel: bars, title: How it compares, query: {model: "all | item {P} | items | compare | '
                             'as table"{B}}, draw: {category: state, range: [p50, p90], mark: took, format: duration, '
                             'columns: [{name: took, title: it}, p50, p90, {name: now, title: "", none: ""}], hover: "{state}: '
                             '{took}: p50 {p50}, p90 {p90}, over {stays} stays"}, quiet: true} (and its fields among its peers: '
                             '{panel: table, '
                             'title: Its fields among its peers, query: {model: "all | item {P} | items | placed | as '
                             'table"{B}}, draw: {columns: [{name: field, format: code}, placed]}, quiet: true})'),
    # (round 6: one item's summary, why and fields as documents of its row's readings and of its own fields: notes
    # and evidence as link pairs, a nested map as rows, a built-in's bookkeeping folded apart)
    "item-summary": ("item", '{panel: datasheet, title: Summary, query: {model: "all | item {P} | items | show notes, '
                             'belongs to, materialization, state, entered, expected done, expected by, expected why, events, '
                             'first, latest, last, on the diagrams, examples | as document"{B}}, draw: {'
                             'layout: row, columns: [{name: notes, title: ""}, {name: belongs to, title: ""}, {name: '
                             'materialization, format: link, to: materialization}, {name: state, text: "{state}, entered '
                             '{entered|ago}"}, {name: expected done, text: "{expected done|time} (90% by {expected '
                             'by|time})"}, {name: events, format: number}, {name: first, format: ago}, {name: latest, '
                             'text: "{latest}, {last|ago}"}, on the diagrams, examples]}}'),
    "item-why": ("item", '{panel: datasheet, title: "Why isn\'t this done?", query: {model: "all | item {P} | items | '
                         'show waiting, next, why, evidence | where waiting | as document"{B}}, '
                         'quiet: true} (why says why nothing holds it: done, it lives on, ergostat\'s own)'),
    "item-fields": ("item", '{panel: datasheet, title: Fields, query: {model: "all | item {P} | items | fields | as '
                            'document"{B}}, draw: {empty: "No fields: its events carry no data."}}'),
    # (round 6: each field's fold, description and from, and what its objects hold in words, in the schema's rows)
    "materialization-fields": ("materialization", '{panel: table, title: Its fields, query: {model: "all | materialization {P} | as '
                                        'schema"{B}}, draw: {columns: [{name: field, format: code}, type, {name: '
                                        'values, format: list, none: ""}, fold, {name: from, format: code, none: ""}, '
                                        'filled, {name: spread, format: histogram}, holds, {name: not its type, none: '
                                        '""}, {name: description, none: ""}], emphasis: key}}'),
    # (round 6: an item's name and latest event, its materialization's fields shown, a table's sizes and ... columns)
    "item-list": ("materialization", '{panel: table, title: Items, query: {model: "all | materialization {P} | items | show '
                                'id, name, state, its fields, entered, events, latest, last | as table"{B}}, draw: '
                                '{columns: [{name: id, title: item, format: link, to: item, text: ["{name}", "{id}"], aside: "{id}"}, '
                                'state, ..., {name: entered, title: entered its state, format: ago}, events, latest, '
                                '{name: last, format: ago}], page: 25, sizes: true, flex: id, sortable: true, search: '
                                'true, finished: hide, address: true}} (its state chosen: where state = $state after '
                                'items, with variables: {state: {values: none}} on its dashboard, set by its graph; '
                                'finished: show is no finished option)'),
    # (round 6: C3's durations (unit: s) and a band's label; a materialization's median took)
    "cycle-time": ("materialization", '{panel: time-chart, title: Its cycle time, query: [{id: took, sql: "' + CYCLE_TIME_SQL
                   + '", materialization: {P}, unit: s, name: took}, {id: median, model: "all | where kind = materialization and '
                   'name = {P} | show median took | as table"}], draw: {style: points, steps: 1000, band: {query: '
                   'median, label: median}, empty: "None finished in the window."}, says: {query: {model: "all | where kind = '
                   'materialization and name = {P} | show finished, median took | as table"}, text: ["{finished} finished in '
                   'the window; the median took {median took|duration}"]}}'),
    # (round 6: C8's draw: {text}, a document's own words, no query)
    "note": (None, '{panel: document, draw: {text: "..."}} (its Markdown its draw: text; a document with text asks no '
                   'query)'),
    # (round 6: one item's numbers and its events over its life, the model query's; C3's split: series, range: series)
    "item-field-chart": ("item", '{panel: time-chart, title: Its numbers over time, query: {model: "all | item {P} | '
                                 'items | numbers | as series"{B}}, draw: {split: series, range: series}, quiet: true} '
                                 '(one field: | where field = F after numbers)'),
    "item-events-histogram": ("item", '{panel: time-chart, title: "Its events over time, by kind", query: {model: '
                                      '"all | item {P} | items | buckets | as series"{B}}, draw: {stack: stacked, '
                                      'range: series}, says: {text: ["{sum(sum)} events, a bar each {step|duration}"]}, '
                                      'quiet: true}'),
    # (round 6: a state's stage, a materialization's finished in the window and the median they took, a real stack)
    "states": ("materialization", '{panel: time-chart, query: {model: "all | materialization {P} | states | show stage, items | '
                             'as series"}, draw: {style: stacked}, says: {query: {model: "all | where kind = '
                             'materialization and name = {P} | show finished, median took | as table"}, text: '
                             '["{finished} finished in the window, the median took {median took|duration}"]}} (each '
                             'state, not its stage: show items)'),
    "materialization-now": ("materialization", '{panel: time-chart, title: Now, query: {model: "all | materialization {P} | states | '
                                     'show stage, items | as series"}, draw: {style: stacked}, says: {query: '
                                     '{model: "all | where kind = materialization and name = {P} | show finished, finished '
                                     'states, median took, process map | as table"}, text: ["{finished} reached '
                                     '{finished states} in the window, the median took {median took|duration} · '
                                     '[process map]({process map})", "None reached {finished states} in the window · '
                                     '[process map]({process map})"]}}'),
    # (round 6: a materialization's title, its not finished and description as readings; a document's heading and columns)
    "materialization-summary": ("materialization", '{panel: datasheet, query: {model: "all | where kind = materialization and name = '
                                         '{P} | show name, title, id pattern, objects, not finished, system, '
                                         'description | as table"{B}}, draw: {heading: 2, name: name, '
                                         'under: description, columns: [{name: name, format: link, to: materialization, '
                                         'text: ["{title}", "{name}"]}, {name: id pattern, title: "", format: code}, '
                                         '{name: objects, title: items, format: number}, {name: not finished, format: '
                                         'number}, {name: system, title: "", format: link, to: system}]}} (heading: 1 '
                                         'when it is the page\'s own head)'),
    # (round 6: a table repeated by the materializations, each its own columns: its fields)
    "items-by-materialization": (None, '{panel: table, query: {model: "all | materialization $row | items | show id, name, state, its'
                                  ' fields, last | as table"}, repeat: {by: {sql: "select distinct materialization from '
                                  'item_list order by materialization"}}, draw: {columns: [{name: id, title: item, format: link,'
                                  ' to: item, text: ["{name}", "{id}"], aside: "{id}"}, state, ..., {name: last, format: ago}], page: 25, '
                                  "search: true, finished: hide}} (each materialization's own table, titled by its name; its "
                                  "search that materialization's)"),
    # (round 4: a goal's behaviour from the background's loop analysis, the attention list as rows)
    "goals": (None, '{panel: table, query: {model: "all | where kind = goal and scope = $system | show name, open '
                    'loop, state, why, keeps, value, how far, time off, back in, y over window, allowed lo, allowed hi, '
                    'behaviour, acted, urgency | sort urgency, name | as table"}, draw: {columns: [{name: name, title: '
                    'goal, format: link, to: goal}, {name: open loop}, {name: state}, {name: why}, {name: keeps}, '
                    '{name: value}, {name: how far}, {name: time off, format: share}, {name: back in, format: '
                    'duration}, {name: y over window, format: sparkline, range: [allowed lo, allowed hi]}, {name: '
                    'behaviour}, {name: acted}]}}'),
    "attention": (None, '{panel: table, query: {model: "$system | attention | where group != waiting | as table"}, '
                        'draw: {columns: [{name: word}, {name: link, title: what, format: link, to: path, text: '
                        '"{what}"}, {name: says}, {name: stops at link, title: where it stops, format: link, to: path, '
                        'text: "{stops at}"}, {name: acting}], group: [group], group_head: "{heading}"}} (what waits '
                        'for you: the decisions panel, or this table without where)'),
    # (round 6: what in the model counts a materialization, each with why, the model query's expand step counted)
    "materialization-model": ("materialization", '{panel: table, title: In the model, query: {model: "all | materialization {P} | '
                                       'counted | as table"{B}}, size: full, draw: {group: [kind], group_head: "{kind}", '
                                       'columns: [{name: link, title: part, format: link, to: path, text: "{name}"}, '
                                       '{name: why}, {name: state, title: "", none: ""}]}}'),
    # (round 6: a materialization's rate out and whether it is quiet, readings; a row repeated by materialization)
    "materializations": (None, '{panel: table, query: {model: "all | where kind = materialization and scope = $system | show '
                          'title, not finished, objects, arrivals, finished an hour, quiet | as table"}} (or a row '
                          'repeated by materialization, as the Overview draws them: {row: "{name}", repeat: {by: {model: '
                          '"... | show quiet | where not quiet | as table"}}, panels: a document of its readings, a '
                          'graph of all | where id = $row | moves, a stacked time-chart of its states by stage})'),
    # (round 6: what a system's work consumed, each consumer's and each line's, the model query's costs step)
    "costs": (None, '{panel: time-chart, title: AI spend, query: {model: "$system | costs | show spend | as series"}} '
                    '(and show cpu, show memory, each its own; the consumers: {panel: table, query: {model: "$system | '
                    'costs | first 8 | as table"}}; the day against its cap: a stat of $system | where kind = budget | show '
                    'name, spent, cap)'),
    # (round 6: a flow's rate as the model query's series where no sensor's series reads it: its items moving, its
    # valves' openings, its declared rate, its stock's changes, as the chart read it (series.rate), said how)
    "chart": (None, '{panel: time-chart, query: {model: "all | where kind in (stock, auxiliary) and scope = $system | '
                    'as series"}, draw: {nulls: connect}} (its flows: where kind = flow; its own parts: all | keep '
                    'stock.NAME, flow.NAME | as series; levels and rates are each their own pane)'),
    # (round 7: the record's events, a log of the event query, its filter kept in the address and how it was read
    # said; an item's AI sessions, the model query's item I | sessions, a transcript)
    "events": (None, '{panel: log, query: {events: "", system: $system}, draw: {fold: true, filter: [query, unexplained, '
                     'scope, remotes, runs], address: true, read: true}} (an item\'s AI sessions: {panel: transcript, '
                     'query: {model: "all | item $item | sessions | events | as log"}})'),
    # (round 7: what the process map makes of each materialization, the readings drawn, read since and capped)
    "diagram-materializations": (None, '{panel: table, views: [process], query: {model: "$system | where kind = materialization '
                                  'and drawn | show name, objects, drawn, process map, read since, capped | as '
                                  'table"}}'),
    # (2026-11-30, D9 for the owner's review: the query panel folded into the components, its chart family (form:) the
    # component that draws it, its queries the component's query: and its options its draw: (spec/query_panel.py))
    "query": (None, "{panel: time-chart, query: {promql: \"its query\"}} (or by its form: bars, stat, table, graph, "
                    "xy, frequency, distribution, heatmap or candlestick, its queries and options kept)"),
}


def instead(kind: str, x: dict) -> str:
    """The panel a deleted kind's use is written as now, with the panel's own materialization, item or goal (else the
    page's word for it: $materialization, $item, $goal)."""
    word, panel = DELETED[kind]
    if kind == "query":                               # (the component its form: draws it with, its queries and options)
        from .query_panel import as_component, flow
        return flow(as_component(x)) if isinstance(x.get("queries"), list) and x["queries"] else panel
    if kind == "chart":                               # (its own parts, or a system's stocks or its flows)
        refs = [x["refs"]] if isinstance(x.get("refs"), str) else x.get("refs")
        if isinstance(refs, list) and refs and all(isinstance(r, str) for r in refs):
            return f'{{panel: time-chart, query: {{model: "all | keep {", ".join(refs)} | as series"}}, draw: {{nulls: connect}}}}'
        if x.get("parts") == "flows":
            return '{panel: time-chart, query: {model: "all | where kind = flow and scope = $system | as series"}}'
    if kind == "events" and isinstance(x.get("sessions"), str) and x["sessions"].strip():   # (its AI sessions')
        who = x["sessions"] if x["sessions"].startswith("$") else f"'{x['sessions']}'"
        return f'{{panel: transcript, query: {{model: "all | item {who} | sessions | events | as log"}}, quiet: true}}'
    if word is None:                                 # (about no one part: the panel as it is)
        return panel
    v = x.get(word)
    if v is None and word == "materialization" and isinstance(x.get("materializations"), list) and x["materializations"]:
        v = x["materializations"][0]
    v = v if isinstance(v, str) and v.strip() else f"${word}"
    #                     (a model query's page word is sent beside its text: {B})
    return panel.replace("{P}", v).replace("{B}", f", {word}: {v}" if v.startswith("$") else "")


# ---- what each kind is, for the page's panel editor (GET /api/panel-kinds): one sentence on what it shows and how,
# and each option it takes: its type and what it does. tests/test_panel_kinds_schema.py checks every kind has both.
ABOUT = {
    "slice-picture": "Proposed: what a model query holds with no as: each held materialization's states as rows of "
                     "items, its fields' values, the parts held, the relations leaving it and the steps' trail; every "
                     "name a step.",
    "diagram": "One of the three diagrams (Dynamics, Blocks or Process) of the parts a model query selects "
               "(query: {model: \"$system | as dynamics\"}), as the Diagrams page draws it; reduced, to read at a "
               "cell's size.",
    "table": "A table of a query's rows, each column in the format chosen (a number, a duration, a bar, a histogram, a "
             "link, a rung...).",
    "stat": "Small tiles, one a row of a query's answer: its number large, its words under it, a link to its list.",
    "bars": "A bar a row of a query's answer, its length a measure, or a range (the median solid, the 90th "
            "percentile lighter), with the numbers said beside it.",
    "time-chart": "Behaviour over time, a query's series: each kind (levels, rates, counts) its own pane in ink, a "
                  "setpoint dashed, times marked; a goal's time response (r, y, e, u on one axis); or a control "
                  "chart with its natural process limits.",
    "spans": "Spans of time, a row of a query's answer each: from its start to its end (to now while open, outlined), "
             "in lanes or one band, a write a tick, the spans a column marks in full ink.",
    "document": "A text a query answers (its first row's column), drawn as Markdown, YAML, JSON, code or a log's "
                "end.",
    "datasheet": "One thing drawn by its attributes, each by its type and size: its head, its own words, short values "
                 "in a grid, maps with the same keys one table, long lists inline, its sections; or a "
                 "materialization's schema.",
    "log": "Events of the record, newest first, as an event query finds them (with an item, a system or a type "
           "narrowing it), runs of alike events folded; a filter bar; an item's history with what each event changed.",
    "graph": "Nodes and edges a query answers (a materialization's states and moves: materialization P | moves | as graph), "
             "laid out in layers, each node's measure in its box and each edge's count on it.",
    "transcript": "An AI session as the conversation it was: what was said as Markdown, each tool call a line that "
                  "opens to its input, a long result cut, thinking folded, each turn's tokens and cost beside it.",
    "xy": "One number against another: a scatter (a point a row, its trend), a phase portrait (one signal against "
          "another in time order) or a line whose X is a number.",
    "frequency": "How a loop responds by frequency: a Bode plot, a Nyquist plot, or a model's poles and zeros; where "
                 "coherence is low the estimate is shown as unreliable, never dropped.",
    "distribution": "How values spread: a histogram (its bins, a running total, a share) or a box plot (its whiskers, "
                    "outliers, a violin of the same values).",
    "heatmap": "Points counted into cells of X by a binned Y, a histogram's buckets over time, or a graph's matrix, "
               "its scale in a margin.",
    "candlestick": "Each bucket's open, high, low and close as a candle, a rise or a fall told by its fill, a count "
                   "pane under it.",
    "page-query": "The page's query: what the page is about, as a model query, in a one-line box at its top that grows "
             "with its lines; edited and said, it opens that page, else the Query page with it.",
    "decisions": "What waits on the owner, a decision a row of its query: what it would change (with its diff), the "
                 "evidence, who asks, how long it waited and buttons that say exactly what they do.",
}
# every option a kind may take (KINDS, and PANEL_KEYS every kind takes): its type for the editor's form, and what it
# does. Types: text, number, flag, list (comma-separated names), choice (one of CHOICES, or of the kind's own check's
# words; many when it is in LISTS), duration, name (of a part of the model: `$WORD` takes it from the page's address),
# data (edited by the kind's own editor: a query's queries).
OPTIONS: dict[str, tuple[str, str]] = {
    "name": ("text", "its name, its heading (a panel's own, required: docs/proposals/model-algebra.md 13)"),
    "kind": ("choice", "the kind of panel; a model query's is inferred from its as, so written only for SQL, PromQL, "
                       "a preset, or a kind its as cannot say"),
    "panel": ("choice", "the kind of panel (the old word for kind:, read for one release)"),
    "title": ("text", "its heading (the old word for name:, read for one release)"),
    "note": ("text", "a line under its heading"),
    "why": ("text", "why its query is written as it is, never drawn: SQL or PromQL where the model query cannot say it, "
                    "or a union beyond its page's slice (docs/proposals/model-algebra.md 12.8)"),
    "size": ("choice", "its width: a third, half, two thirds or the whole row"),
    "fit": ("flag", "as tall as what it shows, not the grid's fixed height"),
    "quiet": ("flag", "not drawn while it has nothing to say"),
    "none_is_answer": ("flag", "its empty words are its question's answer (nothing waits for you): an answer of none, "
                               "kept on the page; without it an empty panel has nothing to draw and the page leaves it "
                               "off (docs/SOLVER-RULES.md, the facts)"),
    "system": ("name", "the system it is about, and its subsystems ($system: the page's)"),
    "refs": ("list", "the stocks and flows charted, as stock.NAME or flow.NAME"),
    "points": ("number", "how many buckets the window is cut into"),
    "replay": ("flag", "with the model's replay of each over the window"),
    "fan": ("flag", "with the forecast's fan"),
    "parts": ("choice", "its stocks alone, or its flows alone"),
    "materialization": ("name", "the materialization ($materialization: the page's)"),
    "state": ("list", "only items in these states"),
    "n": ("number", "how many rows at most"),
    "goal": ("name", "the goal ($goal: the page's)"),
    "controls": ("flag", "with the Diagrams page's controls of its own (views, the system drawn, zoom, export)"),
    "compact": ("flag", "reduced: the same diagram with its flows or signals alone, without information links or "
                        "labels, and ergostat's own subsystems left out; pans and zooms like the whole one"),
    "agent": ("name", "the agent ($agent: the page's)"),
    "counts": ("flag", "with the number of items on each state and move"),
    "sort": ("text", "the field sorted by (-FIELD: descending)"),
    "item": ("name", "the item, by its id ($item: the page's)"),
    "field": ("text", "only this numeric field"),
    "views": ("choice", "drawn only beside these diagrams of the address"),
    "on": ("data", "what a click, a hover or a drag does: {click: link | beside | {set: VARIABLE, from: COLUMN}, "
                   "hover: detail, drag: window | {set: [FROM, TO]}}"),
    "axis": ("choice", "share: a time hovered is shown on every panel of the dashboard that shares its axis"),
    "repeat": ("data", "drawn once per row: row (of its own answer), $VARIABLE (each value chosen), or {by: QUERY} "
                       "(each row of that query, its first column $row)"),
    "live": ("flag", "a live tail: asked again every few seconds, the newest added as it comes"),
    "says": ("data", "words under its heading filled from its answer, in its note's place: a template ({column}, "
                     "{column|FORMAT}: number, duration, ago, time, clock, share; {#rows}), a list of them (the first "
                     "whose values the row holds is said; the note when none is), or {text, query: its own query (a "
                     "diagram's), from: a query id, row: first or last}"),
}
WORDS_AXIS = ("share",)
# a kind's own meaning of an option another kind takes too (an events panel's query is the event query's text; a
# component's, its SQL, PromQL or preset)
KIND_OPTIONS: dict[str, dict[str, tuple[str, str]]] = {k: {
    "query": ("data", "its query: {model: TEXT}, {sql: TEXT}, {promql: TEXT} or {preset: NAME, ...its words}, or a "
                      "list of them, each with an id"),
    "draw": ("data", "how it is drawn: its options (" + ", ".join(DRAW[k]) + ")")} for k in COMPONENTS}
KIND_OPTIONS["diagram"] = {"query": ("data", "its model query: {model: TEXT} (docs/bible/proposals/model-query.md), "
                                             "like {model: \"$system | drop where internal | as dynamics\"}"),
                           "draw": ("data", "how the diagram is drawn: its options (" + ", ".join(DRAW["diagram"])
                                    + ")")}


# a row of a dashboard's panels (``panels: - row: TITLE``, ROW_KEYS): its keys for the editor, as a kind's options
ROW_ABOUT = ("A titled group of the dashboard's panels that folds and unfolds by its title, drawn once, or once per "
             "row of a query or value of a variable, each copy's panels reading $row.")
ROW_OPTIONS: dict[str, tuple[str, str]] = {
    "row": ("text", "its title: words, or a template of its repeat's columns ({name}, {column|FORMAT})"),
    "repeat": ("data", "drawn once per row of a query ({by: QUERY}: its first column each copy's $row, its columns "
                       "the title's and its panels' words) or per value of a variable ($VARIABLE)"),
    "collapsed": ("flag", "folded until a viewer opens it (each viewer's fold is remembered in their browser): true, "
                          "or $VARIABLE, folded while the address chooses that variable (a list filtered to a state)"),
    "panels": ("data", "its panels, each {panel: KIND, ...}; never a row (rows don't nest)"),
}


def option_of(kind: str, k: str) -> tuple[str, str]:
    """An option's type and what it does, for this kind (its own meaning first)."""
    return KIND_OPTIONS.get(kind, {}).get(k) or OPTIONS[k]
WORDS = {"size": ("s", "m", "l", "full"), "axis": WORDS_AXIS}

# ---- the behaviours (the component sheets' vocabulary, approved by the owner 2026-11-29): what a panel does when used.
# ``on:`` EVENT → what it does: B1 link (a row's page, built by the page from its kind and id: lib/hrefs.ts), B2
# {set: VARIABLE, from: COLUMN} (the dashboard's variable set to the clicked row's column; panels reading it ask again;
# a second click clears it), B3 beside (the row opened in the side panel), B4 window (a drag across time sets the
# page's window), B10 detail (what a hover says). ``axis: share`` (B5), ``repeat:`` (B9), ``live: true`` (B11).
ON_EVENTS = {"click": ("link", "beside", "set"), "hover": ("detail",), "drag": ("window", "set")}
CLICKED = {"table", "stat", "bars", "spans", "diagram", "time-chart", "datasheet"}   # the components a click on a row, a
#                                     tile, a bar, a span, a process map's state, a series' name or a schema's field is for
DRAGGED = {"spans", "time-chart"}                # a time axis a drag can brush
HOVERED = {*COMPONENTS, "diagram"}
SHARED_AXIS = {"spans", "time-chart"}            # a time axis a crosshair is shown on
LIVE = {"table", "log", "transcript"}                     # a live tail: a log, a table, a transcript
MOST_REPEATS = MOST                                       # copies of a repeated panel drawn, at most
# ``variables:`` NAME → {values, default, title}: chosen in the dashboard's top row (values: a query of its names, a
# list of them written out, or none: set only by a panel's click) and kept in the address (var-NAME=VALUE). A query reads one as SQL's bound
# :NAME, PromQL's $NAME (written in escaped) and the event query's $NAME (a value of its parse): never text spliced
VARIABLE = __import__("re").compile(r"[a-z][a-z0-9_]{0,63}\Z")
VARIABLE_KEYS = {"values", "default", "title"}
# names a variable cannot take: the window's and the system's (the header's), a repeated copy's $row and a list's
# :n :offset :q :sort (B8), each the page's own
MOMENT = "at"                  # B4's $at: a click on a span sets the page's moment (at=), stepping through the rows' times
MOMENT_PANELS = ("spans",)
NOT_VARIABLES = {"since", "until", "step", "window", "system", "row", "n", "offset", "q", "sort", "finished", "at"}
DEFAULTS_WORDS = ("all", "latest", "first", "none")       # every value; the first its values (or a panel) offers (first: the
#                                                         same, said as a list's first row: the one waiting longest); none
MOST_LISTED = 50                                          # a variable's values written out, at most
MOST_VARIABLES = 8                                        # (query/parse.py MOST_VARS: a query is sent at most so many)


def take(doc, data: Map, defaults: dict) -> None:
    """At load: each dashboard of this file, named SYSTEM.NAME when the file's ``defaults:`` sets a system."""
    body = data["dashboards"]
    if not isinstance(body, dict):
        doc.problems.append(Problem("error", "dashboards: must be a map, each dashboard keyed by its name",
                                    data.at("dashboards"), "not-a-map"))
        return
    for name, entry in body.items():
        w = body.at(name)
        own = entry.get("system") if isinstance(entry, dict) else None
        if own is not None and (not isinstance(own, str) or not NAME.match(own)):
            doc.problems.append(Problem("error", f"dashboard {name}.system: a system's name", w, "bad-name"))
            continue
        system = own or defaults.get("system")
        if not isinstance(name, str) or not NAME.match(name):
            doc.problems.append(Problem("error", f"dashboard {name}: a name is lowercase letters, digits and -, starting "
                                        "with a letter", w, "bad-name"))
            continue
        full = f"{system}.{name}" if system else name
        if full in RESERVED:
            doc.problems.append(Problem("error", f"dashboard {full}: /{full} is the server's own address; name this one "
                                        "otherwise", w, "bad-name"))
            continue
        if full == "default":
            doc.problems.append(Problem("error", "dashboard default: is the model's own (each top system's measures and "
                                        "goals); name this one otherwise", w, "bad-name"))
            continue
        if full in doc.dashboards:
            doc.problems.append(Problem("error", f"dashboard {full} is defined twice: here and at {doc.dashboards[full][1]}",
                                        w, "defined-twice", f"dashboard.{full}"))
            continue
        doc.dashboards[full] = (entry, w, system)


def names(v) -> list | None:
    if isinstance(v, str):
        return [x.strip() for x in v.split(",") if x.strip()]
    if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
        return [str(x) for x in v]
    return None


def check(c, spec, exists) -> None:
    """At compile, once every part is read: each dashboard's keys, caps and references (``exists``: the compiler's
    own check of a reference, as ``show:``'s), those under ``dashboards:`` and each materialization's own; and the
    project's ``page-design:``, one of DESIGNS."""
    spec.page_design = _page_design(c)
    spec.page_solver = _page_solver(c)
    spec.pages = _pages(c, spec, exists)
    for name, (m, w, system) in c.doc.dashboards.items():
        what = f"dashboard {name}"
        if not isinstance(m, dict):
            c.err(f"{what}: a map of its keys (title, description, window, panels)", w, "not-a-map")
            continue
        # (`layout: solve` was the page solver's switch while it was a prototype: every page is laid out by the solver
        # now (the owner, 2026-12-06), so the key is read as nothing and said once, never an error that stops a model)
        c.keys(m, DASHBOARD_KEYS | {"layout"}, what)
        if "layout" in m:
            c.problems.append(Problem("finding", f"{what}.layout: every page is laid out by the page solver now "
                                      "(2026-12-06), its rows, sizes and order the preferences it weighs: remove it",
                                      m.at("layout"), "removed-key", ""))
        nav = _nav(c, m, what)
        page = m.get("page")
        if isinstance(page, str) and page in BUILTIN and page not in PAGES:
            c.err(f"{what}.page: {page} is drawn by the dashboard named {page}: name this one {page} to draw it at "
                  f"/{page}", m.at("page"), "bad-dashboard")
            page = None
        elif page is not None and (not isinstance(page, str) or page not in PAGES):
            c.err(f"{what}.page: one of {', '.join(PAGES)} (every agent's, goal's, item's or materialization's page)", m.at("page"),
                  "bad-dashboard")
            page = None
        elif page is not None and nav is not None:
            c.err(f"{what}.nav: a dashboard in place of a page is reached by that page's own link", m.at("nav"),
                  "bad-dashboard")
            nav = None
        binds = PAGES[page] if page in PAGES else ()  # its panels read as that page's, though the page is taken
        if not binds and name.rsplit(".", 1)[-1] in spec.items:   # named as a materialization: its page, its $materialization it
            binds = ("materialization",)
        binds = (*binds, "system")                        # every dashboard: the system it is drawn in
        if page is not None and (other := next((x for x in spec.dashboards.values() if x.page == page), None)):
            c.err(f"{what}.page: the {page} page is drawn by dashboard {other.name} already", m.at("page"),
                  "defined-twice", f"dashboard.{other.name}")
            page = None
        d = _dashboard(c, spec, exists, name, m, w, what, binds)
        d.system, d.nav, d.page = system, nav, page
        spec.dashboards[name] = d
    system_view_note(c)
    for name, m in (c.doc.sections.get("materializations") or {}).items():
        if name not in spec.items or not isinstance(m, dict) or m.get("dashboards") is None:
            continue
        own = m["dashboards"]
        what = f"materialization {name}.dashboards"
        if not isinstance(own, dict):
            c.err(f"{what}: a map of list: (drawn at /{name}) and show: (each of its items)", m.at("dashboards"),
                  "not-a-map")
            continue
        c.keys(own, {*MATERIALIZATION_DASHBOARDS, "items", "kinds"}, what)
        _own(c, spec, exists, name, own, m.at("dashboards"), what)


def system_view_note(c) -> None:
    """One finding for every owner panel whose model query starts with a system and filters nothing by ``scope`` or
    ``in``: since 2026-12-01 (docs/proposals/hierarchical-views.md, phase 2) a system's start is its view (what it
    contains and a row or box per child), no longer every part at every depth; ``all | where in NAME`` keeps the old
    answer."""
    from .load import Problem
    got = c.__dict__.pop("view_starts", [])
    if not got:
        return
    said = "; ".join(what for what, _ in got[:5]) + (f" and {len(got) - 5} more" if len(got) > 5 else "")
    c.problems.append(Problem(
        "finding", f"{len(got)} panel{'s' if len(got) != 1 else ''} start{'s' if len(got) == 1 else ''} with a system "
        f"({said}): a system's start is now its view, what it contains and one row or box per subsystem, not every part "
        "inside it at every depth; all | where in NAME is every depth", got[0][1], "system-start-view"))


def _own(c, spec, exists, name: str, own, w0, what: str) -> None:
    """A materialization's own pages (its ``dashboards:``, or a built-in's ``pages: P:``): ``list`` and ``show`` (each a
    dashboard named P.ROLE), ``kinds:`` (the page of every item of a kind) and ``items:`` (one item's own page)."""
    at = lambda k: own.at(k) if isinstance(own, Map) else w0      # noqa: E731
    if own.get("items") is not None:
        _items(c, spec, exists, name, own["items"], at("items"), f"{what}.items")
    if own.get("kinds") is not None:
        _items(c, spec, exists, name, own["kinds"], at("kinds"), f"{what}.kinds", kinds=True)
    for role, binds in MATERIALIZATION_DASHBOARDS.items():
        x = own.get(role)
        if x is None:
            continue
        w, full = at(role), f"{name}.{role}"
        if not isinstance(x, dict):
            c.err(f"{what}.{role}: a map of its keys (title, description, window, panels)", w, "not-a-map")
            continue
        if full in spec.dashboards:
            c.err(f"{what}.{role}: dashboard {full} is defined twice: here and at {spec.dashboards[full].where}", w,
                  "defined-twice", f"dashboard.{full}")
            continue
        c.keys(x, OWN_KEYS, f"{what}.{role}")
        d = _dashboard(c, spec, exists, full, x, w, f"{what}.{role}", (*binds, "system"))
        d.system, d.materialization, d.role = spec.items[name].system, name, role
        spec.dashboards[full] = d


def _page_solver(c) -> dict | None:
    """``page-solver:``: the page constraint model's thresholds and rule families (docs/solver/THRESHOLDS.md), each a
    setting the owner tunes; checked here without the solver (layout/z3page.py imports z3 only when solving)."""
    v = getattr(c.doc, "page_solver", None)
    if v is None:
        return None
    from ..layout.z3page import check_setting
    bad = check_setting(v)
    for b in bad:
        c.err(b, c.doc.page_solver_at, "bad-page-solver")
    return None if bad else dict(v)


def _page_design(c) -> str:
    """``page-design:``: the set of built-in default dashboards drawn unless a viewer chooses another ("" unset)."""
    v = getattr(c.doc, "page_design", None)
    if v is None:
        return ""
    if isinstance(v, str) and v in REMOVED_DESIGNS:
        c.problems.append(Problem("finding", f"page-design: {v} was removed (2026-12-05): ergostat has one set of default "
                                  "pages, current, drawn here; take the line out", c.doc.page_design_at,
                                  "removed-page-design", ""))
        return ""
    if not isinstance(v, str) or v not in DESIGNS:
        c.err(f"page-design: one of {', '.join(DESIGNS)} (the set of default dashboards the page draws; "
              f"{v!r} is not one)", c.doc.page_design_at, "bad-page-design")
        return ""
    return v


def _pages(c, spec, exists) -> dict:
    """``pages:``: the project's own default pages (main file only), each a dashboard written as a materialization's own is
    (no nav or page: it is drawn at that page's own addresses), its panels reading that page's words."""
    v = getattr(c.doc, "pages", None)
    if v is None:
        return {}
    if not isinstance(v, dict):
        c.err(f"pages: a map of ergostat's pages ({', '.join(PAGE_KINDS)}), each a dashboard", c.doc.pages_at,
              "not-a-map")
        return {}
    out = {}
    for kind, m in v.items():
        w, what = v.at(kind) if isinstance(v, Map) else c.doc.pages_at, f"pages.{kind}"
        if isinstance(kind, str) and kind.startswith("ergostat.") and kind in spec.items:   # a built-in materialization's
            if not isinstance(m, dict):                                                   # items' pages
                c.err(f"{what}: a map with show: (every item's page), kinds: (every item of a kind's, by the kind) "
                      "and items: (each item's own page, by its key)", w, "not-a-map")
                continue
            c.keys(m, {*MATERIALIZATION_DASHBOARDS, "items", "kinds"}, what)
            _own(c, spec, exists, kind, m, w, what)
            continue
        if kind not in PAGE_KINDS:
            c.err(f"{what}: not one of ergostat's pages ({', '.join(PAGE_KINDS)})", w, "bad-dashboard")
            continue
        if not isinstance(m, dict):
            c.err(f"{what}: a map of its keys (title, description, window, variables, panels)", w, "not-a-map")
            continue
        c.keys(m, OWN_KEYS, what)
        out[kind] = _dashboard(c, spec, exists, what, m, w, what, (*PAGE_KINDS[kind], "system"))
    return out


def item_key(k) -> str:
    """An item's key as the YAML holds it (``1:`` reads as a number): the address's REST."""
    return k if isinstance(k, str) else str(k).lower() if isinstance(k, bool) else str(k)


def _items(c, spec, exists, materialization: str, v, w, what: str, kinds: bool = False) -> None:
    """``items:``: one item's own page each, by the item's key (``/P/KEY``), checked as the materialization's show: is.
    An agent or a goal the model no longer has is a warning (items come and go; the record's are ``check``'s,
    cli/spec_cmds.py ``item_pages_gone``). ``kinds``: ``kinds:``, the page of every item of a kind each, by the kind
    (its items' keys' first part: ``/P/KIND/REST``, an Inbox entry's ``change``), drawn under an item's own."""
    if not isinstance(v, dict):
        c.err(f"{what}: a map of " + ("the page of every item of a kind, by the kind" if kinds
                                      else "each item's own page, by its key"), w, "not-a-map")
        return
    binds = (*ITEM_BINDS.get(materialization, ("item", "materialization")), "system")
    if kinds:
        for k, m in v.items():
            key, at = item_key(k), v.at(k) if isinstance(v, Map) else w
            if not isinstance(m, dict) or not key or "/" in key:
                c.err(f"{what}.{key}: a kind (its items' keys' first part, without a /), a map of its keys (title, "
                      "description, window, variables, panels)", at, "not-a-map")
                continue
            c.keys(m, OWN_KEYS, f"{what}.{key}")
            d = _dashboard(c, spec, exists, f"{materialization}.kinds.{key}", m, at, f"{what}.{key}", binds)
            d.system, d.materialization, d.role = getattr(spec.items.get(materialization), "system", None), materialization, "kind"
            spec.kind_pages.setdefault(materialization, {})[key] = d
        return
    held = {"ergostat.agent": spec.agents, "ergostat.goal": spec.goals}.get(materialization)
    for k, m in v.items():
        key = item_key(k)
        at = v.at(k) if isinstance(v, Map) else w
        if not isinstance(m, dict):
            c.err(f"{what}.{key}: a map of its keys (title, description, window, variables, panels)", at, "not-a-map")
            continue
        c.keys(m, OWN_KEYS, f"{what}.{key}")
        d = _dashboard(c, spec, exists, f"{materialization}.items.{key}", m, at, f"{what}.{key}", binds)
        d.system, d.materialization, d.role = getattr(spec.items.get(materialization), "system", None), materialization, "item"
        spec.item_pages.setdefault(materialization, {})[key] = d
        if held is not None and key not in held:
            c.problems.append(Problem("finding", f"{what}.{key}: the model has no {materialization.split('.')[-1]} {key} now: "
                                      "this page is drawn for nobody (take it out, or keep it for when it is back)",
                                      at, "item-page-gone", f"dashboard.{materialization}.items.{key}"))


def _dashboard(c, spec, exists, name: str, m, w, what: str, binds: tuple) -> Dashboard:
    """One dashboard's words, window and panels, checked (``binds``: the address's words its panels may write
    ``$WORD`` for)."""
    _words(c, m, ("title", "description"), what)
    window = None
    if m.get("window") is not None:
        try:
            window = parse_duration(m["window"], f"{what}.window")
        except (DurationError, OverflowError, ValueError) as e:
            c.err(f"{e} (like 1h, 1d, 7d)", m.at("window"), "bad-duration")
        if window is not None and not math.isfinite(window):
            c.err(f"{what}.window: {m['window']!r} is not a duration (like 1h, 1d, 7d)", m.at("window"), "bad-duration")
            window = None
        if window is not None and window > spec.keep:
            c.err(f"{what}.window: longer than keep: ({spec.keep / 86400:g}d): the record holds no more", m.at("window"),
                  "bad-dashboard")
            window = None
    panels = m.get("panels")
    if not isinstance(panels, list) or not panels:
        c.err(f"{what}.panels: a list of panels, each {{panel: KIND, ...}}, or rows of them ({{row: TITLE, panels: "
              "[...]}})", m.at("panels") or w, "bad-dashboard")
        panels = []
    # (the page's query asks nothing: its text is the page's address, so it is not one of the queries the cap bounds)
    count = sum(len(x["panels"]) if _is_row(x) and isinstance(x.get("panels"), list)
                else 0 if isinstance(x, dict) and (x.get("kind") or x.get("panel")) == "page-query" else 1 for x in panels)
    if count > MOST:
        c.err(f"{what}.panels: {count} panels; at most {MOST}", m.at("panels"), "bad-dashboard")
        panels = []
    d = Dashboard(name, str(m.get("title") or ""), str(m.get("description") or ""), window, where=w)
    if m.get("density") is not None:                 # (compact: its panels packed close, as a part's detail draws them)
        if m.get("density") != "compact":
            c.err(f"{what}.density: compact (its panels packed close, less margin and padding), or left out",
                  m.at("density") or w, "bad-dashboard")
        else:
            d.density = "compact"
    d.variables = _variables(c, m, what, binds)
    for i, x in enumerate(panels):
        if _is_row(x):
            d.panels.extend(_row(c, spec, exists, x, f"{what}.panels[{i}]", m.at("panels"), binds, d, len(d.panels))
                            or ())
            continue
        got = _panel(c, spec, exists, x, f"{what}.panels[{i}]", m.at("panels"), binds, d.variables)
        if got is not None:
            d.panels.append(got)
    _off_slice(c, d, _page_of(name, m, binds), what)
    _dialogs(c, m, _page_of(name, m, binds), what)
    _dependencies(c, m, panels, d.variables, what)
    return d


_READ = re.compile(r"\$([A-Za-z_][A-Za-z0-9_-]*)")


def _sets_of(x) -> list[str]:
    """The variables a panel's gestures set: a click's ``{set: NAME}``, a drag's ``{set: [FROM, TO]}``."""
    on = x.get("on") if isinstance(x, dict) else None
    out: list[str] = []
    for does in (on.values() if isinstance(on, dict) else ()):
        v = does.get("set") if isinstance(does, dict) else None
        out += [str(n) for n in (v if isinstance(v, list) else [v]) if isinstance(n, str)]
    return out


def _reads_of(x, names) -> list[str]:
    """The variables of the dashboard (``names``) a panel's queries read (``$NAME`` in a query's text)."""
    q = x.get("query", x.get("queries")) if isinstance(x, dict) else None
    texts = []
    for e in (q if isinstance(q, list) else [q]):
        if isinstance(e, dict):
            texts += [str(e[k]) for k in ("model", "sql", "promql", "events", "text") if isinstance(e.get(k), str)]
        elif isinstance(e, str):
            texts.append(e)
    got = {m for t in texts for m in _READ.findall(t)} | {m for t in texts for m in re.findall(r"(?<![:\w]):(\w+)", t)}
    return [n for n in names if n in got]


def _dependencies(c, m, panels: list, variables: dict, what: str) -> None:
    """A panel that sets a variable and the panels that read it (story 20's prototype; the design panel's round 3):
    one writer per name (a variable the top row lists is written at the top); a panel reads only names written above
    it (row, then column), so no cycle can be written; no panel reads a name it writes (a brush never filters its
    own chart)."""
    flat = [y for x in panels for y in ((x.get("panels") or []) if _is_row(x) else [x]) if isinstance(y, dict)]
    names = list(variables)
    writer: dict[str, int] = {}
    said = lambda i: repr(name_of(flat[i]) or f"panel {i + 1}")    # noqa: E731
    for i, x in enumerate(flat):
        for n in _sets_of(x):
            if n in writer and writer[n] != i:
                c.err(f"{what}: {n} is set by two panels, {said(writer[n])} and {said(i)}: one writer per name",
                      m.at("panels"), "bad-dashboard")
            elif n in variables and variables[n].get("values") is not None:
                c.err(f"{what}: {n} is chosen in the top row and set by panel {said(i)}: one writer per name",
                      m.at("panels"), "bad-dashboard")
            writer.setdefault(n, i)
    for i, x in enumerate(flat):
        own = set(_sets_of(x))
        for n in _reads_of(x, names):
            if n in own:
                c.err(f"{what}: panel {said(i)} reads ${n}, which it sets itself: a panel never filters by its own "
                      "choice", m.at("panels"), "bad-dashboard")
            elif n in writer and writer[n] > i:
                c.err(f"{what}: panel {said(i)} reads ${n}, set by {said(writer[n])} below it: a panel reads only "
                      "what is chosen above it", m.at("panels"), "bad-dashboard")


DESIGNS_DIR = Path(__file__).resolve().parent.parent / "web" / "ui" / "src" / "lib" / "designs"
_DESIGN_IDS: dict[str, set] | None = None


def design_panel_ids() -> dict[str, set]:
    """The panel ids of each page of one thing in the page designs (web/ui/src/lib/designs: current.json, v1 to v5),
    by page (agent, goal, item: an item's page and each materialization's own item page; session): what a dialog's
    ``beside: ID`` may name. Empty where the designs are not shipped."""
    global _DESIGN_IDS
    if _DESIGN_IDS is None:
        out: dict[str, set] = {"agent": set(), "goal": set(), "item": set()}

        def ids(panels) -> set:
            got = set()
            for x in panels or ():
                if isinstance(x, dict) and isinstance(x.get("panels"), list) and "row" in x:
                    got |= ids(x["panels"])
                elif isinstance(x, dict) and isinstance(x.get("id"), str):
                    got.add(x["id"])
            return got
        for f in sorted(DESIGNS_DIR.glob("*.json")) if DESIGNS_DIR.is_dir() else ():
            try:
                s = json.loads(f.read_text())
            except (OSError, ValueError):
                continue
            for page, d in (s.get("pages") or {}).items():
                key = "item" if page == "session" else page
                if key in out and isinstance(d, dict):
                    out[key] |= ids(d.get("panels"))
            for d in (s.get("items") or {}).values():
                if isinstance(d, dict):
                    out["item"] |= ids(d.get("panels"))
        _DESIGN_IDS = out
    return _DESIGN_IDS


def _dialogs(c, m, page: str | None, what: str) -> None:
    """B3 with a panel (the Bible's dialogs): each ``beside: ID`` (a table column's, a click's ``{beside: ID}``) names a
    panel of the page its row goes to (an item's page; a column ``to: agent`` or ``goal``, that page's) that a page
    design has, and never one on the page it is opened from (that is a missing variable, B2, not a dialog)."""
    if not isinstance(m, dict) or not isinstance(m.get("panels"), list):
        return
    flat = [y for x in m["panels"] for y in (x["panels"] if _is_row(x) and isinstance(x.get("panels"), list) else [x])]
    known = design_panel_ids()
    for i, x in enumerate(flat):
        if not isinstance(x, dict):
            continue
        refs = []
        on = x.get("on")
        if isinstance(on, dict) and isinstance(on.get("click"), dict) and isinstance(on["click"].get("beside"), str):
            refs.append(("on.click.beside", on["click"]["beside"], "item"))
        draw = x.get("draw")
        for col in (draw.get("columns") or []) if isinstance(draw, dict) and isinstance(draw.get("columns"), list) else []:
            if isinstance(col, dict) and "beside" in col:
                to = col.get("to") if col.get("to") in ("agent", "goal") else "item"
                if not isinstance(col["beside"], str) or not col["beside"].strip():
                    c.err(f"{what}.panels: panel {name_of(x) or i + 1!r}, column {col.get('name')!r}: beside: the id of "
                          "a panel of the row's page", m.at("panels"), "bad-dashboard")
                    continue
                refs.append((f"column {col.get('name')!r} beside", col["beside"], to))
        for where, pid, target in refs:
            if target == page:
                c.err(f"{what}.panels: panel {name_of(x) or i + 1!r}, {where}: {pid!r} would be a dialog of a panel of "
                      f"the {page} page it is opened from: a missing variable (B2), never a dialog", m.at("panels"),
                      "bad-dashboard")
            elif known.get(target) and pid not in known[target]:
                c.err(f"{what}.panels: panel {name_of(x) or i + 1!r}, {where}: no {target} page has a panel {pid!r} "
                      f"(its panels: {', '.join(sorted(known[target]))})", m.at("panels"), "bad-dashboard")


def _page_of(name: str, m, binds: tuple) -> str | None:
    """The page a dashboard is drawn as (its ``page:``, a system's page by its name, a materialization's list or item page by
    the words it binds); None for a dashboard of its own (/d/NAME), whose slice is its system's."""
    page = m.get("page") if isinstance(m, dict) else None
    if isinstance(page, str) and page in PAGE_KINDS:
        return page
    last = name.rsplit(".", 1)[-1]
    if last in PAGE_KINDS:
        return last
    return "item" if "item" in binds else "materialization" if "materialization" in binds else None


def _off_slice(c, d: Dashboard, page: str | None, what: str) -> None:
    """A page's panel whose model query is not derived from its page's slice (docs/proposals/model-algebra.md 12.8):
    a note naming what it reads instead (a page wandering off its topic, or a union not said: write it as one,
    ``($slice; …) | …``). A panel from ``$slice``, a union holding it, or the page's slice written out says nothing; nor
    does one whose ``why:`` says why it reads beyond its page (a stated choice, not a finding)."""
    if page is None:
        return
    from ..modelquery.slices import derivation
    from .load import Problem
    for i, p in enumerate(d.panels):
        if p.why:
            continue
        q = p.params.get("query")
        for e in (q if isinstance(q, list) else [q]):
            if not (isinstance(e, dict) and isinstance(e.get("model"), str)):
                continue
            verdict, why = derivation(e["model"], page)
            if verdict == "off":
                c.problems.append(Problem("note", f"{what}: panel {p.title or i + 1!r} is not derived from its page's "
                                          f"slice: {why} (12.8: a union with it is written ($slice; …) | …)",
                                          p.where or d.where, "off-slice", f"dashboard.{d.name}"))


def _is_row(x) -> bool:
    """Whether an entry of a dashboard's panels is a row of them (``row:``, no ``panel:`` or ``kind:``)."""
    return isinstance(x, dict) and "row" in x and "panel" not in x and "kind" not in x


def _variables(c, m, what: str, binds: tuple) -> dict:
    """``variables:``: each one's name (a word SQL can bind), where its values come from (``values:`` a query of one
    column, ``none``: set only by a panel's click) and its default (all, latest, first, none, or a value), checked."""
    v = m.get("variables")
    if v is None:
        return {}
    w = m.at("variables") if isinstance(m, Map) else None
    if not isinstance(v, dict):
        c.err(f"{what}.variables: a map, each variable by its name: {{values: {{sql: ...}} | none, default: all | "
              "latest | first | none | VALUE}", w, "not-a-map")
        return {}
    if len(v) > MOST_VARIABLES:
        c.err(f"{what}.variables: {len(v)} variables; at most {MOST_VARIABLES} (a query is sent no more)", w,
              "bad-dashboard")
        return {}
    out = {}
    for name, x in v.items():
        at = f"{what}.variables.{name}"
        if not isinstance(name, str) or not VARIABLE.match(name):
            c.err(f"{at}: a variable's name is lowercase letters, digits and _, starting with a letter (SQL binds it as "
                  ":NAME)", w, "bad-name")
            continue
        if name in NOT_VARIABLES:
            c.err(f"{at}: {name} is the page's own ({', '.join(sorted(NOT_VARIABLES))}: the window, the system, a "
                  "repeated copy's row and a list's paging); name it otherwise", w, "bad-name")
            continue
        if x is None:
            x = {}
        if not isinstance(x, dict):
            c.err(f"{at}: a map of values: and default:", w, "not-a-map")
            continue
        if extra := sorted(set(x) - VARIABLE_KEYS):
            c.err(f"{at}: {extra[0]!r} is not a key of a variable ({', '.join(sorted(VARIABLE_KEYS))})", w,
                  "bad-dashboard")
            continue
        values = x.get("values", "none")
        if values in (None, "none"):
            values = None
        elif isinstance(values, list):               # (its values written out: the words are the configuration's)
            if not values or len(values) > MOST_LISTED or not all(
                    isinstance(x, str | int | float) and not isinstance(x, bool) and str(x).strip() for x in values):
                c.err(f"{at}.values: a list of 1 to {MOST_LISTED} words or numbers ([itself, sessions, runs])", w,
                      "bad-dashboard")
                continue
            values = [str(x) for x in values]
        elif not _values_query(values):
            c.err(f"{at}.values: none (set by a panel's click: on: {{click: {{set: {name}, from: COLUMN}}}}), a list "
                  "of its values written out ([itself, sessions, runs]), or a query of its values: {sql: SELECT one "
                  "column} or {promql: label_values(selector, label)}", w, "bad-dashboard")
            continue
        default = x.get("default", "none")
        if not isinstance(default, str | int | float) or isinstance(default, bool) or not str(default).strip():
            c.err(f"{at}.default: all, latest, first, none, or a value", w, "bad-dashboard")
            continue
        default = str(default)
        if default == "all" and values is None:
            c.err(f"{at}.default: all is every value its values: query lists, and it has none (values: none)", w,
                  "bad-dashboard")
            continue
        title = x.get("title")
        if title is not None and (not isinstance(title, str) or not title.strip()):
            c.err(f"{at}.title: text", w, "bad-dashboard")
            continue
        out[name] = {"values": values, "default": default, **({"title": title} if title else {})}
    return out


def _values_query(v) -> bool:
    """Whether a variable's ``values:`` is one query its values are asked by: SQL text, or PromQL's label_values."""
    from ..datasources import _LABEL_VALUES
    if not isinstance(v, dict) or len(v) != 1:
        return False
    (k, text), = v.items()
    if not isinstance(text, str) or not text.strip():
        return False
    return k == "sql" or (k == "promql" and _LABEL_VALUES.match(text) is not None)


def _behaviours(c, kind: str, x, at, what: str, variables: dict) -> dict | None:
    """A panel's ``on:``, ``axis:``, ``repeat:`` and ``live:``, each checked against what the kind can do; the words
    kept as written (None: one is wrong, said at its line)."""
    out: dict = {}
    ok = True
    on = x.get("on")
    if on is not None:
        if not isinstance(on, dict) or not on:
            c.err(f"{what}.on: a map of what each use does: {{click: link | beside | {{beside: ID}} | {{set: VARIABLE, "
                  "from: COLUMN}}, hover: detail, drag: window}", at("on"), "bad-dashboard")
            return None
        for ev, does in on.items():
            if ev not in ON_EVENTS:
                c.err(f"{what}.on: {ev!r} is not a use (click, hover, drag)", at("on"), "bad-dashboard")
                ok = False
                continue
            takes = {"click": CLICKED, "drag": DRAGGED, "hover": HOVERED}[ev]
            if kind not in takes:
                c.err(f"{what}.on.{ev}: a {kind} panel has nothing to {ev} (a {ev} is for {', '.join(sorted(takes))})",
                      at("on"), "bad-dashboard")
                ok = False
                continue
            word = ("beside" if ev == "click" and set(does) == {"beside"} else "set") if isinstance(does, dict) else does
            if word == "beside" and isinstance(does, dict):     # B3 with a panel: checked with its page (_dialogs)
                if not isinstance(does["beside"], str) or not does["beside"].strip():
                    c.err(f"{what}.on.{ev}: {{beside: ID}}: the id of the panel of the row's page opened beside",
                          at("on"), "bad-dashboard")
                    ok = False
                continue
            if word not in ON_EVENTS[ev]:
                c.err(f"{what}.on.{ev}: one of {' | '.join(w if w != 'set' else '{set: VARIABLE, from: COLUMN}' for w in ON_EVENTS[ev])}",
                      at("on"), "bad-dashboard")
                ok = False
                continue
            if word == "set" and ev == "drag":       # B4, set: the range brushed, two variables (story 20, a prototype)
                two = does.get("set")
                if set(does) != {"set"} or not isinstance(two, list) or len(two) != 2 or not all(
                        isinstance(v, str) and v.strip() for v in two):
                    c.err(f"{what}.on.drag: {{set: [FROM, TO]}}: the two variables the range brushed sets, its start "
                          "and its end", at("on"), "bad-dashboard")
                    ok = False
                elif [v for v in two if v not in variables]:
                    gone = [v for v in two if v not in variables]
                    c.err(f"{what}.on.drag.set: {', '.join(map(repr, gone))} not a variable of this dashboard (declare "
                          f"it: variables: {{{gone[0]}: {{values: none}}}})", at("on"), "bad-dashboard")
                    ok = False
            elif word == "set":
                if set(does) - {"set", "from"} or not isinstance(does.get("from"), str) or not does["from"].strip():
                    c.err(f"{what}.on.{ev}: {{set: VARIABLE, from: COLUMN}}: the variable set, and the column of the "
                          "row clicked it is set to", at("on"), "bad-dashboard")
                    ok = False
                elif does.get("set") == MOMENT:        # B4's $at: the page's moment, the row's time (never a variable)
                    if kind not in MOMENT_PANELS:
                        c.err(f"{what}.on.{ev}.set: at (the page's moment) is set by a click on a time: a "
                              f"{' or a '.join(sorted(MOMENT_PANELS))} panel's", at("on"), "bad-dashboard")
                        ok = False
                elif does.get("set") not in variables:
                    c.err(f"{what}.on.{ev}.set: {does.get('set')!r} is not a variable of this dashboard" + (
                          f" (its variables: {', '.join(variables)})" if variables else
                          f" (declare it: variables: {{{does.get('set')}: {{values: none}}}})"), at("on"), "bad-dashboard")
                    ok = False
        out["on"] = on
    if (axis := x.get("axis")) is not None:
        if axis != "share" or kind not in SHARED_AXIS:
            c.err(f"{what}.axis: share, on a panel over time ({', '.join(sorted(SHARED_AXIS))})", at("axis"),
                  "bad-dashboard")
            ok = False
        out["axis"] = axis
    if (live := x.get("live")) is not None:
        if not isinstance(live, bool) or kind not in LIVE:
            c.err(f"{what}.live: true or false, on a {' or a '.join(sorted(LIVE))}", at("live"), "bad-dashboard")
            ok = False
        elif live:
            out["live"] = True
    if (rep := x.get("repeat")) is not None:
        ok = _repeat(c, kind, rep, at("repeat"), what, variables) and ok
        out["repeat"] = rep
    return out if ok else None


def _repeat(c, kind: str | None, rep, w, what: str, variables: dict) -> bool:
    """A panel's or a row's ``repeat:`` (``kind`` None: a row's), checked: ``row`` (a component's own rows), a
    ``$VARIABLE`` with values, or ``{by: QUERY}``, one query."""
    if rep == "row":
        if kind is None:
            c.err(f"{what}.repeat: a row repeats by $VARIABLE or {{by: QUERY}} (row is a component's own rows: write "
                  "repeat: row on the panel inside it)", w, "bad-dashboard")
            return False
        if kind not in COMPONENTS:
            c.err(f"{what}.repeat: row is once per row of its own query's answer, for a component "
                  f"({', '.join(COMPONENTS)}); a {kind} panel: repeat: {{by: QUERY}}", w, "bad-dashboard")
            return False
    elif isinstance(rep, str) and rep.startswith("$"):
        var = variables.get(rep[1:])
        if var is None or var["values"] is None:
            c.err(f"{what}.repeat: {rep} is " + ("not a variable of this dashboard" if var is None else
                  "a variable with no values: to list (values: none); repeat by one with values:"), w, "bad-dashboard")
            return False
    elif isinstance(rep, dict) and set(rep) == {"by"}:
        from ..query.presets import BadPreset, expand
        try:
            if len(expand(rep["by"])) != 1:
                raise BadPreset("one query")
        except BadPreset as e:
            c.err(f"{what}.repeat.by: one query, {{sql: ...}}, {{promql: ...}} or {{preset: NAME}} ({e})", w,
                  "bad-dashboard")
            return False
    else:
        c.err(f"{what}.repeat: " + ("" if kind is None else "row, ") + "$VARIABLE or {by: QUERY} (each row of that "
              "query a copy, its first column $row)", w, "bad-dashboard")
        return False
    return True


def _row(c, spec, exists, x, what: str, near, binds: tuple, d: Dashboard, before: int) -> list | None:
    """A row of a dashboard's panels (``{row: TITLE, repeat, collapsed, panels}``): its keys, its title (text, a
    template of its repeat's columns), its repeat, and its panels (never a row: rows don't nest), each checked as a
    panel of the dashboard with, in a repeated row, ``$row`` (and a repeat's variable) its own. ``before``: the
    dashboard's panels before it. The panels in it, checked (None: the row itself is wrong, said at its line)."""
    at = x.at if isinstance(x, Map) else (lambda k: near)
    if extra := sorted(set(x) - ROW_KEYS, key=str):
        c.err(f"{what}: {extra[0]!r} is not a key of a row ({', '.join(sorted(ROW_KEYS))}); a panel is "
              "{panel: KIND, ...}, in the row's panels:", at(extra[0]) or near, "bad-dashboard")
        return None
    title = x.get("row")
    if (why := template_problem(title)) is not None:
        c.err(f"{what}.row: its title, " + ("text" if why == "text" else f"a template of its repeat's columns: {why}")
              + " (like row: \"Goal: {name}\")", at("row"), "bad-dashboard")
        return None
    fold = x.get("collapsed", False)
    if not isinstance(fold, bool) and not (isinstance(fold, str) and fold.startswith("$") and fold[1:] in d.variables):
        c.err(f"{what}.collapsed: true or false (folded until a viewer opens it), or $VARIABLE, a variable of the "
              "dashboard (folded while the address chooses it: story 6's About row)", at("collapsed"), "bad-dashboard")
        return None
    rep = x.get("repeat")
    if rep is not None and not _repeat(c, None, rep, at("repeat"), what, d.variables):
        return None
    inside = x.get("panels", [])
    if not isinstance(inside, list):
        c.err(f"{what}.panels: the row's panels, a list, each {{panel: KIND, ...}}", at("panels") or near,
              "bad-dashboard")
        return None
    if len(d.rows) >= MOST_ROWS:
        c.err(f"{what}: more than {MOST_ROWS} rows in one dashboard", at("row"), "bad-dashboard")
        return None
    own = () if rep is None else ("row", *((rep[1:],) if isinstance(rep, str) else ()))
    got = []
    for i, y in enumerate(inside):
        w = f"{what}.panels[{i}]"
        if _is_row(y):
            c.err(f"{w}: a row in a row; rows don't nest (put it after this row, in the dashboard's panels)",
                  (y.at("row") if isinstance(y, Map) else None) or at("panels"), "bad-dashboard")
            continue
        p = _panel(c, spec, exists, y, w, at("panels"), binds, d.variables, own)
        if p is not None:
            p.row = len(d.rows)
            got.append(p)
    d.rows.append(Row(str(title), before, rep, fold, getattr(x, "where", None) or near))
    return got


def _nav(c, m, what: str) -> str | None:
    """``nav:``: true (its title, else its name, in the page's navigation) or the words of its link; None: not there."""
    v = m.get("nav")
    if v is None or v is False:
        return None
    if v is True:
        return ""
    if isinstance(v, str) and v.strip() and len(v) <= 40:
        return v.strip()
    c.err(f"{what}.nav: true, or its link's words (at most 40 characters)", m.at("nav"), "bad-dashboard")
    return None


def kind_of(x) -> str | None:
    """A panel's kind (docs/proposals/model-algebra.md 13.1, D16): ``kind:`` as written (``panel:``, its old word, read
    for one release), else inferred from its model query's ``as`` (as table → table, as series → time-chart, as stat →
    stat ...). None when neither says it."""
    if not isinstance(x, dict):
        return None
    if x.get("kind") is not None or x.get("panel") is not None:
        return x.get("kind", x.get("panel"))
    q = x.get("query")
    if isinstance(q, dict) and isinstance(q.get("model"), str):
        from ..modelquery.analyse import panel_kind
        return panel_kind(q["model"])
    return None


def datasheet_of_old(x) -> None:
    """A document of fields (``kind: document``, ``draw: {format: fields}``), the old word for a datasheet (C19 took
    C8's fields, 2026-12-16): read as one, in place, so a dashboard written before still loads and draws the same."""
    if not isinstance(x, dict) or (x.get("kind", x.get("panel"))) != "document":
        return
    d = x.get("draw")
    if isinstance(d, dict) and d.get("format") == "fields":
        x["kind" if "kind" in x else "panel"] = "datasheet"
        del d["format"]
        if not any(k in d for k in ("arrange", "layout", "crumbs", "heading")):
            d["arrange"] = "list"                    # (a name and its value a line, as it was drawn)


def name_of(x) -> str:
    """A panel's name (13.1): ``name:``, else ``title:`` (its old word, read for one release)."""
    return str((x.get("name") if x.get("name") is not None else x.get("title")) or "") if isinstance(x, dict) else ""


def _panel(c, spec, exists, x, what: str, near, binds: tuple = (), variables: dict | None = None,
           own: tuple = ()) -> Panel | None:
    if not isinstance(x, dict):
        c.err(f"{what}: a map, {{name: NAME, query: ...}}", near, "bad-dashboard")
        return None
    at = x.at if isinstance(x, Map) else (lambda k: near)
    if x.get("kind") is not None and x.get("panel") is not None and x["kind"] != x["panel"]:
        c.err(f"{what}.kind: {x['kind']!r}, and panel: {x['panel']!r}: panel: is the old word for kind:; write one",
              at("kind"), "bad-dashboard")
        return None
    if x.get("name") is not None and x.get("title") is not None and x["name"] != x["title"]:
        c.err(f"{what}.name: {x['name']!r}, and title: {x['title']!r}: title: is the old word for name:; write one",
              at("name"), "bad-dashboard")
        return None
    datasheet_of_old(x)
    kind = kind_of(x)
    if kind is None and x.get("kind") is None and x.get("panel") is None:
        q = x.get("query")
        model = isinstance(q, dict) and isinstance(q.get("model"), str)
        c.err(f"{what}: " + ("its model query says no kind: end it with as and a shape or a kind (as table, "
                             "as series, as control, as stat ...), or write kind:" if model else
                             "a panel names its kind: kind: KIND (a model query's is inferred from its as; SQL, PromQL "
                             "and a preset say theirs: kind: table, kind: time-chart ...)"),
              at("query") or near, "bad-dashboard")
        return None
    # (a panel that says its kind and no name is drawn with no heading: a page's head, a line said only when it has
    #  something to say; one whose kind is inferred from its as names itself)
    if x.get("panel") is None and x.get("kind") is None and x.get("name") is None and x.get("title") is None:
        c.err(f"{what}: a panel has a name: name: NAME, its heading (13.1, D16), or says its kind (kind: KIND) to be "
              "drawn with no heading", at("kind") or at("query") or near,
              "bad-dashboard")
        return None
    if kind in DELETED:                                  # (no compatibility: the panel it is now, said)
        c.err(f"{what}.panel: {kind!r} is not a kind of panel any more: write {instead(kind, x)}",
              at("panel") or at("kind"), "bad-dashboard")
        return None
    if kind not in KINDS:
        c.err(f"{what}.{'kind' if 'kind' in x else 'panel'}: {kind!r} is not a kind of panel (known: {', '.join(KINDS)})",
              at("kind") or at("panel"), "bad-dashboard")
        return None
    if kind == "diagram" and "address" in x:            # (no compatibility: the model query it is, said)
        from ..modelquery import from_address
        said = from_address(str(x.get("address") or ""), None if str(x.get("system", "")).startswith("$") else x.get("system"))
        c.err(f"{what}.address: a diagram panel holds a model query now: write query: {{model: {json.dumps(said)}}}",
              at("address"), "bad-dashboard")
        return None
    c.keys(x, PANEL_KEYS | KINDS[kind], f"{what} ({kind})")
    _words(c, x, ("name", "title", "note", "why"), what)
    size = x.get("size", "m")
    if size not in SIZES:
        c.err(f"{what}.size: one of {', '.join(SIZES)}", at("size"), "bad-dashboard")
    written = kind == "document" and isinstance(x.get("draw"), dict) and "text" in x["draw"]   # (a note: asks nothing)
    if written and (not isinstance(x["draw"]["text"], str) or x.get("query") is not None):
        c.err(f"{what}.draw.text: the document's own words, a text (a note), with no query: of a query's answer, "
              "draw.column names where its text is", at("draw"), "bad-dashboard")
        return None
    if NEEDS.get(kind) and x.get(NEEDS[kind]) is None and not (kind in INSTEAD and x.get(INSTEAD[kind]) is not None) \
            and not written:
        c.err(f"{what}: a {kind} panel needs {NEEDS[kind]}:", at("panel") or at("kind") or near, "bad-dashboard")
        return None
    variables = variables or {}
    params: dict | None = _behaviours(c, kind, x, at, what, variables)
    if params is None:
        return None
    rep = params.get("repeat")
    # what a $WORD may name besides the address's: a variable of the dashboard; a repeated copy's $row
    # (in a repeated row, its copy's words too: own)
    mine = (*variables, *own, *(("row",) if rep is not None and rep != "row" else ()))
    ok = True
    for flag in ("fit", "quiet", "none_is_answer"):
        if flag not in x:
            continue
        if not isinstance(x[flag], bool):
            c.err(f"{what}.{flag}: true or false", at(flag), "bad-dashboard")
            ok = False
        elif x[flag]:
            params[flag] = True
    for k in sorted((KINDS[kind] | {"views"}) & set(x)):
        v, w = x[k], at(k)
        if isinstance(v, str) and v.startswith("$"):      # taken from the page's address (page:), or a variable
            if v[1:] in mine:
                params[k] = v
                continue
            if v[1:] not in binds or k != v[1:]:
                c.err(f"{what}.{k}: {v!r} is taken from no address" + (
                      f" (this page's: {', '.join(f'{b}: ${b}' for b in binds)})" if binds else
                      " (only $system, or in place of the agent, item or materialization page its word)"), w,
                      "bad-dashboard")
                ok = False
            else:
                params[k] = v
            continue
        if (own := CHECKS.get(kind, {}).get(k)) is not None and (why := own(v)) is not None:
            c.err(f"{what}.{k}: {why}", w, "bad-dashboard")
            ok = False
            continue
        if k in LISTS:                     # kept as written (a round trip); read as a list for the checks
            v = names(v) if not (k == "where" and isinstance(v, str)) else [v]
            params[k] = x[k]
            if v is None:
                c.err(f"{what}.{k}: a name, or a list of them", w, "bad-dashboard")
                ok = False
                continue
        elif k in ("points", "n"):
            low, top = (2, 1000) if k == "points" else (1, 500)
            if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= top:
                c.err(f"{what}.{k}: a whole number from {low} to {top}", w, "bad-dashboard")
                ok = False
                continue
        elif k in ("replay", "fan", "controls"):
            if not isinstance(v, bool):
                c.err(f"{what}.{k}: true or false", w, "bad-dashboard")
                ok = False
                continue
        elif k in TEXTS or k in ("materialization", "goal", "system", "agent"):
            if not isinstance(v, str) or not v:
                c.err(f"{what}.{k}: text", w, "bad-dashboard")
                ok = False
                continue
        elif k == "query" and kind == "log" and not (isinstance(v, dict) and "model" in v):
            ok = _log_query(c, spec, v, what, w, binds, mine) and ok
        elif k == "query" and kind in COMPONENTS:
            ok = _component_query(c, spec, v, what, w, binds, mine) and ok
        elif k == "query" and kind == "diagram":
            ok = _model_query(c, spec, v, what, w, binds, own=mine) and ok
        elif k == "draw" and kind in DRAW:
            ok = _draw(c, kind, v, what, w) and ok and _said_once(c, x.get("query"), v, what, w)
        elif k in CHOICES and not isinstance(v, str):
            c.err(f"{what}.{k}: one of {', '.join(CHOICES[k])}", w, "bad-dashboard")
            ok = False
            continue
        if k in CHOICES and (wrong := [x for x in ([v] if isinstance(v, str) else v) if x not in CHOICES[k]]):
            c.err(f"{what}.{k}: {wrong[0]!r} is not one of {', '.join(CHOICES[k])}", w, "bad-dashboard")
            ok = False
            continue
        params.setdefault(k, v)
        ok = _refs(c, spec, exists, k, v, params, what, w) and ok
    if "says" in x:
        if _says(c, spec, x["says"], what, at("says"), binds, mine):
            params["says"] = x["says"]
        else:
            ok = False
    if not ok:
        return None
    return Panel(kind, name_of(x), size if size in SIZES else "m", str(x.get("note") or ""), params,
                 getattr(x, "where", None) or near, why=str(x.get("why") or ""))


def sent(v) -> tuple[list, list]:
    """A query panel's queries as the page sends them (panels.js ``queryPanels``, its ``send``): its own words (``id``,
    ``label``, ``hidden``) left out; an ``input`` or ``output`` naming another query by id gets that query, as
    written, in its place (one level); an ``x.query`` by id is sent as a query of its own, named by its new id; a
    reference that leads nowhere, or back along its path, gets an ``unknown:`` name the engine refuses; queries asked
    alike are sent once, as ``q0``, ``q1``, .... Unlike the page, every query is sent (a hidden one too) and no form's
    ``ask`` is applied. Returns the queries sent, and each written query's id with the id it went as. At most
    ``MOST_QUERIES`` are read, so an ``x.query`` chain is no deeper than that and costs no more than its square."""
    from ..query.parse import MOST_QUERIES
    qs = [x for x in v if isinstance(x, dict)][:MOST_QUERIES] if isinstance(v, list) else []
    by = {str(x["id"]): x for x in qs if x.get("id") is not None}
    asked: dict[str, dict] = {}

    def plain(x):
        return {k: w for k, w in x.items() if k not in ("id", "label", "hidden")} if isinstance(x, dict) else x

    def named(r) -> bool:
        return isinstance(r, str | int) and not isinstance(r, bool)

    def send(q: dict, path: tuple) -> str:
        rest = plain(q)
        x = rest.get("x")
        if isinstance(x, dict) and named(x.get("query")):
            other = by.get(str(x["query"]))
            rest["x"] = {**x, "query": send(other, (*path, id(other))) if other is not None and id(other) not in path
                         else f"unknown:{x['query']}"}
        elif isinstance(x, dict) and isinstance(x.get("query"), dict):
            rest["x"] = {**x, "query": plain(x["query"])}
        for side in ("input", "output"):
            part = rest.get(side)
            if named(part):
                other = by.get(str(part))
                rest[side] = plain(other) if other is not None and id(other) not in path else {"source": f"unknown:{part}"}
            elif isinstance(part, dict):
                rest[side] = plain(part)
        shape = json.dumps(rest, default=str)
        if shape not in asked:
            asked[shape] = {**rest, "id": f"q{len(asked)}"}
        return asked[shape]["id"]
    wanted = [(str(n if q.get("id") is None else q["id"]), send(q, (id(q),))) for n, q in enumerate(qs)]
    return list(asked.values()), wanted


def _beside(entries: list) -> set:
    """The page's words written beside a query's entries (``item: $session``, ``materialization: tickets``, or under
    ``params``): given to the query, so its ``:WORD`` is not the page's (``_words_bound`` checks what they name)."""
    out = set()
    for e in entries if isinstance(entries, list) else [entries]:
        if isinstance(e, dict):
            out |= {k for k in ADDRESS_WORDS if e.get(k) is not None}
            out |= {k for k, x in (e.get("params") or {}).items() if k in ADDRESS_WORDS and x is not None} \
                if isinstance(e.get("params"), dict) else set()
    return out


def _words_bound(c, entries: list, what: str, w, binds: tuple, own: tuple = ()) -> bool:
    """Each query entry's ``$WORD`` (``materialization: $materialization``) one its page's address gives, or a variable of its
    dashboard (``item: $session``) or, in a repeated copy, ``$row``."""
    ok = True
    for e in entries:
        reads = isinstance(e, dict) and (e.get("sql") is not None or e.get("preset") is not None or e.get("source") == "sql")
        for k, x in (e.items() if isinstance(e, dict) else ()):
            if reads and k in ADDRESS_WORDS and x == f"${k}":   # (its :WORDs read them)
                c.err(f"{what}.{k}: a SQL query or a preset takes the page's words without them written beside it: its "
                      f":{k} reads the page's word {k} itself; drop {k}:", w, "bad-dashboard")
                ok = False
            elif isinstance(x, str) and x.startswith("$") and x[1:] not in own and (x[1:] not in binds or k != x[1:]):
                c.err(f"{what}.{k}: {x!r} is taken from no address" + (
                      f" (this page's: {', '.join(f'{b}: ${b}' for b in binds)})" if binds else ""), w, "bad-dashboard")
                ok = False
    return ok


def _component_query(c, spec, v, what: str, w, binds: tuple, own: tuple = ()) -> bool:
    """A component's ``query:``: SQL or PromQL text, or a preset with the words it takes, each asked as written."""
    from ..query.parse import MOST_QUERIES
    from ..query.presets import BadPreset, entries, expand, generator
    got = entries(v)
    if not 1 <= len(got) <= MOST_QUERIES:
        c.err(f"{what}.query: {{sql: TEXT}}, {{promql: TEXT}} or {{preset: NAME, ...its words}}, or a list of at most "
              f"{MOST_QUERIES}", w, "bad-dashboard")
        return False
    # (a model query's text is its own words, never a word bound: it may start with $system)
    if not _words_bound(c, [{k: x for k, x in e.items() if k != "model"} if isinstance(e, dict) else e for e in got],
                        f"{what}.query", w, binds, own):
        return False
    for e in got:
        if isinstance(e, dict) and "model" in e and not _model_query(c, spec, e, what, w, binds, entry=True, own=own):
            return False
    try:
        flat = expand(got)
    except BadPreset as e:
        c.err(f"{what}.{e}", w, "bad-dashboard")
        return False
    if any(generator(e) for e in got):        # (a generator's X, input or output another of its queries, by id)
        asked, wanted = sent(flat)
        return _asked(c, spec, asked, wanted, what, w, flat, binds=(*binds, *own, *_beside(got)))
    return _asked(c, spec, flat, [(q["id"], q["id"]) for q in flat], what, w, binds=(*binds, *own, *_beside(got)))


def _model_query(c, spec, v, what: str, w, binds: tuple, entry: bool = False, own: tuple = ()) -> bool:
    """A model query (``{model: TEXT}``: modelquery/), a diagram's or a component's: its text read, the parts,
    goals, materializations and budgets it names the model's (the flat model, once it is made: ``check``)."""
    if isinstance(v, dict) and (beside := sorted(set(v) & {*ADDRESS_WORDS, "params"})):   # (its $WORDs read them)
        c.err(f"{what}.query.{beside[0]}: a model query takes no words beside it: its text's ${beside[0]} reads the "
              f"page's word {beside[0]} itself; drop {beside[0]}:", w, "bad-dashboard")
        return False
    if not isinstance(v, dict) or not isinstance(v.get("model"), str) or not v["model"].strip() or \
            (not entry and set(v) - {"model", "id"}):
        c.err(f"{what}.query: {{model: TEXT}}, the model query, like {{model: \"$system | as dynamics\"}}", w,
              "bad-dashboard")
        return False
    if not _words_bound(c, [{k: x for k, x in v.items() if k != "model"}], f"{what}.query", w, binds, own):
        return False
    from ..modelquery import parse
    from ..modelquery.parse import QueryError, tokens
    try:
        parse(v["model"])
    except QueryError as e:
        c.err(f"{what}.query.model: {e.reason} (at character {(e.at or (0, 0))[0] + 1})", w, "bad-dashboard")
        return False
    from ..modelquery.analyse import analyse
    if (d := next((x for x in analyse(None, v["model"], panel=True).errors
                   if x.code in ("fork-in-panel", "panel-needs-as")), None)) is not None:
        c.err(f"{what}.query.model: {d.reason} (at character {d.at[0] + 1})", w, "bad-dashboard")
        return False
    toks = list(tokens(v["model"]))
    systems = {*(getattr(spec, "systems", None) or {}), *(getattr(c.doc, "sections", {}).get("systems") or {})}
    if toks and (toks[0].kind == "var" and toks[0].text == "system" or toks[0].kind == "word" and toks[0].text in
                 systems) and not any(t.kind == "word" and t.text in ("scope", "in")
                                                                     for t in toks):
        c.__dict__.setdefault("view_starts", []).append((what, w))     # (said once: system_view_note)
    for t in toks:      # ($slice: every page's own query, its address's, docs/proposals/model-algebra.md 12.6)
        if t.kind == "var" and t.text not in binds and t.text not in own and t.text != "slice":
            c.err(f"{what}.query.model: ${t.text} (at character {t.at + 1}) is taken from no address: this page has no "
                  f"word {t.text} and the dashboard no variable {t.text}"
                  + (f" (this page's words: {', '.join(f'${b}' for b in binds)})" if binds else ""), w, "bad-dashboard")
            return False
    from ..modelquery.migrate import suggested
    if (rw := suggested(v["model"])) is not None:     # an old spelling: answered the same, its new words named
        from .load import Problem
        c.problems.append(Problem("note", f"{what}.query.model: {rw.old.strip()!r} is written {rw.new!r} now "
                                  f"({'; '.join(rw.rules)}); the old words still answer the same "
                                  "(ergostat check --migrate-queries)", w, "deprecated-query", f"query.{what}"))
    return True


# the page's words a query's $WORD (a model or an event query) or :WORD (SQL) reads (query/parse.py ADDRESS, as written
# there: the words a table's own controls bind, field, state, n, offset, q, sort, are not the page's)
ADDRESS_WORDS = ("system", "materialization", "item", "agent", "goal", "session")


LOG_QUERY = {"events", "item", "system", "match", "n"}   # a log's query: the event record's (D3), as GET /api/events


def _log_query(c, spec, v, what: str, w, binds: tuple, own: tuple = ()) -> bool:
    """A log's ``query:``: ``{events: QUERY}`` (the event query: eventquery.py), with ``item``, ``system`` or ``match``
    narrowing it and ``n`` the most events; the third source, the record itself (the Design Bible D3). ``events: ""``
    asks no query: the record's newest events as ``ergostat event`` lists them (the agents' runs and the AI sessions'
    lines left out), what a log with a filter shows while nothing is typed in it (the Events page's)."""
    if not isinstance(v, dict) or not isinstance(v.get("events"), str):
        c.err(f"{what}.query: {{events: QUERY}}, the event query (aws, or source == 'feed' and unexplained(); \"\": "
              "the newest events), with item:, system:, match: or n: beside it", w, "bad-dashboard")
        return False
    if extra := sorted(set(v) - LOG_QUERY):
        c.err(f"{what}.query: {extra[0]!r} is not a key of a log's query ({', '.join(sorted(LOG_QUERY))})", w, "bad-dashboard")
        return False
    if not _words_bound(c, [v], f"{what}.query", w, binds, own):
        return False
    if v["events"].strip() and (bad := _bad_query(v["events"], (*own, *binds))) is not None:      # (the page's words too, as variables)
        c.err(f"{what}.query.events: {bad}", w, "bad-dashboard")
        return False
    if "n" in v and (isinstance(v["n"], bool) or not isinstance(v["n"], int) or not 1 <= v["n"] <= 500):
        c.err(f"{what}.query.n: a whole number from 1 to 500", w, "bad-dashboard")
        return False
    return True


SEND_ABOUT = ("agent", "item", "session")    # what a transcript's box (send:) may send its words about: a page's word


def _send_problem(v) -> str | None:
    """A transcript's ``send:`` (the box that sends the owner's words as a message): what is wrong with it, or None."""
    if not isinstance(v, dict):
        return "a map: {about: agent | item | session, placeholder: WORDS, when: running | always}"
    if extra := sorted(set(v) - {"about", "placeholder", "when"}):
        return f"{extra[0]!r} is not a key of send (about, placeholder, when)"
    if v.get("about") not in SEND_ABOUT:
        return f"about: the page's word the message is about, one of {', '.join(SEND_ABOUT)}"
    if v.get("when", "running") not in ("running", "always"):
        return "when: running (the box only while the session runs) or always"
    if "placeholder" in v and not isinstance(v["placeholder"], str):
        return "placeholder: its grey words"
    return None


def _notes_problem(v) -> str | None:
    """A transcript's ``notes:``: shown, hidden, or ``{shown: true, correct: true}`` (the owner may say an inferred
    link is right or not, the action set ``correct``: the Bible proposal textlink-correct.md). What is wrong, or None."""
    if v in ("shown", "hidden"):
        return None
    if not isinstance(v, dict):
        return "shown, hidden, or {shown: true, correct: true}"
    if extra := sorted(set(v) - {"shown", "correct"}):
        return f"{extra[0]!r} is not a key of notes (shown, correct)"
    if any(k in v and not isinstance(v[k], bool) for k in ("shown", "correct")):
        return "shown and correct: true or false"
    return None


def _said_once(c, query, draw, what: str, w) -> bool:
    """An option set by both the model query's words after ``as`` (``as graph nodes as schema``: the component's declared
    options in words) and the panel's ``draw:``: refused, never one over the other, so the YAML and its query cannot disagree
    (decided 2026-12-16)."""
    from ..modelquery.parse import QueryError, parse
    if not isinstance(draw, dict):
        return True
    texts = [q.get("model") for q in (query if isinstance(query, list) else [query]) if isinstance(q, dict)]
    for t in texts:
        if not isinstance(t, str):
            continue
        try:
            last = (parse(t).steps or [None])[-1]
        except QueryError:
            continue
        set_ = (last.args.get("draw") or {}) if last is not None and last.name == "as" else {}
        for path in _both(set_, draw):
            c.err(f"{what}.draw.{path}: its query's words set it already ({', '.join(last.args.get('options') or [])}):"
                  " say it once, in the query or in draw:", w, "bad-dashboard")
            return False
    return True


def _both(a: dict, b: dict, at: str = "") -> list[str]:
    """The options (dotted paths) two option maps both set."""
    out = []
    for k, v in a.items():
        if k not in b:
            continue
        if isinstance(v, dict) and isinstance(b[k], dict):
            out += _both(v, b[k], f"{at}{k}.")
        else:
            out.append(f"{at}{k}")
    return out


def _draw(c, kind: str, v, what: str, w) -> bool:
    """A component's ``draw:``: a map of the options it takes (DRAW), its answer set one of ANSWERS."""
    if not isinstance(v, dict):
        c.err(f"{what}.draw: a map of its options ({', '.join(DRAW[kind])})", w, "bad-dashboard")
        return False
    if extra := sorted(set(v) - set(DRAW[kind])):
        c.err(f"{what}.draw: {extra[0]!r} is not an option of a {kind} (its options: {', '.join(DRAW[kind])})", w,
              "bad-dashboard")
        return False
    if kind == "table" and isinstance(v.get("columns"), list) and any(
            isinstance(col, dict) and col.get("format") == "chip" for col in v["columns"]):
        c.err(f"{what}.draw.columns: format chip is gone (a state is a word in a column, never a chip: "
              f"docs/DESIGN.md 8.1); write format: text", w, "bad-dashboard")
        return False
    if kind == "transcript" and "send" in v and (bad := _send_problem(v["send"])):
        c.err(f"{what}.draw.send: {bad}", w, "bad-dashboard")
        return False
    if kind == "transcript" and "send" in v and v.get("order") == "newest":
        c.err(f"{what}.draw.order: with send:, a chat reads oldest first, the newest at the bottom over its box (the "
              f"Bible's dialogs, 6): write order: oldest, or leave it out", w, "bad-dashboard")
        return False
    if kind == "transcript" and "notes" in v and (bad := _notes_problem(v["notes"])):
        c.err(f"{what}.draw.notes: {bad}", w, "bad-dashboard")
        return False
    if kind == "transcript" and "height" in v and (isinstance(v["height"], bool) or not isinstance(v["height"], int)
                                                   or not 160 <= v["height"] <= 2000):
        c.err(f"{what}.draw.height: a whole number of pixels from 160 to 2000 (the chat's height)", w, "bad-dashboard")
        return False
    if kind == "diagram":
        for o, words in DIAGRAM_DRAW.items():
            if o in v and v[o] not in words and not (o == "notes" and v[o] is True):
                c.err(f"{what}.draw.{o}: one of {', '.join(words)}", w, "bad-dashboard")
                return False
        for flag in ("live", "legend"):
            if flag in v and not isinstance(v[flag], bool):
                c.err(f"{what}.draw.{flag}: true or false", w, "bad-dashboard")
                return False
        m = v.get("mark")
        if m is not None and not isinstance(m, bool) and m != {"stops": "off"} and not (
                isinstance(m, dict) and "part" in m and set(m) <= {"part", "says"}
                and all(isinstance(x, str) and x for x in m.values())):
            c.err(f"{what}.draw.mark: true, {{part: NAME, says: WORDS}}, or {{stops: off}}", w, "bad-dashboard")
            return False
        return _diagram_draw(c, {k: x for k, x in v.items() if k in DRAW_DIAGRAM}, what, w) and \
            _dynamics_draw(c, v, what, w)
    if v.get("answer") is not None and v["answer"] not in BUTTONS:
        c.err(f"{what}.draw.answer: one of {', '.join(BUTTONS)} (the writes ergostat has)", w, "bad-dashboard")
        return False
    for k, words in DRAW_WORDS.get(kind, {}).items():
        if kind == "time-chart" and k == "range" and isinstance(v.get(k), dict):
            if set(v[k]) != {"query"} or not isinstance(v[k]["query"], str):
                c.err(f"{what}.draw.range: window, series, or {{query: ID}} (the times that query's rows cover)", w,
                      "bad-dashboard")
                return False
            continue
        if k in v and v[k] not in words:
            c.err(f"{what}.draw.{k}: one of {', '.join(words)}, not {v[k]!r}", w, "bad-dashboard")
            return False
    for k in DRAW_MAPS.get(kind, ()):
        if k in v and not isinstance(v[k], dict):
            c.err(f"{what}.draw.{k}: a map ({DRAW[kind][k][1]})", w, "bad-dashboard")
            return False
    if kind == "time-chart":
        return _time_chart(c, v, what, w)
    if kind == "document" and "lines" in v and (isinstance(v["lines"], bool) or not isinstance(v["lines"], int)
                                                 or not 1 <= v["lines"] <= 1000):
        c.err(f"{what}.draw.lines: a whole number from 1 to 1000 (the lines drawn)", w, "bad-dashboard")
        return False
    if kind == "log" and "page" in v and (isinstance(v["page"], bool) or not isinstance(v["page"], int)
                                          or not 1 <= v["page"] <= 500):
        c.err(f"{what}.draw.page: a whole number from 1 to 500 (events a page)", w, "bad-dashboard")
        return False
    if kind == "log" and "filter" in v and (not isinstance(v["filter"], list) or set(v["filter"]) - set(LOG_FILTER)):
        c.err(f"{what}.draw.filter: a list of {', '.join(LOG_FILTER)}", w, "bad-dashboard")
        return False
    if kind == "graph" and (why := _graph_words(v)) is not None:
        c.err(f"{what}.draw.{why}", w, "bad-dashboard")
        return False
    if kind == "graph" and v.get("select") not in (None, "link") and not (
            isinstance(v["select"], dict) and isinstance(v["select"].get("set"), str)
            and v["select"].get("from", "id") in ("id", "label")):
        c.err(f"{what}.draw.select: link, or {{set: VARIABLE, from: id or label}}", w, "bad-dashboard")
        return False
    # words filled from a row (lib/says.ts): a stat's line under it, a table column's text
    if kind == "stat" and "of" in v and (why := templates_problem(v["of"])) is not None:
        c.err(f"{what}.draw.of: {why}", w, "bad-dashboard")
        return False
    if kind == "stat":
        if "hide_zero" in v and not isinstance(v["hide_zero"], bool):
            c.err(f"{what}.draw.hide_zero: true or false", w, "bad-dashboard")
            return False
        if "count" in v and not isinstance(v["count"], bool) and not (
                isinstance(v["count"], list) and v["count"] and all(isinstance(x, str) and x for x in v["count"])):
            c.err(f"{what}.draw.count: true (every query), or a list of its queries' ids", w, "bad-dashboard")
            return False
        if "cap" in v and (isinstance(v["cap"], bool) or not isinstance(v["cap"], str | int | float) or v["cap"] == ""):
            c.err(f"{what}.draw.cap: a column, or a number", w, "bad-dashboard")
            return False
        if v.get("to") not in (None, *STAT_TO):
            c.err(f"{what}.draw.to: one of {', '.join(STAT_TO)}", w, "bad-dashboard")
            return False
    if kind == "table" and isinstance(v.get("columns"), list):
        for col in v["columns"]:
            if isinstance(col, dict) and "text" in col and (why := templates_problem(col["text"])) is not None:
                c.err(f"{what}.draw.columns: {col.get('name')!r}'s text: {why}", w, "bad-dashboard")
                return False
    return True


def _graph_words(v: dict) -> str | None:
    """What is wrong with a graph's node and edge words (C6's lines, text, ends, dashed, link, group), said from its key;
    None when they are as C6 reads them."""
    node, edge = v.get("node") if isinstance(v.get("node"), dict) else {}, v.get("edge") if isinstance(v.get("edge"), dict) else {}
    for where, m, keys in (("node", node, {"label", "value", "finished", "faded", "lines", "datasheet"}),
                           ("edge", edge, {"label", "text", "ends", "dashed", "link", "orders"})):
        if extra := sorted(set(m) - keys):
            return f"{where}: {extra[0]!r} is not one of its words ({', '.join(sorted(keys))})"
    for where, m, k in (("node", node, "lines"), ("edge", edge, "text")):
        if k in m:
            xs = m[k]
            if not isinstance(xs, list) or not xs or any(
                    (why := templates_problem(x)) is not None for x in xs):
                return f"{where}.{k}: a list of lines, each a template or a list of them"
    if "ends" in edge and (not isinstance(edge["ends"], dict) or set(edge["ends"]) - {"from", "to"}
                           or not all(isinstance(x, str) and x for x in edge["ends"].values())):
        return "edge.ends: {from: FIELD, to: FIELD}, a field of the edges at each end"
    if "datasheet" in node and not (node["datasheet"] is True or (isinstance(node["datasheet"], dict) and not (
            set(node["datasheet"]) - {"of", "fields"}) and node["datasheet"].get("of", "fields") == "fields" and (
            "fields" not in node["datasheet"] or (isinstance(node["datasheet"]["fields"], int)
                                                  and 1 <= node["datasheet"]["fields"] <= 60)))):
        return "node.datasheet: {of: fields, fields: N} (its kind's fields, the first N shown, 1 to 60: 6)"
    for k in ("dashed", "link", "orders"):
        if k in edge and not (isinstance(edge[k], str) and edge[k]):
            return f"edge.{k}: a field of the edges"
    if "group" in v and not (isinstance(v["group"], str) and v["group"]):
        return "group: a field of the nodes"
    return None


STAT_TO = ("item", "materialization", "agent", "goal", "path", "dashboard")   # what a stat's href column names
DRAW_MAPS = {"time-chart": ("series", "y", "band", "marks", "u", "exclude"), "document": ("diff",),
             "graph": ("node", "edge")}   # a component's options that are a map


def _time_chart(c, v: dict, what: str, w) -> bool:
    """A Time chart's own words: what its band, marks, u and exclude take, and limits drawn of a chart, not a response."""
    takes = {"band": {"query", "value", "values", "on", "style", "label"},
             "marks": {"query", "label", "delta", "emphasis"},
             "u": {"style", "effort"}, "exclude": {"first", "query", "say"}, "y": {"min", "max", "clip"}}
    for k, keys in takes.items():
        if isinstance(v.get(k), dict) and (extra := sorted(set(v[k]) - keys)):
            c.err(f"{what}.draw.{k}: {extra[0]!r} is not one of its words ({', '.join(sorted(keys))})", w, "bad-dashboard")
            return False
    if isinstance(v.get("band"), dict) and v["band"].get("style") not in (None, "dash", "shade"):
        c.err(f"{what}.draw.band.style: dash (a setpoint: a muted dash) or shade (a region)", w, "bad-dashboard")
        return False
    if isinstance(v.get("u"), dict) and v["u"].get("style") not in (None, "impulses"):
        c.err(f"{what}.draw.u.style: impulses (a dot a change made, a hollow dot a run that made none)", w, "bad-dashboard")
        return False
    if "steps" in v and (isinstance(v["steps"], bool) or not isinstance(v["steps"], int)
                          or not 2 <= v["steps"] <= 1000):
        c.err(f"{what}.draw.steps: a whole number of steps from 2 to 1000", w, "bad-dashboard")
        return False
    if isinstance(v.get("marks"), dict) and v["marks"].get("query") is None:
        c.err(f"{what}.draw.marks: {{query: ID}}, the query whose rows (time, label, id) it marks", w, "bad-dashboard")
        return False
    ex = v.get("exclude")
    if isinstance(ex, dict) and ("first" in ex) == ("query" in ex):
        c.err(f"{what}.draw.exclude: {{first: N}} or {{query: ID}}, with say: the words it is named with", w,
              "bad-dashboard")
        return False
    if isinstance(ex, dict) and "first" in ex and (isinstance(ex["first"], bool) or not isinstance(ex["first"], int)
                                                   or ex["first"] < 1):
        c.err(f"{what}.draw.exclude.first: a whole number of the first points, 1 or more", w, "bad-dashboard")
        return False
    if v.get("mode") == "response" and v.get("limits") not in (None, "none"):
        c.err(f"{what}.draw.limits: of a chart; a response's panes are y and r, e and u", w, "bad-dashboard")
        return False
    if (clip := (v.get("y") or {}).get("clip") if isinstance(v.get("y"), dict) else None) is not None and \
            clip not in ("p95", "outliers") and (isinstance(clip, bool) or not isinstance(clip, int | float)):
        c.err(f"{what}.draw.y.clip: p95, outliers, or the number above which a value is cut", w, "bad-dashboard")
        return False
    return True


def _diagram_draw(c, v, what: str, w) -> bool:
    """A diagram's ``draw:``: the Process map's options (DRAW_DIAGRAM), each of its kind."""
    def bad(words: str) -> bool:
        c.err(f"{what}.draw{words}", w, "bad-dashboard")
        return False
    if not isinstance(v, dict):
        return bad(f": a map of its options ({', '.join(DRAW_DIAGRAM)})")
    for k in ("counts", "hide_unreached"):
        if k in v and not isinstance(v[k], bool):
            return bad(f".{k}: true or false")
    node = v.get("node")
    if node is not None and (not isinstance(node, dict) or set(node) - set(NODE_SAYS)):
        return bad(f".node: a map of {', '.join(NODE_SAYS)}")
    if node and "tokens" in node and not isinstance(node["tokens"], (bool, str)):
        return bad(".node.tokens: true, or a template of each item's fields ({source} · {type})")
    if "tokens_most" in v and (isinstance(v["tokens_most"], bool) or not isinstance(v["tokens_most"], int)
                               or not 1 <= v["tokens_most"] <= 10):
        return bad(".tokens_most: a whole number from 1 to 10")
    if "times" in v and v["times"] not in TIMES:
        return bad(f".times: one of {', '.join(TIMES)}")
    if "grid" in v and (isinstance(v["grid"], bool) or not isinstance(v["grid"], (int, float))
                        or not 120 <= v["grid"] <= 400):
        return bad(".grid: a width in px from 120 to 400 (152: a 104 px box and a 48 px gap)")
    if "empty" in v and not isinstance(v["empty"], str):
        return bad(".empty: text")
    ex = v.get("exceptions")
    if ex is not None and ex != "all" and not (isinstance(ex, dict) and set(ex) <= {"share", "most"} and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 for x in ex.values())):
        return bad(".exceptions: all, or {share: 0.02, most: 3}")
    vs = v.get("value_stream")
    if vs is None or vs is True:
        return True
    if not isinstance(vs, dict) or set(vs) - set(VALUE_STREAM):
        return bad(f".value_stream: true, or a map of {', '.join(VALUE_STREAM)}")
    for k in ("steps", "suppliers"):
        xs = vs.get(k)
        if xs is None:
            continue
        if not isinstance(xs, list) or not all(isinstance(x, str) or (isinstance(x, dict) and isinstance(x.get("name"), str))
                                                for x in xs):
            return bad(f".value_stream.{k}: a list, each a name or a map with its name")
        for x in xs:
            for f in ("states", "queue"):
                if isinstance(x, dict) and f in x and not (isinstance(x[f], list) and all(isinstance(s, str) for s in x[f])):
                    return bad(f".value_stream.{k}.{x['name']}.{f}: a list of states")
    o = vs.get("owner")
    if o is not None and not isinstance(o, bool) and not (isinstance(o, dict) and set(o) <= {"states", "after", "before"}):
        return bad(".value_stream.owner: true, or {states, after, before}")
    for k in ("queues", "bottleneck"):
        if k in vs and not isinstance(vs[k], bool):
            return bad(f".value_stream.{k}: true or false")
    lad = vs.get("ladder")
    if lad is not None and not isinstance(lad, bool) and not (isinstance(lad, dict) and set(lad) <= {"label"}
                                                             and isinstance(lad.get("label", ""), str)):
        return bad(".value_stream.ladder: true or false, or {label: TEXT} (a rung's words, {field}s of its item)")
    for k in ("sources", "written"):
        e = vs.get(k)
        if e is not None and not isinstance(e, bool) and not (isinstance(e, dict) and set(e) <= {"name", "says"}
                                                               and all(isinstance(x, str) for x in e.values())):
            return bad(f".value_stream.{k}: true, or {{name, says}}")
    return True


SUBSCRIPT_BY = ("source",)      # what a flow's reading is split by in the model query's answer (modelquery/answer.py)


def _dynamics_draw(c, v: dict, what: str, w) -> bool:
    """A diagram's ``draw:`` options for C9 Dynamics, each of its type."""
    def bad(why: str) -> bool:
        c.err(f"{what}.draw{why}", w, "bad-dashboard")
        return False
    for k in ("pending", "levels-only"):
        if k in v and not isinstance(v[k], bool):
            return bad(f".{k}: true or false")
    if "per-row" in v and (isinstance(v["per-row"], bool) or not isinstance(v["per-row"], int)
                           or not 2 <= v["per-row"] <= 12):
        return bad(".per-row: a whole number from 2 to 12")
    if "loops" in v and names(v["loops"]) is None:
        return bad(".loops: all, or a list of loop names (B1, events-explained)")
    s = v.get("subscript")
    if s is not None and not (isinstance(s, dict) and isinstance(s.get("flow"), str) and s["flow"]
                              and s.get("by") in SUBSCRIPT_BY and set(s) <= {"flow", "by", "unit"}):
        return bad(".subscript: {flow: NAME, by: source} (the field the model query reads a flow's rate by; unit: "
                   "what its numbers are in)")
    return True


def _asked(c, spec, flat: list, wanted: list, what: str, w, v: list | None = None, binds: tuple | None = None) -> bool:
    """Queries as sent, each asked as the engine reads it (``query.parse``), the materialization each names the model's; a
    SQL query's ``:WORD`` of the page's words one its page gives (``binds``: its address's words and the dashboard's
    variables), or one it tests ``:WORD is null`` (all or one)."""
    from ..datasources._interpolate import sql_dollar, sql_unbound
    from ..query.parse import BadQuery, Refused, parse
    v = flat if v is None else v
    try:
        got = parse({"queries": flat}).queries
    except BadQuery as e:
        c.err(f"{what}.queries: {e}", w, "bad-dashboard")
        return False
    ok = True
    for q in got:
        if isinstance(q, Refused):
            whose = ", ".join(mine for mine, went in wanted if went == q.id) or q.id
            c.err(f"{what}.queries: {whose}: {q.error}", w, "bad-dashboard")
            ok = False
        elif getattr(q, "source", None) == "sql" and (got_ := sql_dollar(q.text)) is not None:
            whose = ", ".join(mine for mine, went in wanted if went == q.id) or q.id
            name, line = got_
            c.err(f"{what}.queries: {whose}: ${name} (line {line} of its SQL): in SQL a word or a variable is a bound "
                  f"parameter, never text written in: write :{name}", w, "bad-dashboard")
            ok = False
        elif getattr(q, "source", None) == "sql" and binds is not None and (got_ := sql_unbound(
                q.text, ADDRESS_WORDS, {*binds, *(k for k, x in q.params if x is not None)})) is not None:
            whose = ", ".join(mine for mine, went in wanted if went == q.id) or q.id
            name, line = got_
            mine_ = [b for b in ADDRESS_WORDS if b in binds]
            c.err(f"{what}.queries: {whose}: :{name} (line {line} of its SQL) reads the page's word {name}, and this page "
                  f"has no {name}" + (f" (its words: {', '.join(f':{b}' for b in mine_)})" if mine_ else "")
                  + f"; or say what none means: :{name} is null or ... = :{name}", w, "bad-dashboard")
            ok = False
    for x in v:
        k = (x.get("materialization") or (x.get("params") or {}).get("materialization")) if isinstance(x, dict) else None
        if k is not None and not str(k).startswith("$") and k not in spec.items:
            c.err(f"{what}.queries: {k!r} is not a materialization" + c.suggest(str(k), spec.items), w, "unknown-ref",
                  f"materializations.{k}")
            ok = False
    return ok


# the words a panel says filled from its answer (``says:``, a stat's ``of``, a table column's ``text``: web/ui/src/lib/
# says.ts): ``{column}`` or ``{column|FORMAT}`` in one of the page's formats, ``{#rows}`` the rows' number,
# ``{sum(column)}`` (min, max, mean) over the rows. A template,
# never code: what is not one of these is said at its line.
SAY_FORMATS = ("number", "duration", "ago", "time", "clock", "share", "text", "usd")
SAYS_KEYS = {"text", "query", "from", "row"}
_FIELD = re.compile(r"\{([^{}]*)\}")
_SAID = re.compile(r"(#rows|(?:sum|min|max|mean)\([A-Za-z_][A-Za-z0-9_ ]*\)|[A-Za-z_][A-Za-z0-9_ ]*?)(?:\|([a-z]+))?")


def template_problem(t) -> str | None:
    """What is wrong with a template (None: it can be said): text whose every ``{...}`` is a column, with a format of
    the page's after ``|``, or ``#rows``."""
    if not isinstance(t, str) or not t.strip():
        return "text"
    for m in _FIELD.finditer(t):
        f = _SAID.fullmatch(m.group(1))
        if f is None:
            return f"{{{m.group(1)}}} is not {{COLUMN}}, {{COLUMN|FORMAT}} or {{#rows}}"
        if f.group(2) is not None and f.group(2) not in SAY_FORMATS:
            return f"{{{m.group(1)}}}: {f.group(2)!r} is not a format ({', '.join(SAY_FORMATS)})"
    return None


def templates_problem(v) -> str | None:
    """A template, or a list of them (the first whose values the row holds is said)."""
    xs = v if isinstance(v, list) and v else [v]
    for t in xs:
        if (why := template_problem(t)) is not None:
            return why if isinstance(v, str) else f"a template, or a list of them: {why}"
    return None


def _says(c, spec, v, what: str, w, binds: tuple, own: tuple) -> bool:
    """A panel's ``says:``: a template, a list of them, or ``{text, query, from, row}`` (its own query a component's)."""
    text = v.get("text") if isinstance(v, dict) else v
    if isinstance(v, dict) and (set(v) - SAYS_KEYS or "text" not in v):
        c.err(f"{what}.says: a template, a list of them, or {{text, query, from, row}}", w, "bad-dashboard")
        return False
    if (why := templates_problem(text)) is not None:
        c.err(f"{what}.says: {why}", w, "bad-dashboard")
        return False
    if isinstance(v, dict):
        if v.get("row") not in (None, "first", "last"):
            c.err(f"{what}.says.row: first or last", w, "bad-dashboard")
            return False
        if v.get("from") is not None and not isinstance(v["from"], (str, int)):
            c.err(f"{what}.says.from: the id of one of its queries", w, "bad-dashboard")
            return False
        if v.get("query") is not None:
            return _component_query(c, spec, v["query"], f"{what}.says", w, binds, own)
    return True


def _words(c, m, keys: tuple, what: str) -> None:
    for k in keys:
        if m.get(k) is not None and not isinstance(m[k], str):
            c.err(f"{what}.{k}: text", m.at(k) if isinstance(m, Map) else None, "bad-dashboard")


def _refs(c, spec, exists, k: str, v, params: dict, what: str, w) -> bool:
    """Whether every name in ``v`` is the model's: a missing one is ``unknown-ref`` at its line."""
    def bad(msg: str, about: str) -> bool:
        c.err(f"{what}.{k}: {msg}", w, "unknown-ref", about)
        return False
    ok = True
    if k == "refs":
        for raw in v:
            r = c.ref(raw, w, f"{what}.refs", ("stock", "flow", "auxiliary"))
            if r is None:
                ok = False
            elif (why := exists(r)) is not None:
                ok = bad(why, str(r))
    elif k in ("goal", "goals"):
        for g in [v] if k == "goal" else v:
            if g not in spec.goals:
                ok = bad(f"{g!r} is not a goal" + c.suggest(g, spec.goals), str(Ref("goal", g)))
    elif k in ("materialization", "materializations"):
        for n in [v] if k == "materialization" else v:
            if n not in spec.items:
                ok = bad(f"{n!r} is not a materialization" + c.suggest(n, spec.items), f"materializations.{n}")
    elif k == "system" and v not in spec.systems and v not in {x.system for t in (spec.stocks, spec.flows, spec.goals,
                                                                                    spec.blocks) for x in t.values()}:
        ok = bad(f"{v!r} is not a system" + c.suggest(v, spec.systems), f"system.{v}")
    elif k == "agent" and v not in spec.blocks:          # the model's agents are its blocks
        ok = bad(f"{v!r} is not an agent" + c.suggest(v, spec.blocks), f"block.{v}")
    elif k == "state":
        kind = spec.items.get(params.get("materialization") or "")
        for s in v:
            if kind is not None and s not in kind.states:
                ok = bad(f"{kind.name} has no state {s!r} (its states: {', '.join(kind.states) or 'none'})" +
                         c.suggest(s, kind.states), f"materializations.{kind.name}")
    return ok


def query(params: dict) -> dict:
    """A panel's parameters as its endpoint's query (each a list of strings, as ``parse_qs`` gives them)."""
    q: dict = {}
    for k, v in params.items():
        if isinstance(v, bool):
            if v:
                q[k] = ["1"]
        elif isinstance(v, list):
            q[k] = [",".join(str(x) for x in v)]
        else:
            q[k] = [str(v)]
    return q


def plain_panel(p: Panel) -> dict:
    return {"panel": p.panel, "title": p.title, "size": p.size, "note": p.note, **p.params}


def plain_row(r: Row, panels: list) -> dict:
    return {"row": r.title, **({"repeat": r.repeat} if r.repeat is not None else {}),
            **({"collapsed": r.collapsed} if r.collapsed else {}), "panels": panels}


def plain_panels(d: Dashboard) -> list:
    """A dashboard's panels as declared: each row in its place, its panels in it."""
    out: list = []
    starts: dict[int, list[int]] = {}
    for i, r in enumerate(d.rows):
        starts.setdefault(r.at, []).append(i)
    for at in range(len(d.panels) + 1):
        for i in starts.get(at, ()):
            out.append(plain_row(d.rows[i], [plain_panel(p) for p in d.panels if p.row == i]))
        if at < len(d.panels) and d.panels[at].row is None:
            out.append(plain_panel(d.panels[at]))
    return out


def plain(d: Dashboard) -> dict:
    """A dashboard as the API and the snapshot carry it: what was declared, in the declaration's own words."""
    return {"name": d.name, "title": d.title, "description": d.description, "window": d.window, "system": d.system,
            "nav": d.nav, "page": d.page, "materialization": d.materialization, "role": d.role, "declared": True,
            "variables": d.variables, **({"density": d.density} if d.density else {}), "panels": plain_panels(d)}


def page_words(e: dict, address: dict) -> dict:
    """The page's words a query entry reads itself, from the address (as web/ui normalize.ts modelWords): a SQL
    entry's ``:WORD``s, a preset's words it takes; each the entry does not write beside it."""
    from ..datasources._interpolate import sql_words
    from ..query.presets import presets
    sql = e.get("sql") if isinstance(e.get("sql"), str) else e.get("text") if e.get("source") == "sql" else None
    if isinstance(sql, str):
        wanted = sql_words(sql)
    elif e.get("preset") is not None:
        wanted = set((presets().get(str(e["preset"])) or {}).get("params") or ())
    else:
        return {}
    return {w: address[w] for w in ADDRESS_WORDS if w in wanted and w not in e and address.get(w) is not None}


def bound(p: Panel, address: dict) -> Panel:
    """A panel with each ``$WORD`` parameter taken from the page's address (``address``: WORD → its value); one the
    address does not give is left as written (its endpoint says it is not there)."""
    def one(v):
        return (address[v[1:]] if address.get(v[1:]) is not None else v) if isinstance(v, str) and v.startswith("$") else v

    def entry(e):                                 # (a query's words: inside each of its entries)
        return {**page_words(e, address), **{k: one(x) for k, x in e.items()}} if isinstance(e, dict) else e
    params = {k: [entry(e) for e in v] if k in ("query", "queries") and isinstance(v, list)
              else entry(v) if k == "query" else one(v) for k, v in p.params.items()}
    if params == p.params:
        return p
    return Panel(p.panel, p.title, p.size, p.note, params, p.where, p.row)
