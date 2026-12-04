"""Each goal's loop as one textbook row (modelquery/control.py; the Blocks diagram's ``layout: row``, the component
sheet K-Blocks): its parts from the model, its readings' classes, the two rules (nothing acts for it; P, not
identified), where the loop is now from its steps, the function words, and the diagram panel's ``draw:`` options."""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from ergostat import model as mdl
from ergostat.modelquery.answer import answer
from ergostat.modelquery.control import _step, verb
from ergostat.store import Project
from ergostat.web.server import Live

ROOT = Path(__file__).resolve().parent
OPEN = """\
name: open
stocks:
  backlog:
    unit: things
    sensor: {run: echo 3, every: 1m}
  level:
    unit: things
    sensor: {run: echo 1, every: 1m}
flows:
  arriving:
    to: backlog
goals:
  backlog-small:
    stock: backlog
    hold: "<= 5"
  level-held:
    stock: level
    hold: ">= 1"
"""


def ask(p, live, text: str) -> dict:
    now = time.time()
    return answer(live, p, text, {}, now - 3600, now, 60, now + 20)


@pytest.fixture(scope="module")
def chirp(tmp_path_factory):
    d = tmp_path_factory.mktemp("rows") / "chirp"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    p = Project(mdl.load(d))
    return p, Live(p)


@pytest.fixture(scope="module")
def open_(tmp_path_factory):
    d = tmp_path_factory.mktemp("rows") / "open"
    d.mkdir()
    (d / "ergostat.yaml").write_text(OPEN)
    p = Project(mdl.load(d))
    return p, Live(p)


def test_a_goals_loop_is_a_row_of_its_controller_actuators_valve_process_and_sensor(chirp):
    got = ask(*chirp, "modelling | goal events-explained | as control")
    assert got["shape"] == "control" and [r["goal"] for r in got["rows"]] == ["events-explained"]
    r = got["rows"][0]
    assert r["r"] == {"value": "≤ 0", "class": "literal"} and r["e"]["class"] == "computed"
    assert (r["controller"]["block"], r["controller"]["fn"], r["controller"]["rung"]) == ("drafter", "draft", "ai")
    assert [(c["block"], c["fn"]) for c in r["chain"]] == [("judge", "test")]
    assert r["valve"]["flow"] == "events-taken" and r["valve"]["drawn"] and r["v"]["sign"] == -1
    assert r["d"]["names"] == ["unexplained-arrived"] and r["d"]["signs"] == [1]
    assert r["process"]["fn"] == "1/s" and r["process"]["integrator"] and r["process"]["says"] == "stock, events"
    assert r["sensor"]["part"] == "sensor.unexplained-events.main" and r["sensor"]["every"] == "every 2m"
    assert r["u"]["value"] == "0" and r["step"] is None                   # nothing runs, nothing is off


def test_a_system_draws_each_of_its_goals_and_an_implied_onoff_controls_when_nothing_written_does(chirp):
    got = ask(*chirp, "modelling | as control")
    assert sorted(r["goal"] for r in got["rows"]) == ["events-explained", "model-fits", "requests-handled"]
    one = ask(*chirp, "chirp | as control")["rows"]
    assert [r["goal"] for r in one] == ["pending-short"]
    r = one[0]
    assert r["controller"]["fn"] == "on/off" and r["controller"]["implied"]
    assert r["chain"][0]["block"] == "starter" and r["chain"][0]["role"] == "valve" and not r["valve"]["drawn"]
    hr = ask(*chirp, "modelling | goal requests-handled | as control")["rows"][0]
    assert hr["controller"]["block"] == "fixer" and [x["block"] for x in hr["controller"]["also"]] == ["modeller", "redesigner"]


def test_a_goal_step_takes_a_goals_id_as_a_model_tables_first_column_names_it(chirp):
    got = ask(*chirp, "modelling | goal goal.model-fits | as control")
    assert [r["goal"] for r in got["rows"]] == ["model-fits"]


def test_nothing_acts_for_it_and_a_process_nobody_identified_are_said(open_):
    rows = {r["goal"]: r for r in ask(*open_, "all | as control")["rows"]}
    b = rows["backlog-small"]
    assert b["controller"] is None and b["u"]["value"] == "none" and b["valve"] is None
    assert b["process"]["fn"] == "1/s"                                    # a stock with a flow: an integrator
    lv = rows["level-held"]
    assert lv["process"] == {**lv["process"], "fn": "P", "identified": False}   # no flows: P, not identified
    assert lv["d"] is None


def test_where_the_loop_is_now_is_its_first_stop_else_the_step_under_way():
    chain = [{"block": "drafter", "type": "ai"}, {"block": "judge", "type": "judge"}]
    stuck = {"steps": [{"step": "block", "block": "drafter", "stuck": True, "says": "the drafter's last 3 runs proposed nothing"}]}
    assert _step(None, chain, stuck, "stuck") == {"part": "drafter", "says": "stuck here", "stuck": True,
                                                  "line": "the drafter's last 3 runs proposed nothing",
                                                  "word": "nothing proposed", "tone": "warn"}
    judging = {"steps": [{"step": "block", "block": "drafter", "stuck": False, "says": "the drafter ran 2m ago"},
                         {"step": "changes", "at": "judge", "stuck": False, "says": "1 change ...: 1 with the judge"}]}
    assert _step(None, chain, judging, "correcting")["part"] == "judge"
    running = {"steps": [{"step": "block", "block": "drafter", "stuck": False, "says": "the drafter is running (for 1m)"}]}
    assert _step(None, chain, running, "correcting") == {"part": "drafter", "says": "now", "stuck": False,
                                                         "line": "the drafter is running (for 1m)",
                                                         "word": None, "tone": None}
    unmoved = {"steps": [{"step": "stock", "stuck": True, "says": "it acted, and x did not move"}]}
    assert _step(None, chain, unmoved, "stuck")["part"] == "process"
    assert _step(None, chain, None, "met") is None


@pytest.mark.parametrize("name, word", [("drafter", "draft"), ("model-reviewer", "review"), ("improver", "improve"),
                                        ("modeller", "model"), ("fixer", "fix"), ("redesigner", "redesign"),
                                        ("events-taken", "take"), ("task-starts", "start"), ("model-mended", "mend"),
                                        ("requests-answered", "answer"), ("ec2-feed", "feed")])
def test_a_blocks_function_word_is_read_from_its_name(name, word):
    assert verb(name) == word


def test_the_modelling_templates_blocks_say_their_function_words(chirp):
    r = ask(*chirp, "modelling | goal events-explained | as control")["rows"][0]
    assert (r["controller"]["fn"], r["controller"]["fn_class"]) == ("draft", "literal")
    assert [(c["fn"], c["fn_class"]) for c in r["chain"]] == [("test", "literal")]
    assert (r["valve"]["flow"], r["valve"]["fn"], r["valve"]["fn_class"]) == ("events-taken", "write", "literal")
    p, _ = chirp
    assert {n: p.model.spec.blocks[n].function for n in ("drafter", "judge", "fixer", "modeller", "improver")} == {
        "drafter": "draft", "judge": "test", "fixer": "fix", "modeller": "model", "improver": "improve"}
    mended = ask(*chirp, "modelling | goal model-fits | as control")["rows"][0]["valve"]
    assert (mended["fn"], mended["fn_class"]) == ("mend", "computed")    # none written: guessed from its name


OWN = OPEN + """\
blocks:
  shrinker:
    type: program
    function: trim
    run: echo 1
    goal: backlog-small
    out: flow.served
"""


def test_a_function_written_is_drawn_and_one_that_is_not_one_short_word_is_an_error(tmp_path):
    from ergostat.spec import read
    d = tmp_path / "own"
    d.mkdir()
    f = d / "ergostat.yaml"
    own = OWN.replace("flows:\n  arriving:\n    to: backlog\n",
                      "flows:\n  arriving:\n    to: backlog\n  served:\n    from: backlog\n    function: serve\n")
    f.write_text(own)
    p = Project(mdl.load(d))
    assert p.model.spec.blocks["shrinker"].function == "trim" and p.model.spec.flows["served"].function == "serve"
    r = {x["goal"]: x for x in ask(p, Live(p), "all | as control")["rows"]}["backlog-small"]
    assert [(c["block"], c["fn"], c["fn_class"]) for c in r["chain"]] == [("shrinker", "trim", "literal")]
    assert (r["controller"]["fn"], r["controller"]["fn_class"]) == ("on/off", "computed")   # (the onoff it implies)
    for bad in ("draft it", "Draft", "a-very-long-word", "1"):
        f.write_text(own.replace("function: trim", f"function: {bad!r}"))
        errs = [x for x in read(f)[1] if x.level == "error"]
        assert [x.code for x in errs] == ["bad-function"], (bad, [x.message for x in errs])
        assert "block shrinker.function: one short word" in errs[0].message


def test_the_diagram_panels_draw_options_are_checked_and_offered_to_the_editor(tmp_path):
    from ergostat.spec import read
    from ergostat.web.dashboard_api import kinds
    d = tmp_path / "m"
    shutil.copytree(ROOT / "fixtures" / "model-query", d)
    f = d / "ergostat.yaml"
    base = f.read_text()

    def errors(draw: str) -> list[str]:
        f.write_text(base + f"""
dashboards:
  pics:
    panels:
      - {{panel: diagram, query: {{model: "modelling | goal events-explained | as control"}}, draw: {draw}}}
""")
        return [x.message for x in read(f)[1] if x.level == "error"]
    assert errors("{layout: row, values: live, live: true, mark: true, notes: stuck}") == []
    assert errors("{layout: row, mark: {part: drafter, says: 'now: round 2'}}") == []
    assert any("draw.layout" in e for e in errors("{layout: column}"))
    assert any("draw.mark" in e for e in errors("{layout: row, mark: {says: x}}"))
    assert any("not an option" in e for e in errors("{layout: row, colour: red}"))
    k = kinds()["diagram"]
    assert {"layout", "values", "live", "mark", "notes"} <= set(k["draw"]) and "draw" in k["params"]


def test_a_resident_that_says_it_affects_its_goal_is_its_controller_and_its_flows_its_valves(tmp_path):
    """examples/resident-integrator (docs/bible/proposals/block-symbols.md): the integrator, an ai block on events with
    ``affects: goal.ready-merged`` and its merges and rejections as outputs, is the loop's controller, its own valve;
    the flows it moves are never the loop's disturbances (invariant 7)."""
    from ergostat.blockdiagram import diagram
    d = tmp_path / "ri"
    shutil.copytree(ROOT.parent / "examples" / "resident-integrator", d)
    p = Project(mdl.load(d))
    lp = p.model.spec.loop("ready-merged")
    assert lp.controllers == ["integrator"] and lp.valves == ["merges", "rejections"]
    assert "merges" not in lp.disturbances and "rejections" not in lp.disturbances
    r = ask(p, Live(p), "all | goal ready-merged | as control")["rows"][0]
    assert (r["controller"]["block"], r["controller"]["rung"]) == ("integrator", "ai")
    assert r["valve"]["flow"] == "merges" and r["valve"]["block"] == "integrator"
    assert r["d"] is None and r["others"] == [{"flow": "suites-passed", "block": "builder", "sign": 1}]   # the builder's
    node = next(n for n in diagram(p.model, {})["nodes"] if n["id"] == "blk:integrator")
    assert node["role"] == "controller" and node["tier"] == "ai"


ZOO = ROOT.parent / "docs" / "bible" / "proposals" / "block-symbols" / "zoo.yaml"


@pytest.fixture(scope="module")
def zoo(tmp_path_factory):
    d = tmp_path_factory.mktemp("rows") / "zoo"
    d.mkdir()
    shutil.copy(ZOO, d / "ergostat.yaml")
    p = Project(mdl.load(d))
    return p, Live(p)


def row(zoo, goal: str) -> dict:
    return ask(*zoo, f"all | goal {goal} | as control")["rows"][0]


def test_another_loops_valve_into_the_stock_is_never_a_disturbance(zoo):
    """docs/bible/proposals/block-symbols.md §9: worker2 moves served2 out of queue, so it is a valve, not one of
    queue-short's disturbances (invariant 7: an input no valve controls); it is said apart, with its block."""
    p, _ = zoo
    lp = p.model.spec.loop("queue-short")
    assert lp.disturbances == ["arrivals"] and lp.others == ["served2"]
    r = row(zoo, "queue-short")
    assert r["d"]["names"] == ["arrivals"] and r["others"] == [{"flow": "served2", "block": "worker2", "sign": -1}]


def test_the_blocks_between_the_controller_and_its_actuator_are_drawn_in_order(zoo):
    r = row(zoo, "queue-short")
    assert r["controller"]["block"] == "pctl"
    assert [c["block"] for c in r["chain"]] == ["lim", "dl", "server"] and r["valve"]["block"] == "server"


def test_two_actuators_side_by_side_are_drawn_in_parallel_not_in_series(zoo):
    r = row(zoo, "errs-none")
    assert [c["block"] for c in r["chain"]] == ["fixer"], r["chain"]
    assert r["chain"][0]["beside"] == [{"block": "classifier", "rung": "narrow-ai"}]
    assert r["valve"]["flow"] == "fixes" and r["valve"]["block"] == "fixer"
    assert "auto-fixes" not in (r["d"] or {}).get("names", [])
