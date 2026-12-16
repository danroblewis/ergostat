"""The page designs (web/ui/src/lib/designs): the project's `page-design:` checked by the model, the sets the Python and
the page know the same, the project's default handed to the page (GET /api/routes), and each set's default dashboards
(current.json: the only one since 2026-12-05) checked as the model checks an owner's dashboards: every panel a kind it has, every option one its component
takes, every query one that reads."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
import yaml

from ergostat import model as mdl
from ergostat.spec import read
from ergostat.spec.dashboards import DESIGNS
from ergostat.store import Project
from ergostat.web.server import Live, _answer

ROOT = Path(__file__).resolve().parent
UI = ROOT.parent / "ergostat" / "web" / "ui" / "src" / "lib" / "designs"
FIXTURE = ROOT / "fixtures" / "model-query"
# a page of one thing: the dashboard drawn in its place (spec/dashboards.py PAGES)
IN_PLACE = {"goal": "goal", "materialization": "materialization", "agent": "agent", "item": "item", "session": "item"}


def model(tmp_path: Path, extra: str = "") -> Path:
    d = tmp_path / "chirp"
    shutil.copytree(FIXTURE, d)
    f = d / "ergostat.yaml"
    f.write_text(f.read_text() + extra)
    return f


def errors(f: Path) -> list:
    return [x for x in read(f)[1] if x.level == "error"]


def test_page_design_is_current_and_a_removed_one_is_a_finding(tmp_path):
    """One set of default pages is left (owner, 2026-12-05: "remove other dashboards"): `page-design: current` reads,
    a removed design (v1 to v5) is said as a finding and current drawn, any other word is an error."""
    f = model(tmp_path, "page-design: current\n")
    assert errors(f) == [] and read(f)[0].page_design == "current"
    f.write_text(f.read_text().replace("page-design: current", "page-design: v2"))
    assert errors(f) == [] and read(f)[0].page_design == ""
    assert "removed-page-design" in [x.code for x in read(f)[1]]
    f.write_text(f.read_text().replace("page-design: v2", "page-design: v9"))
    (bad,) = errors(f)
    assert bad.code == "bad-page-design" and "current" in bad.message


def test_page_design_unset_is_none_and_belongs_in_the_main_file(tmp_path):
    f = model(tmp_path, "include: [more.yaml]\n")
    assert read(f)[0].page_design == ""
    (f.parent / "more.yaml").write_text("page-design: current\n")
    assert [x.code for x in errors(f)] == ["page-design-in-include"]


def test_the_page_knows_the_same_sets():
    said = re.search(r"export const DESIGNS = \[([^\]]*)\]", (UI / "index.ts").read_text()).group(1)
    assert tuple(re.findall(r'"([^"]+)"', said)) == DESIGNS == ("current",)
    assert sorted(x.name for x in UI.glob("*.json")) == ["current.json", "slice-view.json"]


def test_the_projects_design_is_handed_to_the_page(tmp_path):
    f = model(tmp_path, "page-design: current\n")
    p = Project(mdl.load(f.parent))
    assert _answer(Live(p), "routes", {}, p)["design"] == "current"


def _as_dashboards(pages: dict, items: dict, lists: dict | None = None) -> dict:
    """A design's pages as the model's dashboards: a page of the system by its name, a page of one thing in its place."""
    def entry(d: dict) -> dict:                       # (a row's panels too: the page's handle is never written)
        return {k: [entry(x) for x in v] if k == "panels" else v for k, v in d.items() if k != "id"}

    def plain(d_: dict, **more) -> dict:
        return {"title": d_["title"], **more, **({"variables": d_["variables"]} if d_.get("variables") else {}),
                "panels": [entry(d) for d in d_["panels"]]}
    out = {}
    for name, page in pages.items():
        out[f"design-{name}" if name in IN_PLACE else name] = plain(page, **({"page": IN_PLACE[name]} if name in IN_PLACE else {}))
    for materialization, page in items.items():
        out[f"design-item-{materialization.replace('.', '-')}"] = plain(page, page="item")
    for materialization, page in (lists or {}).items():      # (a materialization's own list: drawn in its list's place)
        out[f"design-list-{materialization.replace('.', '-')}"] = plain(page, page="materialization")
    return out


TRACE_PAGES = ("ergostat.run", "ergostat.episode")     # item pages binding more words than an item's (ITEM_BINDS)

# each design's own pages (every other page is today's: current's, which has every page), and the materializations it gives
# an item page of their own
DESIGN_PAGES = {
    "current": ({"overview", "diagrams", "goals", "agents", "inbox", "agent", "goal", "item", "session",
                 "materialization",
                 *(f"part-{k}" for k in ("gap", "stock", "flow", "process", "sum", "valve", "controller", "sensor", "sampler"))},
                {"ergostat.inbox", "ergostat.run", "ergostat.episode"}),
}


@pytest.mark.parametrize("design", ["current"])
def test_a_designs_dashboards_are_what_the_model_checks(tmp_path, design):
    s = json.loads((UI / f"{design}.json").read_text())
    boards = _as_dashboards(s["pages"], s.get("items", {}), s.get("lists", {}))
    assert (set(s["pages"]), set(s.get("items", {}))) == DESIGN_PAGES[design]
    assert set(s.get("lists", {})) == ({"ergostat.ladder"} if design == "current" else set())
    # (the model draws one dashboard in an item's place: each of the design's item pages is checked in a model of its own)
    boards = {k: b for k, b in boards.items() if k not in {f"design-item-{p.replace('.', '-')}" for p in TRACE_PAGES}}
    items = [k for k, b in boards.items() if b.get("page") == "item" or k.startswith("design-list-")]
    rest = {k: b for k, b in boards.items() if k not in items}
    for i, one in enumerate([rest, *({k: boards[k]} for k in items)]):
        f = model(tmp_path / str(i), yaml.safe_dump({"dashboards": one}, sort_keys=False, allow_unicode=True))
        assert [str(e) for e in errors(f)] == []
    # a run's and an episode's page (their trace, story 14) bind their block and its goal too (ITEM_BINDS): checked as one
    # item's own page of that built-in materialization is, with the words it binds
    for i, (materialization, page) in enumerate((k, v) for k, v in s.get("items", {}).items() if k in TRACE_PAGES):
        own = {k: v for k, v in _as_dashboards({}, {materialization: page})[f"design-item-{materialization.replace('.', '-')}"].items()
               if k != "page"}
        f = model(tmp_path / f"trace{i}", yaml.safe_dump({"pages": {materialization: {"items": {"some-block/x1": own}}}},
                                                       sort_keys=False, allow_unicode=True))
        assert [str(e) for e in errors(f)] == [], materialization


# ---- what v2's pages read, said as it is (the live check of 2026-11-29)
@pytest.fixture(scope="module")
def chirp(tmp_path_factory):
    import time as _t
    f = model(tmp_path_factory.mktemp("answers"))
    p = Project(mdl.load(f.parent))
    now = _t.time()
    for i in range(5):
        p.events.add("aws.eventbridge", item=f"i-{i}", source="ec2-feed", data={"n": i}, at=now - 30 - 120 * i)
    p.events.add("aws.eventbridge", item="i-x", source="ec2-feed/ec2", at=now - 10)
    p.events.add("aws.eventbridge", item="v-1", source="ebs-feed", at=now - 7200)       # before the window
    return p, Live(p), now


def ask(chirp, text, values=None):
    import time as _t
    from ergostat.modelquery.answer import answer
    p, live, now = chirp
    return answer(live, p, text, {"system": "", **(values or {})}, now - 3600, now, 60, _t.monotonic() + 10, False)


def test_each_blocks_events_are_counted_from_the_index_in_the_window_and_its_last_minute(chirp):
    got = ask(chirp, "all | keep block.ec2-feed | show recorded, a minute | as table")
    assert got["rows"] == [["block.ec2-feed", 6, 2]]
    assert all(c["source"] == "events" for c in got["compiled"])
    s = ask(chirp, "all | keep block.ec2-feed | events | as series")
    (one,) = s["series"]
    assert one["kind"] == "count" and sum(v or 0 for v in one["values"]) == 6 and s["unit"] == "events"
    first = next(i for i, v in enumerate(one["values"]) if v is not None)
    assert first > 0 and set(one["values"][:first]) == {None}        # before its first event: not recording, not 0
    assert all(v is not None for v in one["values"][first:])


def test_a_series_of_parts_the_model_has_not_is_not_measurable_yet_never_an_error(chirp):
    got = ask(chirp, "all | where kind = stock and name = nowhere | as series")
    assert got["series"] == [] and "not measurable yet" in got["empty"]


def test_a_goal_says_what_it_keeps_in_words_and_where_it_is_stuck_only_when_it_is(chirp):
    got = ask(chirp, "(all; ergostat) | where kind = goal | show keeps, r, state, stuck at | as table")
    rows = {r[0]: r[1:] for r in got["rows"]}
    assert rows["goal.requests-handled"][:2] == ["unanswered-requests at 0", "≤ 0"]
    assert all(r[3] is None for r in rows.values() if r[2] not in ("stuck", "correcting"))
    doc = ask(chirp, "ergostat | goal $goal | where kind = goal | show state, keeps | as document", {"goal": "model-fits"})
    assert list(doc["value"]) == ["state", "keeps"]                     # no part's id among its fields


def test_a_reading_shown_of_no_parts_is_no_rows_never_an_error(chirp):
    """v3's goal line: a goal modelling has not got (its drafting off) answers nothing, said by the panel's empty."""
    got = ask(chirp, "all | where kind = goal and name = nowhere | show state, keeps, stuck at | as document")
    assert "error" not in got and not got.get("rows")


def test_no_design_says_group_or_feed():
    """The owner's words (docs/stories/01: "never use undefined words"): no design's text a reader sees (titles, notes,
    captions, empty states, column titles) says "group" or "feed"; a collector is named by its block, an
    unexplained-events item by its source and type. SQL and field names are not text a reader sees."""
    import json
    import re
    seen = {"title", "note", "says", "empty", "text", "of", "caption", "group_head"}
    bad = re.compile(r"\b(groups?|feeds?)\b", re.I)
    found = []

    def walk(x, where):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in seen and isinstance(v, (str, list)):
                    for s in ([v] if isinstance(v, str) else v):
                        if isinstance(s, str) and bad.search(re.sub(r"\{[^}]*\}|[a-z0-9]+-feed", "", s)):
                            found.append(f"{where}.{k}: {s}")
                walk(v, f"{where}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{where}[{i}]")

    for f in sorted((ROOT.parent / "ergostat" / "web" / "ui" / "src" / "lib" / "designs").glob("*.json")):
        walk(json.loads(f.read_text()), f.name)
    assert found == []
