"""A loop design on the query surface (ergostat/loopdesign/page.py, docs/bible/proposals/loop-design.md): the binding
design: and version: beside model:, the steps simulate, simulate before, scores, marks and candidates, definition with
a design bound, and the action set's endpoint."""

from __future__ import annotations

import base64
import json
import shutil
from pathlib import Path

import pytest

from ergostat import model as mdl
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
    R.new(p, "tonight", "queue-short")
    R.step(p, "tonight", "tune", ["desk.gain=8"])
    return Live(p)


def ask(live, *qs) -> dict:
    raw = base64.urlsafe_b64encode(json.dumps({"since": 3600, "points": 60, "queries": [
        {"id": str(i), "source": "model", **q} for i, q in enumerate(qs)]}).encode()).decode().rstrip("=")
    return {r["id"]: r for r in engine.answer(live, live.p, raw)["results"]}


def test_simulate_answers_four_series_with_roles_and_elapsed_seconds(live):
    got = ask(live, {"text": "all | simulate | show r, y, e, u | as series", "design": "tonight"})["0"]
    assert [s["role"] for s in got["series"]] == ["r", "y", "e", "u"]
    assert got["times"][0] == 300 and got["times"][-1] == 12 * 3600 and got["x"] == "elapsed"


def test_without_a_binding_it_answers_empty_and_says_why(live):
    got = ask(live, {"text": "all | simulate | show r, y | as series"},
              {"text": "all | candidates | as table"})
    assert got["0"]["series"] == [] and "needs a loop design" in got["0"]["empty"]
    assert got["1"]["rows"] == []


def test_simulate_before_at_step_0_is_empty_and_said(live):
    got = ask(live, {"text": "all | simulate before | show y | as series", "design": "tonight", "version": "0"},
              {"text": "all | simulate before | show y | as series", "design": "tonight"})
    assert got["0"]["series"] == [] and "no step before" in got["0"]["empty"]
    assert got["1"]["series"] and got["1"]["series"][0]["name"].endswith("step 0")


def test_scores_equal_show_and_candidates_carry_verbs(live):
    got = ask(live, {"text": "all | simulate | scores | as table", "design": "$item", "params": {"item": "ergostat.loop-design/tonight"}},
              {"text": "all | candidates | as table", "design": "tonight"},
              {"text": "all | simulate | marks | as table", "design": "tonight"},
              {"text": "all | definition | as document", "design": "tonight", "version": "0"})
    cols = [c["name"] for c in got["0"]["columns"]]
    rows = [dict(zip(cols, r)) for r in got["0"]["rows"]]
    shown = R.show(live.p, "tonight")
    assert [r["said"] for r in rows] == [r["said"] for r in shown["table"]]
    ccols = [c["name"] for c in got["1"]["columns"]]
    cands = [dict(zip(ccols, r)) for r in got["1"]["rows"]]
    assert cands and all(c["id"].startswith("tonight|") and c["kind"] in ("design", "reality") for c in cands)
    assert any(c["verbs"] == ["make"] for c in cands)
    assert [r[1] for r in got["2"]["rows"]][0] == "ceiling 10 → 6"
    assert "gain: 2" in got["3"]["text"] and got["3"]["text"].startswith("loop-design: tonight")


def test_the_design_is_drawn_not_the_model(live):
    got = ask(live, {"text": "all | as dynamics", "design": "tonight"})["0"]
    labels = {n.get("label") for n in got["nodes"]}
    assert "queue" in labels and "backlog" not in labels          # the model has a backlog; the design has not
    bad = ask(live, {"text": "all | as dynamics", "design": "tonight", "version": "9"})["0"]
    assert "no step 9" in bad["error"]


def test_the_endpoint_makes_a_step_by_the_person_signed_in(live):
    from ergostat.web.loopdesign_api import post
    code, got = post(live, "loop-design/tonight/make", json.dumps({"id": "tonight|tune desk.gain=4"}).encode())
    assert code == 200 and got["n"] == 2 and got["by"] == "the owner (person)"
    code, got = post(live, "loop-design/tonight/step", json.dumps({"input": "back-to 0"}).encode())
    assert code == 200 and got["n"] == 3
    code, got = post(live, "loop-design/tonight/make", json.dumps({"id": "tonight|tune desk.gain=lots"}).encode())
    assert code == 400 and "does not compile" in got["error"]


def test_the_head_says_which_step_is_shown_and_an_earlier_step_offers_no_make(live):
    got = ask(live, {"text": "all | definition | show name, step, of, shown, said | as table", "design": "tonight",
                     "version": "0"},
              {"text": "all | definition | show step, shown | as table", "design": "tonight"},
              {"text": "all | candidates | as table", "design": "tonight", "version": "0"})
    cols = [c["name"] for c in got["0"]["columns"]]
    row = dict(zip(cols, got["0"]["rows"][0]))
    assert row["step"] == 0 and row["of"] == 1 and "an earlier step" in row["shown"]
    c1 = [c["name"] for c in got["1"]["columns"]]
    r1 = dict(zip(c1, got["1"]["rows"][0]))
    assert r1["step"] == 1 and "the newest" in r1["shown"]
    assert got["2"]["rows"] == [] and "earlier step" in got["2"]["empty"]


def test_a_design_s_loop_is_never_said_unmeasured(live):
    got = ask(live, {"text": "all | as control", "design": "tonight"})["0"]
    loops = [r for r in got["rows"] if isinstance(r, dict)]
    assert loops and all(not lp.get("word") for lp in loops)
    assert "unmeasured" not in json.dumps(loops)


def test_back_on_a_step_s_row(live):
    from ergostat.web.loopdesign_api import post
    st = R.steps_of(live.p, "tonight")
    assert st[0]["steps"]["id"] == "tonight|0" and st[0]["steps"]["verbs"] == ["back"]
    code, got = post(live, "loop-design/tonight/back", json.dumps({"id": "0"}).encode())
    assert code == 200 and got["n"] == 2 and got["said"].startswith("back to step 0")


def test_the_head_is_the_step_s_fields_as_a_document(live):
    got = ask(live, {"text": "all | definition | show name, goal, shown, said, by, rung, verdict_said | as document",
                     "design": "tonight"})["0"]
    assert got["format"] == "fields" and got["value"]["name"] == "tonight" and got["value"]["goal"] == "queue-short"
    assert "the newest" in got["value"]["shown"] and got["value"]["rung"] == "person"
