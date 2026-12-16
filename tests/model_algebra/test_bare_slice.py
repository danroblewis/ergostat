"""The bare slice as the Query page asks it (docs/stories/11-the-whole-slice-on-the-query-page.md, the gaps G1 to G4),
on Story 1's fixture: the plan (which sections a slice has, cheaply), a section asked under the exploring bounds (a
drawing folded to 120 parts, a table's first rows), a table's total after ``first N`` the count before the cut, and
the narrowing steps sent with each section."""

from __future__ import annotations

import base64
import json
import time

from ergostat.modelquery.answer import BARE, SECTIONS, answer
from ergostat.modelquery.complete import problem


def ask(w, text: str, bare=False) -> dict:
    return answer(w.live, w.p, text, w.values, w.since, w.until, 60, time.monotonic() + 60, bare=bare)


def test_the_plan_names_each_section_and_answers_none(story1):
    got = ask(story1, "all", bare="plan")
    assert got["shape"] == "slice" and got["plan"] is True
    names = [s["section"] for s in got["sections"]]
    assert [SECTIONS.index(n) for n in names] == sorted(SECTIONS.index(n) for n in names), "12.2's order"
    assert {"dynamics", "control", "parts", "items", "readings", "events", "runs"} <= set(names)
    for s in got["sections"]:
        assert not {"rows", "nodes", "series", "events"} & set(s), f"{s['section']}: the plan answers no section"
        assert s["ask"] == s["section"]
        assert s["keep"].endswith(s["heading"]), "the heading's step keeps the section alone"
    assert got["parts"] == 64          # (the user's systems: ergostat's own, 110 more, are the system ergostat)
    assert got["took_ms"] < 50 * 4, "the structure only (12.4: 50 ms; four times that on a loaded machine)"


def test_the_plan_says_why_a_section_is_absent(story1):
    got = ask(story1, "all | keep block.stopper", bare="plan")
    absent = {a["section"]: a["why"] for a in got["absent"]}
    assert {"dynamics", "control", "process", "items"} <= set(absent)
    assert absent["dynamics"] == "no stock, flow or auxiliary in it"
    assert "process" not in {s["section"] for s in got["sections"]}


def test_items_are_the_slices_own_materializations_first(story1):
    items = [s for s in ask(story1, "all", bare="plan")["sections"] if s["section"] == "items"]
    assert 1 <= len(items) <= BARE["materializations"]
    assert not items[0]["materialization"].startswith("ergostat."), [s["materialization"] for s in items]
    assert items[0]["materializations"] >= len(items), "how many materializations had items, beside those shown"


def test_each_narrowing_step_is_a_query_that_reads(story1):
    for text in ("all", "all | goal tasks-running-held"):
        got = ask(story1, text, bare="plan")
        steps = [(s["section"], n) for s in got["sections"] for n in s["narrow"]]
        assert steps, text
        for section, n in steps:
            assert n.startswith("| "), n
            assert problem(story1.p.model, f"{text} {n}") is None, f"{section}: {text} {n}"
    control = next(s for s in ask(story1, "all", bare="plan")["sections"] if s["section"] == "control")
    assert "| goals stuck" in control["narrow"], control["narrow"]


def test_a_table_after_first_says_the_count_before_the_cut(story1):
    whole = ask(story1, "all | materialization task | items | as table")
    cut = ask(story1, "all | materialization task | items | first 20 | as table")
    assert len(cut["rows"]) == 20
    one = ask(story1, "all | materialization task | items | first 1 | as table")
    assert cut["total"] == one["total"] >= len(whole["rows"]) > 20, (cut["total"], one["total"], len(whole["rows"]))
    runs = ask(story1, "all | runs | as table")
    first = ask(story1, "all | runs | first 3 | as table")
    assert len(first["rows"]) == 3 and first["total"] == len(runs["rows"]) > 3


def test_a_drawing_of_a_big_slice_folds_to_120_parts(story1):
    plain = ask(story1, "(all; ergostat)\n| as dynamics")
    assert "folded" not in plain, "as dynamics on its own keeps today's bounds (12.3)"
    for view in ("dynamics", "control"):
        got = ask(story1, f"(all; ergostat)\n| as {view}", bare=view)
        assert got["folded"], "174 parts: past 120, the largest system folded"
        assert got["drawn_parts"] <= BARE["drawn"]
        assert got["cut_line"] == f"{got['drawn_parts']} of 174 parts drawn: {', '.join(got['folded'])} folded to a box"
    small = ask(story1, "all | goal tasks-running-held\n| as control", bare="control")
    assert "folded" not in small and small["cut_line"] == "9 parts"


def test_a_section_says_what_was_cut(story1):
    parts = ask(story1, "all\n| as table", bare="parts")
    assert len(parts["rows"]) == BARE["parts"] and parts["total"] == 64
    assert parts["cut_line"] == "first 50 of 64 parts"
    series = ask(story1, "all\n| as series", bare="readings")
    assert len(series["series"]) == BARE["series"] < series["total"]
    assert series["cut_line"] == f"12 of {series['total']:,} series"
    log = ask(story1, "all\n| events | first 50 | as log", bare="events")
    assert log["cut_line"] == f"newest 50 of {log['total']:,} events"
    items = ask(story1, "all | materialization task | items | first 20 | as table", bare="items")
    assert items["cut_line"].startswith("first 20 of ") and items["cut_line"].endswith(" task items")


def test_the_whole_bare_slice_carries_the_steps_and_the_cuts(story1):
    got = ask(story1, "all", bare=True)
    for s in got["sections"]:
        assert "narrow" in s and "heading" in s and s.get("cut_line"), s["section"]
    assert got["first_ms"] is not None and "absent" in got


def test_a_fork_plans_its_members_in_the_order_written(story1):
    text = "all | goal tasks-running-held | as (control\n runs | table)"
    got = ask(story1, text, bare="plan")
    assert got["shape"] == "fork" and got["plan"] is True
    assert [s["section"] for s in got["sections"]] == ["control", "runs | table"]
    assert all(s["ask"] == "member" and s["keep"] == s["query"] for s in got["sections"])
    m = ask(story1, got["sections"][1]["query"], bare="member")
    assert m["cut_line"] == f"{m['total']} runs"
    whole = ask(story1, text, bare=True)
    assert [x["section"] for x in whole["members"]] == ["control", "runs | table"]


def test_a_query_that_is_not_a_bare_slice_is_answered_as_always(story1):
    for bare in ("plan", "parts"):
        got = ask(story1, "all | goals | show name | as table", bare=bare)
        assert got["shape"] == "table" and not got.get("plan")


def test_the_query_engine_takes_bare_on_a_model_query(story1):
    from ergostat.query import answer as query_answer

    def encode(d: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    raw = encode({"since": 3600, "points": 60, "queries": [
        {"id": "p", "source": "model", "text": "all", "bare": "plan"},
        {"id": "s", "source": "model", "text": "all\n| as table", "bare": "parts"}]})
    got = {r["id"]: r for r in query_answer(story1.live, story1.p, raw)["results"]}
    assert got["p"]["plan"] is True and got["p"]["sections"], got["p"]
    assert got["s"]["cut_line"] == "first 50 of 64 parts"
    bad = {"since": 3600, "points": 60, "queries": [{"id": "x", "source": "model", "text": "all", "bare": "every"}]}
    try:
        said = query_answer(story1.live, story1.p, encode(bad))["results"][0].get("error")
    except Exception as e:                            # (a malformed request: refused whole)
        said = str(e)
    assert said and "bare" in said, said
    assert json.dumps(got["p"])


def test_the_engine_faults_open_are_in_every_bare_slice_and_none_when_cleared(story1):
    """The header counts the engine's open faults on every page: the plan offers their objects (items) and, after the
    events, their record (a log), each of the materialization ergostat.fault; none once they clear."""
    from ergostat.faults import FAULT, Faults
    f = Faults(story1.p)
    f.failed("evaluating", "boom")
    try:
        got = [s for s in ask(story1, "all", bare="plan")["sections"] if s.get("materialization") == FAULT]
        assert [s["section"] for s in got] == ["items", "events"], got
        assert all("where state = 'open'" in s["query"] for s in got)
    finally:
        f.ok("evaluating")
    assert not [s for s in ask(story1, "all", bare="plan")["sections"] if s.get("materialization") == FAULT]


def test_a_count_of_items_is_one_line_named_by_what_it_counts(story1):
    """``items | count by time`` over several materializations is one line, the counts of each bucket added, named "items"
    (it was each materialization's buckets interleaved as one line named "count"); over one materialization, named by it."""
    many = ask(story1, "(all; ergostat) | items | count by time | as series")
    assert [s["name"] for s in many["series"]] == ["items"]
    times = many["series"][0]["times"]
    assert len(times) == len(set(times)), "one value a bucket"
    one = ask(story1, "all | materialization task | items | count by time | as series")
    assert [s["name"] for s in one["series"]] == ["task"]
    assert sum(v or 0 for v in many["series"][0]["values"]) > sum(v or 0 for v in one["series"][0]["values"]) > 0
