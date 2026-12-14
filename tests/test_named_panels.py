"""Named panels, their kind inferred (docs/proposals/model-algebra.md 13, D16): ``name:`` a panel's own, ``kind:``
inferred from its model query's ``as`` and written only where the ``as`` cannot say it; ``panel:`` and ``title:``
still read; a panel's model query ends in ``as`` and draws one rendering (D6, D10); and the migration that writes the
new form (``ergostat check --migrate-queries``, migrate.py ``plan_panels``)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from ergostat.modelquery import migrate as mg
from ergostat.modelquery.analyse import panel_kind
from ergostat.spec import read

from .test_dashboards import MODEL

ROOT = Path(__file__).parent.parent
PANEL = "{panel: time-chart, query: {model: \"all | keep stock.queue, flow.closed | as series\"}, size: m}"


def _read(tmp_path, panel: str):
    text = MODEL.replace(PANEL, panel)
    assert text != MODEL
    (tmp_path / "ergostat.yaml").write_text(text)
    spec, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    return spec, [p for p in problems if p.level == "error"]


def _ops(spec):
    return spec.dashboards["ops"].panels[1]


@pytest.mark.parametrize("text, kind", [
    ("all | keep stock.queue | as series", "time-chart"),
    ("all | as table", "table"),
    ("$system | as control", "diagram"),
    ("all | materialization ticket | items | as stat", "stat"),
    ("all | materialization ticket | items | as spans", "spans"),
    ("all | materialization ticket | items | events | as transcript", "transcript"),
    ("all | materialization ticket | moves | as graph", "graph"),
    ("all | as (control; dynamics)", None),
    ("all | goals", None),
    ("all | where", None),
])
def test_the_kind_is_inferred_from_the_as(text, kind):
    assert panel_kind(text) == kind


def test_a_named_panel_with_no_kind_is_drawn_by_its_as(tmp_path):
    spec, errors = _read(tmp_path, '{name: The queue, query: {model: "all | keep stock.queue | as series"}}')
    assert not errors, errors
    p = _ops(spec)
    assert (p.panel, p.title) == ("time-chart", "The queue")


def test_kind_is_written_where_the_as_cannot_say_it(tmp_path):
    spec, errors = _read(tmp_path, '{name: Stays, kind: bars, query: {preset: materialization-stays, materialization: ticket}}')
    assert not errors, errors
    assert _ops(spec).panel == "bars"


def test_panel_and_title_are_still_read(tmp_path):
    spec, errors = _read(tmp_path, '{panel: table, title: Parts, query: {model: "all | as table"}}')
    assert not errors, errors
    assert (_ops(spec).panel, _ops(spec).title) == ("table", "Parts")


@pytest.mark.parametrize("panel, says", [
    ('{query: {model: "all | as table"}}', "a panel has a name"),
    ('{name: x, query: {sql: "select 1 as n"}}', "a panel names its kind"),
    ('{name: x, query: {model: "all | goals"}}', "says no kind: end it with as"),
    ('{panel: table, query: {model: "all | goals"}}', "a panel draws one rendering: end with as"),
    ('{panel: table, query: {model: "all | as (control; dynamics)"}}', "make a panel each, or a dashboard from $slice"),
    ('{name: x, kind: table, panel: bars, query: {model: "all | as table"}}', "panel: is the old word for kind:"),
    ('{name: x, title: y, query: {model: "all | as table"}}', "title: is the old word for name:"),
])
def test_what_a_panel_must_say(tmp_path, panel, says):
    _, errors = _read(tmp_path, panel)
    assert any(says in p.message for p in errors), errors


# ---- the migration (13.3)
OLD_FLOW = '{panel: table, title: Parts, query: {model: "all | as table"}, size: m}'
OLD_BLOCK = """\
dashboards:
  x:
    panels:
      - panel: spans
        title: What ran
        query:
          model: all | materialization ticket | items | as table
        size: m
      - title: Its runs
        panel: table
        query: {sql: "select 1 as n"}
      - panel: document
        draw: {text: words}
"""


def test_a_flow_panel_takes_the_new_form(tmp_path):
    (tmp_path / "d.yaml").write_text(f"dashboards:\n  x:\n    panels:\n      - {OLD_FLOW}\n")
    got = mg.plan_panels([tmp_path / "d.yaml"], write=True)
    assert got[0].written, got[0].why_not
    assert (tmp_path / "d.yaml").read_text() == \
        'dashboards:\n  x:\n    panels:\n      - {name: Parts, query: {model: "all | as table"}, size: m}\n'


def test_a_block_panel_takes_the_new_form_and_its_as_names_its_kind(tmp_path):
    (tmp_path / "d.yaml").write_text(OLD_BLOCK)
    got = mg.plan_panels([tmp_path / "d.yaml"], write=True)
    assert got[0].written, got[0].why_not
    panels = yaml.safe_load((tmp_path / "d.yaml").read_text())["dashboards"]["x"]["panels"]
    assert panels[0] == {"name": "What ran", "query": {"model": "all | materialization ticket | items | as spans"},
                         "size": "m"}
    assert panels[1] == {"name": "Its runs", "kind": "table", "query": {"sql": "select 1 as n"}}
    assert panels[2] == {"panel": "document", "draw": {"text": "words"}}         # (no title: named by hand)
    assert [r.why for r in got[0].rewrites if r.new is None] == \
        ["no title: give it a name: by hand (its heading), then its panel: can go"]


def test_the_model_still_checks_after_its_panels_are_migrated(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(MODEL.replace(PANEL, OLD_FLOW))
    mg.plan_panels([tmp_path / "ergostat.yaml"], write=True)
    assert "{name: Parts," in (tmp_path / "ergostat.yaml").read_text()
    spec, problems = read(tmp_path / "ergostat.yaml", extremes=False)
    assert not [p for p in problems if p.level == "error"], problems
    assert (_ops(spec).panel, _ops(spec).title) == ("table", "Parts")


def test_the_shipped_designs_migrate_to_the_same_pages(tmp_path):
    """Every design panel with a title takes the new form, and each page reads back with the same kinds and names
    (the panels' kinds as the page draws them, normalize.ts and dashboards.kind_of alike)."""
    from ergostat.spec.dashboards import kind_of, name_of
    src = ROOT / "ergostat/web/ui/src/lib/designs"
    for f in src.glob("*.json"):
        shutil.copy(f, tmp_path / f.name)
    before = {f.name: json.loads(f.read_text()) for f in tmp_path.glob("*.json")}
    found = mg.plan_panels(sorted(tmp_path.glob("*.json")), write=True)
    assert all(x.written or not any(r.new for r in x.rewrites) for x in found), [x.why_not for x in found]
    for f in tmp_path.glob("*.json"):
        after = json.loads(f.read_text())
        was = [(kind_of(x), name_of(x)) for _, x in _panels(before[f.name])]
        now = [(kind_of(x), name_of(x)) for _, x in _panels(after)]
        assert was == now, f.name


def _panels(o, under=False):
    if isinstance(o, dict):
        if under and "row" not in o:
            yield (), o
        for k, v in o.items():
            yield from _panels(v, k == "panels" and isinstance(v, list))
    elif isinstance(o, list):
        for x in o:
            yield from _panels(x, under)
