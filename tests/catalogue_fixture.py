"""The catalogue's fixture page (tests/test_react_layout_catalogue.py): one panel of each component the vocabulary
does not hold to the page (bars, document, log, graph, a diagram and the five chart families), over the vocabulary's
seeded record (tests/layout_fixture.py), each panel's query asked again of the server so its answer's characteristics
(ergostat/layout/characteristics.py) give the catalogue's predicted height (ergostat/layout/catalogue.py)."""

from __future__ import annotations

from pathlib import Path

from ergostat import model as mdl
from ergostat.store import Project

PANELS = [
    # (title, component, its query, draw)
    ("Bars", "bars", {"sql": "select state, count(*) as n from item_list where materialization = 'ticket' group by state"}, {}),
    ("Fields", "document", {"sql": "select id, state, events from item_list where materialization = 'ticket' order by id limit 1"},
     {"format": "fields"}),
    ("Log", "log", {"model": "all | materialization ticket | events | as log"}, {}),
    ("Graph", "graph", {"model": "all | materialization ticket | moves | as graph"}, {}),
    ("Diagram", "diagram", {"model": "all | goal inbox-short | as dynamics"}, {}),
    ("Spread", "distribution", {"sql": "select events from item_list where materialization = 'ticket'"}, {"form": "histogram"}),
    ("Boxes", "distribution", {"sql": "select state, events from item_list where materialization = 'ticket'"}, {"form": "box"}),
    ("Pairs", "xy", {"sql": "select last, events from item_list where materialization = 'ticket'"}, {"form": "scatter"}),
    ("Heat", "heatmap", {"sql": "select last, events from item_list where materialization = 'ticket'"}, {}),
    ("Candles", "candlestick", {"model": "all | keep stock.inbox | as candlestick"}, {}),
]


# (drawn as tall as they show; the rest in the page's box, as the solver draws them: lib/layout/contract.ts)
FITTED = ("bars", "document", "graph")


def board() -> str:
    import json
    lines = ["  catalogue:", "    title: The catalogue's fixtures", "    panels:"]
    for title, kind, q, draw in PANELS:
        fit = ", fit: true" if kind in FITTED else ""
        lines.append(f"      - {{panel: {kind}, title: {title}, size: m{fit}, query: {json.dumps(q)}"
                     + (f", draw: {json.dumps(draw)}" if draw else "") + "}")
    return "\n".join(lines) + "\n"


def seeded(d: Path) -> Project:
    """The vocabulary's seeded record and page, and the catalogue's page beside it."""
    from tests.layout_fixture import seeded as vocab_seeded
    p = vocab_seeded(d)
    p.model.path.write_text(p.model.path.read_text() + board())
    return Project(mdl.load(p.model.path.parent))


# each panel's height, and the page's width, from the panel's own article
HEIGHTS = r"""
() => Object.fromEntries([...document.querySelectorAll("article.panel")].map((a) => {
  const r = a.getBoundingClientRect();
  return [a.getAttribute("aria-label"), [r.width, r.height, (a.innerText || "").slice(0, 60)]];
}))
"""
