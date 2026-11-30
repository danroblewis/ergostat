"""What GET /api/panel-kinds tells the panel editor for a chart family's options and a stat's spark: each option of a
form its forms (the editor shows only the chosen form's, as a diagram's only its view's), and the stat's `spark` a
column of the answer (the Bible's C2, ported from the old stat family's sparkline)."""

from __future__ import annotations

from ergostat.spec import dashboards as sd
from ergostat.web.dashboard_api import draw_forms, draw_option


def test_a_families_options_say_the_forms_they_are_drawn_in():
    assert draw_option("xy", "size")["forms"] == ["scatter"]
    assert draw_option("xy", "direction")["forms"] == ["phase"]
    assert draw_option("xy", "style")["forms"] == ["line"]
    assert draw_option("distribution", "bins")["forms"] == ["histogram"]
    assert draw_option("distribution", "whiskers")["forms"] == ["box"]
    assert draw_option("frequency", "mirror")["forms"] == ["nyquist"]
    # every form's: the form itself, the columns, the unit and the empty words
    for kind, k in (("xy", "form"), ("xy", "x"), ("xy", "unit"), ("xy", "empty"), ("distribution", "value")):
        assert "forms" not in draw_option(kind, k), (kind, k)
    # a component with no forms: none said
    assert not any(draw_forms("time-chart", k) for k in sd.DRAW["time-chart"])
    assert not any(draw_forms("heatmap", k) for k in sd.DRAW["heatmap"])


def test_every_form_named_by_an_option_is_one_of_its_kinds_forms():
    for kind, words in sd.DRAW_WORDS.items():
        for k in sd.DRAW[kind]:
            assert set(draw_forms(kind, k)) <= set(words.get("form", ())), (kind, k)


def test_a_stat_takes_a_spark_a_column_of_its_answer():
    o = draw_option("stat", "spark")
    assert o["type"] == "text" and o.get("column") is True and "series" in o["about"]
