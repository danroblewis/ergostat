"""docs/QUERYING.md is true: every model query in it runs on Story 1's record (tests/fixtures/story1, the AWS
simulators' example with its drafted ``task`` materialization, held=True for a stuck goal), each ``query-fails`` block fails
as section 5 says, its SQL and events blocks answer, and every step and data shape the language has is named in it.

The page's words are bound as a page would bind them: ``$system`` chirp, ``$item`` the task the owner's session worked
on (an Inbox entry for ``about $item``), ``$session`` that session, ``$agent`` the drafter, ``$goal`` and
``$materialization`` the guide's own."""

from __future__ import annotations

import base64
import importlib.util
import json
import re
import time
import tomllib
from pathlib import Path

import pytest

from ergostat import helpdocs
from ergostat.modelquery import QueryError
from ergostat.modelquery.answer import answer
from ergostat.modelquery.parse import EXPAND, MEASURES, SAID, SELECT, SHAPE_STEPS, SHAPES, TESTS
from ergostat.web.server import Live, api

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "QUERYING.md"
TEXT = DOC.read_text(encoding="utf-8")
FENCE = re.compile(r"^```([\w-]*)\n(.*?)^```", re.M | re.S)
BLOCKS = [(m[1], m[2].strip()) for m in FENCE.finditer(TEXT)]
QUERIES = [t for lang, t in BLOCKS if lang == "query"]
FAILS = [t for lang, t in BLOCKS if lang == "query-fails"]
STARTS = ("all ", "$system", "chirp ", "modelling ", "ergostat ", "(all; ergostat)")
# the queries written inline (in the tables and the prose), whole ones only: a start, a step, no "..."
INLINE = sorted({q.replace("\\|", "|") for q in re.findall(r"`([^`\n]+)`", TEXT)
                 if q.startswith(STARTS) and " | " in q.replace("\\|", "|") and "..." not in q and "NAME" not in q})
ENTRY = "ergostat.inbox/change/d4e8a7"      # the decision waiting about the stopper (build.py, held=True)

_SPEC = importlib.util.spec_from_file_location("story1_build", ROOT / "tests" / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    now = time.time()
    p = story1.build(tmp_path_factory.mktemp("querying") / "chirp", now, held=True)
    return p, Live(p), now


def values(p, text: str) -> dict:
    return {"system": "chirp", "item": ENTRY if "about $item" in text else story1.worked_task(p),
            "session": story1.WORKED, "agent": "drafter", "goal": "tasks-running-held", "materialization": "task"}


def ask(s, text: str) -> dict:
    p, live, now = s
    return answer(live, p, text, values(p, text), now - 900, time.time(), 60, time.monotonic() + 30, False)


def test_the_guide_has_its_queries():
    assert len(QUERIES) >= 40 and len(FAILS) >= 10 and len(INLINE) >= 30
    cookbook = TEXT.split("## 3. A cookbook", 1)[1].split("## 4.", 1)[0]
    assert len(FENCE.findall(cookbook)) >= 25


@pytest.mark.parametrize("text", QUERIES + [q for q in INLINE if q not in QUERIES])
def test_every_query_runs(seeded, text):
    got = ask(seeded, text)
    assert got.get("shape"), got


@pytest.mark.parametrize("text", FAILS)
def test_every_failing_query_fails_as_it_says(seeded, text):
    with pytest.raises(QueryError) as e:
        ask(seeded, text)
    said = TEXT.split(f"```query-fails\n{text}\n```", 1)[1].split("```", 1)[0]
    words = re.findall(r'\*\*"([^"]+)"', said)
    if words:                                      # the reason as the guide quotes it (its start, before any "...")
        assert e.value.reason.startswith(words[0].split("…")[0].split(" ...")[0].rstrip(". ")), (e.value.reason, words[0])


def _sourced(s, source: str, text: str) -> dict:
    p, live, _ = s
    q = base64.urlsafe_b64encode(json.dumps({"since": "15m", "queries": [
        {"id": "q", "source": source, "text": text, "params": {"system": "chirp"}}]}).encode()).decode()
    return api(live, "query", {"q": [q]})["results"][0]


@pytest.mark.parametrize("text", [t for lang, t in BLOCKS if lang == "sql"])
def test_its_sql_answers(seeded, text):
    got = _sourced(seeded, "sql", text)
    assert not got.get("error") and got.get("rows"), got


@pytest.mark.parametrize("text", [t for lang, t in BLOCKS if lang == "events"])
def test_its_events_queries_answer(seeded, text):
    got = _sourced(seeded, "events", text)
    assert not got.get("error") and got.get("events"), got


def test_every_step_and_shape_is_named():
    named = set(re.findall(r"`([a-z][a-z0-9]*)\b", TEXT))     # (p50, p90: a word with digits)
    missing = [s for s in (*SELECT, *EXPAND, *SHAPE_STEPS, *MEASURES, *SAID, *TESTS, "as") if s not in named]
    assert not missing, f"steps the guide never names: {missing}"
    shapes = TEXT.split("### `as`: the shapes", 1)[1].split("###", 1)[0]
    assert not [s for s in SHAPES if f"| `{s}` |" not in shapes], "each shape has its row in the shapes' table"


def test_it_is_a_guide_of_ergostat_help_and_linked():
    assert helpdocs.read("querying") == TEXT
    wheel = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["force-include"]["docs/QUERYING.md"] == "ergostat/help/querying.md"
    for doc in ("README.md", "docs/DASHBOARDS.md", "docs/DESIGNING-PAGES.md", "docs/bible/proposals/model-query.md"):
        assert "QUERYING.md" in (ROOT / doc).read_text(encoding="utf-8"), doc
    ui = ROOT / "ergostat" / "web" / "ui" / "src"
    assert "docs/QUERYING.md" in (ui / "lib" / "hrefs.ts").read_text(encoding="utf-8")
    for page in ("pages/query/index.tsx", "components/panels/editor/PanelEditor.tsx"):
        assert "queryingGuide(" in (ui / page).read_text(encoding="utf-8"), page
