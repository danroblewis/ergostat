"""Each example's own dashboards: a table never says a row's name twice. A model query's parts keep their id first
(``goal.tickets-answered``) beside the ``name`` shown (``tickets-answered``); a table panel naming no columns draws
both, so the Goals table repeated each goal's name (found walking examples/resident-desk, 2026-12-04). Such a panel
names its columns, as the built-in pages' goal tables do."""

import re
import time
from pathlib import Path

import pytest
import yaml

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.store import Project
from ergostat.web.server import Live

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
CASES = [d.name for d in sorted(EXAMPLES.iterdir()) if (d / "ergostat.yaml").exists()
         and "dashboards:" in (d / "ergostat.yaml").read_text()]


def _drawn(panel: dict, got: dict) -> list[str]:
    cols = (panel.get("draw") or {}).get("columns")
    if cols:
        return [c if isinstance(c, str) else c.get("name") for c in cols]
    return [c["name"] for c in got.get("columns") or []]


@pytest.mark.parametrize("name", CASES)
def test_no_table_says_a_part_twice(name, tmp_path, monkeypatch):
    monkeypatch.setenv("ERGOSTAT_HOME", str(tmp_path))
    doc = yaml.safe_load((EXAMPLES / name / "ergostat.yaml").read_text())
    panels = [(d, p) for d, dash in (doc.get("dashboards") or {}).items() for p in dash.get("panels") or []
              if isinstance((p.get("query") or {}).get("model"), str) and re.search(r"\|\s*goals\b", p["query"]["model"])]
    if not panels:
        pytest.skip("no goals table")
    p = Project(mdl.load(EXAMPLES / name))
    now = time.time()
    for dash, panel in panels:
        got = answer(Live(p), p, panel["query"]["model"], {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
        if got.get("shape") != "table" or not got.get("rows"):
            continue
        drawn = _drawn(panel, got)
        assert not ("id" in drawn and "name" in drawn), (dash, panel["name"], drawn)
