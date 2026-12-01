"""The page drafter's design education (the owner, 2026-11-30: "The drafter should probably have a lot of information
about how to do good design, right?"): the design guide (ergostat/library/templates/modelling/page-design.md) whole in
the drafter's brief and its short form in the adapter's; one more turn once a dashboard passes, a self-check against
the guide's checklist that confirms the draft or revises it; and the guide linted. No test spends AI: tests/fake_ai.py
answers as scripted."""
from __future__ import annotations

import json
import re

import pytest

from ergostat.query import drafter as qd
from ergostat.query import pagedrafter as pd
from ergostat.spec.dashboards import DRAW, templates_problem
from ergostat.web.server import Live

from .test_page_drafter import CONFIRM, COUNT, GOOD, PLAN, TWO, dashboard, project
from .test_query_drafter import prompts, scripted

GUIDE = qd.TEMPLATE / "page-design.md"
BIBLE = qd.TEMPLATE.parents[2].parent / "docs" / "DESIGN-BIBLE.md"


def text() -> str:
    return GUIDE.read_text(encoding="utf-8")


# ---- the briefs

def test_the_drafter_s_brief_holds_the_whole_guide_and_the_adapter_s_its_short_form(tmp_path):
    spec = project(tmp_path).model.spec
    brief = pd._brief(spec, "which prs are stuck", "", {}, "")
    assert "DESIGN_GUIDE" not in brief and "## The design guide: How to design a page well" in brief
    for part in ("## In short", "## 2. Choosing the encoding", "## 7. Anti-patterns", "## 8. Worked examples",
                 "## The checklist", "Cleveland and McGill", "Answer the question first", '{"confirmed": '):
        assert part in brief, part
    assert brief.index("## The design guide") < brief.index("## The four sources") < brief.index("## The model you")
    adapter = pd._brief(spec, "which prs are stuck", "", {}, "", "page-adapter", "page-adapter.md")
    assert "DESIGN_SHORT" not in adapter and pd.guide("In short") in adapter
    assert "## 8. Worked examples" not in adapter and "## The checklist" not in adapter
    assert len(adapter) < len(brief) / 3                      # the adapter's brief stays small
    assert pd.guide("The checklist").startswith("Check the page against each line")
    assert pd.revised(TWO_SAVED, TWO_SAVED[:1]) == 1 and pd.revised(TWO_SAVED, TWO_SAVED[::-1]) == 0
    assert pd.revised(TWO_SAVED, [TWO_SAVED[0], {**TWO_SAVED[1], "title": "Which"}, TWO_SAVED[1]]) == 1
    assert pd.checked_words(1) == "checked against the design guide; revised 1 panel"


# ---- the self-check

TWO_SAVED = [{"panel": "stat", "title": "How many", "size": "m", "query": {"sql": COUNT}},
             {"panel": "table", "title": "Which prs", "size": "m", "query": {"sql": GOOD}}]

REVISED = dashboard({"title": "How many prs are open", "source": "sql", "query": COUNT, "kind": "stat", "size": "s",
                     "says": ["{n} open"]},
                    {"title": "Which prs are open, the most events first", "source": "sql", "query": GOOD,
                     "kind": "table", "size": "l"}, title="Open prs, checked")


def test_the_self_check_turn_shows_the_checklist_and_the_first_rows_and_a_revision_replaces_the_draft(tmp_path, monkeypatch):
    p = project(tmp_path)
    f = scripted(tmp_path, monkeypatch, [PLAN, TWO, REVISED])
    got = pd.answer(Live(p), p, {"question": "which prs are open", "place": "new"})
    assert got["ok"] and got["turns"] == 3 and got["cost_usd"] == pytest.approx(0.03)
    assert got["title"] == "Open prs, checked"
    assert [x["title"] for x in got["panels"]] == ["How many prs are open", "Which prs are open, the most events first"]
    assert got["panels"][0]["says"] == ["{n} open"] and got["panels"][1]["size"] == "l"
    assert got["checked"] == {"revised": 2, "words": "checked against the design guide; revised 2 panels"}
    ask = prompts(f)[2]
    assert "Every panel passes" in ask and "1. **Answer first, above the fold.**" in ask
    assert '"title": "Which prs"' in ask and "its first rows:" in ask and "n: 3" in ask and "id: pr/" in ask
    (drafted,) = [e["data"] for e in p.events.query(n=None, item=got["of"], type="ergostat.question.drafted")]
    assert drafted["checked"] == got["checked"] and drafted["panels"] == [x["title"] for x in got["panels"]]
    # recorded in its session: the checklist asked, and the revision run
    lines = [e for e in p.events.query(n=None, type="claude.message") if "revision" in json.dumps(e.get("data"))]
    assert lines


def test_a_confirmation_keeps_the_draft_and_a_failing_revision_leaves_it_standing(tmp_path, monkeypatch):
    p = project(tmp_path)
    live = Live(p)
    scripted(tmp_path, monkeypatch, [PLAN, TWO, CONFIRM])
    got = pd.answer(live, p, {"question": "which prs are open"})
    assert got["ok"] and [x["title"] for x in got["panels"]] == ["How many prs are open", "Which prs"]
    assert got["checked"] == {"revised": 0, "words": "checked against the design guide; it stands as drafted"}
    bad = dashboard({"title": "Nonsense", "source": "sql", "query": "select nonsense", "kind": "table"})
    (tmp_path / "answers.json.n").unlink()
    scripted(tmp_path, monkeypatch, [PLAN, TWO, bad])
    got = pd.answer(live, p, {"question": "which prs are open now"})
    assert got["ok"] and [x["title"] for x in got["panels"]] == ["How many prs are open", "Which prs"]
    assert got["checked"]["revised"] == 0 and "did not pass" in got["checked"]["words"] and not got["dropped"]


def test_the_adapter_has_no_self_check(tmp_path, monkeypatch):
    from .test_page_drafter import keep
    p = project(tmp_path)
    live = Live(p)
    keep(p, live, "how many prs are open", "new", [{"panel": "stat", "title": "How many", "query": {"sql": COUNT}}])
    f = scripted(tmp_path, monkeypatch, [dashboard({"title": "How many prs", "source": "sql", "query": COUNT,
                                                    "kind": "stat"})])
    got = pd.answer(live, p, {"question": "how many prs are open today", "place": "new", "after": "program",
                              "rung": "narrow-ai"})
    assert got["ok"] and got["rung"] == "narrow-ai" and got["checked"] is None and len(prompts(f)) == 1


# ---- the guide, linted

def bible_components() -> list[str]:
    out = []
    for line in BIBLE.read_text(encoding="utf-8").splitlines():
        if re.match(r"### C\d+\. ", line):
            for part in line[4:].split(" · "):
                out.append(re.sub(r"^C\d+\.\s*", "", part).split(" — ")[0].split(" (")[0].strip())
    return out


def test_the_guide_names_every_component_the_bible_lists_and_each_kind_the_drafter_may_choose():
    names = bible_components()
    assert len(names) == 18 and "Transcript" in names and "Process map" in names
    t = text()
    for n, name in enumerate(names, 1):
        assert f"C{n} {name}" in t, name
    for kind in qd.KINDS:
        assert re.search(rf"\| `{re.escape(kind)}`[^|]*\|[^\n]*\| yes \|", t), kind


def examples() -> list[dict]:
    return [json.loads(b) for b in re.findall(r"```\n(\{\"dashboard\".*?)\n```", text(), re.S)]


def test_the_worked_examples_are_whole_pages_the_drafter_could_give():
    got = examples()
    assert 3 <= len(got) <= 5
    width = {"s": 1, "m": 1.5, "l": 2, "full": 3}
    for d in got:
        panels = d["dashboard"]["panels"]
        assert pd.LEAST <= len(panels) <= pd.MOST and d["dashboard"]["title"]
        row = 0.0
        for x in panels:
            assert x["kind"] in qd.KINDS and x["source"] in qd.SOURCES and x["size"] in pd.SIZES, x["title"]
            assert set(x.get("draw") or {}) <= set(DRAW[x["kind"]]), (x["title"], set(x["draw"]) - set(DRAW[x["kind"]]))
            assert "says" not in x or templates_problem(x["says"]) is None, x["title"]
            assert x["title"][0].isupper() and not x["title"].isupper()
            row += width[x["size"]]
            assert row <= 3, f"{x['title']}: its row does not add up"
            row = 0.0 if row == 3 else row
        assert row == 0, f"{d['dashboard']['title']}: its last row does not add up"
        assert sum("$" in x["query"] for x in panels) >= len(panels) - 1    # the page's words, never their values


def fields(x, out: list) -> list:
    if isinstance(x, dict):
        out += [k for k in x]
        out += [v for k, v in x.items() if k in ("name", "category", "value", "lane", "label") and isinstance(v, str)]
        for v in x.values():
            fields(v, out)
    elif isinstance(x, list):
        for v in x:
            fields(v, out)
    return out


def test_the_guide_keeps_ergostat_s_words_and_names_no_one_it_should_not():
    t = text()
    assert len(t.split()) < 6000                                 # a sonnet call stays affordable
    for d in examples():
        names = fields(d, [])
        assert not {"group", "feed", "task", "worker", "machine"} & set(names)
        assert not any(re.search(r"\b(group|feed|task)\b", json.dumps(x["title"])) for x in d["dashboard"]["panels"])
    # "group" and "feed" are named only as words not to use (quoted), never as ergostat's own
    for m in re.finditer(r"\b(group|feed|groups|feeds)\b", t):
        assert t[m.start() - 1] in "\"`", t[m.start() - 40:m.end() + 20]
    # no proper name but the field's authors and ergostat's own: an employer's (a system, a person) never
    prose = re.sub(r"`[^`]*`", "", re.sub(r"```.*?```", "", t, flags=re.S))
    named = {m.group(1) for m in re.finditer(r"(?<=[a-z,;&] )([A-Z][A-Za-z']+)", prose)}
    known = {"AI", "Agents", "Analysis", "Bible's", "Cleveland", "DESIGN", "Dashboard", "Design", "Display", "Few",
             "Inbox", "Information", "McGill", "Munzner", "Murray", "Murray's", "Perception", "Quantitative", "Robert",
             "SQL", "Sterman", "Sterman's", "Supervisor", "Tufte", "Tufte's", "Vensim", "Vensim's", "Visual",
             "Visualization", "Ware"}
    assert named <= known, named - known
