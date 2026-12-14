"""docs/DASHBOARDS.md's panels are real: every panel in it (a Design Bible component, ``{panel, query, draw}``: the
query panel folded into the components, D9) is put in a dashboard of the document's own example model and checked as
``ergostat check`` checks it, and its queries are asked of the query API (``GET /api/query``) over a record of that
model, each answering with a value. The rules the document states as checks
hold for every panel not marked bad, and each bad panel breaks exactly the rule it is marked with. The document is one
of ``ergostat help``'s guides, linked from the agent guide and the ergostat-author skill."""

from __future__ import annotations

import base64
import copy
import json
import re
import tomllib
from pathlib import Path

import pytest
import yaml

from ergostat import helpdocs
from ergostat import model as mdl
from ergostat.query.presets import expand
from ergostat.spec import read
from ergostat.spec.dashboards import sent
from ergostat.store import Project
from ergostat.web.server import Live, api

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "DASHBOARDS.md"
MARK = re.compile(r"^<!-- (?:panel: ([\w-]+)(?:, (fix|bad: ([\w-]+)))?|(example model)) -->$")
FENCE = re.compile(r"^```(\w*)")
T = 1_795_400_000.0          # the window's end: the record below is the day before it
DAY = 86400.0
KINDS = ("time-chart", "bars", "stat", "table")   # the components the document's panels are
RULES = ("no-decision", "duration-averaged", "units-apart", "stacked-not-a-whole", "too-many-groups", "flow-as-a-count",
         "threshold-unnamed")


def blocks() -> list[dict]:
    """Each fenced block: its language, text, line, and the mark on the line just before it (if any)."""
    lines, out = DOC.read_text(encoding="utf-8").splitlines(), []
    i = 0
    while i < len(lines):
        if f := FENCE.match(lines[i]):
            start, body = i, []
            i += 1
            while not lines[i].startswith("```"):
                body.append(lines[i])
                i += 1
            m = MARK.match(lines[start - 1]) if start else None
            out.append({"lang": f[1], "text": "\n".join(body), "at": f"DASHBOARDS.md:{start + 1}",
                        "name": m and m[1], "role": None if not m else "model" if m[4] else "bad" if m[3] else m[2] or "good",
                        "rule": m and m[3]})
        i += 1
    return out


BLOCKS = blocks()
PANELS = [b for b in BLOCKS if b["name"]]


def seeded(tmp_path) -> Project:
    """The example model, and a day of its record: 40 requests, a sixth left working, a sixth in review, a sixth failed,
    the rest done; fifteen requesters, three sizes; the backlog and the busy agents read every five minutes."""
    model = next(b for b in BLOCKS if b["role"] == "model")
    (tmp_path / "ergostat.yaml").write_text(model["text"] + "\n")
    p = Project(mdl.load(tmp_path))
    for n in range(40):
        t0, rid = T - DAY + 600 + n * 2000, f"request/{n}"
        steps = [(0, "request.opened", {"requester": f"person-{n % 15}", "size": "sml"[n % 3], "cost_usd": 0.1}),
                 (300, "request.started", {"cost_usd": 0.4 + n % 3})]
        if n % 6 != 0:
            steps.append((300 + 600 * (1 + n % 4), "request.reviewed", {"cost_usd": 0.2}))
        if n % 6 == 5:
            steps.append((4000, "request.failed", {}))
        elif n % 6 not in (0, 1):
            steps.append((5000, "request.done", {"cost_usd": 0.1}))
        for dt, ty, data in steps:
            if t0 + dt < T:
                p.events.add(ty, item=rid, data=data, at=t0 + dt)
    for i in range(int(DAY // 300)):
        p.measurements.add("sensor/backlog.count", float(5 + i % 11), at=T - DAY + i * 300)
        p.measurements.add("sensor/agents.busy", float(i % 5), at=T - DAY + i * 300)
    return p


def answers(p, cfg: dict) -> list[dict]:
    """The panel's queries asked as the dashboard asks them (its entries written out, a query asked alike sent once:
    spec/dashboards.py ``sent``), over the day before ``T``, each answer by its entry's id."""
    flat, wanted = sent(expand(cfg["query"]))
    body = {"since": "1d", "until": T, "points": 120, "queries": flat}
    q = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    by = {r["id"]: r for r in api(Live(p), "query", {"q": [q]})["results"]}
    return [{**by[went], "id": mine} for mine, went in wanted]


def problems(tmp: Path, cfg: dict) -> list[str]:
    """What ``ergostat check`` says of the panel in a dashboard of the example model: its errors."""
    model = next(b for b in BLOCKS if b["role"] == "model")["text"]
    panel = {k: v for k, v in cfg.items() if k != "id"}
    (tmp / "ergostat.yaml").write_text(model + "\ndashboards:\n  doc:\n    title: A dashboard\n    panels:\n      - "
                                       + json.dumps(panel) + "\n")
    _, found = read(tmp / "ergostat.yaml")
    return [x.message for x in found if x.level == "error"]


def checked(tmp: Path, cfg: dict, got: list[dict]) -> None:
    """The panel is one the model checks clean, and every query answered with a value."""
    assert cfg["panel"] in KINDS and cfg.get("size", "m") in ("s", "m", "l", "full")
    assert isinstance(cfg.get("title"), str) and cfg["title"]
    said = problems(tmp, cfg)
    assert not said, said
    qs = cfg["query"]
    assert isinstance(qs, list) and 1 <= len(qs) <= 12 and len({q["id"] for q in qs}) == len(qs)
    assert [r["id"] for r in got] == [q["id"] for q in qs]
    for r in got:
        assert "error" not in r, r
        assert any(v for s in r["series"] for v in s["values"] if v is not None), f"query {r['id']} answered nothing"


def breaches(cfg: dict, got: list[dict]) -> set[str]:
    """Which of the document's checkable rules the panel breaks."""
    out, qs, draw = set(), cfg["query"], cfg.get("draw") or {}
    plotted = cfg["panel"] == "time-chart"
    if not (cfg.get("note") or "").strip():
        out.add("no-decision")
    if plotted and any(q.get("measure") == "time_in_state" and q.get("agg") == "avg" for q in qs):
        out.add("duration-averaged")
    if len({r["unit"] for r in got}) > 1:
        out.add("units-apart")
    if draw.get("stack", "none") != "none" and not (len(qs) == 1 and qs[0].get("group_by")):
        out.add("stacked-not-a-whole")
    if any(r.get("capped") for r in got):
        out.add("too-many-groups")
    flow = lambda q: q.get("measure") in ("entries", "exits") or q["source"] == "events"   # noqa: E731
    fixed = lambda q: q.get("bucket") not in (None, "auto")                               # noqa: E731
    if plotted and any(flow(q) and q.get("transform", "none") == "none" and (draw.get("style") != "bars" or not fixed(q))
                       for q in qs):
        out.add("flow-as-a-count")
    band = draw.get("band")
    if isinstance(band, dict) and not (band.get("label") or "").strip():
        out.add("threshold-unnamed")
    return out


@pytest.fixture(scope="module")
def record(tmp_path_factory):
    return seeded(tmp_path_factory.mktemp("dashboards"))


def test_every_example_config_in_the_document_is_marked_and_loads():
    assert len(PANELS) >= 25, len(PANELS)
    unmarked = [b["at"] for b in BLOCKS if b["lang"] == "json" and not b["name"]]
    assert not unmarked, f"a json block with no panel mark, so no test reads it: {unmarked}"
    assert all(b["lang"] == "json" for b in PANELS) and [b["lang"] for b in BLOCKS if b["role"] == "model"] == ["yaml"]
    assert all(b["lang"] in ("json", "yaml") for b in BLOCKS), [b["at"] for b in BLOCKS]
    ids = [json.loads(b["text"])["id"] for b in PANELS]
    assert all("panel" in json.loads(b["text"]) for b in PANELS), "a panel with no kind"
    assert len(set(ids)) == len(ids), "two panels with one id"
    bad = {b["name"] for b in PANELS if b["role"] == "bad" and b["rule"] != "no-decision"}   # (its fix is removing it)
    assert len(bad) >= 6 and bad <= {b["name"] for b in PANELS if b["role"] == "fix"}, "a bad panel with no fix"
    assert {b["rule"] for b in PANELS if b["role"] == "bad"} == set(RULES), "a rule no bad panel shows"
    assert isinstance(yaml.safe_load(next(b["text"] for b in BLOCKS if b["role"] == "model")), dict)


@pytest.mark.parametrize("block", PANELS, ids=lambda b: f"{b['name']}-{b['role']}-{b['at'].split(':')[1]}")
def test_each_panel_is_answered_by_the_query_api_and_keeps_its_rules(record, block, tmp_path):
    cfg = json.loads(block["text"])
    got = answers(record, cfg)
    checked(tmp_path, cfg, got)
    if block["role"] == "bad":
        assert breaches(cfg, got) == {block["rule"]}, f"{block['at']}: marked {block['rule']}"
    else:
        assert breaches(cfg, got) == set(), f"{block['at']}: a panel the document recommends breaks its rules"


@pytest.mark.parametrize("break_it", [
    lambda c: c["query"][0].update(state="finished"),               # a state the model does not have
    lambda c: c["query"][0].update(source="moves", measure="dwell"),   # a measure the query API does not know
    lambda c: c["query"][0].update(materialization="ticket"),            # a materialization the model does not have
    lambda c: c.update(draw={"style": "wavy"}),                     # a style the time chart does not draw
    lambda c: c.update(draw={"stack": "piled"}),
    lambda c: c.update(draw={"colour": "red"}),                     # an option it does not take
    lambda c: c.update(panel="pie"),
    lambda c: c.update(panel="query"),                              # the kind folded into the components (D9)
])
def test_the_check_fails_a_broken_panel(record, break_it, tmp_path):
    cfg = copy.deepcopy(json.loads(next(b["text"] for b in PANELS if b["name"] == "flowing")))
    checked(tmp_path, cfg, answers(record, cfg))
    break_it(cfg)
    with pytest.raises((AssertionError, KeyError)):
        checked(tmp_path, cfg, answers(record, cfg))


def test_it_is_a_guide_of_ergostat_help_and_linked_for_agents(capsys):
    assert helpdocs.read("dashboards") == DOC.read_text(encoding="utf-8")
    wheel = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert wheel["force-include"]["docs/DASHBOARDS.md"] == "ergostat/help/dashboards.md"
    from ergostat.cli import main
    assert main(["help"]) == 0 and "ergostat help dashboards" in capsys.readouterr().out
    for doc in ("docs/AGENT-GUIDE.md", "docs/skills/ergostat-author/SKILL.md"):
        text = (ROOT / doc).read_text(encoding="utf-8")
        assert "DASHBOARDS.md" in text and "ergostat help dashboards" in text, doc
