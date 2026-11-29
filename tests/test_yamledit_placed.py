"""An edit that adds a section the file has gained since it was made (two suggested goals drafted together, on a
file with no goals: yet, the first accepted): its entries go into that section, never a second ``goals:``."""

from pathlib import Path

from ergostat.numbers import yamledit as ye


def _goal(path: Path, name: str) -> ye.Edit:
    return ye.add_entries(path, "goals", [[f"  {name}:", "    stock: backlog", '    hold: "<= 5"']])


def test_a_section_written_since_takes_the_entries(tmp_path):
    f = tmp_path / "ergostat.yaml"
    f.write_text("stocks:\n  backlog: {}\n", encoding="utf-8")
    a, b = _goal(f, "a"), _goal(f, "b")                 # both made while the file has no goals:
    f.write_text(ye.apply(a), encoding="utf-8")
    text = ye.apply(ye.placed(b))
    assert text.count("goals:") == 1
    assert text == "stocks:\n  backlog: {}\n\ngoals:\n  a:\n    stock: backlog\n    hold: \"<= 5\"\n" \
                   "  b:\n    stock: backlog\n    hold: \"<= 5\"\n"


def test_a_section_not_last_takes_them_at_its_end(tmp_path):
    f = tmp_path / "ergostat.yaml"
    f.write_text("stocks:\n  backlog: {}\n", encoding="utf-8")
    f.write_text("stocks:\n  backlog: {}\ngoals:\n  a:\n    stock: backlog\nflows: {}\n", encoding="utf-8")
    b = ye.Edit(str(f), [ye.Hunk(7, [], ["", "goals:", "  b:", "    stock: backlog", "", "auxiliaries:", "  x: 1"])])
    text = ye.apply(ye.placed(b))
    assert text.count("goals:") == 1
    assert "  a:\n    stock: backlog\n  b:\n    stock: backlog\nflows: {}" in text
    assert text.endswith("\nauxiliaries:\n  x: 1\n")


def test_an_edit_with_no_such_section_is_as_it_was(tmp_path):
    f = tmp_path / "ergostat.yaml"
    f.write_text("stocks:\n  backlog: {}\n", encoding="utf-8")
    a = _goal(f, "a")
    assert ye.placed(a) == a
