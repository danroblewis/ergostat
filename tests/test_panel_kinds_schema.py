"""Every kind of panel can be edited on the page (SPEC §4f): it says what it shows and how (spec/dashboards.py ABOUT),
and every option it takes has a type the editor's form draws (OPTIONS), so no kind's editor is blank and none is
editable only in the YAML. GET /api/panel-kinds serves both; the page draws a kind's form from it."""

from __future__ import annotations

import re
from pathlib import Path

from ergostat.spec import dashboards as sd
from ergostat.web import dashboard_api

UI = Path(__file__).resolve().parent.parent / "ergostat" / "web" / "ui" / "src" / "components" / "panels" / "kinds"
TYPES = {"text", "number", "flag", "list", "choice", "duration", "name", "data"}


def test_every_kind_says_what_it_shows():
    assert set(sd.ABOUT) == set(sd.KINDS), set(sd.ABOUT) ^ set(sd.KINDS)
    for kind, about in sd.ABOUT.items():
        assert about.strip() and about.endswith(".") and len(about) < 260, kind


def test_every_option_has_a_type_and_a_purpose():
    for kind, params in sd.KINDS.items():
        for k in params | (sd.PANEL_KEYS - {"panel"}):
            assert k in sd.OPTIONS or k in sd.KIND_OPTIONS.get(kind, {}), \
                f"{kind}.{k}: no type for the editor (spec/dashboards.py OPTIONS)"
            ty, about = sd.option_of(kind, k)
            assert ty in TYPES and about.strip(), (kind, k)


def test_the_editor_schema_draws_a_form_for_every_kind():
    got = dashboard_api.kinds()
    assert set(got) == set(sd.KINDS) | {"row"}
    row = got.pop("row")                                  # a row of the panels, declared beside the kinds
    assert row["row"] is True and set(row["params"]) == sd.ROW_KEYS and row["about"] == sd.ROW_ABOUT
    for kind, x in got.items():
        assert x["about"] == sd.ABOUT[kind]
        fields = {**x["shared"], **x["params"]}
        assert fields, f"{kind}: an editor with no options"
        for k, o in fields.items():
            assert o["type"] in TYPES and o["about"], (kind, k)
            if o["type"] == "choice":
                assert o["words"], (kind, k)
        if x["needs"]:
            assert x["needs"] in x["params"], (kind, x["needs"])


def test_every_kind_is_drawn_by_the_page():
    text = "\n".join(f.read_text() for f in UI.glob("*.tsx"))
    for kind in sd.KINDS:
        assert re.search(rf'(^|\s|")({re.escape(kind)}|"{re.escape(kind)}"):\s*(\{{|[a-zA-Z]+\()', text, re.M), kind
