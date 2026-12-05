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
