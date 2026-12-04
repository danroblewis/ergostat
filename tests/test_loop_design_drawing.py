"""A loop design drawn as the textbook draws it, and every step's behaviour (ergostat/loopdesign/drawing.py,
page.steps_rows; docs/proposals/designing-loops-step-by-step.md, the status of round 2): the integral its own block,
summers as circles, a cascade's inner loop nested in the outer row, a filter and a second sensor on the return path;
``simulate steps`` a series a step, oldest first."""

from __future__ import annotations

import base64
import json
import shutil
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.loopdesign import drawing as D
from ergostat.loopdesign import record as R
from ergostat.query import engine
from ergostat.store import Project
from ergostat.web.server import Live

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "loop-design"


@pytest.fixture
def live(tmp_path, monkeypatch):
    monkeypatch.setenv("ERGOSTAT_HOME", str(tmp_path / "home"))
    d = tmp_path / "desk"
    shutil.copytree(EXAMPLE, d, ignore=shutil.ignore_patterns("loop-designs"))
    p = Project(mdl.load(d))
    R.new(p, "c", "queue-short")
    for words in ("add-integral desk", "add-cascade", "add-sensor arrivals mix=sum weight=0.5", "add-filter tau=15m",
                  "add-feedforward"):
        w = words.split()
        R.step(p, "c", w[0], w[1:])
    return Live(p)


def ask(live, *qs) -> dict:
    raw = base64.urlsafe_b64encode(json.dumps({"since": 3600, "points": 60, "queries": [
        {"id": str(i), "source": "model", **q} for i, q in enumerate(qs)]}).encode()).decode().rstrip("=")
    return {r["id"]: r for r in engine.answer(live, live.p, raw)["results"]}


def rows_of(got: dict) -> list[dict]:
    return (got.get("data") or {}).get("rows") or got.get("rows") or []


def test_the_design_is_one_row_with_its_integral_summers_and_the_inner_loop_nested(live):
    got = ask(live, {"text": "all | as control", "design": "c"})["0"]
    rows = rows_of(got)
    assert [r["goal"] for r in rows] == ["queue-short"]          # the inner goal served-at nested, not drawn apart
    r = rows[0]
    assert r["design"] and r["integral"]["block"] == "desk-i" and r["integral"]["mark"]["key"] == "integral"
    assert not [x for x in r["controller"].get("also") or [] if x["block"] == "desk-i"]
    kinds = [c.get("kind") for c in r["chain"]]
    assert kinds == ["sum", "sum", "inner"]
    assert r["chain"][0]["below"] == "integral" and r["chain"][1]["ff"]["from"] == "arrivals"
    inner = r["chain"][2]
    assert inner["goal"] == "served-at" and inner["valve"] == "reviewer" and inner["controller"]["block"] == "reviewer-loop"
    assert r["process"]["name"] == "queue" and r["process"]["fn"] == "1/s"
    assert r["valve"]["flow"] == "served" and r["valve"]["sign"] == -1
    s = r["sensor"]
    assert s["part"] == "sensor" and s["filter"]["tau"] == 0.25 and s["mark"]["key"] == "filter"
    assert s["mix"] == {"name": "queue-mixed", "fn": "sum", "with": "arrivals", "sign": "+", "weight": 0.5}


def test_the_inner_loop_draws_its_return_through_a_sensor_and_its_valve_as_a_plain_row_does(live):
    r = rows_of(ask(live, {"text": "all | as control", "design": "c"})["0"])[0]
    inner = r["chain"][2]
    assert inner["sensor"]["name"] == "served-rate" and inner["valve_mark"] is not None and "process" not in inner


def test_an_outer_loop_nests_the_whole_loop_with_its_process_and_its_cascade(live):
    p = live.p
    R.step(p, "c", "add-outer-loop", ["wait", "hold=<= 1.3"])
    r = rows_of(ask(live, {"text": "all | as control", "design": "c"})["0"])[0]
    assert r["goal"] == "wait-held" and r["process"]["name"] == "wait" and r["process"]["fn"] == "f(·)"
    assert "d" not in r and "valve" not in r                      # (inside the frame)
    mid = r["chain"][-1]
    assert mid["kind"] == "inner" and mid["goal"] == "queue-short" and mid["process"]["name"] == "queue"
    assert mid["process"]["d"] == ["arrivals"] and mid["integral"]["block"] == "desk-i"
    assert [x["kind"] for x in mid["between"]][-1] == "inner" and mid["through"] and mid["valve"] == "reviewer"
    assert mid["between"][-1]["goal"] == "served-at"


def test_every_step_shows_only_the_steps_that_watch_what_the_shown_step_does(live):
    R.step(live.p, "c", "add-outer-loop", ["wait", "hold=<= 1.3"])
    got = ask(live, {"text": "all | simulate steps | as series", "design": "c"},
              {"text": "all | simulate steps | as series", "design": "c", "version": "5"})
    names = [s["name"] for s in got["0"]["series"] if s.get("role") != "r"]
    assert len(names) == 1 and names[0].startswith("step 6: added an outer loop")
    assert got["0"]["series"][0]["unit"] == "h"
    assert len([s for s in got["1"]["series"] if s.get("role") != "r"]) == 6 and got["1"]["series"][0]["unit"] == "items"


def test_sensor_of_unpicks_a_weight_by_its_parameter():
    d = {"goals": {"g": {"auxiliary": "m"}}, "parameters": {"arrivals-ahead": {"value": 0.5, "unit": "h"}},
         "auxiliaries": {"m": {"equation": "MAX(stock.queue, arrivals-ahead * flow.arrivals)"}}}
    got = D.sensor_of(d, "g")["mix"]
    assert got["fn"] == "max" and got["weight"] == 0.5 and got["with"] == "arrivals"


def test_a_goal_page_s_row_is_not_redrawn(live):
    got = ask(live, {"text": "all | as control"})["0"]
    assert all(not r.get("design") for r in rows_of(got))


def test_sensor_of_unpicks_mean_and_max():
    d = {"goals": {"g": {"auxiliary": "m"}}, "auxiliaries": {"m": {"equation": "MAX(stock.queue, flow.arrivals)"}}}
    assert D.sensor_of(d, "g")["mix"]["fn"] == "max" and D.sensor_of(d, "g")["read"] == "stock.queue"
    d["auxiliaries"]["m"]["equation"] = "(stock.queue + flow.arrivals) / 2"
    assert D.sensor_of(d, "g")["mix"]["fn"] == "mean"


def test_simulate_steps_answers_a_series_a_step_oldest_first(live):
    got = ask(live, {"text": "all | simulate steps | as series", "design": "c"},
              {"text": "all | simulate steps | as series", "design": "c", "version": "2"},
              {"text": "all | simulate steps | as series"})
    names = [s["name"] for s in got["0"]["series"] if s.get("role") != "r"]
    assert len(names) == 6 and names[0].startswith("step 0: ") and names[1].startswith("step 1: added integral action")
    assert got["0"]["x"] == "elapsed" and got["0"]["times"][-1] == 12 * 3600
    r = [s for s in got["0"]["series"] if s.get("role") == "r"]   # the setpoint, drawn in every step's chart
    assert len(r) == 1 and r[0]["values"][0] == 10 and r[0]["values"][-1] == 6
    assert all(s["unit"] == "items" for s in got["0"]["series"])
    assert len(got["1"]["series"]) == 3 + 1                        # as far as the step shown, and r
    assert got["2"]["series"] == [] and "needs a loop design" in got["2"]["empty"]


def test_candidates_narrow_to_the_part_a_click_chooses(live):
    got = ask(live, {"text": "all | candidates $part | as table", "design": "c"},
              {"text": "all | candidates $part | as table", "design": "c", "vars": {"part": ["sensor"]}},
              {"text": "all | candidates $part | as table", "design": "c", "vars": {"part": ["desk-i"]}})
    def table(x):
        cols = [c["name"] for c in x["columns"]]
        return [dict(zip(cols, r)) for r in x["rows"]]
    every, sensor, integ = table(got["0"]), table(got["1"]), table(got["2"])
    assert len(every) > len(sensor) > 0
    assert {r["part"] for r in sensor} == {"sensor"}
    assert {r["move"].split()[0] for r in integ} >= {"tune", "remove"}
