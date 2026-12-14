"""An item a materialization keys by its events' data (an EC2 instance id, an ECS task's ARN: no id glob names its
materialization) is found by its id alone: its page's answer (GET /api/items/ID, no materialization asked), `ergostat item ID`
and the engine's `item` call each give its state and history, never "no item"."""

from __future__ import annotations

import importlib.util
import json
import textwrap
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from ergostat import model as mdl
from ergostat.cli import main
from ergostat.spec import items as its
from ergostat.store import Project
from ergostat.web.server import Live, _answer

ROOT = Path(__file__).resolve().parent
T0 = time.time() - 600

INSTANCE = """
materializations:
  instance:
    query: source == 'ec2'
    key: instance_id
    time: data.time
    fields:
      instance_id: text
      state: {values: [pending, running, stopping, stopped]}
    events:
      changed:
        when: true
        instance_id: data.detail['instance-id']
        state: data.detail.state
"""


def snap() -> dict:
    return {"at": time.time(), "window": 3600.0}


@pytest.fixture
def ec2(tmp_path):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(INSTANCE))
    p = Project(mdl.load(tmp_path))
    for i, st in enumerate(["pending", "running", "stopping"]):
        p.events.add("aws.ec2", source="ec2", at=T0 + i,
                     data={"time": T0 + i, "detail": {"instance-id": "i-322a1da6703d915d3", "state": st}})
    return tmp_path, p


def test_an_item_keyed_by_its_data_is_found_by_its_id_alone(ec2, capsys):
    d, p = ec2
    got = its.detail(p.events, p.model.spec, "i-322a1da6703d915d3")
    assert got is not None and got["materialization"] == "instance" and got["state"] == "stopping" and got["events"] == 3
    page = _answer(Live(p), "items/i-322a1da6703d915d3", {}, p)        # the item page asks with no materialization
    assert page["state"] == "stopping" and [m["to"] for m in page["moves"]][-1] == "stopping"
    assert main(["-C", str(d), "item", "i-322a1da6703d915d3"]) == 0
    assert "stopping" in capsys.readouterr().out
    assert main(["-C", str(d), "item", "i-322a1da6703d915d3", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "stopping"


def test_an_ecs_task_s_arn_is_found_by_its_id_alone(tmp_path):
    spec = importlib.util.spec_from_file_location("story1_build", ROOT / "fixtures" / "story1" / "build.py")
    story = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(story)
    p = story.build(tmp_path / "chirp", time.time())
    arn = its.listing(p.events, p.model.spec, kind="task")["items"][0]["id"]
    assert ":" in arn and "/" in arn
    page = _answer(Live(p), f"items/{quote(arn, safe='')}", {}, p)    # as the page asks it
    assert page["materialization"] == "task" and page["state"] and page["events"] > 1 and page["moves"]
    assert main(["-C", str(tmp_path / "chirp"), "item", arn]) == 0
