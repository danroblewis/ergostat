"""examples/resident-desk (docs/proposals/re-entrant-residents.md 8): its model passes check, and each panel of its
dashboard answers from the model query. It does not play the scenario's minutes: tests/test_resident_fanout.py runs
the same example compressed."""

import json
import time
from pathlib import Path

import yaml

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.spec import read
from ergostat.store import Project
from ergostat.web.server import Live

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "resident-desk"


def test_the_example_passes_check():
    spec, probs = read(EXAMPLE / "ergostat.yaml")
    assert [str(p) for p in probs if p.level == "error"] == []
    desk, lead = spec.blocks["desk"].resident, spec.blocks["lead"].resident
    assert (desk.by, desk.most, desk.items_each, desk.with_) == ("topic", 3, 2, ("milestone",))
    assert (lead.by, lead.items_each, lead.with_) == ("item", 1, ("tickets",))
    assert {f for f in spec.flows} >= {"tickets-from-customers", "tickets-from-lead", "reopens", "milestones-planned"}
    standin = json.loads((EXAMPLE / "sim" / "standin.json").read_text())
    assert set(standin["rules"]) >= {"open", "planned", "ticket/3"}


def test_each_dashboard_panel_answers(tmp_path):
    p = Project(mdl.load(EXAMPLE))
    p.events.add("ticket.opened", item="ticket/1", source="customer",
                 data={"topic": "login", "origin": "customer", "title": "x"})
    doc = yaml.safe_load((EXAMPLE / "ergostat.yaml").read_text())
    now = time.time()
    for panel in doc["dashboards"]["desk"]["panels"]:
        got = answer(Live(p), p, panel["query"]["model"], {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
        assert not got.get("error"), (panel["name"], got)


def test_its_history_says_the_login_line_costs_more(tmp_path):
    """sim/history.py: eight weeks of the desk's turns, login's costing 2.5 times as much for the last four; the
    day's check then says login rising, billing and docs steady, each with its learned cap (feedback: on)."""
    import importlib.util
    import shutil
    from ergostat.costs import spend
    root = tmp_path / "desk"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("state"))
    p = Project(mdl.load(root))
    spec_ = importlib.util.spec_from_file_location("history", root / "sim" / "history.py")
    history = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(history)
    now = time.time()
    history.play(p, now)
    got = {x["line"]: x for x in spend.check(p, p.model.spec, now=now, force=True)}
    assert got["login"]["state"] == "rising" and got["billing"]["state"] == "steady" and got["docs"]["state"] == "steady"
    assert 2.0 < got["login"]["ratio"] < 3.5
    lines, warn, short = spend.block_words(p, p.model.spec, "desk")
    assert warn and short.startswith("costs more: ") and "Context a turn" in lines[0], lines
    assert spend.learned_cap(p, p.model.spec, "desk", "billing") is not None
