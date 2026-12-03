"""Every whole model on docs/CONTROL-PATTERNS.md (a ```yaml block starting `name:`) compiles with no error, and each of
its goals is closed by a loop: the page's examples are what `ergostat check` passes."""

import re
from pathlib import Path

import pytest

from ergostat.spec import read

ROOT = Path(__file__).parent.parent
PAGE = ROOT / "docs" / "CONTROL-PATTERNS.md"
MODELS = [b for b in re.findall(r"```yaml\n(.*?)```", PAGE.read_text(), re.S) if b.startswith("name:")]


def test_the_page_has_its_models():
    assert len(MODELS) >= 6


@pytest.mark.parametrize("text", MODELS, ids=lambda t: t.split("\n", 1)[0].split()[1])
def test_each_pattern_checks(tmp_path, text):
    p = tmp_path / "ergostat.yaml"
    p.write_text(text)
    _, problems = read(p)
    assert not [x for x in problems if x.level == "error"], problems
    assert not [x for x in problems if x.code == "missing-feedback"], problems


def test_an_installed_ergostat_has_the_page():
    import tomllib

    from ergostat import helpdocs
    assert helpdocs.read("control-patterns") == PAGE.read_text()
    wheel = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["force-include"]["docs/CONTROL-PATTERNS.md"] == "ergostat/help/control-patterns.md"
