"""What a block did, and why (SPEC §9.1, spec/traces.py): one trace at every rung, woke, saw, did, produced and
effect, on a run's object (``ergostat.run``) and on a continuous block's episode (``ergostat.episode``)."""

from __future__ import annotations

import textwrap
from pathlib import Path

from ergostat import model as mdl
from ergostat import runner
from ergostat.spec import episodeitems, runitems, traces
from ergostat.spec import items as its
from ergostat.spec.engine import Engine
from ergostat.spec.item_sets import ItemSet, select
from ergostat.store import Project

MODEL = """\
name: t
stocks:
  q: {unit: things, sensor: {run: echo 7, every: 1h}}
flows:
  drained: {from: q}
goals:
  low: {stock: q, hold: "<= 5"}
blocks:
  relay: {type: onoff, goal: low, out: block.drain}
  rule: {type: expr, in: {x: stock.q}, expr: "1 if x > 5 and x < 100 else 0"}
  drain:
    type: program
    run: python3 drain.py
    out: flow.drained
  guess:
    type: program
    run: python3 guess.py
materializations:
  flower:
    query: key.startswith('flower/')
    fields:
      state: {values: [wrong, right]}
      species: text
    events:
      corrected: {when: "type == 'flower.corrected'", species: data.species, state: set('right')}
"""
DRAIN = ('import sys, json\nsys.stdin.read()\n'
         'for i in range(60): print(f"line {i}", file=sys.stderr)\n'
         'print(json.dumps({"out": "flow.drained", "moved": 3}))\n'
         'print(json.dumps({"event": "flower.corrected", "item": "flower/f-117", "data": {"species": "versicolor"}}))\n'
         'print(json.dumps({"claim": {"says": "drained 3", "check": {"exit": 0}}}))\n')
GUESS = ('import sys, json\nsys.stdin.read()\n'
         'print(json.dumps({"prediction": "versicolor", "confidence": 0.82, '
         '"features": {"petal width": 0.41, "petal length": -0.6}}))\n')


def project(tmp_path: Path) -> Project:
    runner.STOPPING.clear()
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    (tmp_path / "drain.py").write_text(DRAIN)
    (tmp_path / "guess.py").write_text(GUESS)
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def fields(p, id: str) -> dict:
    return its.detail(p.events, p.model.spec, id)["fields"]


def run_id(p, block: str) -> str:
    (end,) = [x for x in p.events.query(n=None, type="agent.ran,agent.failed") if x["item"] == block]
    return runitems.id_of(block, end["causedby"])


def test_a_programs_run_keeps_its_output_bounded_and_its_trace(tmp_path):
    p = project(tmp_path)
    e = Engine(p, say=lambda s: None)
    e.signals["stock.q"] = 7.0
    e.run_block(p.model.spec.blocks["drain"], "by hand")
    f = fields(p, run_id(p, "drain"))
    assert f["woke"] == [{"what": "by hand", "value": None, "link": None}]
    out = f["did"]["output"]
    assert out["lines"] == 60 and out["bytes"] > 0 and not out["whole"]
    assert out["head"].splitlines()[0] == "line 0" and out["tail"].splitlines()[-1] == "line 59"
    assert len(out["head"].splitlines()) == traces.OUTPUT_LINES          # bounded: head and tail, never the whole
    kinds = {x["kind"]: x for x in f["produced"]}
    assert kinds["flow"]["what"] == "flow.drained" and kinds["flow"]["count"] == 3
    assert kinds["claim"]["what"] == "drained 3" and kinds["claim"]["link"].startswith("ergostat.claim/")


def test_narrow_ai_reports_its_prediction_into_its_trace(tmp_path):
    p = project(tmp_path)
    Engine(p, say=lambda s: None).run_block(p.model.spec.blocks["guess"], "by hand")
    did = fields(p, run_id(p, "guess"))["did"]
    assert did["prediction"] == "versicolor" and did["confidence"] == 0.82
    assert did["features"][0] == {"feature": "petal length", "weight": -0.6}   # the heaviest first
    assert not [x for x in p.events.query(n=None, type="agent.refused")]       # (a prediction line is never refused)


def test_a_commanded_run_says_what_woke_it_and_what_it_saw(tmp_path):
    p = project(tmp_path)
    e = Engine(p, say=lambda s: None)
    e.start = lambda *a, **k: False                                 # (the pass decides; the run is by hand below)
    p.measurements.add(next(iter(p.model.spec.stocks["q"].sensors.values())).series, 7.0)
    e.evaluate(full=True)
    e.run_block(p.model.spec.blocks["drain"], "command")
    f = fields(p, run_id(p, "drain"))
    assert f["woke"][0]["what"] == "relay commanded it" and f["woke"][0]["value"] == 1.0
    assert f["woke"][0]["link"].startswith("ergostat.episode/relay/")          # its decision, to open
    assert f["saw"]["goals"]["low"]["value"] == 7.0
    assert f["effect"]["goal"] == "low" and f["effect"]["before"] == 7.0


def test_a_controllers_switch_and_a_rules_change_are_episodes_with_their_evaluation(tmp_path):
    p = project(tmp_path)
    e = Engine(p, say=lambda s: None)
    e.start = lambda *a, **k: False
    p.measurements.add(next(iter(p.model.spec.stocks["q"].sensors.values())).series, 7.0)
    e.evaluate(full=True)
    got = select(p.events, p.model.spec, ItemSet(episodeitems.EPISODE), n=25)
    by = {r["id"].split("/")[1]: r for r in got["items"]}
    assert set(by) >= {"relay", "rule"}, by
    relay = fields(p, by["relay"]["id"])
    assert by["relay"]["state"] == "switched-on" and relay["kind"] == "switched on"
    assert relay["did"]["before"] is None and relay["did"]["after"] == 1.0 and "on while low is off" in relay["did"]["law"]
    assert relay["saw"]["goal.low.off"] == 1.0                                  # its inputs as it read them
    rule = fields(p, by["rule"]["id"])
    conds = rule["did"]["conditions"]
    assert conds[-1]["term"] == "1 if x > 5 and x < 100 else 0" and conds[-1]["value"] == 1.0
    assert any(c["term"] == "x > 5" and c["value"] == 1.0 for c in conds)       # each term with its value
    assert any(c.get("branch") == "then" for c in conds)
    assert rule["saw"] == {"stock.q": 7.0}


def test_a_daemons_lifecycle_is_its_episodes():
    evs = [{"id": "d1", "seq": 1, "time": 1.0, "type": "ergostat.daemon.started", "item": "ergostat.daemon/feed",
            "source": "ergostat", "data": {"daemon": "feed", "pid": 10, "restarts": 0, "why": ""}},
           {"id": "d2", "seq": 2, "time": 5.0, "type": "ergostat.daemon.restarted", "item": "ergostat.daemon/feed",
            "source": "ergostat", "data": {"daemon": "feed", "why": "exited 1", "exit": 1, "restarts": 1}}]
    a, b = episodeitems.derived(evs)
    assert a["item"] == "ergostat.episode/feed/d1" and a["data"]["kind"] == "started"
    assert a["data"]["why"] == "its first start"
    assert b["data"]["kind"] == "restarted" and b["data"]["why"] == "exited 1" and b["data"]["did"]["exit"] == 1
    it = its.fold(b["item"], [b], episodeitems.episode_kind())
    assert it.state == "restarted"


def test_clip_bounds_any_value():
    big = {f"k{i}": "x" * 5000 for i in range(100)}
    out = traces.clip(big)
    assert len(str(out)) < traces.MOST_BYTES * 2
    assert traces.clip(list(range(1000)))[-1] == f"… {1000 - traces.MOST_ITEMS} more"


# ---- read back: the model query, the API

def ask(p, text, values=None):
    import time

    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    now = time.time()
    got = answer(Live(p), p, text, values or {}, now - 3600, now + 5, 60, time.monotonic() + 10, False)
    assert not got.get("error"), got
    names = [c["name"] for c in got["columns"]]
    return [dict(zip(names, r, strict=False)) for r in got["rows"]]


def driven(tmp_path):
    p = project(tmp_path)
    e = Engine(p, say=lambda s: None)
    e.start = lambda *a, **k: False
    series = next(iter(p.model.spec.stocks["q"].sensors.values())).series
    p.measurements.add(series, 7.0)
    e.evaluate(full=True)
    e.run_block(p.model.spec.blocks["drain"], "command")
    e.run_block(p.model.spec.blocks["guess"], "by hand")
    p.measurements.add(series, 2.0)
    e.evaluate()
    return p, e


def test_the_episodes_step_lists_a_controllers_history_and_runs_say_their_trace_in_a_line(tmp_path):
    p, _ = driven(tmp_path)
    eps = ask(p, "all | where kind = block and name = relay | episodes | as table")
    assert [r["kind"] for r in eps] == ["switched off", "switched on"]          # newest first
    assert eps[1]["ended"] == eps[0]["started"] and eps[0]["ended"] is None     # each lasts till the next
    assert eps[1]["did"] == "– → 1: its measure = 7" and eps[0]["did"] == "1 → 0: its measure = 2"
    runs = {r["block"]: r for r in ask(p, "all | where kind = block | runs | as table")}
    assert runs["drain"]["woke"] == "relay commanded it 1" and runs["drain"]["did"] == "line 59"
    assert runs["guess"]["did"] == "predicted versicolor (0.82)"
    got = ask(p, "all | item $item | items | field did.features | as table",
              {"item": next(r["id"] for r in runs.values() if r["block"] == "guess")})
    assert got and got[0]["feature"] == "petal length"


def test_a_blocks_now_history_and_now_since(tmp_path):
    p, _ = driven(tmp_path)
    got = {r["name"]: r for r in ask(p, "all | where kind = block | show name, history, now, now since | as table")}
    assert got["relay"]["history"] == "episodes" and got["relay"]["now"].startswith("switched off since")
    assert got["drain"]["history"] == "runs" and got["drain"]["now"].startswith("idle since its last run")
    assert got["drain"]["now since"] is not None
    assert got["rule"]["now"].startswith("switched off since") or got["rule"]["now"].startswith("switched on since")


def test_the_api_reads_one_trace_and_a_blocks_history(tmp_path):
    p, _ = driven(tmp_path)
    spec = p.model.spec
    h = traces.of_block(p.events, spec, "relay")
    assert h["history"] == "episodes" and [r["kind"] for r in h["items"]] == ["switched off", "switched on"]
    assert h["now"]["ended"] is None and h["items"][1]["ended"] == h["items"][0]["started"]
    t = traces.read(p.events, spec, h["items"][1]["id"])
    assert t["as"] == "episode" and t["did"]["after"] == 1.0 and set(traces.PARTS) <= set(t)
    r = traces.of_block(p.events, spec, "drain")
    t = traces.read(p.events, spec, r["now"]["id"])
    assert t["as"] == "run" and t["woke"][0]["what"] == "relay commanded it"
    claim = next(x for x in t["produced"] if x["kind"] == "claim")
    assert claim["verdict"] == "verified"                                        # (checked after the run: as it is now)


def test_why_does_it_think_this_from_an_items_field_to_the_run_that_set_it(tmp_path):
    p, _ = driven(tmp_path)
    by = {r["field"]: r for r in ask(p, "all | item $item | items | lineage | as table", {"item": "flower/f-117"})}
    run = by["species"]["set in"]
    assert by["species"]["value"] == "versicolor" and run.startswith("ergostat.run/drain/")
    assert by["state"]["set in"] == run
    t = traces.read(p.events, p.model.spec, run)                 # its trace: what woke it and what it saw
    assert t["woke"][0]["what"] == "relay commanded it" and t["saw"]["goals"]["low"]["value"] == 7.0
    assert any(x["what"] == "flower.corrected" and x["link"] == "flower/f-117" for x in t["produced"])


def test_a_blocks_episodes_are_capped_in_the_index_and_a_trace_is_bounded(tmp_path):
    p = project(tmp_path)
    n = episodeitems.KEPT + 50
    p.events.add_many([{"type": "controller.decided", "item": "low", "source": "relay", "time": 1000.0 + i,
                        "data": {"decision": "act", "block": "relay", "value": float(i % 2),
                                 "saw": {"x": "y" * 10_000}, "did": traces.clip({"big": list(range(10_000))})}}
                       for i in range(n)])
    got = select(p.events, p.model.spec, ItemSet(episodeitems.EPISODE, where={"block": ["relay"]}), n=5)
    assert got["total"] == episodeitems.KEPT                     # the newest KEPT: never the record's count
    assert len(str(traces.clip({"x": "y" * 10_000, "l": list(range(10_000))}))) < traces.MOST_BYTES
    out = traces.output_of("a\n" * 5000, "b\n" * 5000, 20_000, 10_000)
    assert len(out["head"]) <= traces.OUTPUT_BYTES and len(out["tail"]) <= traces.OUTPUT_BYTES


def test_a_runs_last_line_is_read_for_its_words_never_cut_mid_json():
    from ergostat.spec.traces import last_line
    assert last_line('x\n{"status": {"item": "ticket/3", "is": "done", "says": "fixed the login"}}') == "fixed the login"
    assert last_line('{"status": {"item": "ticket/3", "is": "done", "state": "r') == "item ticket/3, is done"
    long = last_line("word " * 80)
    assert long.endswith("…") and len(long) <= 200 and "wor…" not in long
