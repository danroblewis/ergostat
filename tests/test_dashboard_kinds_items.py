"""The items group's kinds of panel (SPEC §4f): none is left (round 6). Each part of one item is a document of the
model query now (its summary, why and fields: tests/test_model_query_item_notes.py), and a dashboard naming a deleted
kind is a model error at its line saying the panel to write."""

import pytest

from tests.test_dashboards import MODEL, errors

TEXT = MODEL + """\
  items:
    title: Items, as the pages draw them
    panels:
"""


@pytest.mark.parametrize("kind, says", [("item-field-chart", "time-chart"), ("item-events-histogram", "time-chart"),
                                        ("item-summary", "show notes, belongs to"), ("item-why", "where waiting"),
                                        ("item-fields", "items | fields | as document")])
def test_a_deleted_item_kind_is_a_model_error_saying_the_panel_to_write(tmp_path, kind, says):
    text = TEXT + f"      - {{panel: {kind}, item: ticket/1}}\n"
    got = errors(tmp_path, text)
    assert [p.code for p in got] == ["bad-dashboard"], got
    assert says in got[0].message and "ticket/1" in got[0].message
    line = next(i for i, x in enumerate(text.splitlines(), 1) if kind in x)
    assert got[0].where is None or got[0].where.line == line
