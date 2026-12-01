"""Round 3, on a quiet `ai: false` install of examples/aws-sim: the Diagrams opened on modelling's pipeline (the one
system at the top, opened of itself), where the owner's own saved projection was counted on the AI improver's flow
("AI block improver 14.2 changes/day"); and the Overview's "drop where internal" left ergostat's own projections in
"At a glance"."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

from ergostat import model as mdl
from ergostat.fold import default_open
from ergostat.store import Project

ROOT = Path(__file__).resolve().parent.parent


def quiet(d: Path, feeds_only: bool = False) -> Project:
    """The example installed with AI off; ``feeds_only``: its stream collectors alone, none of the support system's
    stocks, flows or roles (a model with nothing of the owner's own yet)."""
    shutil.copytree(ROOT / "examples" / "aws-sim", d)
    text = (d / "ergostat.example.yaml").read_text().replace("ai: true", "ai: false")
    if feeds_only:
        text = text.split("systems:\n", 1)[0] + "blocks:\n" + "".join(
            ln + "\n" for ln in text.splitlines() if ln.startswith("  ") and ": {type: program, daemon:" in ln
            and "system:" not in ln)
    (d / "ergostat.yaml").write_text(text)
    return Project(mdl.load(d))


def test_modelling_alone_is_not_opened_and_the_owner_s_changes_are_the_owner_s(tmp_path):
    p = quiet(tmp_path / "chirp")
    spec = p.model.spec
    assert "modelling" in spec.subsystems(None) and "modelling" not in default_open(spec, None)
    made = spec.flows["changes-made"].sensors
    owner = spec.flows["changes-made-by-owner"]
    assert all("owner" not in str(s.items) for s in made.values()) and "owner" in str(next(iter(owner.sensors.values())).items)
    assert not [b for b in spec.blocks.values() if "flow.changes-made-by-owner" in str(getattr(b, "out", ""))]


def test_drop_where_internal_drops_ergostat_s_own_projections(tmp_path):
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p = quiet(tmp_path / "chirp")
    now = time.time()
    got = answer(Live(p), p, "all | where kind = projection | drop where internal | show name | as table", {},
                 now - 3600, now, 60, time.monotonic() + 30)
    names = [r[[c["name"] for c in got["columns"]].index("name")] for r in got["rows"]]
    assert not [n for n in names if n.startswith("ergostat.")], names


def test_a_quiet_overview_says_what_is_empty_and_what_no_projection_takes(tmp_path):
    """"Stocks and flows: Nothing to draw: the model is empty" beside a Diagrams drawing modelling's model, and "Every
    projection here took events in the window" with no projection at all: each now says what is empty."""
    import json

    from ergostat.datasources import sql
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p = quiet(tmp_path / "chirp", feeds_only=True)
    now = time.time()
    for i in range(5):
        p.events.add("aws.eventbridge", source="ec2-feed", data={"id": f"e{i}"}, at=now - 300 + i)
    got = answer(Live(p), p, "all | drop where internal | drop edges information | as dynamics", {}, now - 3600, now, 60,
                 time.monotonic() + 30)
    assert not got.get("nodes") and got["subset"]["says"].startswith("No part of your own model here yet")
    design = json.loads((ROOT / "ergostat/web/ui/src/lib/designs/current.json").read_text())
    [doc] = [x for x in design["pages"]["overview"]["panels"] if x.get("id") == "no-projection"]
    _, rows = sql.rows(p, p.model.spec, doc["query"]["sql"], {"since": now - 3600, "until": now, "system": ""}, 20)
    assert rows == [("No projection is defined here yet, so none takes the 5 events ec2-feed recorded in the window: "
                     "each is on the Query page (its events source), and a projection (the + in the nav bar) folds them into objects.",)]
