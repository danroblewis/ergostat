"""docs/DESIGNING-PAGES.md, the guide an agent designs a page from, held to what is built: every option a component
takes (spec/dashboards.py DRAW) named in its section 3, every panel key and `says:` format in section 1, every design
set in section 6, and each YAML example a dashboard the model checks. A new option fails here until the guide says it."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from ergostat.spec import dashboards as D
from tests.test_page_designs import errors, model

ROOT = Path(__file__).resolve().parent.parent
GUIDE = (ROOT / "docs" / "DESIGNING-PAGES.md").read_text()
GENERAL = (ROOT / "ergostat" / "web" / "ui" / "src" / "components" / "general.tsx").read_text()


def section(n: int) -> str:
    return re.search(rf"^## {n}\. .*?(?=^## {n + 1}\. )", GUIDE, re.S | re.M).group(0)


def bullet(kind: str) -> str:
    """Section 3's bullet of a component: from its `- **`KIND`**` to the next component's."""
    s = section(3)
    m = re.search(rf"^- \*\*`{re.escape(kind)}`\*\*.*?(?=^- \*\*`|\Z)", s, re.S | re.M)
    assert m, f"section 3 has no bullet for the {kind} component"
    return m.group(0)


def named(text: str) -> set[str]:
    """The words written in code in a text: `x`, and each word of `{a, b}` or `x (a, b)` inside one."""
    return {w for c in re.findall(r"`([^`]+)`", text) for w in re.findall(r"[A-Za-z_][A-Za-z0-9_-]*", c)}


@pytest.mark.parametrize("kind", sorted(D.DRAW))
def test_every_option_a_component_takes_is_named_in_section_3(kind):
    b = bullet(kind)
    missing = sorted(set(D.DRAW[kind]) - named(b))
    assert not missing, f"docs/DESIGNING-PAGES.md section 3, {kind}: say {', '.join(missing)} (spec/dashboards.py DRAW)"
    words = {w for ws in {**D.DRAW_WORDS.get(kind, {}), **D.DRAW_OFFERS.get(kind, {})}.values() for w in ws}
    unsaid = sorted(w for w in words if not re.search(rf"\b{re.escape(w)}\b", b))
    assert not unsaid, f"section 3, {kind}: the words its options take: {', '.join(unsaid)}"


def test_a_diagrams_own_keys_and_a_tables_cell_formats_are_named():
    assert {"system", "controls", "compact"} <= named(bullet("diagram"))
    formats = re.search(r"export const FORMATS = \[([^\]]*)\]", GENERAL).group(1)
    cells = re.findall(r'"([a-z-]+)"', formats)
    assert len(cells) > 10
    assert not set(cells) - named(bullet("table")), set(cells) - named(bullet("table"))
    assert set(D.KINDS["query"]) - {"display", "layout"} <= named(bullet("query"))   # (the editor's own two)


def test_every_panel_key_and_says_format_is_named_in_section_1():
    s = section(1)
    assert not D.PANEL_KEYS - named(s), D.PANEL_KEYS - named(s)
    assert not set(D.SAY_FORMATS) - named(s) and not D.SAYS_KEYS - named(s)


def test_every_design_set_is_named_in_section_6():
    s = section(6)
    sets = [d for d in D.DESIGNS if d != "current"]
    assert f"`{sets[0]}` to `{sets[-1]}`" in s or all(f"`{d}`" in s for d in sets)
    for d in sets:
        test = "tests/test_react_page_designs.py" if d == "v2" else f"tests/test_react_page_designs_{d}.py"
        assert (ROOT / test).is_file() and test in s, test



# the page a panel's $WORDs say it is drawn on (spec/dashboards.py PAGES), checked as the owner's dashboard in its place
PAGE_OF = (("$goal", "goal"), ("$agent", "agent"), ("$projection", "projection"), ("$item", "item"))


def _dedent(t: str) -> str:
    lines = t.splitlines()
    pad = min((len(x) - len(x.lstrip()) for x in lines if x.strip()), default=0)
    return "\n".join(x[pad:] for x in lines) + "\n"


def yaml_examples() -> list[tuple[int, str]]:
    return [(GUIDE[:m.start()].count("\n") + 1, _dedent(m.group(1)))
            for m in re.finditer(r"```yaml\n(.*?)```", GUIDE, re.S)]


def as_dashboards(text: str) -> str | None:
    """An example as the model's ``dashboards:`` (the model's own reader reads it: ``on:`` stays a word): a list of
    panels, ``{variables, panels}``, or ``dashboards:`` itself; None for a fragment."""
    v = yaml.safe_load(text)                         # (its shape only)
    if isinstance(v, dict) and "dashboards" in v:
        return text
    if isinstance(v, dict) and "panels" in v:
        body = text
    elif isinstance(v, list) and all(isinstance(x, dict) and ("panel" in x or "row" in x) for x in v):
        body = "panels:\n" + text
    else:
        return None                                  # (a variables: fragment, ...)
    page = next((p for w, p in PAGE_OF if w in text), None)
    head = "title: An example\n" + (f"page: {page}\n" if page else "")
    return "dashboards:\n  example:\n" + "".join(f"    {x}\n" if x else "\n" for x in (head + body).splitlines())


@pytest.mark.parametrize("line,example", yaml_examples(), ids=lambda x: str(x) if isinstance(x, int) else "")
def test_each_yaml_example_is_a_dashboard_the_model_checks(tmp_path, line, example):
    boards = as_dashboards(example)
    if boards is None:
        pytest.skip(f"line {line}: a fragment, not a dashboard")
    f = model(tmp_path, boards)
    if "system: factory" in boards:                  # (section 6's example: a system of the model)
        f.write_text(f.read_text().replace("systems:\n", "systems:\n  factory:\n    description: an example\n", 1))
    assert [str(e) for e in errors(f)] == [], f"docs/DESIGNING-PAGES.md:{line}"
