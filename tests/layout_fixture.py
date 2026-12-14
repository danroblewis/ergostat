"""The vocabulary's fixture page (tests/test_react_layout_skeleton.py, scripts/layout_sheet.py): a Table, Stat tiles
(several and one), a Time chart and Spans (in lanes, and one band) over a record that stands still, each panel's
description and answer as the vocabulary reads them (``FIXTURES``), and the page's parts as boxes (``MEASURE``: a
script the browser runs, every part a skeleton names that the page draws, from the panel's own top left)."""

from __future__ import annotations

import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.store import Project

T0 = 1764990000
LANES = ["build-runner", "deploy", "review"]
_SPANS = " union all ".join(
    f"select '{lane}' as lane, '{st}' as state, {T0 + i * 300 + j * 1200} as start, {T0 + i * 300 + j * 1200 + 900} as end"
    for i, lane in enumerate(LANES) for j, st in enumerate(("queued", "running", "done")))

BOARD = f"""
dashboards:
  sheet:
    title: The vocabulary's fixtures
    variables: {{ticket: {{values: none}}}}
    panels:
      - panel: table
        title: Tickets
        size: m
        query: {{sql: "select id, state, last, events from item_list where materialization = 'ticket' order by id"}}
        draw: {{columns: [{{name: id, format: link, to: item}}, {{name: state, format: text}}, {{name: last, format: ago}},
                         {{name: events, format: number}}]}}
        on: {{click: {{set: ticket, from: id}}}}
      - panel: stat
        title: By state
        size: m
        query: {{sql: "select state, count(*) as n from item_list where materialization = 'ticket' group by state"}}
        draw: {{value: n, label: state}}
      - panel: stat
        title: All
        size: s
        query: {{sql: "select count(*) as n from item_list where materialization = 'ticket'"}}
        draw: {{value: n}}
      - {{panel: time-chart, title: Events, size: l, query: {{preset: materialization-events, materialization: ticket}}, on: {{drag: window}}}}
      - panel: spans
        title: Lanes
        size: full
        query: {{sql: "{_SPANS}"}}
        draw: {{lane: lane, label: state, start: start, end: end, range: spans}}
      - {{panel: spans, title: One, size: m, query: {{preset: item-state-timeline, item: ticket/1}}}}
      - panel: time-chart
        title: Split
        size: l
        query: {{preset: materialization-events, materialization: ticket}}
        draw: {{split: series, legend: end}}
      - panel: table
        title: Listed
        says: "{{#rows}} tickets"
        size: l
        fit: true
        query: {{sql: "select id, state from item_list where materialization = 'ticket' order by id"}}
"""

TICKETS = 13
# each fixture panel as the vocabulary reads it: kind, its description (cfg) and its answer's shape (stats)
FIXTURES = {
    "Tickets": ("table", {"title": "Tickets", "size": "m", "writes": {"click": "ticket"},
                          "columns": [{"name": "id", "chars": 9, "format": "link"}, {"name": "state", "chars": 7},
                                      {"name": "last", "chars": 7, "format": "ago"},
                                      {"name": "events", "chars": 6, "format": "number"}]},
                {"rows": TICKETS, "columns": 4}),
    "By state": ("stat", {"title": "By state", "fit": True}, {"tiles": 3}),
    "All": ("stat", {"title": "All", "fit": True, "label": False}, {"tiles": 1}),
    "Events": ("time-chart", {"title": "Events", "fit": True, "writes": {"drag": True}}, {"series": 3, "panes": 1}),
    "Lanes": ("spans", {"title": "Lanes", "lane": True}, {"lanes": 3, "lane_chars": len("build-runner")}),
    "One": ("spans", {"title": "One"}, {"lanes": 1, "labels": 2}),
    "Split": ("time-chart", {"title": "Split", "fit": True, "legend": "end"}, {"series": 3, "panes": 3}),
    "Listed": ("table", {"title": "Listed", "size": "l", "fit": True, "note_lines": 1,
                         "columns": [{"name": "id", "chars": 9}, {"name": "state", "chars": 7}]},
               {"rows": TICKETS, "columns": 2}),
}


def seeded(d: Path) -> Project:
    """The first loop with thirteen tickets and the fixture page; a record that stands still apart from `now`."""
    from tests.test_react_pages import project_with_items
    p = project_with_items(d)
    now = time.time()
    for n in range(4, TICKETS + 1):
        for j, s in enumerate(("opened", "working", "done")[: 1 + n % 3]):
            p.events.add(f"ticket.{s}", item=f"ticket/{n}", data={"state": s, "title": f"ticket number {n}"},
                         at=now - 900 + 30 * n + 20 * j)
    p.model.path.write_text(p.model.path.read_text() + BOARD)
    return Project(mdl.load(p.model.path.parent))


# the page's parts, as the skeleton names them, from each panel's own top left
MEASURE = r"""
(title) => {
  const a = document.querySelector(`article.panel[aria-label="${title}"]`);
  if (!a) return null;
  const o = a.getBoundingClientRect();
  const box = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return [r.x - o.x, r.y - o.y, r.width, r.height]; };
  const all = (sel) => [...a.querySelectorAll(sel)];
  const out = { panel: [0, 0, o.width, o.height] };
  // (no title is drawn (2026-12-06, the textbook page): one shown would be a part the skeleton does not name; the
  // caption's words under the figure are its `note`)
  const t = a.querySelector(".panel-title"); if (t && t.getClientRects().length) out.title = box(t);
  const note = a.querySelector(".panel-caption [data-says]"); if (note) out.note = box(note);
  const fitTiny = a.querySelector("[data-fit=tiny]");
  if (a.querySelector("table.general-table")) {
    out.header = box(a.querySelector("table.general-table thead tr"));
    all("table.general-table tbody tr").forEach((tr, i) => { out[`row${i}`] = box(tr); });
    const more = a.querySelector(".table-narrow"); if (more) out.more = box(more);
  }
  if (fitTiny || a.querySelector(".panel-stats")) {
    all(".panel-stat").forEach((t, i) => {
      out[`tile${i}`] = box(t); out[`num${i}`] = box(t.querySelector(".panel-stat-num"));
      const l = t.querySelector(".panel-stat-name"); if (l) out[`label${i}`] = box(l);
      const of = t.querySelector(".panel-stat-of"); if (of) out[`of${i}`] = box(of);
      const sp = t.querySelector(".panel-stat-spark"); if (sp) out[`spark${i}`] = box(sp);
    });
    if (fitTiny) { out.value = out.num0; if (out.label0) out.label = out.label0; }
  }
  all(".tc-pane").forEach((p, i) => {
    out[`pane${i}`] = box(p.querySelector("svg"));
    const h = p.querySelector(".tc-head"); if (h) out[`pane${i}:head`] = box(h);
  });
  const xa = a.querySelector(".tc-xaxis"); if (xa) out.xaxis = box(xa);
  const lg = a.querySelector(".tc-legend"); if (lg) out.legend = box(lg);
  const sd = a.querySelector(".tc-said"); if (sd) { out.said = box(sd); out._said = sd.querySelectorAll("li").length; }
  all(".spark-row").forEach((r, i) => { out[`spark${i}`] = box(r); });
  const sm = a.querySelector(".spark-rows > p"); if (sm) out.more = box(sm);
  all(".general-spans .spans-lane").forEach((l, i) => {
    out[`lane${i}`] = box(l.querySelector(".item-timeline-band"));
    const n = l.querySelector(".spans-lane-name"); if (n) out[`lane${i}:name`] = box(n);
  });
  const ax = a.querySelector(".item-timeline-axis"); if (ax) out.axis = box(ax);
  const sp = a.querySelector(".item-timeline-spent"); if (sp) out.spent = box(sp);
  return out;
}
"""

# every panel of the fixture page drawn `w` px wide, one under another, at the page's own heights
SIZED = r"""
([w]) => {
  let s = document.getElementById("vocab-sized");
  if (!s) { s = document.createElement("style"); s.id = "vocab-sized"; document.head.appendChild(s); }
  s.textContent = `.panel-grid { display: flex !important; flex-direction: column; align-items: flex-start; }
    .panel-grid > article.panel { width: ${w}px !important; flex: none; }`;
}
"""
